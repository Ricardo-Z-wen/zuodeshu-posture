"""Download Google's official Pose Landmarker Lite model, only on explicit execution."""
from pathlib import Path
from urllib.request import urlopen
import zipfile

URL = 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task'

def main():
    target=Path(__file__).resolve().parent/'models'/'pose_landmarker_lite.task'
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        print('模型已存在：',target); return
    temporary=target.with_suffix('.download')
    try:
        print('正在下载官方模型…')
        with urlopen(URL,timeout=60) as response, temporary.open('wb') as out:
            while block:=response.read(1024*1024): out.write(block)
        if not zipfile.is_zipfile(temporary): raise ValueError('下载内容不是有效的 task 模型包')
        temporary.replace(target); print('模型已保存：',target)
    finally:
        temporary.unlink(missing_ok=True)

if __name__=='__main__': main()
