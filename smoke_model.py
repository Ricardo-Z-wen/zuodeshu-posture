"""Verify native runtime and model loading without opening a camera."""
import numpy as np
import mediapipe as mp
from storage import ROOT

options=mp.tasks.vision.PoseLandmarkerOptions(
    base_options=mp.tasks.BaseOptions(model_asset_buffer=(ROOT/'models'/'pose_landmarker_lite.task').read_bytes()),
    running_mode=mp.tasks.vision.RunningMode.VIDEO, num_poses=1)
with mp.tasks.vision.PoseLandmarker.create_from_options(options) as detector:
    frame=mp.Image(image_format=mp.ImageFormat.SRGB,data=np.zeros((480,640,3),dtype=np.uint8))
    result=detector.detect_for_video(frame,0)
    assert not result.pose_landmarks
print('Model smoke OK: native runtime, official model, VIDEO inference')
