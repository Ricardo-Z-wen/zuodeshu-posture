import csv
import json
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class Store:
    def __init__(self, path=None):
        path = Path(path or ROOT/'data'/'sessions.sqlite3')
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute('CREATE TABLE IF NOT EXISTS preferences (name TEXT PRIMARY KEY, value INTEGER)')
        self.db.execute('CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, created TEXT, report TEXT)')
        self.db.commit()

    def popup_interval(self):
        row = self.db.execute("SELECT value FROM preferences WHERE name='popup_minutes'").fetchone()
        return row[0] if row else 5

    def set_popup_interval(self, minutes):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO preferences VALUES ('popup_minutes', ?)", (minutes,))

    def save(self, report):
        with self.db:
            result = self.db.execute('INSERT INTO sessions(created, report) VALUES (?, ?)',
                (datetime.now().astimezone().isoformat(timespec='seconds'), json.dumps(report, ensure_ascii=False)))
        return result.lastrowid

    def list(self):
        return self.db.execute('SELECT id, created, report FROM sessions ORDER BY id DESC').fetchall()

    def delete(self, session_id):
        with self.db:
            self.db.execute('DELETE FROM sessions WHERE id=?', (session_id,))


def export_csv(path, report):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['有效监测秒数', '不可评估秒数', '确认偏离秒数', '确认偏离占比'])
        writer.writerow([report[k] for k in ('valid_seconds','invalid_seconds','deviation_seconds','deviation_ratio')])
        writer.writerow([])
        writer.writerow(['类型','事件次数','确认偏离秒数'])
        for key, count in report['event_counts'].items():
            writer.writerow([key,count,report['category_seconds'][key]])
        writer.writerow([])
        writer.writerow(['事件开始（会话有效及不可评估累计秒）','类型','确认持续秒数'])
        for event in report['events']:
            writer.writerow([event['elapsed'],event['type'],event.get('duration','')])
        writer.writerow([])
        writer.writerow(['数据来源',report.get('source','未知')])
        if 'effective_thresholds' in report:
            writer.writerow(['阈值模式','侧倾（度）','肩部（度）','眼肩距离缩短比例' if 'shrink_ratio' in report.get('settings',{}) else '横移占肩宽比例'])
            writer.writerow(['自适应' if report['settings']['adaptive'] else '固定',*report['effective_thresholds']])
        if report.get('hourly') and report.get('source')=='camera' and 'trial' not in report:
            writer.writerow(['本次监测的本地小时','有效秒数','偏离秒数','偏离占比'])
            for key,(valid,deviating) in sorted(report['hourly'].items()):
                if valid:
                    writer.writerow([key.replace('T',' ')+':00',valid,deviating,deviating/valid])
        if 'reminders' in report:
            writer.writerow(['姿态提醒次数',len(report['reminders'])])
            writer.writerow(['首次提醒时间（秒）','本次提醒包含的动作'])
            for reminder in report['reminders']:
                writer.writerow([reminder['elapsed'],'、'.join(reminder['types'])])
        if 'followups' in report:
            writer.writerow(['应用内提醒时间（秒）','观察结果','确认恢复用时（秒）','观察上限（秒）'])
            for row in report['followups']:
                writer.writerow([row['elapsed'],row['result'],row['seconds'],report['follow_seconds']])
        if 'trial' in report:
            writer.writerow(['实测动作','时长（秒）','有效覆盖率','新增事件','观察结果','偏离峰值'])
            for row in report['trial']:
                writer.writerow([row['action'],row['seconds'],f"{row['coverage']:.1%}",row['detected'],row['result'],row.get('peak','—')])
