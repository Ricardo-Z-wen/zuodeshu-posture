import json
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap, QFontDatabase, QFont
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QSpinBox, QDoubleSpinBox, QCheckBox, QComboBox,
    QTabWidget, QProgressBar, QTextBrowser, QFileDialog, QMessageBox)
from posture_v4 import Monitor, Settings, features
from storage import Store, ROOT, export_csv
from trial import Trial
from desktop import Desktop, STYLE
from PySide6.QtWidgets import QSizePolicy


class Camera(QThread):
    stage = Signal(str)
    first_frame = Signal(QImage)
    sample = Signal(object, object, float)
    error = Signal(str)

    def __init__(self, index, demo=False):
        super().__init__()
        self.index, self.demo = index, demo

    def connect_device(self, cv2):
        modes = [(cv2.CAP_DSHOW, 'DirectShow'), (cv2.CAP_MSMF, 'Media Foundation')] if sys.platform=='win32' else []
        modes.append((cv2.CAP_ANY, '自动'))
        for backend, name in modes:
            if self.isInterruptionRequested():
                return None
            self.stage.emit(f'连接摄像头 {self.index} · {name}')
            device = cv2.VideoCapture()
            connected = False
            try:
                if not device.open(self.index, backend):
                    continue
                for _ in range(6):
                    if self.isInterruptionRequested():
                        return None
                    ok, frame = device.read()
                    if ok and frame is not None and frame.size:
                        h,w = frame.shape[:2]
                        self.first_frame.emit(QImage(frame.data,w,h,frame.strides[0],QImage.Format.Format_BGR888).copy())
                        connected = True
                        return device
                    self.msleep(100)
            except cv2.error:
                continue
            finally:
                if not connected:
                    device.release()
        raise RuntimeError(f'摄像头 {self.index} 未返回画面。内置摄像头请选编号 0。请关闭其他相机或视频会议窗口，检查镜头开关和 Windows 桌面应用相机权限，再点“打开预览”。')

    def run(self):
        cap = detector = None
        try:
            if self.demo:
                while not self.isInterruptionRequested():
                    # User selects simulated posture via the UI; no real inference here.
                    self.sample.emit(None, (0., 0., 0.), time.monotonic())
                    self.msleep(100)
                return
            import cv2
            cap = self.connect_device(cv2)
            if cap is None: return
            self.stage.emit('画面已连接，正在加载姿态识别…')
            import mediapipe as mp
            model = ROOT/'models'/'pose_landmarker_lite.task'
            if not model.exists():
                raise RuntimeError('缺少模型。请先运行 python setup_model.py；也可选择演示模式。')
            options = mp.tasks.vision.PoseLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_buffer=model.read_bytes()),
                running_mode=mp.tasks.vision.RunningMode.VIDEO, num_poses=1)
            detector = mp.tasks.vision.PoseLandmarker.create_from_options(options)
            last_ms = -1
            failures = 0
            while not self.isInterruptionRequested():
                ok, frame = cap.read()
                if not ok:
                    failures += 1
                    self.sample.emit(None, None, time.monotonic())
                    if failures >= 10:
                        raise RuntimeError('摄像头连续读取失败，监测已停止。请重新连接。')
                    self.msleep(100)
                    continue
                failures = 0
                if frame.shape[1] > 800:
                    frame = cv2.resize(frame,(640,round(640*frame.shape[0]/frame.shape[1])))
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                timestamp = max(last_ms+1, int(time.monotonic()*1000))
                last_ms = timestamp
                result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), timestamp)
                values = None
                if result.pose_landmarks:
                    points = result.pose_landmarks[0]
                    h, w = rgb.shape[:2]
                    values = features(points, w, h)
                    for a,b in ((7,8),(11,12),(7,11),(8,12)):
                        if min(points[a].visibility, points[b].visibility) >= .65:
                            p,q = points[a],points[b]
                            cv2.line(rgb,(int(p.x*w),int(p.y*h)),(int(q.x*w),int(q.y*h)),(55,210,170),2)
                    for i in (7,8,11,12):
                        p = points[i]
                        if p.visibility >= .65:
                            cv2.circle(rgb,(int(p.x*w),int(p.y*h)),5,(55,210,170),-1)
                h,w = rgb.shape[:2]
                img = QImage(rgb.data,w,h,rgb.strides[0],QImage.Format.Format_RGB888).copy()
                self.sample.emit(img, values, time.monotonic())
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            if cap is not None:
                cap.release()
            if detector is not None:
                detector.close()


class Window(QMainWindow):
    def __init__(self, store=None):
        super().__init__()
        # Explicit font registration also supports headless/offscreen Windows tests.
        font_path=Path('C:/Windows/Fonts/msyh.ttc')
        if font_path.exists():
            font_id=QFontDatabase.addApplicationFont(str(font_path))
            families=QFontDatabase.applicationFontFamilies(font_id)
            if families: QApplication.instance().setFont(QFont(families[0],10))
        self.setWindowTitle('钢背兽 · 坐姿习惯反馈助手')
        self.resize(1120, 780)
        self.store = store if store is not None else Store()
        self.monitor = Monitor()
        self.worker = None
        self.preview_ready = False
        self.calibration_start = None
        self.samples = []
        self.running = self.paused = self.dirty = False
        self.break_at = 0
        self.last_report = None
        self.trial = None
        self.trial_pending = False
        from dashboard import Preview, Readings, card, label, STYLE_EXTRA
        from desktop import app_icon
        self.daily_pending=False
        root=QWidget(); root.setObjectName('root'); self.setCentralWidget(root)
        layout=QVBoxLayout(root); layout.setContentsMargins(24,16,24,18); layout.setSpacing(10)
        header=QHBoxLayout(); layout.addLayout(header)
        logo=QLabel(); logo.setPixmap(app_icon().pixmap(36,36))
        header.addWidget(logo); header.addWidget(label('钢背兽','title'))
        header.addStretch()
        header.addWidget(label('本机处理   /   不保存视频   '))
        self.pill=label('','pill'); header.addWidget(self.pill)
        self.tabs=QTabWidget(); layout.addWidget(self.tabs)
        page=QWidget(); self.tabs.addTab(page,'实时监测')
        body=QVBoxLayout(page); body.setContentsMargins(0,4,0,0); body.setSpacing(12)
        self.guide=label('','guide'); self.guide.setWordWrap(True); body.addWidget(self.guide); self.guide.hide()
        middle=QHBoxLayout(); middle.setSpacing(16); body.addLayout(middle,1)
        left=QVBoxLayout(); middle.addLayout(left,5); left.setSpacing(12)
        controls=QHBoxLayout(); left.addLayout(controls)
        controls.addWidget(label('摄像头','eyebrow'))
        self.camera_id=QSpinBox(); self.camera_id.setRange(0,9); controls.addWidget(self.camera_id)
        self.open_btn=QPushButton('仅预览'); self.open_btn.clicked.connect(self.open_camera); controls.addWidget(self.open_btn)
        controls.addStretch()
        self.demo=QCheckBox('模拟演示'); controls.addWidget(self.demo)
        self.simulation=QComboBox(); self.simulation.addItems(['参考姿态','头部侧倾','肩部倾斜','低头／驼背','多项偏离','不可评估'])
        controls.addWidget(self.simulation)
        self.preview=Preview()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.preview.setMinimumSize(330,200); self.preview.setObjectName('preview'); left.addWidget(self.preview,1)
        self.readings=Readings(); left.addWidget(self.readings)
        self.values=label('开始监测后显示实时读数，眼肩缩短以个人基准为准。')
        self.values.setWordWrap(True); left.addWidget(self.values)
        side=card(middle,3,20)
        side.addWidget(label('本次监测   /   有效时长','eyebrow'))
        self.timer_label=label('00:00','timer'); side.addWidget(self.timer_label)
        self.stats=label('偏离  0 秒     ·     提醒  0 次'); self.stats.setWordWrap(True); side.addWidget(self.stats)
        self.status=label('准备好了吗？','status'); self.status.setWordWrap(True); side.addWidget(self.status)
        self.progress=QProgressBar(); self.progress.setTextVisible(False); side.addWidget(self.progress)
        self.message=label('点击开始后，摄像头会自动开启。保持自然坐姿 8 秒，校准完成后自动开始监测。','notice')
        self.message.setWordWrap(True); side.addWidget(self.message)
        side.addStretch()
        def button(text,callback,parent,style=''):
            b=QPushButton(text); b.setObjectName(style); b.clicked.connect(callback); parent.addWidget(b)
            return b
        self.start_btn=button('一键开始监测',self.request_daily,side,'primary')
        self.cal_btn=button('手动校准',self.calibrate,side)
        self.trial_btn=button('引导实测',self.request_trial,side)
        self.background=button('后台监测',lambda:self.desktop.background(),side)
        actions=QHBoxLayout(); side.addLayout(actions)
        self.pause_btn=button('暂停监测',self.pause,actions)
        self.end_btn=button('结束并保存',self.finish,actions,'end')
        self.mute=QCheckBox('静音 · 仅在应用内提示'); side.addWidget(self.mute)
        settings_page=QWidget(); self.tabs.addTab(settings_page,'监测设置')
        settings_layout=QVBoxLayout(settings_page); settings_layout.setContentsMargins(0,6,0,0)
        settings_row=QHBoxLayout(); settings_layout.addLayout(settings_row)
        sensitivity=card(settings_row); alerts=card(settings_row)
        sensitivity.addWidget(label('识别灵敏度','section'))
        alerts.addWidget(label('提醒与休息','section'))
        self.notifications=QCheckBox('启用桌面通知'); alerts.addWidget(self.notifications)
        self.popup_minutes=QSpinBox(); self.popup_minutes.setRange(1,60); self.popup_minutes.setSuffix(' 分钟')
        self.popup_minutes.setValue(self.store.popup_interval())
        self.popup_minutes.valueChanged.connect(self.store.set_popup_interval)
        self.notifications.toggled.connect(self.popup_minutes.setEnabled)
        def field(parent,title,box):
            row=QHBoxLayout(); row.addWidget(QLabel(title)); row.addStretch(); row.addWidget(box); parent.addLayout(row)
        field(alerts,'弹窗最短间隔',self.popup_minutes)
        self.desktop=Desktop(self)
        self.notifications.setChecked(self.desktop.tray.supportsMessages())
        preferences=dict(self.store.db.execute('SELECT name,value FROM preferences'))
        self.adaptive=QCheckBox('日常监测时根据校准波动调整阈值')
        self.adaptive.setChecked(bool(preferences.get('adaptive',1)))
        self.adaptive.toggled.connect(lambda v:self.save_preference('adaptive',int(v)))
        sensitivity.addWidget(self.adaptive)
        self.notifications.setChecked(bool(preferences.get('notifications',self.notifications.isChecked())))
        self.mute.setChecked(bool(preferences.get('mute',0)))
        self.camera_id.setValue(preferences.get('camera',0))
        self.notifications.toggled.connect(lambda v:self.save_preference('notifications',int(v)))
        self.mute.toggled.connect(lambda v:self.save_preference('mute',int(v)))
        self.camera_id.valueChanged.connect(lambda v:self.save_preference('camera',v))
        self.popup_minutes.setEnabled(self.notifications.isChecked())
        self.inputs={}
        for key,title,low,high,unit in [
                ('head_degrees','头部侧倾',3,40,'°'),('shoulder_degrees','肩部倾斜',3,40,'°'),
                ('shrink_ratio','眼肩距离缩短比例',5,80,'%'),('confirm_seconds','持续确认时间',1,60,' 秒'),
                ('cooldown_seconds','同类提醒冷却',5,600,' 秒'),('break_minutes','休息提醒间隔',1,120,' 分钟')]:
            box=QDoubleSpinBox(); box.setRange(low,high); box.setSuffix(unit)
            box.setDecimals(0 if key=='shrink_ratio' else 1)
            box.setValue(getattr(self.monitor.settings,key)*(100 if key=='shrink_ratio' else 1))
            if key in preferences:
                box.setValue(preferences[key]/10)
            box.setKeyboardTracking(False)
            box.valueChanged.connect(lambda v,k=key:self.save_preference(k,round(v*10)))
            field(alerts if key in ('cooldown_seconds','break_minutes') else sensitivity,title,box)
            self.inputs[key]=box
        for group,hint in [(sensitivity,'校准波动较大时，对应阈值最多上调 25%。引导实测和演示使用手动设置值。'),
                           (alerts,'休息提醒仅按有效监测时间计算。头肩离开画面时自动停计，重新入镜后继续。弹窗间隔由所有姿态共用。')]:
            tip=label(hint,'notice'); tip.setWordWrap(True); group.addWidget(tip); group.addStretch()
        bottom=QHBoxLayout(); settings_layout.addLayout(bottom)
        bottom.addWidget(label('设置自动保存。识别和计时参数从下次监测开始生效。')); bottom.addStretch()
        button('恢复默认设置',self.reset_settings,bottom)
        button('返回监测',lambda:self.tabs.setCurrentIndex(0),bottom,'primary')
        reports=QWidget(); self.tabs.addTab(reports,'报告与历史')
        rl=QVBoxLayout(reports); rl.setContentsMargins(0,6,0,0)
        row=QHBoxLayout(); rl.addLayout(row)
        self.kind=QComboBox(); self.kind.addItems(['全部记录','日常监测','引导实测','模拟演示']); row.addWidget(self.kind)
        self.history=QComboBox(); row.addWidget(self.history,1)
        self.export_btn=button('导出 CSV',self.export,row)
        self.delete_btn=button('删除记录',self.delete,row,'end')
        self.report_view=QTextBrowser(); rl.addWidget(self.report_view)
        self.report_view.document().setDocumentMargin(18)
        self.kind.currentIndexChanged.connect(self.filter_history)
        self.history.activated.connect(lambda _: self.show_history())
        self.demo.toggled.connect(self.sync_buttons)
        self.setStyleSheet(STYLE+STYLE_EXTRA)
        self.filter_history()
        self.sync_buttons()

    def save_preference(self,name,value):
        with self.store.db:
            self.store.db.execute('INSERT OR REPLACE INTO preferences VALUES (?,?)',(name,value))

    def reset_settings(self):
        defaults=Settings()
        self.adaptive.setChecked(True)
        for key,box in self.inputs.items():
            box.setValue(getattr(defaults,key)*(100 if key=='shrink_ratio' else 1))
        self.popup_minutes.setValue(5)
        self.notifications.setChecked(self.desktop.tray.supportsMessages())
        self.mute.setChecked(False)
        if self.worker is None:
            self.camera_id.setValue(0)

    def filter_history(self):
        self.refresh_history()
        self.show_history()

    def request_daily(self):
        if self.daily_pending:
            self.daily_pending=False
            self.message.setText('已取消自动开始。可继续预览或关闭摄像头。')
        elif self.monitor.baseline is not None:
            self.start()
            return
        else:
            if self.worker is None:
                self.open_camera()
            self.daily_pending=True
            self.message.setText('请让头肩完整入镜。校准 8 秒后将自动开始日常监测。')
        self.sync_buttons()

    def sync_buttons(self):
        ready = self.worker is not None
        self.open_btn.setEnabled(not ready)
        self.demo.setEnabled(not ready); self.camera_id.setEnabled(not ready)
        self.cal_btn.setEnabled(ready and self.preview_ready and not self.running and self.calibration_start is None)
        busy=self.calibration_start is not None
        self.open_btn.setVisible(not ready)
        self.cal_btn.setVisible(ready and not self.running and not busy and not self.daily_pending and not self.trial_pending)
        self.cal_btn.setText('重新校准' if self.monitor.baseline is not None else '仅校准 · 8 秒')
        self.start_btn.setVisible(not self.running and not self.trial_pending)
        self.start_btn.setText('取消自动开始' if self.daily_pending else ('开始监测' if self.monitor.baseline is not None else '一键开始监测'))
        self.pause_btn.setVisible(self.running)
        self.end_btn.setVisible(ready)
        self.background.setVisible(self.running and self.trial is None)
        self.trial_btn.setVisible(not self.daily_pending and self.trial is None)
        self.pause_btn.setEnabled(self.running)
        self.trial_btn.setEnabled(not (self.running and self.trial is not None))
        if self.running and self.trial is not None:
            title = '引导实测进行中'
        elif self.trial_pending:
            title = '取消自动进入实测'
        elif self.demo.isChecked():
            title = '退出演示并打开摄像头实测'
        elif self.running:
            title = '保存当前监测并切换到引导实测'
        elif self.monitor.baseline is None:
            title = '引导实测 · 自动校准后开始'
        else:
            title = '开始引导实测 · 9 步'
        self.trial_btn.setText(title)
        self.simulation.setVisible(self.demo.isChecked())
        self.end_btn.setText('结束并保存报告' if self.running else '关闭预览')
        self.end_btn.setEnabled(ready)
        self.progress.setVisible(self.calibration_start is not None)
        self.desktop.sync()

    def open_camera(self):
        self.readings.refresh()
        self.timer_label.setText('00:00')
        self.preview_ready = False
        self.preview.setText('正在准备预览，请稍候…')
        self.values.setText('等待画面…')
        self.progress.setValue(0)
        self.stats.setText('等待开始监测')
        self.message.setText('请保持双眼、双耳与双肩入镜，校准时自然坐好。')
        self.monitor = Monitor(); self.calibration_start = None
        self.worker = Camera(self.camera_id.value(), self.demo.isChecked())
        self.worker.sample.connect(self.on_sample); self.worker.error.connect(self.camera_error)
        self.worker.stage.connect(self.show_stage)
        self.worker.first_frame.connect(self.show_frame)
        self.status.setText('正在启动…')
        self.sync_buttons()
        self.worker.start()

    def show_stage(self, text):
        if self.sender() is self.worker:
            self.status.setText(text)

    def show_frame(self, img):
        if self.worker is not None and self.sender() is self.worker:
            self.display_preview(img)

    def display_preview(self, img):
        # Mirror the completed overlay only. Pose features use camera coordinates.
        mirrored = img.flipped(Qt.Orientation.Horizontal) if hasattr(img, 'flipped') else img.mirrored(True, False)
        self.preview.setPixmap(QPixmap.fromImage(mirrored).scaled(
            self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def camera_error(self, message):
        if not self.isVisible() or self.isMinimized():
            self.desktop.restore()
        self.finish(); QMessageBox.warning(self,'摄像头或模型问题',message)

    def request_trial(self):
        if self.trial_pending:
            self.trial_pending = False
            self.message.setText('已取消自动进入实测。')
            self.sync_buttons()
            return
        if self.demo.isChecked():
            if self.worker is not None:
                self.finish()
                if self.worker is not None:
                    return
                self.tabs.setCurrentIndex(0)
            self.demo.setChecked(False)
            self.open_camera()
        elif self.worker is None:
            self.open_camera()
        if self.running:
            report = self.monitor.report()
            report['source'] = 'camera'
            self.store.save(report)
            self.refresh_history()
        if self.monitor.baseline is not None and self.calibration_start is None:
            self.start(guided=True)
            return
        self.trial_pending = True
        self.message.setText('请正对镜头，双眼、双耳和双肩入镜。校准成功后自动进入第 1 步。')
        self.sync_buttons()

    def calibrate(self):
        self.monitor.baseline=None
        self.samples=[]; self.calibration_start=time.monotonic(); self.progress.setValue(0); self.sync_buttons()

    def start(self, checked=False, guided=False):
        settings = {k:v.value() for k,v in self.inputs.items()}
        settings['shrink_ratio'] /= 100
        settings['adaptive'] = self.adaptive.isChecked() and not guided and not self.demo.isChecked()
        self.monitor.settings = Settings(**settings)
        self.trial = Trial(self.monitor.settings.confirm_seconds) if guided else None
        self.guide.setVisible(guided)
        self.guide.setText('按提示做动作，如有不适可随时结束。')
        self.monitor.reset(); self.running=True; self.paused=False; self.dirty=True; self.break_at=0
        self.status.setText('正在监测')
        head,shoulder,offset=self.monitor.thresholds
        mode='自适应' if self.monitor.settings.adaptive else '固定'
        self.message.setText(f'{mode}阈值　侧倾 {head:.1f}° · 肩部 {shoulder:.1f}° · 眼肩缩短 {offset:.1%}')
        self.sync_buttons()

    def pause(self):
        if not self.running: return
        self.paused=not self.paused; self.monitor.interrupt()
        self.readings.refresh()
        self.desktop.sync()
        if self.trial and self.paused: self.guide.setText('实测暂停，点击继续后恢复计时')
        self.status.setText('已暂停' if self.paused else '监测继续')

    def on_sample(self, img, values, now):
        if self.worker is None:
            return
        if not self.preview_ready and (img is not None or self.demo.isChecked()):
            self.preview_ready = True
            self.sync_buttons()
        if not self.running and self.calibration_start is None and self.monitor.baseline is None and self.progress.value()<100:
            self.status.setText('已连接，请调整姿态并校准' if values is not None else '已连接，等待头肩入镜')
        if self.demo.isChecked():
            simulated=[(0.,0.,0.,.5),(22.,0.,0.,.5),(0.,18.,0.,.5),(0.,0.,0.,.3),(22.,18.,0.,.3),None]
            values=simulated[self.simulation.currentIndex()]
            self.preview.show_demo(self.simulation.currentIndex(), self.simulation.currentText())
        elif img is not None and self.isVisible() and not self.isMinimized() and self.tabs.currentIndex()==0:
            self.display_preview(img)
        if (self.trial_pending or self.daily_pending) and self.calibration_start is None:
            if values is None:
                self.status.setText('等待头肩入镜，识别后自动校准')
                self.values.setText('暂未识别到完整头肩，请稍微后移并正对镜头。')
                return
            self.calibrate()
            self.calibration_start = now
        self.values.setText('特征不可用：请保持头肩入镜' if values is None else f'头部角度 {values[0]:.1f}°  |  肩部角度 {values[1]:.1f}°  |  眼肩距离 {values[3]:.3f} 肩宽')
        if self.calibration_start is not None:
            if values is not None: self.samples.append(values)
            elapsed=now-self.calibration_start; self.progress.setValue(min(100,int(elapsed/8*100)))
            self.status.setText(f'校准中 · 剩余 {max(0,8-elapsed):.0f} 秒 · 有效样本 {len(self.samples)}/30' if len(self.samples)<30 else f'校准中 · 请保持自然姿态 {max(0,8-elapsed):.0f} 秒')
            if elapsed>=8:
                self.calibration_start=None
                try:
                    self.monitor.calibrate(self.samples); self.status.setText('校准完成，可以开始监测')
                    if self.trial_pending:
                        self.trial_pending = False
                        self.start(guided=True)
                    elif self.daily_pending:
                        self.daily_pending=False
                        self.start()
                except ValueError as exc:
                    self.daily_pending=False
                    self.trial_pending = False
                    self.message.setText('请调整取景，重新选择日常监测或引导实测。')
                    self.status.setText(str(exc))
                self.sync_buttons()
            return
        if self.paused:
            self.values.setText('计时与提醒已暂停，摄像头仍在预览。')
            return
        if not self.running: return
        waiting=self.monitor.waiting
        alerts,state=self.monitor.update(now,values)
        if self.trial and self.monitor.waiting:
            state='当前不可评估 · 实测倒计时继续'
        if waiting != self.monitor.waiting and not self.trial:
            self.desktop.sync()
        self.status.setText(state)
        self.readings.refresh(self.monitor)
        if self.monitor.smooth is not None:
            raw_head,_,raw_shift=self.monitor.deviations
            self.values.setText(f'当前值 / 阈值    ·    校正前侧倾 {raw_head:.1f}°，眼肩距离缩短 {raw_shift:.0%}')
        if self.trial:
            prompt=self.trial.tick(self.monitor)
            if prompt is None:
                if not self.mute.isChecked(): QApplication.beep()
                self.finish()
                return
            if self.trial.steps[self.trial.index][2] == -1 and self.mute.isChecked():
                prompt=prompt.replace('听到提示后返回','约 6 秒后返回')
            self.guide.setText(prompt)
        if self.monitor.reminder_updated:
            types = self.monitor.reminders[-1]['types']
            self.message.setText('最近提醒 · '+ '、'.join(types)+'。可以调整或换个姿势。')
            if alerts:
                self.desktop.notify('钢背兽 · 姿态提醒',self.message.text(),posture=True)
        total=self.monitor.valid_seconds
        if not self.trial and self.monitor.smooth is not None and total-self.break_at>=self.monitor.settings.break_minutes*60:
            self.break_at=total; self.message.setText('已经专注了一段时间，可以暂停监测并活动一下。')
            self.desktop.notify('钢背兽 · 休息提醒',self.message.text())
        minutes,seconds=divmod(int(self.monitor.valid_seconds),60)
        self.timer_label.setText(f'{minutes:02d}:{seconds:02d}')
        self.stats.setText(f'偏离 {self.monitor.deviation_seconds:.0f} 秒   ·   提醒 {len(self.monitor.reminders)} 次   ·   不可评估 {self.monitor.invalid_seconds:.0f} 秒')

    def finish(self):
        self.daily_pending=False
        self.readings.refresh()
        self.values.setText('开始监测后显示实时读数，眼肩缩短以个人基准为准。')
        self.trial_pending = False
        self.running=False; self.calibration_start=None
        self.guide.hide()
        self.preview.simulation=None
        self.preview.clear()
        if self.worker:
            self.worker.requestInterruption()
            if not self.worker.wait(5000):
                self.status.setText('正在等待摄像头释放，请稍候…')
                self.worker.finished.connect(self.finish)
                return
            self.worker=None
        if self.dirty:
            report=self.monitor.report(); report['source']='demo' if self.demo.isChecked() else 'camera'
            if self.trial:
                report['trial']=self.trial.rows
                self.trial=None
            sid=self.store.save(report); self.dirty=False; self.last_report=report
            self.kind.setCurrentIndex(0)
            self.refresh_history(); self.render_report(report,sid); self.tabs.setCurrentIndex(2)
        self.message.setText('开始新的监测时会重新校准。')
        self.status.setText('已结束；重新打开预览后请重新校准'); self.monitor.baseline=None; self.sync_buttons()

    def refresh_history(self):
        self.history.clear()
        for sid,created,raw in self.store.list():
            report=json.loads(raw)
            kind='引导实测' if 'trial' in report else ('模拟演示' if report.get('source')=='demo' else '日常监测')
            if self.kind.currentIndex() and self.kind.currentText()!=kind:
                continue
            self.history.addItem(f'{created.replace("T"," ")[:19]}  [{kind}]',sid)
        self.export_btn.setEnabled(bool(self.history.count()))
        self.delete_btn.setEnabled(bool(self.history.count()))

    def show_history(self):
        if not self.history.count():
            self.last_report=None
            self.report_view.setHtml('<h2>暂无匹配记录</h2><p>可切换记录类型，或回到实时监测页开始一次监测。</p>')
            return
        for sid,created,raw in self.store.list():
            if sid==self.history.currentData(): self.last_report=json.loads(raw); self.render_report(self.last_report,sid)

    def render_report(self,r,sid):
        from report_view import build_html
        self.report_view.setHtml(build_html(r, [row for row in self.store.list() if row[0]<=sid]))

    def export(self):
        self.show_history()
        if self.history.currentData() is None: return
        path,_=QFileDialog.getSaveFileName(self,'导出统计','钢背兽统计.csv','CSV (*.csv)')
        if path:
            try: export_csv(path,self.last_report)
            except OSError as exc: QMessageBox.warning(self,'导出失败',str(exc))

    def delete(self):
        sid=self.history.currentData()
        if sid is not None and QMessageBox.question(self,'删除记录','确定删除选中的本地记录？')==QMessageBox.StandardButton.Yes:
            self.store.delete(sid); self.refresh_history(); self.last_report=None; self.show_history()

    def closeEvent(self,event):
        self.finish()
        if self.worker:
            event.ignore()
            if not self.isVisible():
                self.desktop.restore()
        else:
            self.desktop.tray.hide()
            self.store.db.close(); event.accept()


if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion'); window=Window(); window.show(); sys.exit(app.exec())
