"""Presentation widgets for the desktop workspace."""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import QLabel, QWidget, QVBoxLayout, QHBoxLayout, QProgressBar

STYLE_EXTRA = """
QWidget#root {background:#f1f5f6}
QLabel#title {font-size:23px; font-weight:700}
QLabel#section {font-size:18px;font-weight:700;color:#163f43}
QLabel#eyebrow {color:#39796e;font-weight:600;font-size:13px}
QLabel#metric {font-size:22px;font-weight:700;color:#153e43}
QLabel#timer {font-size:32px;font-weight:700;color:#153e43}
QLabel#status {font-size:18px}
QLabel#notice {padding:12px;background:#edf6f3;color:#35665d}
QWidget#panel,QWidget#settings,QWidget#reports {border:1px solid #dde8e7;border-radius:15px}
QPushButton#primary {padding:12px 15px;font-size:15px}
QPushButton:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus {border:1px solid #269d8c}
QPushButton#link {background:transparent;border:0;color:#16745f;padding:6px}
QPushButton#link:hover {background:#deeee9}
QTabBar::tab {padding:10px 23px;margin-right:4px;border-bottom:3px solid transparent}
QTabBar::tab:selected {background:transparent;color:#10735d;border-bottom:3px solid #16886d;border-radius:0}
QTabWidget::pane {margin-top:6px}
QCheckBox {spacing:7px}
QCheckBox::indicator {width:16px;height:16px}
QLabel#guide {background:#d8efe7;padding:10px;font-weight:600;color:#115d4c;border-radius:10px}
"""


def label(text, name='caption'):
    widget=QLabel(text)
    widget.setObjectName(name)
    return widget


def card(parent, weight=1, padding=20):
    panel=QWidget()
    panel.setObjectName('panel')
    parent.addWidget(panel,weight)
    layout=QVBoxLayout(panel)
    layout.setContentsMargins(padding,padding,padding,padding)
    layout.setSpacing(12)
    return layout


class Preview(QLabel):
    """Draw a framing guide whenever there is no live camera image."""
    simulation = None

    def show_demo(self, index, title):
        if self.simulation != (index,title) or self.text():
            self.clear()
            self.simulation=(index,title)
            self.update()

    def paintEvent(self,event):
        if self.text() or not self.pixmap().isNull():
            return super().paintEvent(event)
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        grad=QLinearGradient(0,0,self.width(),self.height())
        grad.setColorAt(0,QColor('#12333f'))
        grad.setColorAt(1,QColor('#175953'))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(self.rect()),16,16)
        p.translate(self.width()/2,self.height()/2)
        scale=min(self.width()/560,self.height()/365)
        p.scale(scale,scale)
        p.setBrush(QColor('#17505a'))
        p.drawEllipse(QPointF(0,-32),125,125)
        for radius in (103,125,147):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(117,227,202,45),1))
            p.drawEllipse(QPointF(0,-32),radius,radius)
        mode = self.simulation[0] if self.simulation else -1
        p.save()
        if mode==5:
            p.setOpacity(.18)
        p.save()
        if mode in (2,4):
            p.rotate(-14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#498f8b'))
        torso=QPainterPath()
        torso.moveTo(-112,56)
        torso.cubicTo(-109,-6,-31,15,-22,-20)
        torso.lineTo(22,-20)
        torso.cubicTo(31,15,109,-6,112,56)
        torso.closeSubpath()
        p.drawPath(torso)
        def markers(x,y):
            p.setPen(QPen(QColor('#a4f2cf'),2))
            p.drawLine(x,y,-x,y)
            for sign in (-1,1):
                p.setBrush(QColor('#153f46'))
                p.drawEllipse(QPointF(sign*x,y),6,6)
        p.restore()
        drop = 30 if mode in (3,4) else 0
        p.setPen(QPen(QColor('#498f8b'),38,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawLine(0,12,0,-42+drop)
        p.save()
        if mode in (2,4):
            p.rotate(-14)
        markers(-84,22)
        p.restore()
        p.translate(0,drop)
        if mode in (1,4):
            p.rotate(21)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#86c7b8'))
        p.drawRoundedRect(QRectF(-43,-120,86,105),42,42)
        markers(-43,-66)
        p.restore()
        p.setPen(QPen(QColor('#a4f2cf'),2))
        for x in (-1,1):
            for y in (-1,1):
                p.drawLine(x*146,y*120-32,x*120,y*120-32)
                p.drawLine(x*146,y*120-32,x*146,y*95-32)
        p.setPen(QColor('#f3fffb'))
        p.setFont(QFont('Microsoft YaHei',14,QFont.Weight.Bold))
        title='模拟演示  ·  '+self.simulation[1] if self.simulation else '让双眼、双耳和双肩完整入镜'
        p.drawText(QRectF(-270,104,540,32),Qt.AlignmentFlag.AlignCenter,title)
        p.setPen(QColor('#b6dcd5'))
        p.setFont(QFont('Microsoft YaHei',10))
        note='切换上方动作，体验提醒与统计' if self.simulation else '正对摄像头，放松肩膀，保持自然坐姿'
        p.drawText(QRectF(-270,140,540,26),Qt.AlignmentFlag.AlignCenter,note)
        p.end()


class Readings(QWidget):
    def __init__(self):
        super().__init__()
        self.items=[]
        line=QHBoxLayout(self)
        line.setContentsMargins(0,0,0,0)
        for title,color in zip(('头部侧倾','肩部倾斜','低头／驼背'),('#15866d','#427ab9','#b47c33')):
            tile=card(line,padding=13)
            tile.setSpacing(5)
            tile.addWidget(label(title))
            number=label('—','metric')
            tile.addWidget(number)
            bar=QProgressBar()
            bar.setRange(0,100)
            bar.setTextVisible(False)
            bar.setFixedHeight(5)
            bar.setStyleSheet('QProgressBar::chunk {background:'+color+';border-radius:2px}')
            tile.addWidget(bar)
            self.items.append((number,bar))

    def refresh(self,monitor=None):
        for i,(number,bar) in enumerate(self.items):
            if monitor is None or monitor.smooth is None:
                number.setText('—')
                bar.setValue(0)
                continue
            value,limit=monitor.decision_values[i],monitor.thresholds[i]
            fmt='.0%' if i==2 else '.1f'
            unit='' if i==2 else '°'
            number.setText(f'{value:{fmt}}{unit} <span style="font-size:12px;color:#65817e">/ {limit:{fmt}}{unit}</span>')
            bar.setValue(min(100,round(value/limit*100)))
            number.setToolTip(f'校正前 {monitor.deviations[i]:{fmt}}{unit}，进度条表示达到阈值的比例')

