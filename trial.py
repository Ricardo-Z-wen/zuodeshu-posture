"""Guided camera trials. Keep only aggregate measurements, never images."""
from posture_v4 import LABELS


class Trial:
    def __init__(self, confirm):
        hold = confirm + 5
        self.steps = [
            ('保持自然坐姿，看向屏幕', hold, None),
            ('短暂转头一次，随即回正', 6, None),
            ('头轻轻向一侧倾斜，保持舒适', hold, 0),
            ('回到参考姿态', 5, None),
            ('轻轻抬起一侧肩膀', hold, 1),
            ('回到参考姿态', 5, None),
            ('放松双肩，轻轻低头，让眼睛靠近肩线', hold, 2),
            ('回到参考姿态', 5, None),
            ('请完全离开画面，听到提示后返回', 6, -1),
        ]
        self.index = 0
        self.rows = []
        self.begin(0, 0, 0)

    def begin(self, elapsed, valid, events):
        self.start, self.valid, self.first = elapsed, valid, events
        self.peaks = [0.,0.,0.]
        self.adjusted = [0.,0.,0.]
        self.longest = [0.,0.,0.]

    def tick(self, monitor):
        elapsed = monitor.valid_seconds + monitor.invalid_seconds
        title, duration, target = self.steps[self.index]
        span = elapsed - self.start
        if monitor.smooth is not None:
            adjusted = monitor.decision_values
            for i, value in enumerate(monitor.deviations):
                self.peaks[i] = max(self.peaks[i],value)
                self.adjusted[i] = max(self.adjusted[i],adjusted[i])
                if not monitor.active[i]:
                    self.longest[i] = max(self.longest[i],monitor.pending[i])
        if span >= duration:
            seen = [e['type'] for e in monitor.events[self.first:]]
            coverage = (monitor.valid_seconds-self.valid)/span
            if target == -1:
                result = '多数时间不可评估' if coverage < .5 else '请检查取景'
            elif coverage < .7:
                result = '有效时间不足'
            elif target is None:
                result = '出现额外事件' if seen else '未新增事件'
            else:
                result = '检测到目标' if LABELS[target] in seen else '未检测到目标'
                if LABELS[target] not in seen:
                    if self.peaks[target] < monitor.thresholds[target]:
                        result = '偏离未达阈值'
                    elif self.adjusted[target] < monitor.thresholds[target]:
                        result = '扣除伴随动作后未达阈值'
                    else:
                        result = f'持续不足，最长 {self.longest[target]:.1f} 秒'
            detail = f'头 {self.peaks[0]:.1f}° / 肩 {self.peaks[1]:.1f}° / 眼肩缩短 {self.peaks[2]:.0%}' if coverage else '—'
            if coverage:
                detail += f'（校正后头 {self.adjusted[0]:.1f}° / 眼肩缩短 {self.adjusted[2]:.0%}）'
            self.rows.append(dict(action=title, seconds=round(span, 2), coverage=coverage,
                                  detected='、'.join(seen) or '—', result=result, peak=detail))
            self.index += 1
            if self.index == len(self.steps):
                return None
            self.begin(elapsed, monitor.valid_seconds, len(monitor.events))
            # An unconfirmed movement belongs only to the prompt that elicited it.
            # Keep confirmed events and recovery timers intact.
            monitor.pending = [0.] * 3
            title, duration, target = self.steps[self.index]
            span = 0
        prompt = f'步骤 {self.index+1}/{len(self.steps)}   ·   {title}   ·   剩余 {duration-span:.0f} 秒'
        if target is not None and target >= 0 and monitor.smooth is not None:
            value = monitor.decision_values[target]
            threshold = monitor.thresholds[target]
            measurement = (f'{value:.1%} / {threshold:.0%} 缩短' if target == 2
                           else f'{value:.1f}° / {threshold:g}°')
            if any(e['type'] == LABELS[target] for e in monitor.events[self.first:]):
                feedback = '已确认，可以放松'
            elif monitor.pending[target] > 0:
                feedback = f'已保持 {monitor.pending[target]:.1f} / {monitor.settings.confirm_seconds:g} 秒'
            elif target == 2 and monitor.deviations[0] >= monitor.thresholds[0]:
                feedback = '头部有侧倾，试着保持双眼水平'
            else:
                feedback = '尚未达到阈值，请保持舒适'
            prompt += f'\n{LABELS[target]}判定值　{measurement}　·　{feedback}'
        return prompt
