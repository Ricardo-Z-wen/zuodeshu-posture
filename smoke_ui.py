"""Offscreen UI integration check; never accesses camera or real user data."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import tempfile
import time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from app import Window, Camera
from storage import Store

def main():
    app=QApplication([])
    app.setStyle('Fusion')
    with tempfile.TemporaryDirectory() as directory:
        w=Window(Store(Path(directory)/'smoke.db'))
        (Path(__file__).parent/'data').mkdir(exist_ok=True)
        w.show(); app.processEvents()
        w.demo.setChecked(True); w.mute.setChecked(True)
        w.worker=Camera(0,True)  # intentionally not started: feed deterministic synthetic samples
        w.start_btn.click()
        w.start_btn.click()
        assert not w.daily_pending and not w.running
        w.start_btn.click()
        now=time.monotonic()-9
        for i in range(81):
            w.on_sample(None,None,now+i/10)
        assert w.monitor.baseline is not None and w.running and not w.trial
        w.simulation.setCurrentIndex(4)
        assert w.monitor.settings.shrink_ratio == .20
        start=time.monotonic()
        for i in range(130): w.on_sample(None,None,start+i/10)
        assert w.monitor.counts==[1,1,1]
        assert all(bar.value()==100 for _,bar in w.readings.items)
        app.processEvents(); w.grab().save(str(Path(__file__).parent/'data'/'preview.png'))
        assert w.background.isEnabled()
        w.desktop.pause_action.trigger()
        before=w.monitor.valid_seconds
        w.on_sample(None,None,start+14)
        assert w.paused and w.monitor.valid_seconds==before
        w.desktop.pause_action.trigger()
        assert not w.paused
        assert all(e['duration']>0 for e in w.monitor.report()['events'])
        w.finish(); assert len(w.store.list())==1
        w.show_history(); assert '模拟演示' in w.report_view.toPlainText()
        app.processEvents(); w.grab().save(str(Path(__file__).parent/'data'/'report-preview.png'))
        w.demo.setChecked(False)
        w.inputs['shrink_ratio'].setValue(11)
        w.worker=Camera(0,True)
        w.sync_buttons()
        w.trial_btn.click()
        w.on_sample(None,None,start)
        assert w.trial_pending and w.calibration_start is None
        for i in range(81):
            w.on_sample(None,(0,0,0,.5),start+i/10)
        assert w.running and w.trial is not None and not w.trial_pending
        assert not w.monitor.settings.adaptive
        assert w.monitor.settings.shrink_ratio == .11
        start += 9
        values=[(0,0,0,.5),(0,0,0,.5),(25,0,0,.5),(0,0,0,.5),(0,18,0,.5),(0,0,0,.5),(0,0,0,.3),(0,0,0,.5),None]
        for i in range(900):
            if not w.running: break
            w.on_sample(None,values[w.trial.index],start+i/10)
        assert not w.running
        rows=w.last_report['trial']
        assert len(rows)==9 and rows[-1]['coverage']<.1
        assert all(rows[i]['result']=='检测到目标' for i in (2,4,6))
        assert '已完成 9/9' in w.report_view.toPlainText()
        w.kind.setCurrentIndex(1)
        assert not w.history.count() and not w.export_btn.isEnabled()
        w.kind.setCurrentIndex(3)
        assert w.history.count()==1 and '模拟演示' in w.report_view.toPlainText()
        w.kind.setCurrentIndex(2)
        assert w.history.count()==1 and '已完成 9/9' in w.report_view.toPlainText()
        app.processEvents()
        w.grab().save(str(Path(__file__).parent/'data'/'trial-test.png'))
        w.worker=Camera(0,True)
        w.monitor.calibrate([(0.,0.,0.,.5)]*80)
        w.sync_buttons()
        w.start_btn.click()
        assert w.running and w.trial is None
        assert w.monitor.settings.adaptive
        start += 100
        for i in range(800):
            value=(18,0,0,.5) if i<60 else (None if 100<=i<170 else (0,0,0,.5))
            w.on_sample(None,value,start+i/10)
            if i==150:
                assert w.monitor.waiting and '等待入镜' in w.pill.text()
        assert w.monitor.auto_pauses==1 and not w.monitor.waiting
        w.finish()
        assert '提醒后的姿态变化' in w.report_view.toPlainText()
        assert '七天坐姿热力图' in w.report_view.toPlainText()
        assert '已恢复的记录平均用时' in w.report_view.toPlainText()
        app.processEvents()
        w.grab().save(str(Path(__file__).parent/'data'/'daily-test.png'))
        w.adaptive.setChecked(False)
        w.worker=Camera(0,True)
        w.monitor.calibrate([(0.,0.,0.,.5)]*80)
        w.sync_buttons()
        w.start_btn.click()
        w.trial_btn.click()
        assert w.running and w.trial is not None and len(w.store.list())==4
        w.close(); app.processEvents()
        restored=Window(Store(Path(directory)/'smoke.db'))
        assert restored.inputs['shrink_ratio'].value()==11 and restored.mute.isChecked()
        assert not restored.adaptive.isChecked()
        restored.reset_settings()
        assert restored.adaptive.isChecked()
        assert restored.inputs['shrink_ratio'].value()==20
        restored.close()
    print('UI smoke OK: calibration, reminder, union statistics, save and history')

if __name__=='__main__': main()
