import json
from html import escape
from datetime import date, timedelta


def hourly_totals(records):
    totals={}
    for r in records:
        if r.get('source')!='camera' or 'trial' in r:
            continue
        for key,(valid,dev) in r.get('hourly',{}).items():
            if valid<=0:
                continue
            pair=totals.setdefault(key,[0.,0.])
            pair[0]+=valid
            pair[1]+=dev
    return totals


def heatmap(r,history):
    if not r.get('hourly'):
        return '<p>这次记录没有可用的分时数据。</p>'
    last=date.fromisoformat(max(r['hourly'])[:10])
    totals=hourly_totals([r]+[json.loads(raw) for _,_,raw in history[1:]])
    days=[(last-timedelta(days=i)).isoformat() for i in reversed(range(7))]
    out=['<h3>七天坐姿热力图　·　每小时偏离占比</h3>',
         f'<p>{days[0]} 至 {days[-1]}　按本地时间统计，仅含截至本次的日常监测。</p>',
         '<table cellspacing="2" cellpadding="3" width="100%"><tr><td>日期</td>']
    out.extend(f'<td align="center"><small>{h:02d}</small></td>' for h in range(24))
    out.append('</tr>')
    by_hour={}
    for day in days:
        out.append(f'<tr><td>{day[5:]}</td>')
        for h in range(24):
            valid,dev=totals.get(f'{day}T{h:02d}',(0,0))
            bg,fg,text='#edf1f2','#859795','·'
            if valid:
                bucket=by_hour.setdefault(h,[0.,0.])
                bucket[0]+=valid
                bucket[1]+=dev
                ratio=dev/valid
                bg,fg=('#d1f0e6','#185b4a') if ratio<.1 else (
                    ('#87d6bd','#143e35') if ratio<.25 else (
                    ('#288c78','white') if ratio<.5 else ('#115346','white')))
                text='&lt;1' if 0<ratio<.01 else str(round(ratio*100))
            out.append(f'<td align="center" bgcolor="{bg}"><font color="{fg}" size="2">{text}</font></td>')
        out.append('</tr>')
    out.append('</table><p>灰点表示没有有效数据，0 表示未确认偏离。数字为百分比，颜色越深占比越高。旧版记录不补算。</p>')
    eligible=[h for h,(v,d) in by_hour.items() if v>=300]
    if len(eligible)>=2:
        peak=max(eligible,key=lambda h:by_hour[h][1]/by_hour[h][0])
        v,d=by_hour[peak]
        if d:
            out.append(f'<p>在累计有效监测满 5 分钟的时段中，{peak:02d}:00–{peak:02d}:59 偏离占比最高，为 {d/v:.1%}（有效 {v/60:.1f} 分钟）。</p>')
    else:
        out.append('<p>至少两个不同时段各累计 5 分钟有效监测后显示时段对比。</p>')
    return ''.join(out)


def timeline(r):
    """Render an offline chart. Older records only contain event onset times."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt, QRect
    from PySide6.QtGui import QImage, QPainter, QColor, QFont
    from posture import LABELS
    total = r['valid_seconds'] + r['invalid_seconds']
    if not total or not r['events']:
        return ''
    image=QImage(800,150,QImage.Format.Format_RGB32)
    image.fill(QColor('#f4f8f7'))
    p=QPainter(image)
    p.setFont(QFont('Microsoft YaHei',10))
    try:
        for i,label in enumerate(r.get("event_counts") or LABELS):
            y=19+34*i
            p.setPen(QColor('#254946'))
            p.drawText(14,y+13,label)
            p.fillRect(120,y,650,15,QColor('#dfebe8'))
            for event in r['events']:
                if event['type']!=label: continue
                x=120+min(647,int(650*event['elapsed']/total))
                width=max(3,round(650*event.get('duration',0)/total))
                p.fillRect(x,y,min(width,770-x),15,QColor(('#128373','#487ab5','#c77e36')[i]))
        for i in range(5):
            t=round(total*i/4)
            p.drawText(QRect(90+round(i*162.5),112,60,24),Qt.AlignmentFlag.AlignCenter,
                       f'{t//60:02d}:{t%60:02d}')
    finally:
        p.end()
    buf=QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf,'PNG')
    encoded=bytes(buf.data().toBase64()).decode('ascii')
    legend='色带表示确认偏离的时段，重叠动作分行显示。' if 'duration' in r['events'][0] else '旧记录仅显示触发时刻。'
    return f'<h3>姿态变化　·　分 / 秒</h3><p><img src="data:image/png;base64,{encoded}"></p><p>{legend} 暂停时间已扣除。</p>'


def bar(value, color='#198574'):
    n = round(240 * min(1, max(0, value)))
    cells = ''.join(f'<td bgcolor="{shade}" width="{width}">&nbsp;</td>'
                    for width,shade in ((n,color),(240-n,'#dce6e8')) if width)
    return f'<table cellspacing="0" cellpadding="0"><tr>{cells}</tr></table>'


def daily_feedback(r, history):
    parts=[]
    if 'auto_pauses' in r:
        parts.append(f'<p>连续缺少头肩画面达 3 秒共 {r["auto_pauses"]} 次，期间休息计时暂停。</p>')
    if 'followups' in r:
        rows=r['followups']
        restored=[row['seconds'] for row in rows if row['result']=='已恢复']
        interrupted=sum(row['result']=='观察中断' for row in rows)
        n=len(rows)-interrupted
        parts.append('<h3>提醒后的姿态变化</h3>')
        if n:
            parts.append(f'<p>可评估的 {n} 次应用内提醒中，{len(restored)} 次在 {r["follow_seconds"]} 秒内恢复参考姿态（{len(restored)/n:.0%}）。</p>')
            if restored:
                parts.append(f'<p>已恢复的记录平均用时 <b>{sum(restored)/len(restored):.1f} 秒</b>，包含稳定确认时间。</p>')
        elif not rows:
            parts.append('<p>本次没有姿态提醒。</p>')
        else:
            parts.append('<p>本次没有完整的观察结果。</p>')
        if interrupted:
            parts.append(f'<p>{interrupted} 次观察因画面丢失、暂停或结束而中断，未计入恢复比例。</p>')
        if rows:
            parts.append('<p>统计包含静音和未弹窗的文字提醒，仅描述时间先后。</p>')
    comparable=[]
    for _,_,raw in history[1:]:
        prev=json.loads(raw)
        if (prev.get('source')=='camera' and 'trial' not in prev and prev['valid_seconds']>=60
                and prev.get('settings')==r.get('settings') and prev.get('algorithm')==r.get('algorithm')):
            comparable.append(prev)
            if len(comparable)==5: break
    parts.append('<h3>个人习惯对比</h3>')
    if r['valid_seconds']<60 or not comparable:
        parts.append('<p>使用相同参数和算法完成至少两次日常监测，每次有效时间满 1 分钟后显示对比。</p>')
    else:
        base=sum(x['deviation_seconds'] for x in comparable)/sum(x['valid_seconds'] for x in comparable)
        diff=100*(r['deviation_ratio']-base)
        change='基本持平' if abs(diff)<.05 else f'{"增加" if diff>0 else "减少"} {abs(diff):.1f} 个百分点'
        parts.append(f'<p>此前 {len(comparable)} 次同设置日常监测合计偏离占比为 {base:.1%}，本次{change}。</p>')
    if r['deviation_seconds'] and r['valid_seconds'] >= .7*(r['valid_seconds']+r['invalid_seconds']):
        main=max(r['category_seconds'],key=r['category_seconds'].get)
        tips={'头部侧倾':'留意是否常把头偏向一侧看资料，试试将资料移到屏幕正前方。',
              '肩部倾斜':'可以检查两侧手臂支撑高度，留意使用鼠标时是否习惯抬肩。',
              '低头／驼背':'眼肩距离较校准时缩短，可回到舒适坐姿并检查取景。',
              '头部横向偏移':'可以把常用窗口移到屏幕中央，观察下次横移时长是否变化。'}
        parts.append(f'<p>本次持续最久的是{escape(main)}，共 {r["category_seconds"][main]:.1f} 秒。{tips.get(main,"")}</p>')
    return ''.join(parts)


def build_html(r, history):
    valid = r['valid_seconds']
    total = valid + r['invalid_seconds']
    trial = 'trial' in r
    demo = r.get('source') == 'demo'
    name = '模拟演示' if demo else ('引导实测' if trial else '日常监测')
    ratio = f"{r['deviation_ratio']:.1%}" if valid else '暂无有效数据'
    cards = [('有效监测',f'{valid:.1f} 秒'),('不可评估',f'{r["invalid_seconds"]:.1f} 秒'),
             ('有效覆盖率',f'{valid/total:.1%}' if total else '—'),('确认偏离占比',ratio)]
    parts = [f'<h2>{name}　·　姿态回顾</h2>', '<table width="100%" cellspacing="4" cellpadding="12"><tr>']
    for label,value in cards:
        parts.append(f'<td width="25%" bgcolor="#e9f5ef">{label}<br><font size="5" color="#116957"><b>{value}</b></font></td>')
    parts.append('</tr></table>')
    if 'effective_thresholds' in r:
        a,b,c=r['effective_thresholds']
        mode='自适应' if r['settings'].get('adaptive') else '固定'
        parts.append(f'<p>本次{mode}阈值　头部侧倾 {a:.1f}°　肩部倾斜 {b:.1f}°　{"眼肩缩短" if "shrink_ratio" in r["settings"] else "横移占肩宽"} {c:.1%}</p>')
    parts.append(timeline(r))
    if not trial and not demo:
        parts.append(heatmap(r,history))
    if trial:
        parts.append(f'<h3>已完成 {len(r["trial"])}/9 步　·　按动作查看结果</h3>'
                     '<p>仅统计各步中新确认的事件。动作提示不能替代人工标注，结果仅供调试。</p>'
                     '<table cellpadding="6"><tr><th>动作</th><th>有效覆盖率</th><th>新增事件</th><th>结果</th><th>偏离峰值</th></tr>')
        for row in r['trial']:
            parts.append(f'<tr><td>{escape(row["action"])}</td><td>{row["coverage"]:.0%}</td>'
                         f'<td>{escape(row["detected"])}</td><td>{escape(row["result"])}</td><td>{escape(row.get("peak","—"))}</td></tr>')
        parts.append('</table>')
    parts.append('<table cellpadding="6"><tr><th>类别</th><th>次数</th><th>确认时长</th><th>占有效时间比例</th></tr>')
    for label, seconds in r['category_seconds'].items():
        parts.append(f'<tr><td>{escape(label)}</td><td>{r["event_counts"][label]}</td><td>{seconds:.1f} 秒</td>'
                     f'<td>{bar(seconds/valid if valid else 0)}</td></tr>')
    parts.append('</table><p>总体偏离时长 %.1f 秒，重叠时间只计一次。持续确认后开始统计，含恢复确认阶段。</p>' % r['deviation_seconds'])
    if not trial and not demo:
        parts.append(daily_feedback(r,history))
        recent = []
        for _, date, raw in history:
            other = json.loads(raw)
            if other.get('source')=='camera' and 'trial' not in other and other['valid_seconds']:
                recent.append((date,other['deviation_ratio']))
                if len(recent)==7: break
        parts.append('<h3>最近 7 次有效日常监测　·　确认偏离占比</h3>')
        for date, rate in reversed(recent):
            parts.append(f'<p>{escape(date[5:16].replace("T"," "))}　{bar(rate,"#4479a0")}　{rate:.1%}</p>')
    if 'reminders' in r:
        parts.append(f'<h3>姿态提醒 {len(r["reminders"])} 次　·　确认事件 {len(r["events"])} 项</h3>')
        parts.append(f'<p>同类提醒有冷却时间。首次提醒后 {r["merge_seconds"]:g} 秒内重叠的不同动作合并提醒，静音时仍计入文字提醒。</p>')
        for reminder in r['reminders']:
            names = '、'.join(reminder['types'])
            parts.append(f'<p>+ {reminder["elapsed"]:.1f} 秒　　{escape(names)}</p>')
    parts.append('<h3>事件时间线</h3>')
    for e in r['events']:
        duration = f'　持续 {e["duration"]:.1f} 秒' if 'duration' in e else ''
        parts.append(f'<p>+ {e["elapsed"]:.1f} 秒　　{escape(e["type"])}{duration}</p>')
    if not r['events']:
        parts.append('<p>未记录到持续偏离事件。</p>')
    if not valid or valid < .7*total:
        parts.append('<p>有效画面较少，建议先检查光线、拍摄距离和头肩入镜情况。</p>')
    return ''.join(parts)
