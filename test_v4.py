import unittest
from types import SimpleNamespace
from posture_v4 import features,Monitor,LABELS
from study_v4 import schedule
from experiment import replay


class EyeGapTests(unittest.TestCase):
    def test_projection(self):
        p=[SimpleNamespace(x=.5,y=.3,visibility=1) for _ in range(13)]
        for a,b in ((2,5),(7,8)):
            p[a].x,p[b].x=.4,.6
        p[11].x,p[12].x=.25,.75
        p[11].y=p[12].y=.7
        self.assertAlmostEqual(features(p,800,500)[3],.5)
        self.assertAlmostEqual(features(p,1600,1000)[3],.5)
        p[2].visibility=.1
        self.assertIsNone(features(p,800,500))

    def test_threshold_and_direction(self):
        for gap,expected in ((.4,1),(.41,0),(.65,0),(.5,0)):
            m=Monitor()
            m.calibrate([(0,0,0,.5)]*40)
            for i in range(30): m.update(i/10,(0,0,.3,gap))
            self.assertFalse(any(m.active))
            m.update(3,(0,0,.3,gap))
            self.assertEqual(m.counts,[0,0,expected])
            self.assertEqual(tuple(m.report()['event_counts']),LABELS)

    def test_gap_interruption(self):
        m=Monitor()
        m.calibrate([(0,0,0,.5)]*40)
        for i in range(48):
            m.update(i/10,None if i==24 else (0,0,0,.25))
        self.assertFalse(any(m.active))
        with self.assertRaises(ValueError):
            Monitor().calibrate([(0,0,0,0)]*40)

    def test_retained_actions_use_e(self):
        for pose in [(8,0,.18),(30,10,.22),(0,4.5,0),(30,-7,0)]:
            frames=[(i/10,pose) for i in range(60)]
            old=replay('E',[(i/10,(0,0,0)) for i in range(80)],frames)[0]
            m=Monitor()
            m.calibrate([(0,0,0,.5)]*80)
            for t,v in frames: m.update(t,(*v,.5))
            self.assertEqual(m.active,[key in old for key in LABELS[:2]]+[False])
        tasks=schedule(104)
        self.assertEqual(sum('低头' in t for t in tasks),2)
        self.assertFalse(any('平移' in t for t in tasks))
