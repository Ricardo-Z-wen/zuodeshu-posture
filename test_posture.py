import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from posture import Monitor, Settings, features
from storage import Store, export_csv


class MonitorTests(unittest.TestCase):
    def test_adaptive_limits_are_independent_and_bounded(self):
        m=Monitor(Settings(adaptive=True))
        m.calibrate([(2*s,2*s,.01*s) for s in (-1,1)*20])
        self.assertEqual(m.thresholds,(8,6.25,.10))
        m.reset()
        self.assertEqual(m.thresholds,(8,6.25,.10))
        m.settings.adaptive=False
        self.assertEqual(m.thresholds,(7,5,.10))
        m.settings.adaptive=True
        m.calibrate([(0,0,0)]*39+[(50,30,.5)])
        self.assertEqual(m.thresholds,(7,5,.10))

    def test_local_hours_split_and_ignore_missing(self):
        from datetime import datetime
        m=self.make()
        end=datetime(2026,12,1,0,0,0,300000)
        m.update(0,(0,0,0))
        m.update(.8,(0,0,0),wall_time=end)
        m.update(1,None)
        m.interrupt()
        m.update(30,(0,0,0))
        self.assertEqual(m.report()['hourly'],{'2026-11-30T23':[.5,0],'2026-12-01T00':[.3,0]})
        m.record_interval(end,.8,True)
        self.assertEqual(m.report()['hourly']['2026-11-30T23'],[1.,.5])

    def test_weighted_heatmap_excludes_trials_demo_and_legacy(self):
        from report_view import hourly_totals, heatmap
        key='2026-12-01T09'
        r=dict(source='camera',hourly={key:[100,20]})
        totals=hourly_totals([r,dict(r,trial=[]),dict(r,source='demo'),{'source':'camera'},
                              dict(r,hourly={key:[300,0]})])
        self.assertEqual(totals[key],[400,20])
        self.assertIn('2026-11-25',heatmap(r,[]))
    def test_followup_needs_continuous_return_and_merges(self):
        m=self.make()
        self.feed(m,0,4,(15,14,0))
        self.feed(m,4,4,(0,0,0))
        self.assertEqual(len(m.followups),1)
        self.assertEqual(m.followups[0]['result'],'已恢复')
        self.assertGreater(m.followups[0]['seconds'],2)
        self.assertLess(m.followups[0]['seconds'],6)

    def test_missing_not_counted_as_recovery(self):
        m=self.make()
        self.feed(m,0,4,(20,0,0))
        before=m.valid_seconds
        self.feed(m,4,6,None)
        self.assertTrue(m.waiting)
        self.assertEqual(m.valid_seconds,before)
        self.feed(m,10,5,(0,0,0))
        self.assertFalse(m.waiting)
        self.assertEqual(m.auto_pauses,1)
        self.assertEqual(m.followups[0]['result'],'观察中断')

    def test_followup_timeout_and_history_filters(self):
        import json
        from report_view import daily_feedback
        m=self.make()
        self.feed(m,0,20,(15,0,0))
        self.feed(m,20,50,(0,0,0))
        self.assertEqual(m.followups[0]['result'],'未在窗口内恢复')
        r=dict(m.report(),source='camera')
        history=[(i,'',json.dumps(record)) for i,record in enumerate(
            [r,dict(r,trial=[]),dict(r,source='demo'),dict(r,algorithm='old'),dict(r,deviation_seconds=0)])]
        self.assertIn('此前 1 次',daily_feedback(r,history))
        self.assertIn('增加',daily_feedback(r,history))

    def test_staggered_roll_and_shift_share_one_reminder(self):
        m=self.make()
        # Shift crosses its threshold 1.4 s after the roll, as in the guided run.
        signals=[]
        for n in range(51):
            alerts,_=m.update(n/10,(10,0,.20 if n>=12 else 0))
            if alerts:
                signals.append(n)
        self.assertEqual(len(signals),1)
        self.assertEqual(m.counts,[1,0,1])
        self.assertAlmostEqual(m.events[1]['elapsed']-m.events[0]['elapsed'],1.4)
        self.assertEqual(m.reminders,[dict(elapsed=m.events[0]['elapsed'],types=['头部侧倾','头部横向偏移'])])
        self.assertGreater(m.category_seconds[2],0)

    def test_later_action_gets_a_separate_reminder(self):
        m=self.make()
        self.feed(m,0,4,(15,0,0))
        self.assertEqual(self.feed(m,4,4,(15,10,0)),['肩部倾斜'])
        self.assertEqual(len(m.reminders),2)

    def test_interruption_separates_reminders(self):
        m=Monitor(Settings(confirm_seconds=1))
        m.calibrate([(0,0,0)]*40)
        self.feed(m,0,1.3,(12,0,0))
        m.interrupt()
        self.feed(m,1.3,1.4,(0,10,0))
        self.assertEqual(len(m.reminders),2)

    def test_roll_linked_shift_both_directions(self):
        for sign in (-1,1):
            m=self.make()
            alerts=self.feed(m,0,5,(sign*18.9,4.3,sign*.22))
            self.assertEqual(alerts,['头部侧倾'])
            self.assertEqual(m.counts,[1,0,0])
            self.assertAlmostEqual(m.deviations[2],.22)
            self.assertLess(m.decision_values[2],m.settings.offset_ratio)

    def test_modest_shift_and_short_turn(self):
        for sign in (-1,1):
            m=Monitor()
            m.calibrate([(0,0,0)]*40)
            self.feed(m,0,4,(0,0,.08*sign))
            self.feed(m,4,1,(6,0,.14*sign))
            self.feed(m,5,4,(0,0,0))
            self.assertEqual(m.counts,[0,0,0])
            self.feed(m,9,5,(3*sign,0,.11*sign))
            self.assertEqual(m.counts,[0,0,1])

    def test_shrug_minor_roll_and_independent_roll(self):
        m=self.make()
        self.assertEqual(self.feed(m,0,4,(7.3,10.6,.05)),['肩部倾斜'])
        self.assertEqual(self.feed(m,4,4,(15,10.6,.05)),['头部侧倾'])

    def test_translation_alone_and_opposite_to_roll(self):
        m=self.make()
        self.assertEqual(self.feed(m,0,4,(2,0,.19)),['头部横向偏移'])
        m=self.make()
        self.feed(m,0,4,(18,0,-.21))
        self.assertEqual(m.counts,[1,0,1])

    def test_translation_after_roll(self):
        m=self.make()
        self.feed(m,0,4,(19,0,.22))
        self.assertEqual(m.counts,[1,0,0])
        self.feed(m,4,4,(0,0,.22))
        self.assertEqual(m.counts,[1,0,1])

    def test_candidate_does_not_spill_into_recovery_step(self):
        from trial import Trial
        m=Monitor()
        m.calibrate([(0,0,0)]*40)
        trial=Trial(3)
        trial.index=2
        for n in range(101):
            m.update(n/10,(18,0,.34 if 55<=n<=89 else 0))
            trial.tick(m)
        self.assertEqual(trial.index,3)
        self.assertEqual(m.counts,[1,0,0])
        self.assertTrue(m.active[0])

    def test_gentle_tilt_near_threshold(self):
        m=Monitor()
        m.calibrate([(1,1,0)]*40)
        self.feed(m,0,1,(1,1,0))
        self.feed(m,1,2,(10,7,0))
        self.feed(m,3,1,(7.3,5.5,0))
        self.feed(m,4,2,(10,7,0))
        self.assertEqual(m.counts,[1,1,0])

    def test_subthreshold_and_brief_tilt(self):
        m=Monitor()
        m.calibrate([(0,0,0)]*40)
        self.feed(m,0,5,(6,4,0))
        self.feed(m,5,1,(15,10,0))
        self.feed(m,6,5,(0,0,0))
        self.assertEqual(m.counts,[0,0,0])

    def test_calibration_rejects_movement(self):
        with self.assertRaises(ValueError):
            Monitor().calibrate([(0,0,0)]*20+[(25,0,0)]*20)

    def test_pixel_aspect_and_visibility(self):
        p=[SimpleNamespace(x=.5,y=.5,visibility=1.) for _ in range(33)]
        p[7].x=.4; p[8].x=.6; p[8].y=.6
        p[11].x=.3; p[12].x=.7
        f=features(p,640,480)
        self.assertAlmostEqual(f[0],20.556,places=2)
        p[7].visibility=.2
        self.assertIsNone(features(p,640,480))

    def make(self):
        m=Monitor(Settings(confirm_seconds=2,recovery_seconds=1,cooldown_seconds=20))
        m.calibrate([(0,0,0)]*30)
        return m

    def feed(self,m,start,duration,values):
        alerts=[]
        for n in range(int(duration*10)):
            a,_=m.update(start+n/10,values); alerts.extend(a)
        return alerts

    def test_short_movement_does_not_trigger(self):
        m=self.make(); self.feed(m,0,1,(25,0,0)); self.feed(m,1,2,(0,0,0))
        self.assertEqual(m.counts,[0,0,0])

    def test_overlap_counted_once_and_cooldown(self):
        m=self.make(); alerts=self.feed(m,0,5,(25,20,.4))
        self.assertEqual(len(alerts),3)
        self.assertEqual(len(m.reminders),1)
        self.assertEqual(m.counts,[1,1,1])
        self.assertAlmostEqual(m.category_seconds[0],m.deviation_seconds)
        self.assertLess(m.deviation_seconds,sum(m.category_seconds))
        self.feed(m,5,3,(0,0,0))
        alerts=self.feed(m,8,5,(25,20,.4))
        self.assertEqual(alerts,[])
        self.assertEqual(m.counts,[2,2,2])
        self.assertEqual(len(m.reminders),1)

    def test_missing_and_pause_do_not_create_deviation(self):
        m=self.make(); self.feed(m,0,1,(25,0,0)); self.feed(m,1,3,None)
        self.assertEqual(m.counts,[0,0,0]); self.assertGreater(m.invalid_seconds,2)
        m.interrupt(); m.update(100,(0,0,0))
        self.assertLess(m.valid_seconds,2)

    def test_camera_stall_is_invalid(self):
        m=self.make(); m.update(0,(25,0,0)); m.update(10,(25,0,0))
        self.assertEqual(m.invalid_seconds,10); self.assertEqual(m.counts,[0,0,0])

    def test_storage_export_delete(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/'test.db'); m=self.make()
            sid=store.save(m.report()); self.assertEqual(len(store.list()),1)
            out=Path(d)/'report.csv'; export_csv(out,m.report()); self.assertIn('有效监测',out.read_text(encoding='utf-8-sig'))
            store.delete(sid); self.assertEqual(store.list(),[]); store.db.close()

if __name__=='__main__': unittest.main()
