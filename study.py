"""Standalone observer-guided acquisition. No algorithm predictions during labeling."""
import json
import time
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap, QFontDatabase, QFont
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QPushButton,QVBoxLayout,QHBoxLayout,
    QComboBox,QSpinBox,QCheckBox,QMessageBox,QProgressBar,QSizePolicy)
from app import Camera
from desktop import STYLE,app_icon
from study_v4 import ROOT,PROTOCOL,VALIDATION,LABELS,schedule,validate_calibration,analyze
from PySide6.QtGui import QShortcut,QKeySequence


def cue(task):
    if '低头' in task:
        return '双肩自然放松，轻轻低头，保持双眼入镜。动作以舒适为限。'
    if '侧倾' in task:
        return '耳朵轻轻靠向同侧肩膀，双肩放松，脸朝前。'
    if '抬起' in task:
        return '只抬一侧肩膀，双眼保持水平，身体保持居中。'
    if '转头' in task:
        return '只转一次，约 1 秒后回正，剩余时间自然阅读。'
    return '像平时一样阅读屏幕，放松双肩，不必刻意挺直。'


class Study(QWidget):
    def __init__(self,validation=False):
        super().__init__()
        self.validation=validation
        font=Path('C:/Windows/Fonts/msyh.ttc')
        if font.exists():
            families=QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(font)))
            if families: QApplication.instance().setFont(QFont(families[0],10))
        self.setWindowTitle('钢背兽 · 对比实验工作台')
        self.setWindowIcon(app_icon())
        self.resize(970,710)
        self.setStyleSheet(STYLE)
        self.setObjectName('root')
        self.camera=None
        self.phase='idle'
        self.frames=[]
        self.record=None
        layout=QVBoxLayout(self)
        layout.setContentsMargins(26,22,26,22)
        layout.setSpacing(13)
        title=QLabel('钢背兽    /    对比实验'); title.setObjectName('title')
        layout.addWidget(title)
        layout.addWidget(QLabel('单人入镜，另一人观察标注。仅保存编号、动作标注和逐帧特征，不保存视频。'))
        top=QHBoxLayout(); layout.addLayout(top)
        self.group=QComboBox(); self.group.addItems(['预实验','正式实验'])
        self.person=QSpinBox(); self.person.setRange(1,999); self.person.setPrefix('P')
        self.person.setValue(6)
        if validation:
            self.setWindowTitle('钢背兽 · 第二阶段独立验证')
            self.group.clear()
            self.group.addItem('独立验证 v4')
            self.person.setMinimum(104)
        self.select_available()
        self.device=QSpinBox(); self.device.setRange(0,9)
        for name,widget in [('数据组',self.group),('参与者编号',self.person),('摄像头',self.device)]:
            top.addWidget(QLabel(name)); top.addWidget(widget)
        top.addStretch()
        self.collect=QPushButton('打开预览'); self.collect.clicked.connect(self.open_camera)
        top.addWidget(self.collect)
        self.stop=QPushButton('结束采集'); self.stop.clicked.connect(self.cancel); top.addWidget(self.stop)
        self.prompt=QLabel(); self.prompt.setObjectName('status'); self.prompt.setWordWrap(True)
        layout.addWidget(self.prompt)
        self.progress=QProgressBar(); self.progress.setTextVisible(False); layout.addWidget(self.progress)
        self.preview=QLabel(); self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setObjectName('preview'); self.preview.setMinimumHeight(190)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        layout.addWidget(self.preview,1)
        self.info=QLabel(); self.info.setWordWrap(True); layout.addWidget(self.info)
        labels=QHBoxLayout(); layout.addLayout(labels)
        self.boxes=[QCheckBox(name) for name in (*LABELS,'无持续偏离')]
        for index,box in enumerate(self.boxes,1):
            box.setText(f'{index}  {box.text()}')
            shortcut=QShortcut(QKeySequence(str(index)),self)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(box.click)
            labels.addWidget(box)
            box.clicked.connect(self.choose)
        labels.addStretch()
        self.retry=QPushButton('本段重做'); self.retry.clicked.connect(self.repeat); labels.addWidget(self.retry)
        self.next=QPushButton(); self.next.setObjectName('primary'); self.next.clicked.connect(self.advance)
        space=QShortcut(QKeySequence('Space'),self)
        space.setAutoRepeat(False)
        space.activated.connect(self.next.click)
        layout.addWidget(self.next)
        bottom=QHBoxLayout(); layout.addLayout(bottom)
        self.summary=QPushButton('生成并查看本组报告'); self.summary.clicked.connect(self.results)
        bottom.addWidget(self.summary)
        folder=QPushButton('打开实验数据目录'); folder.clicked.connect(self.open_folder); bottom.addWidget(folder)
        self.idle()

    def folder(self):
        if self.validation:
            return ROOT/'validation'
        return ROOT/('formal' if self.group.currentIndex() else 'pilot')

    def occupied(self,number):
        name=f'P{number:03d}.json'
        return any((ROOT.parent/f'comparison-v{n}'/g/name).exists()
                   for n in range(1,5) for g in ('formal','pilot','validation'))

    def select_available(self):
        while self.person.value()<999 and self.occupied(self.person.value()):
            self.person.stepUp()

    def open_folder(self):
        self.folder().mkdir(exist_ok=True,parents=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder())))

    def sync(self):
        idle=self.phase=='idle'
        for w in (self.person,self.group,self.device,self.collect,self.summary):
            w.setEnabled(idle)
        self.stop.setEnabled(not idle)
        for box in self.boxes: box.setEnabled(self.phase=='review')
        self.retry.setEnabled(self.phase=='review')
        self.next.setEnabled(self.phase in ('ready','prepare','save') or
                             (self.phase=='review' and any(b.isChecked() for b in self.boxes)))
        self.next.setText({'ready':'开始 8 秒校准','prepare':'准备就绪，开始倒计时',
                           'review':'确认标注','save':'重试保存'}.get(self.phase,'等待采集'))
        if self.phase in ('ready','prepare','review','save'):
            self.next.setText(self.next.text()+'   [空格]')
        if self.phase=='review':
            selected='、'.join(b.text() for b in self.boxes if b.isChecked())
            self.info.setText(f'已选　{selected or "待标注"}　｜　按实际表现多选，无法判断请重做。')

    def idle(self):
        self.phase='idle'
        self.preview.setText('先关闭日常监测的摄像头预览，再点击「打开预览」。\n\n8 秒校准   /   10 段动作   /   每段 8 秒   /   预计 3–5 分钟')
        self.prompt.setText('实验 v4 · E 方案　空格开始校准或继续，数字 1–4 标注。')
        if self.validation:
            self.prompt.setText('独立验证 v4 · E 方案　空格校准或继续，数字 1–4 标注。请先征得参与者同意。')
        self.info.setText('每段结束后按实际表现多选。看不清或做错动作时重做本段。')
        self.progress.setValue(0)
        for b in self.boxes: b.setChecked(False)
        self.sync()

    def open_camera(self):
        person=f'P{self.person.value():03d}'
        self.path=self.folder()/(person+'.json')
        if self.occupied(self.person.value()):
            self.info.setText('该编号已有完整数据，请使用新编号。')
            return
        self.record=dict(protocol=VALIDATION if self.validation else PROTOCOL,person=person,group=self.folder().name,
                         created=datetime.now().astimezone().isoformat(),segments=[])
        self.order=schedule(self.person.value())
        self.phase='connecting'; self.sync()
        self.prompt.setText('正在连接摄像头…')
        self.camera=Camera(self.device.value())
        self.camera.sample.connect(self.sample)
        self.camera.error.connect(self.failed)
        self.camera.start()

    def choose(self):
        if self.sender().isChecked():
            for box in (self.boxes[:-1] if self.sender()==self.boxes[-1] else self.boxes[-1:]):
                box.setChecked(False)
        self.sync()

    def repeat(self):
        self.phase='prepare'
        self.frames=[]
        for box in self.boxes: box.setChecked(False)
        self.progress.setValue(0)
        self.prompt.setText(f'第 {len(self.record["segments"])+1}/10 段　请回到自然坐姿')
        task=self.order[len(self.record['segments'])]
        self.info.setText('倒计时结束再开始。'+cue(task))
        self.sync()

    def advance(self):
        if self.phase in ('ready','prepare'):
            self.phase='calibrate' if self.phase=='ready' else 'countdown'
            self.frames=[]; self.start=time.monotonic()
            self.sync()
        elif self.phase=='review':
            labels=[label for label,box in zip(LABELS,self.boxes) if box.isChecked()]
            self.record['segments'].append(dict(prompt=self.order[len(self.record['segments'])],
                                                labels=labels,frames=self.frames))
            if len(self.record['segments'])<len(self.order):
                self.repeat()
            else:
                self.save()
        elif self.phase=='save':
            self.save()

    def save(self):
        self.phase='save'; self.sync()
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_suffix('.pending')
            temp.write_text(json.dumps(self.record,ensure_ascii=False),encoding='utf-8')
            if self.path.exists(): raise FileExistsError('该编号已被占用')
            temp.rename(self.path)
        except OSError as exc:
            self.info.setText(str(exc)); return
        self.release()
        self.record=None
        self.frames=[]
        self.idle()
        self.info.setText(f'{self.path.stem} 已保存。可继续下一人，或点击下方按钮汇总本组。')
        self.person.stepUp()
        self.select_available()

    def sample(self,img,values,now):
        if self.camera is None or self.sender() not in (None,self.camera): return
        if img is not None:
            self.preview.setPixmap(QPixmap.fromImage(img.mirrored(True,False)).scaled(
                self.preview.size(),Qt.AspectRatioMode.KeepAspectRatio))
        if self.phase=='connecting' and img is not None:
            self.phase='ready'; self.prompt.setText('双眼、双耳和双肩完整入镜，正对镜头，自然坐好。'); self.sync()
        if self.phase=='ready':
            self.info.setText('头肩已入镜。先放松，视线停在屏幕中央，坐稳后开始。' if values is not None else '等待头肩入镜')
            self.next.setEnabled(values is not None)
        if self.phase not in ('calibrate','countdown','capture'): return
        elapsed=now-self.start
        if elapsed<0: return
        if self.phase=='countdown':
            if elapsed<3:
                self.prompt.setText(f'准备　{3-int(elapsed)}'); return
            self.phase='capture'; self.start=now; elapsed=0
        cal=self.phase=='calibrate'
        title='校准中，请自然坐好' if cal else self.order[len(self.record['segments'])]
        self.prompt.setText(f'{title}　·　剩余 {max(0,8-elapsed):.1f} 秒')
        self.info.setText('保持视线和坐姿稳定，进度条走完再动。' if cal else cue(title))
        self.progress.setValue(min(100,int(elapsed*12.5)))
        if elapsed<8:
            self.frames.append((round(elapsed,5),values)); return
        if cal:
            try:
                validate_calibration(self.frames)
            except ValueError as exc:
                self.phase='ready'; self.prompt.setText(f'{exc}，请重试'); self.sync(); return
            self.record['calibration']=self.frames; self.repeat()
        else:
            self.phase='review'
            self.prompt.setText(f'第 {len(self.record["segments"])+1}/10 段　请放松。观察者只勾选实际持续约 3 秒及以上的偏离。')
            self.sync()

    def results(self):
        try:
            self.info.setText(analyze(self.folder()))
            path=self.folder()/'实验报告.html'
            if any(self.folder().glob('P[0-9][0-9][0-9].json')):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        except (OSError,ValueError,KeyError,TypeError) as exc:
            QMessageBox.warning(self,'汇总失败',str(exc))

    def failed(self,message):
        if self.sender() is not self.camera: return
        self.release(); self.idle(); self.info.setText(message)

    def release(self):
        if self.camera:
            self.camera.requestInterruption()
            self.camera.wait()
            self.camera=None

    def cancel(self):
        if self.record and self.record['segments'] and QMessageBox.question(
                self,'结束采集','本轮未保存的数据将丢失，确定结束？')!=QMessageBox.StandardButton.Yes:
            return False
        self.release(); self.record=None; self.frames=[]; self.idle()
        return True

    def closeEvent(self,event):
        if self.phase!='idle' and not self.cancel(): event.ignore()
        else: event.accept()


if __name__=='__main__':
    app=QApplication([]); app.setStyle('Fusion')
    import sys
    window=Study(validation='--validation' in sys.argv); window.show()
    raise SystemExit(app.exec())
