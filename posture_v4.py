"""E head/shoulder compensation plus calibrated eye-to-shoulder shortening."""
from dataclasses import dataclass
from math import isfinite
from statistics import median
from posture import Settings as BaseSettings, features as geometry
from experiment import Candidate, VALIDATION

LABELS=('头部侧倾','肩部倾斜','低头／驼背')


@dataclass
class Settings(BaseSettings):
    shoulder_degrees: float = 4
    shrink_ratio: float = .20


def features(points, width, height):
    base=geometry(points,width,height)
    if base is None or not all(points[i].visibility>=.65 and
            0<=points[i].x<=1 and 0<=points[i].y<=1 for i in (2,5)):
        return None
    (ex,ey),(fx,fy),(ax,ay),(bx,by)=[
        (points[i].x*width,points[i].y*height) for i in (2,5,11,12)]
    dx,dy=bx-ax,by-ay
    # Point-to-line distance divided by shoulder width, in pixel coordinates.
    gap=abs(dx*((ey+fy)/2-ay)-dy*((ex+fx)/2-ax))/(dx*dx+dy*dy)
    return (*base,gap) if isfinite(gap) else None


class Monitor(Candidate):
    labels=LABELS

    def __init__(self,settings=None):
        super().__init__(settings or Settings(),VALIDATION)

    def confirmation_time(self,index):
        return self.settings.confirm_seconds

    def calibrate(self,samples):
        if len(samples)<30 or any(len(v)!=4 or not all(map(isfinite,v)) for v in samples):
            raise ValueError('有效样本不足，请保持双眼、双耳和双肩入镜')
        gaps=sorted(v[3] for v in samples)
        ref=median(gaps)
        if ref<.1 or gaps[3*len(gaps)//4]-gaps[len(gaps)//4]>.15*ref:
            raise ValueError('眼肩距离过小或不稳定，请自然坐直并正对镜头')
        super().calibrate(samples)
        self.baseline=(*self.baseline,ref)
        self.noise=(*self.noise[:2],median(abs(v-ref)/ref for v in gaps))

    @property
    def thresholds(self):
        limit=self.settings.shrink_ratio
        if self.settings.adaptive:
            limit=min(limit*1.25,max(limit,4*self.noise[2]))
        return (*super().thresholds[:2],limit)

    @property
    def deviations(self):
        shortening=max(0.,round((self.baseline[3]-self.smooth[3])/self.baseline[3],10))
        return (*super().deviations[:2],shortening)

    @property
    def decision_deltas(self):
        # Horizontal displacement only compensates roll inside E. No shift event.
        return (*super().decision_deltas[:2],self.deviations[2])

    def report(self):
        return dict(super().report(),algorithm='E-eye-gap-v4')
