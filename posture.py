"""Pure Python posture features and time-based monitoring; no camera dependency."""
from dataclasses import dataclass, asdict
from math import atan2, degrees, hypot, isfinite, radians, sin, copysign
from statistics import median
from datetime import datetime, timedelta

LABELS = ('头部侧倾', '肩部倾斜', '头部横向偏移')
MERGE_SECONDS = 2.0
FOLLOW_SECONDS = 15


def features(points, width, height):
    """points: MediaPipe landmarks. Reject occlusion and tiny/out-of-frame shoulders."""
    ids = (7, 8, 11, 12)
    if any(points[i].visibility < .65 or not (0 <= points[i].x <= 1 and 0 <= points[i].y <= 1) for i in ids):
        return None
    ear1, ear2, sh1, sh2 = [(points[i].x * width, points[i].y * height) for i in ids]
    shoulder_width = hypot(sh1[0]-sh2[0], sh1[1]-sh2[1])
    if shoulder_width < width * .12:
        return None
    def angle(a, b):
        a, b = sorted((a, b))
        return degrees(atan2(b[1]-a[1], b[0]-a[0]))
    head = angle(ear1, ear2)
    # The eye line provides a second estimate when ears are poorly localized.
    if all(points[i].visibility >= .65 and 0 <= points[i].x <= 1 and
           0 <= points[i].y <= 1 for i in (2, 5)):
        eyes = [(points[i].x*width, points[i].y*height) for i in (2, 5)]
        if abs(eyes[0][0]-eyes[1][0]) > .08*shoulder_width:
            eye_angle = angle(*eyes)
            if abs(eye_angle-head) < 15:
                head = .6*eye_angle + .4*head
    return (head, angle(sh1, sh2),
            ((ear1[0]+ear2[0])-(sh1[0]+sh2[0])) / (2*shoulder_width))


@dataclass
class Settings:
    head_degrees: float = 7
    shoulder_degrees: float = 5
    offset_ratio: float = .10
    confirm_seconds: float = 3
    recovery_seconds: float = 2
    cooldown_seconds: float = 60
    break_minutes: float = 30
    adaptive: bool = False


class Monitor:
    labels = LABELS
    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self.baseline = None
        self.noise = (0.,0.,0.)
        self.reset()

    def reset(self):
        self.hourly = {}
        self._previous_delta = [0.]*3
        self.last = None
        self.smooth = None
        self.active = [False]*3
        self.pending = [0.]*3
        self.recovery = [0.]*3
        self.since_alert = [1e9]*3
        self.valid_seconds = self.invalid_seconds = self.deviation_seconds = 0.
        self.category_seconds = [0.]*3
        self.counts = [0]*3
        self.events = []
        self.open_events = [None]*3
        self.reminders = []
        self.followups = []
        self.observing = []
        self.reference_since = None
        self.missing_since = None
        self.auto_pauses = 0
        self.waiting = False
        self.reminder_start = None
        self.reminder_updated = False

    def calibrate(self, samples):
        if len(samples) < 30:
            raise ValueError('有效样本不足，请保持头肩入镜后重试。')
        for i, limit in enumerate((6, 5, .08)):
            ordered = sorted(s[i] for s in samples)
            if ordered[int(len(ordered)*.75)]-ordered[int(len(ordered)*.25)] > limit:
                raise ValueError('校准期间姿态变化较大，请保持自然稳定后重试。')
        self.baseline = tuple(median(s[i] for s in samples) for i in range(3))
        self.noise = tuple(median(abs(s[i]-center) for s in samples)
                           for i,center in enumerate(self.baseline))
        self.reset()

    def interrupt(self):
        self.observing.clear()
        self.reference_since = self.missing_since = None
        self.waiting = False
        self.open_events = [None]*3
        self.reminder_start = None
        self.reminder_updated = False
        self.last = None
        self.smooth = None
        self.active = [False]*3
        self.pending = [0.]*3
        self.recovery = [0.]*3

    @property
    def thresholds(self):
        base = self.settings.head_degrees, self.settings.shoulder_degrees, self.settings.offset_ratio
        if not self.settings.adaptive:
            return base
        # Robust to occasional outliers. Never make a stable calibration more sensitive.
        return tuple(min(limit*1.25, max(limit, 4*mad))
                     for limit,mad in zip(base,self.noise))

    def record_interval(self, end, seconds, deviating):
        # Only valid intervals reach here. Split at local hour boundaries.
        while seconds > 0:
            hour = (end-timedelta(microseconds=1)).replace(minute=0,second=0,microsecond=0)
            span = min(seconds,(end-hour).total_seconds())
            valid = self.hourly.setdefault(hour.isoformat(timespec='hours'),[0.,0.])
            valid[0] += span
            if deviating:
                valid[1] += span
            seconds -= span
            end = hour

    @property
    def deviations(self):
        return tuple(abs(a-b) for a,b in zip(self.smooth[:3], self.baseline[:3]))

    def confirmation_time(self, index):
        return self.settings.confirm_seconds

    @property
    def decision_deltas(self):
        """Signed deviations after conservative compensation for linked movement."""
        head, shoulder, shift = (a-b for a,b in zip(self.smooth[:3], self.baseline[:3]))
        head_limit, shoulder_limit, _ = self.thresholds
        # In image coordinates a clockwise roll can move the ear midpoint right.
        # Only remove same-direction motion, never manufacture an opposite shift.
        if head * shift > 0:
            roll = min(40., max(0., abs(head)-4.))
            linked = .32 * sin(radians(roll))
            # At pronounced roll, allow extra same-side displacement from the neck.
            linked += min(.06, max(0., abs(head)-12.) * .008)
            shift = copysign(max(0., abs(shift)-linked), shift)
        # Strong shoulder tilt can bring a small head movement with it.
        # Ramp compensation in gradually and cap it to preserve clear dual tilts.
        excess = max(0., abs(shoulder)/shoulder_limit - 1.)
        allowance = head_limit * min(.40, .40 * excess)
        head = copysign(max(0., abs(head)-allowance), head)
        return head, shoulder, shift

    @property
    def decision_values(self):
        return tuple(map(abs, self.decision_deltas))

    def update(self, now, values, *, wall_time=None):
        self.reminder_updated = False
        if self.baseline is None:
            return [], '请先完成个人校准'
        dt = 0 if self.last is None else max(0, now-self.last)
        self.last = now
        # A stalled camera must not manufacture valid time.
        if dt > 1:
            self.invalid_seconds += dt
            self.interrupt()
            self.last = now
            dt = 0
        if values is None or not all(isfinite(v) for v in values):
            self.invalid_seconds += dt
            missing = self.missing_since if self.missing_since is not None else now
            was_waiting = self.waiting
            self.interrupt()
            self.missing_since = missing
            self.last = now
            if now-missing >= 3:
                self.waiting = True
                self.auto_pauses += int(not was_waiting)
                return [], '计时已暂停 · 头肩入镜后自动恢复'
            return [], '不可评估：请保持双耳和双肩入镜'
        self.missing_since = None
        self.waiting = False
        # First recovered frame has no valid preceding interval.
        if self.smooth is None:
            self.invalid_seconds += dt
            dt = 0
            self.smooth = values
        alpha = 1 - 2.718281828 ** (-dt/.3)
        self.smooth = tuple(a+alpha*(b-a) for a,b in zip(self.smooth, values))
        self.valid_seconds += dt
        alerts = []
        signed = self.decision_deltas
        for i, (change, threshold) in enumerate(zip(signed, self.thresholds)):
            self.since_alert[i] += dt
            delta = abs(change)
            if not self.active[i]:
                # Start at the full threshold, tolerate small fluctuations on the same side.
                if change*self._previous_delta[i] < 0:
                    self.pending[i] = 0
                limit = threshold * (.8 if self.pending[i] else 1)
                self.pending[i] = self.pending[i]+dt if delta >= limit else 0
                if self.pending[i] >= self.confirmation_time(i):
                    self.active[i] = True
                    self.counts[i] += 1
                    event = {'elapsed': round(self.valid_seconds+self.invalid_seconds, 2),
                             'type': self.labels[i], 'duration': 0.}
                    self.events.append(event)
                    self.open_events[i] = event
                    if self.since_alert[i] >= self.settings.cooldown_seconds:
                        alerts.append(self.labels[i])
                        self.since_alert[i] = 0
            else:
                self.recovery[i] = self.recovery[i]+dt if delta < threshold*.7 else 0
                if self.recovery[i] >= self.settings.recovery_seconds:
                    self.active[i] = False
                    self.open_events[i] = None
                    self.pending[i] = self.recovery[i] = 0
            if self.active[i]:
                self.category_seconds[i] += dt
                self.open_events[i]['duration'] += dt
        self._previous_delta = signed
        # Only coalesce notifications while a previously reported condition persists.
        # Keep each measurement, event and cooldown independent.
        ongoing = {self.labels[i] for i in range(3) if self.active[i]}
        if self.reminder_start is not None and (
                now-self.reminder_start > MERGE_SECONDS or
                not ongoing.intersection(self.reminders[-1]['types'])):
            self.reminder_start = None
        if alerts:
            self.reminder_updated = True
            if self.reminder_start is None:
                self.reminder_start = now
                self.reminders.append({'elapsed': self.events[-1]['elapsed'], 'types': alerts.copy()})
                self.followups.append({'elapsed':self.events[-1]['elapsed'], 'result':'观察中断', 'seconds':None})
                self.observing.append((now,self.followups[-1]))
            else:
                self.reminders[-1]['types'].extend(alerts)
                alerts = []
        if self.observing:
            inside = all(abs(d) < .7*t for d,t in zip(signed,self.thresholds))
            if not inside:
                self.reference_since = None
            elif self.reference_since is None:
                self.reference_since = now
            remaining = []
            for start, row in self.observing:
                age = now-start
                if age <= FOLLOW_SECONDS and self.reference_since is not None and now-self.reference_since >= self.settings.recovery_seconds:
                    row.update(result='已恢复',seconds=round(age,2))
                elif age >= FOLLOW_SECONDS:
                    row['result']='未在窗口内恢复'
                else:
                    remaining.append((start,row))
            self.observing = remaining
        else:
            self.reference_since = None
        if any(self.active):
            self.deviation_seconds += dt
        if dt > 0:
            self.record_interval(wall_time or datetime.now(),dt,any(self.active))
        state = '、'.join(self.labels[i] for i in range(3) if self.active[i])
        if not state and any(self.pending):
            i = self.pending.index(max(self.pending))
            state = f'{self.labels[i]} · {self.pending[i]:.1f} / {self.confirmation_time(i):g} 秒'
        return alerts, state or '位于个人参考范围'

    def report(self):
        return {'algorithm': 'linked-motion-v2', 'valid_seconds': round(self.valid_seconds, 2),
                'invalid_seconds': round(self.invalid_seconds, 2),
                'deviation_seconds': round(self.deviation_seconds, 2),
                'deviation_ratio': self.deviation_seconds/self.valid_seconds if self.valid_seconds else 0,
                'category_seconds': dict(zip(self.labels, map(lambda x: round(x, 2), self.category_seconds))),
                'event_counts': dict(zip(self.labels, self.counts)),
                'events': [dict(e,duration=round(e['duration'],2)) for e in self.events],
                'reminders': self.reminders, 'merge_seconds': MERGE_SECONDS,
                'followups': [row.copy() for row in self.followups], 'follow_seconds':FOLLOW_SECONDS,
                'auto_pauses':self.auto_pauses,
                'hourly': {k:[round(v,4),round(d,4)] for k,(v,d) in self.hourly.items()},
                'effective_thresholds':self.thresholds, 'calibration_mad':self.noise,
                'baseline': self.baseline, 'settings': asdict(self.settings)}
