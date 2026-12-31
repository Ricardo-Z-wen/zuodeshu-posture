"""Paired, segment-level evaluation. Each algorithm sees identical timed features."""
import csv
import json
import random
from math import copysign
from pathlib import Path
from statistics import median
from posture import LABELS, Monitor, Settings

ROOT = Path(__file__).resolve().parent / 'data' / 'comparison-v2'
PROTOCOL = 'paired-v2'
VALIDATION='paired-v3'
CONFIRM_TIMES = {'paired-v1': (3,3,3), PROTOCOL: (3,3,2.25), VALIDATION:(3,3,2.25)}
MODES = {'A':'固定零基准', 'B':'个人基准', 'B2':'个人基准＋时序',
         'C':'时序＋动作解耦', 'D':'解耦＋自适应'}
VALIDATION_MODES={**MODES,'E':'双向补偿＋肩部 4°'}
TASKS = ('自然坐好，模拟阅读', '短暂转头一次，约 1 秒后回正',
         '头部轻轻向{side}侧倾，保持', '轻轻抬起{side}肩，保持',
         '保持双眼水平，头向{side}平移，保持')


def schedule(number):
    rng=random.Random(number)
    order=[]
    for block in range(2):
        side=('左','右')[(number+block)%2]
        tasks=list(TASKS)
        rng.shuffle(tasks)
        order.extend(t.format(side=side) for t in tasks)
    return order


class ExperimentalMonitor(Monitor):
    def __init__(self, settings, protocol):
        super().__init__(settings)
        self.times = CONFIRM_TIMES[protocol]

    def confirmation_time(self, index):
        return self.times[index]


class Candidate(ExperimentalMonitor):
    """E uses only current and past geometry, never prompts or annotations."""
    @property
    def decision_deltas(self):
        head, shoulder, shift = super().decision_deltas
        roll = self.smooth[0] - self.baseline[0]
        h, s, _ = self.thresholds
        x = self.settings.offset_ratio
        # Ramp in only for pronounced same-side roll. Keep strong dual tilts.
        if roll * shoulder > 0:
            linked = min(2*s, .5*max(0., abs(roll)-2*h))
            shoulder = copysign(max(0., abs(shoulder)-linked), shoulder)
        # A lateral shift can be accompanied by modest same-side roll.
        # Leave previously confirmed head events to normal recovery.
        if head * shift > 0 and not self.active[0]:
            linked = h * min(.6, max(0., abs(shift)/x-1))
            head = copysign(max(0., abs(head)-linked), head)
        return head, shoulder, shift


class Temporal(ExperimentalMonitor):
    @property
    def decision_deltas(self):
        return tuple(v-b for v,b in zip(self.smooth,self.baseline))


def coverage(frames):
    return sum(t-s for (s,a),(t,b) in zip(frames,frames[1:])
               if a is not None and b is not None and 0<t-s<=1)


def validate_calibration(frames):
    if coverage(frames)<6.4:
        raise ValueError('有效时间不足 80%，请保持双耳和双肩入镜')
    windows = [[(t,v) for t,v in frames if start<=t<start+2] for start in (0,6)]
    if any(coverage(w)<1.2 for w in windows):
        raise ValueError('校准开始或结束时数据不足，请全程保持入镜')
    for i,(limit,unit) in enumerate(((4,'°'),(3,'°'),(.05,'% 肩宽'))):
        first,last = [median(v[i] for _,v in w if v is not None) for w in windows]
        drift = abs(last-first)
        if drift>limit:
            value = drift*100 if i==2 else drift
            raise ValueError(f'{LABELS[i]}前后变化 {value:.1f}{unit}，请保持自然坐姿')
    Monitor().calibrate([v for _,v in frames if v is not None])


def replay(mode,calibration,frames,protocol=PROTOCOL,*,settings=None):
    if mode not in MODES and mode!='E':
        raise ValueError('未知方案')
    cls={'B2':Temporal,'E':Candidate}.get(mode,ExperimentalMonitor)
    if settings is None:
        settings=Settings(shoulder_degrees=4 if mode=='E' else 5,adaptive=mode=='D')
    monitor=cls(settings,protocol)
    monitor.calibrate([v for _,v in calibration if v is not None])
    if mode=='A':
        monitor.baseline=(0.,0.,0.)
    first={}
    for t,values in frames:
        if mode in ('A','B'):
            active=[False]*3 if values is None else [
                abs(v-b)>=limit for v,b,limit in zip(values,monitor.baseline,monitor.thresholds)]
        else:
            monitor.update(t,values)
            active=monitor.active
        for label,on in zip(LABELS,active):
            if on:
                first.setdefault(label,t)
    return first,monitor.thresholds


def evaluate(record, modes=None, *, settings=None):
    if record['protocol'] not in CONFIRM_TIMES or len(record['segments'])!=10:
        raise ValueError('实验版本或段数不匹配')
    if modes is None:
        modes=VALIDATION_MODES if record['protocol']==VALIDATION else MODES
    rows=[]
    for i,segment in enumerate(record['segments'],1):
        frames=segment['frames']
        truth=set(segment['labels'])
        if not truth.issubset(LABELS):
            raise ValueError('未知标注')
        for mode in modes:
            detected,limits=replay(mode,record['calibration'],frames,record['protocol'],settings=settings)
            rows.append(dict(person=record['person'],segment=i,action=segment['prompt'],
                             mode=mode,truth=sorted(truth),predicted=sorted(detected),
                             coverage=coverage(frames)/8,limits=limits,first=detected))
    return rows


def metrics(rows):
    tp=fp=fn=neg=false_alarm_segments=0
    times=[]
    for row in rows:
        truth,pred=set(row['truth']),set(row['predicted'])
        tp+=len(truth & pred)
        fp+=len(pred-truth)
        fn+=len(truth-pred)
        if not truth:
            neg+=1
            false_alarm_segments+=bool(pred)
        times.extend(row['first'][key] for key in truth & pred)
    def ratio(a,b):
        return round(a/b,4) if b else None
    return [len(rows),tp,fp,fn,ratio(tp,tp+fp),ratio(tp,tp+fn),ratio(2*tp,2*tp+fp+fn),
            neg,false_alarm_segments,ratio(false_alarm_segments,neg),
            round(median(times),3) if times else None,
            ratio(sum(r['coverage'] for r in rows),len(rows))]


HEADER=['组别','算法','动作段数','TP','FP','FN','精确率','召回率','F1','负样本段数',
        '误报段数','负样本误报率','提示至命中中位秒数','有效覆盖率']


def write_csv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f).writerows(rows)


def participant_note(folder, sessions):
    path=folder/'session_groups.json'
    mapping=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    groups={}
    for key in sessions:
        if mapping.get(key):
            groups.setdefault(mapping[key],[]).append(key)
    note=f'{len(sessions)} 次采集，每次 10 段'
    if groups:
        missing=len(sessions)-sum(map(len,groups.values()))
        note+=f'，已确认 {len(groups)} 位参与者'
        if missing:
            note+=f'，另有 {missing} 次采集待核对参与者'
        for ids in groups.values():
            if len(ids)>1:
                note+='。'+'、'.join(ids)+' 为同一人重复测量'
    return note


def analyze(folder):
    folder=Path(folder)
    validation=folder.name=='validation'
    protocol=VALIDATION if validation else PROTOCOL
    modes=VALIDATION_MODES if validation else MODES
    rows=[]
    people=[]
    for path in sorted(folder.glob('P[0-9][0-9][0-9].json')):
        record=json.loads(path.read_text(encoding='utf-8'))
        if record['protocol']!=protocol:
            raise ValueError(f'{path.name} 实验版本不匹配，请分版本汇总')
        if record['person']!=path.stem or record['group']!=folder.name:
            raise ValueError(f'{path.name} 的编号或组别不匹配')
        if validation:
            number=int(path.stem[1:])
            if number<101 or [s['prompt'] for s in record['segments']]!=schedule(number):
                raise ValueError(f'{path.name} 编号或动作顺序异常')
            validate_calibration(record['calibration'])
        rows.extend(evaluate(record))
        people.append(path.stem)
    if not people:
        return '还没有完整记录。'
    note=participant_note(folder,people)
    summary=[HEADER]
    details=[['编号','段号','动作提示','方案','人工标注','检测结果','有效覆盖率','头部阈值','肩部阈值','横移比例阈值','各类首次确认秒数']]
    for r in rows:
        details.append([r['person'],r['segment'],r['action'],r['mode'],
                        '、'.join(r['truth']) or '无','、'.join(r['predicted']) or '无',
                        round(r['coverage'],4),*r['limits'],json.dumps(r['first'],ensure_ascii=False)])
    for who in ['汇总']+people:
        for mode in modes:
            selected=[r for r in rows if r['mode']==mode and (who=='汇总' or r['person']==who)]
            summary.append([who,mode,*metrics(selected)])
    write_csv(folder/'逐段结果.csv',details)
    write_csv(folder/'对比汇总.csv',summary)
    html=['<meta charset="utf-8"><title>钢背兽 · 配对实验</title>',
          '<style>body{font:16px Microsoft YaHei;margin:5%;color:#184841}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:12px;border-bottom:1px solid #c9deda}b{display:block;background:#60cbb0;height:7px;margin-top:5px}</style>',
          '<h1>钢背兽 · '+('独立验证' if validation else '正式实验' if folder.name=='formal' else '预实验')+'</h1>',
          f'<p>{protocol}　时序方案的侧倾、肩倾、横移确认时间分别为 3、3、2.25 秒。人工标注仍以持续约 3 秒为准。</p>',
          f'<p>{note}。按动作段与类别汇总，所有方案使用相同输入。重复测量按采集次数计入，不能视为独立参与者。</p>',
          '<table><tr><th>算法</th><th>精确率</th><th>召回率</th><th>F1</th><th>负样本误报率</th><th>命中中位时间</th><th>覆盖率</th></tr>']
    for row in summary[1:1+len(modes)]:
        html.append(f'<tr><td>{row[1]}　{modes[row[1]]}</td>')
        for i in (6,7,8,11,12,13):
            x=row[i]
            value='—' if x is None else (f'{x:.2f} 秒' if i==12 else f'{x:.1%}<b style="width:{x:.1%}"></b>')
            html.append('<td>'+value+'</td>')
        html.append('</tr>')
    html.append('</table><p>时间从动作提示出现起算，含参与者反应时间。误报率越低越好。空值表示没有可计算的样本。</p>')
    if validation:
        html.append(paired_table(rows,people))
    focus='E' if validation else 'C'
    html.append(f'<h2>{focus} 方案逐次结果</h2><table><tr><th>采集编号</th><th>命中</th><th>误报</th><th>漏检</th><th>F1</th><th>误报段 / 负样本段</th></tr>')
    for key in people:
        m=metrics([r for r in rows if r['mode']==focus and r['person']==key])
        score='—' if m[6] is None else f'{m[6]:.1%}'
        html.append(f'<tr><td>{key}</td><td>{m[1]}</td><td>{m[2]}</td><td>{m[3]}</td><td>{score}</td><td>{m[8]} / {m[7]}</td></tr>')
    html.append(f'</table><h2>{focus} 方案逐类结果</h2><table><tr><th>类别</th><th>命中</th><th>误报</th><th>漏检</th></tr>')
    for label in LABELS:
        pairs=[(label in r['truth'],label in r['predicted']) for r in rows if r['mode']==focus]
        html.append(f'<tr><td>{label}</td><td>{pairs.count((True,True))}</td><td>{pairs.count((False,True))}</td><td>{pairs.count((True,False))}</td></tr>')
    html.append('</table><p>误报按人工标注之外的类别计数。负样本误报率仅统计人工标注为无持续偏离的动作段。</p>')
    (folder/'实验报告.html').write_text(''.join(html),encoding='utf-8')
    return f'已汇总 {note}，结果保存在 {folder}'


def paired_table(rows, people):
    html=['<h2>主比较 · E 与 C</h2><p>汇总 F1 按全部段的标签计数计算。每位新参与者只采集一次，编号数量须由现场记录核实。</p>',
          '<table><tr><th>编号</th><th>C 的 F1</th><th>E 的 F1</th><th>变化（百分点）</th><th>负样本误报段 C → E</th></tr>']
    for key in ['汇总',*people]:
        c,e=[metrics([r for r in rows if r['mode']==mode and (key=='汇总' or r['person']==key)]) for mode in ('C','E')]
        scores=['—' if x is None else f'{x:.2%}' for x in (c[6],e[6])]
        diff='—' if None in (c[6],e[6]) else f'{100*(e[6]-c[6]):+.2f}'
        html.append(f'<tr><td>{key}</td><td>{scores[0]}</td><td>{scores[1]}</td><td>{diff}</td><td>{c[8]} → {e[8]}（共 {c[7]} 段）</td></tr>')
    return ''.join(html)+'</table>'
