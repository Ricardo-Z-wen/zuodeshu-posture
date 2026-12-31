"""Interactive desktop smoke test using synthetic features and a temporary database."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from app import Window, Camera
from storage import Store


def main():
    app=QApplication([])
    with TemporaryDirectory() as tmp:
        w=Window(Store(Path(tmp)/'tray.db'))
        w.demo.setChecked(True)
        w.worker=Camera(0, True)
        w.monitor.calibrate([(0,0,0)]*40)
        w.show()
        w.start()
        app.processEvents()
        tray=w.desktop.tray
        assert QSystemTrayIcon.isSystemTrayAvailable() and tray.isVisible()
        w.background.click()
        app.processEvents()
        assert not w.isVisible() and w.running
        w.simulation.setCurrentIndex(1)
        with patch.object(QSystemTrayIcon,'showMessage') as notify, patch('desktop.time.monotonic',return_value=1000.) as clock:
            for i in range(50):
                w.on_sample(None,None,i/10)
            assert notify.call_count==1 and w.monitor.valid_seconds>4
            w.simulation.setCurrentIndex(2)
            for i in range(50,110):
                w.on_sample(None,None,i/10)
            assert len(w.monitor.reminders)==2 and notify.call_count==1
            clock.return_value=1299.
            w.desktop.notify('test','shift',posture=True)
            assert notify.call_count==1
            w.desktop.notify('test','break')
            assert notify.call_count==2
            clock.return_value=1300.
            w.desktop.notify('test','shift',posture=True)
            assert notify.call_count==3
            w.popup_minutes.setValue(10)
            assert w.store.popup_interval()==10
            clock.return_value=1601.
            w.desktop.notify('test','tilt',posture=True)
            assert notify.call_count==3
            w.desktop.mute_action.trigger()
            w.desktop.notify('test','silent')
            assert notify.call_count==3
        w.desktop.pause_action.trigger()
        assert w.paused
        w.desktop.pause_action.trigger()
        tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
        app.processEvents()
        assert w.isVisible() and not w.paused
        w.background.click()
        w.desktop.end_action.trigger()
        app.processEvents()
        assert w.isVisible() and not tray.isVisible() and len(w.store.list())==1
        assert w.tabs.currentIndex()==2
        w.close()
    print('Windows tray OK: background, notification dispatch (mock), mute, pause, restore, save')


if __name__=='__main__':
    main()
