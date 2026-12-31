"""Window styling, tray controls and local desktop notifications."""
import time
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QApplication


STYLE = """
QWidget {font-family:'Microsoft YaHei'; font-size:14px; color:#193d40}
QMainWindow, QWidget#root {background:#eff5f3}
QLabel {background:transparent}
QLabel#title {font-size:26px;font-weight:700;color:#123d39}
QLabel#caption {color:#526d6a;font-size:13px}
QLabel#pill {background:#d7ebe4;color:#146551;border-radius:14px;padding:6px 14px;font-weight:600}
QLabel#preview {background:#123536;color:#d5eee9;border-radius:16px;font-size:16px}
QLabel#status {font-size:19px;font-weight:700;color:#15574f}
QLabel#notice {background:#edf7f3;padding:11px;border-radius:9px;color:#205e52}
QLabel#metrics {font-size:15px;font-weight:600;padding:8px;color:#20574f}
QWidget#panel,QWidget#settings,QWidget#reports {background:white;border:1px solid #dce9e5;border-radius:16px}
QPushButton {background:#fff;border:1px solid #c8dcd6;border-radius:9px;padding:9px 14px;font-weight:600}
QPushButton:hover {background:#e0f2eb;border-color:#6ab29e}
QPushButton#primary {color:white;background:#117962;border:1px solid #117962}
QPushButton#primary:hover {background:#08604e}
QPushButton:disabled,QPushButton#primary:disabled {background:#edf2f0;color:#859b96;border-color:#e3ebe8}
QPushButton#end:enabled {color:#a94c35;background:#fff5ee;border-color:#f5d8c7}
QSpinBox,QDoubleSpinBox,QComboBox {background:white;border:1px solid #cbded8;padding:6px 10px;border-radius:7px;min-width:50px}
QDoubleSpinBox {min-width:120px}
QTabWidget::pane {border:none;margin-top:10px}
QTabBar::tab {padding:9px 24px;color:#607876;background:transparent;font-weight:600}
QTabBar::tab:selected {color:#08624f;background:#d6ebe3;border-radius:9px}
QTextBrowser {background:white;border:none;selection-background-color:#14866f}
QProgressBar {background:#dfece7;border:none;border-radius:4px;max-height:8px}
QProgressBar::chunk {background:#1b987b;border-radius:4px}
QMenu {background:white;padding:6px}
QMenu::item {padding:8px 22px}
QMenu::item:selected {background:#def2eb}
"""


def app_icon():
    canvas=QPixmap(64,64)
    canvas.fill(Qt.GlobalColor.transparent)
    p=QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor('#117962'))
    p.drawRoundedRect(0,0,64,64,17,17)
    p.setBrush(QColor('#b6f6cf'))
    p.drawEllipse(QPointF(32,15),7,7)
    p.setPen(QPen(QColor('white'),6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
    p.drawLine(32,29,32,49)
    p.drawLine(14,34,32,29)
    p.drawLine(32,29,50,34)
    p.end()
    return QIcon(canvas)


class Desktop:
    def __init__(self, window):
        self.window=window
        self.last_posture_popup = None
        icon=app_icon()
        window.setWindowIcon(icon)
        self.tray=QSystemTrayIcon(icon,window)
        self.menu=QMenu(window)
        self.menu.addAction('显示钢背兽',self.restore)
        self.pause_action=self.menu.addAction('暂停监测',window.pause)
        self.mute_action=self.menu.addAction('静音提醒')
        self.mute_action.setCheckable(True)
        self.mute_action.toggled.connect(window.mute.setChecked)
        window.mute.toggled.connect(self.mute_action.setChecked)
        self.end_action=self.menu.addAction('结束并查看报告',self.end)
        self.menu.addSeparator()
        self.menu.addAction('保存并退出',window.close)
        self.tray.setContextMenu(self.menu)
        self.tray.messageClicked.connect(self.restore)
        self.tray.activated.connect(self.activated)

    def activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    def restore(self):
        if self.window.isMaximized():
            self.window.showMaximized()
        else:
            self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def end(self):
        self.restore()
        self.window.finish()

    def sync(self):
        w=self.window
        state=('已暂停' if w.paused else '监测中') if w.running else ('预览中' if w.worker else '未开启')
        if w.running and not w.paused and not w.trial and w.monitor.waiting:
            state='等待入镜'
        w.pill.setText(('模拟演示  ·  ' if w.demo.isChecked() else '')+state)
        self.tray.setToolTip('钢背兽 · '+state)
        self.pause_action.setEnabled(w.running)
        self.end_action.setEnabled(w.running)
        self.pause_action.setText('继续监测' if w.paused else '暂停监测')
        w.pause_btn.setText('继续监测' if w.paused else '暂停监测')
        self.tray.setVisible(bool(w.running and QSystemTrayIcon.isSystemTrayAvailable()))
        w.background.setText('后台监测  ·  收至系统托盘' if QSystemTrayIcon.isSystemTrayAvailable() else '后台监测  ·  最小化窗口')
        w.background.setEnabled(w.running and w.trial is None)

    def background(self):
        if not self.window.running or self.window.trial is not None:
            return
        if self.tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
            self.window.hide()
        else:
            self.window.showMinimized()

    def notify(self, title, text, *, posture=False):
        w=self.window
        if w.mute.isChecked():
            return
        if w.notifications.isChecked() and self.tray.isVisible() and self.tray.supportsMessages():
            if posture:
                now = time.monotonic()
                if (self.last_posture_popup is not None and
                        now - self.last_posture_popup < w.popup_minutes.value()*60):
                    return
                self.last_posture_popup = now
            self.tray.showMessage(title,text,QSystemTrayIcon.MessageIcon.Information,5000)
        else:
            QApplication.beep()
