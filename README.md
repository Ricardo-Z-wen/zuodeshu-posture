# 钢背兽 · MediaPipe 坐姿反馈系统

Windows 桌面应用。OpenCV 读取摄像头，MediaPipe Pose Landmarker Lite 提取关键点，PySide6 显示姿态变化和提醒。适合在固定机位下观察电脑使用习惯。低头与含胸可能产生相似投影，不能据此诊断驼背。

## 安装与启动

在 Windows 64 位、Python 3.14.7 环境测试。解压后在项目根目录打开 PowerShell，依次运行以下命令。安装依赖需要联网。提交文档附带的 ZIP 已含模型，setup_model.py 检测到模型会跳过下载。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe setup_model.py
.\.venv\Scripts\python.exe smoke_model.py
.\.venv\Scripts\python.exe app.py
~~~

也可双击 启动.bat。摄像头被占用时先退出其他预览，检查权限，再切换设备编号。没有摄像头时勾选演示模式，用下拉菜单模拟不同姿态。若模型文件损坏，请将损坏文件移出 models 文件夹后重新运行 setup_model.py。

## 操作与复核

1. 固定镜头，眼睛、双耳、双肩入镜，自然坐好 8 秒。日常监测可调整阈值、休息间隔和通知。历史记录保存在本机 data/sessions.sqlite3。
2. 独立验证.bat 运行 v4 方案 E。对比实验.bat 用于预实验和分组采集。先征得参与者同意，使用匿名编号。空格校准、开始倒计时和确认。1 侧倾，2 肩倾，3 低头，4 无持续偏离。根据实际表现独立标注，不根据提示猜测。每轮共 10 段，完成后点击生成报告。
3. 三项固定阈值为 7°、4°、20%，持续 3 秒确认。眼肩距离为双眼中点到肩线的垂距除以肩宽，缩短比例与个人校准中位数比较。实验记录只存匿名编号、时序特征、动作与标注，不保存视频。数据在 data/comparison-v4 下，勿提交个人数据到仓库。
4. posture.py 负责计时和事件，experiment.py 保留早期算法与 E 的补偿逻辑，posture_v4.py 为当前特征和判断。app.py、dashboard.py、desktop.py 和 trial.py 实现交互。storage.py、report_view.py 负责历史和报告。study.py 与 study_v4.py 用于实验。phase1.py 仅用于旧版开发数据复核，运行主程序无需该数据。

## 自动验证

~~~powershell
.\.venv\Scripts\python.exe -m unittest -q
.\.venv\Scripts\python.exe smoke_ui.py
.\.venv\Scripts\python.exe smoke_study.py --validation
~~~

界面测试使用模拟输入，在临时目录保存测试记录。首次单独运行工作台测试前请创建 data 目录以存放预览图。MediaPipe 模型来源见 [Google 模型文件](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)，模型及第三方依赖归各自权利人所有。
