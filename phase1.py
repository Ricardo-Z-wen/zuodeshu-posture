"""Offline development replay. Never discover or pool later participants."""
import json
from experiment import ROOT, LABELS, Settings, evaluate, metrics


GROUPS = [
    ('旧版预实验', ROOT.parent/'comparison-v1'/'pilot', ['P001']),
    ('第二轮预实验', ROOT/'pilot', ['P002']),
    ('同一人三次重复测量', ROOT/'formal', ['P003','P004','P005']),
]
VARIANTS = [
    ('C 原版','C',None),
    ('仅降低肩部阈值','C',Settings(shoulder_degrees=4)),
    ('仅增加联动补偿','E',Settings(shoulder_degrees=5)),
    ('E 两项合用','E',None),
    ('E 加自适应','E',Settings(shoulder_degrees=4,adaptive=True)),
]


def score(name, rows):
    m=metrics(rows)
    pct=lambda x: '—' if x is None else f'{x:.2%}'
    return (f'| {name} | {m[1]} | {m[2]} | {m[3]} | {pct(m[4])} | {pct(m[5])} | '
            f'{pct(m[6])} | {m[8]}/{m[7]} | {m[10] if m[10] is not None else "—"} |')


def report():
    lines=['# 钢背兽 · 第一阶段算法复核','',
           '以下数据已用于开发和选参。P003–P005 来自同一人。各组分别回放，同组共享逐帧输入，不能据此推断跨人效果。',
           'P001 沿用旧版 3 秒横移确认时间，且未通过新版校准检查，仅作历史压力测试。其他记录横移确认 2.25 秒。头部与肩部均为 3 秒。',
           '', '## 候选方案 E','',
           '肩部阈值从 5° 调至 4°。头肩同向且头部偏离超过 14° 时，肩角扣除超出部分的一半，最多扣除 8°。反向倾斜不扣除。',
           '横移经过原有侧倾补偿后仍超过肩宽 10% 时，同向、尚未确认的头部偏离最多扣除 4.2°。已经确认的头部事件按原规则恢复。',
           '参数是工程假设。补偿可能掩盖真实复合动作，降低阈值也可能把轻微姿态变化计作肩倾。输入只有三个几何量，无法从旧记录还原单侧肩点轨迹。',
           '下表按动作段与类别计数。负样本列为有误报的段数除以无持续偏离段数。时间从动作提示至正确命中，包含反应时间。']
    for title,folder,ids in GROUPS:
        records=[json.loads((folder/(key+'.json')).read_text(encoding='utf8')) for key in ids]
        if any(r['person']!=key or r['group']!=folder.name for key,r in zip(ids,records)):
            raise ValueError('记录编号或分组不符')
        lines+=['',f'## {title} · {"、".join(ids)}','',
                '| 方案 | 命中 | 误报 | 漏检 | 精确率 | 召回率 | F1 | 负样本 | 中位秒数 |',
                '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        variants=[]
        for name,mode,settings in VARIANTS:
            rows=[x for r in records for x in evaluate(r,[mode],settings=settings)]
            variants.append(rows)
            lines.append(score(name,rows))
        old,_,_,new,adaptive=variants
        if len(ids)>1:
            for key in ids:
                for mode,rows in [('C',old),('E',new)]:
                    lines.append(score(key+' '+mode,[x for x in rows if x['person']==key]))
        changes=sum(a['limits']!=b['limits'] for a,b in zip(new,adaptive))
        lines+=['',f'自适应阈值发生变化的动作段共 {changes} 段。','',
                '| 类别 | C 误报 | E 误报 | C 漏检 | E 漏检 |','|---|---:|---:|---:|---:|']
        for label in LABELS:
            counts=[sum(label in x[a] and label not in x[b] for x in rows)
                    for a,b in [('predicted','truth'),('truth','predicted')] for rows in (old,new)]
            lines.append('| '+label+' | '+' | '.join(map(str,counts))+' |')
        lines+=['','以下仅列出预测发生变化的段。','',
                '| 采集编号 | 段号 | 人工标注 | C | E |','|---|---:|---|---|---|']
        for a,b in zip(old,new):
            if a['predicted']!=b['predicted']:
                fields=[a['truth'],a['predicted'],b['predicted']]
                lines.append(f'| {a["person"]} | {a["segment"]} | '+' | '.join('、'.join(v) or '无' for v in fields)+' |')
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    path=ROOT/'第一阶段算法复核.md'
    path.write_text(report(),encoding='utf8')
    print(path)
