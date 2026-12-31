"""Separate v4 recordings and E-only analysis; never relabel older records."""
import json
from statistics import median
from experiment import (ROOT as OLD_ROOT, schedule as original_schedule,
                        validate_calibration as check_pose, coverage, metrics,
                        HEADER, write_csv, participant_note)
from posture_v4 import Monitor,LABELS

ROOT=OLD_ROOT.parent/'comparison-v4'
PROTOCOL=VALIDATION='eye-gap-v4'


def schedule(number):
    return ['放松双肩，轻轻低头并保持' if '平移' in task else task
            for task in original_schedule(number)]


def validate_calibration(frames):
    check_pose(frames)
    samples=[v for _,v in frames if v is not None]
    m=Monitor()
    m.calibrate(samples)
    a,b=[median(v[3] for t,v in frames if v is not None and i<=t<i+2) for i in (0,6)]
    if abs(a-b)>.1*m.baseline[3]:
        raise ValueError('眼肩距离前后变化超过 10%，请坐稳后重新校准')


def evaluate(record):
    number=int(record['person'][1:])
    if record['protocol']!=PROTOCOL or [s['prompt'] for s in record['segments']]!=schedule(number):
        raise ValueError('请仅使用 v4 的完整记录')
    validate_calibration(record['calibration'])
    m=Monitor()
    m.calibrate([v for _,v in record['calibration'] if v is not None])
    rows=[]
    for i,s in enumerate(record['segments'],1):
        m.reset()
        first={}
        if not set(s['labels']).issubset(LABELS):
            raise ValueError('标注类别不匹配')
        for t,v in s['frames']:
            if v is not None and len(v)!=4:
                raise ValueError('缺少眼肩距离')
            m.update(t,v)
            for key,on in zip(LABELS,m.active):
                if on: first.setdefault(key,t)
        rows.append(dict(person=record['person'],segment=i,action=s['prompt'],mode='E',
                         truth=s['labels'],predicted=list(first),first=first,
                         limits=m.thresholds,coverage=coverage(s['frames'])/8))
    return rows


def analyze(folder):
    rows=[]
    ids=[]
    for path in sorted(folder.glob('P[0-9][0-9][0-9].json')):
        record=json.loads(path.read_text(encoding='utf8'))
        if record['person']!=path.stem or record['group']!=folder.name:
            raise ValueError('编号或组别不匹配')
        rows.extend(evaluate(record))
        ids.append(path.stem)
    if not ids: return '还没有完整记录。'
    note=participant_note(folder,ids)
    summary=[HEADER]
    for key in ['汇总',*ids]:
        summary.append([key,'E',*metrics([r for r in rows if key=='汇总' or r['person']==key])])
    details=[['编号','段号','动作提示','方案','人工标注','检测结果','有效覆盖率','头部阈值','肩部阈值','眼肩缩短阈值','各类首次确认秒数']]
    for r in rows:
        details.append([r['person'],r['segment'],r['action'],'E','、'.join(r['truth']) or '无',
                        '、'.join(r['predicted']) or '无',round(r['coverage'],4),*r['limits'],
                        json.dumps(r['first'],ensure_ascii=False)])
    write_csv(folder/'逐段结果.csv',details)
    write_csv(folder/'对比汇总.csv',summary)
    html=['<meta charset="utf-8"><title>钢背兽 · v4</title><style>body{font:16px Microsoft YaHei;margin:5%;color:#184841}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:12px;border-bottom:1px solid #c9deda}th{background:#e4f5ef}</style>',
          '<h1>钢背兽 · E 方案 v4</h1><p>'+note+'</p>',
          '<p>头部侧倾 7°，肩部倾斜 4°，眼肩距离缩短 20%。均持续 3 秒确认。低头／驼背为姿态变化提示，无法区分具体原因。</p>',
          '<table><tr><th>编号</th><th>精确率</th><th>召回率</th><th>F1</th><th>负样本误报率</th><th>覆盖率</th></tr>']
    for row in summary[1:]:
        html.append('<tr><td>'+row[0]+'</td>'+''.join('<td>—</td>' if row[i] is None else f'<td>{row[i]:.2%}</td>' for i in (6,7,8,11,13))+'</tr>')
    html.append('</table><h2>逐类复核</h2><table><tr><th>动作</th><th>命中</th><th>误报</th><th>漏检</th></tr>')
    for label in LABELS:
        pairs=[(label in r['truth'],label in r['predicted']) for r in rows]
        html.append(f'<tr><td>{label}</td><td>{pairs.count((True,True))}</td><td>{pairs.count((False,True))}</td><td>{pairs.count((True,False))}</td></tr>')
    html.append('</table><h2>逐段结果</h2><table>')
    for row in details:
        html.append('<tr>'+''.join(f'<td>{row[i]}</td>' for i in (0,1,2,4,5,6))+'</tr>')
    (folder/'实验报告.html').write_text(''.join(html)+'</table>',encoding='utf8')
    return '已汇总 '+note
