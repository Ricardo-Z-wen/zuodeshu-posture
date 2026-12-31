import unittest
from experiment import LABELS,metrics,replay,schedule,coverage,validate_calibration,MODES


class ComparisonTests(unittest.TestCase):
    def test_candidate_is_opt_in_and_symmetric(self):
        self.assertNotIn('E',MODES)
        cal=[(i/10,(2,-1,.02)) for i in range(80)]
        for sign in (-1,1):
            for (head,shoulder,shift),expected in [
                ((30,10,.22),{0}), ((8,0,.18),{2}), ((0,4.5,0),{1}),
                ((30,18,.2),{0,1}), ((30,-7,0),{0,1}),
                ((8,0,-.18),{0,2}), ((0,0,0),set())]:
                pose=(2+sign*head,-1+sign*shoulder,.02+sign*shift)
                detected,limits=replay('E',cal,[(i/10,pose) for i in range(60)])
                self.assertEqual(limits,(7,4,.1))
                self.assertEqual(set(detected),{LABELS[i] for i in expected})
        self.assertEqual(replay('C',cal,[])[1],(7,5,.1))

    def test_candidate_timing_and_interruption(self):
        cal=[(i/10,(0,0,0)) for i in range(80)]
        frames=[(i/10,(0,4.5,.17)) for i in range(27)]
        self.assertEqual(set(replay('E',cal,frames)[0]),{LABELS[2]})
        self.assertFalse(replay('E',cal,frames,'paired-v1')[0])
        split=frames[:20]+[(2,None)]+[(3+t,v) for t,v in frames[:20]]
        self.assertFalse(replay('E',cal,split)[0])

    def test_shift_does_not_cancel_confirmed_head(self):
        from experiment import Candidate, Settings, PROTOCOL
        m=Candidate(Settings(shoulder_degrees=4),PROTOCOL)
        m.calibrate([(0,0,0)]*40)
        for i in range(80):
            m.update(i/10,(8,0,0 if i<40 else .2))
        self.assertEqual(m.active,[True,False,True])

    def test_calibration_windows(self):
        frames=[(i/10,(0,0,0)) for i in range(80)]
        validate_calibration(frames)
        with self.assertRaisesRegex(ValueError,'数据不足'):
            validate_calibration(frames[10:])
        for end in [(5,0,0),(0,4,0),(0,0,.06)]:
            with self.assertRaisesRegex(ValueError,'前后变化'):
                validate_calibration(frames[:60]+[(t,end) for t,_ in frames[60:]])

    def test_only_shift_changes_in_v2(self):
        cal=[(i/10,(0,0,0)) for i in range(80)]
        for mode in ('B2','C','D'):
            for i,pose in enumerate([(15,0,0),(0,12,0),(0,0,.2)]):
                frames=[(n/10,pose) for n in range(27)]
                self.assertFalse(replay(mode,cal,frames,'paired-v1')[0])
                self.assertEqual(set(replay(mode,cal,frames)[0]),{LABELS[2]} if i==2 else set())

    def test_same_input_isolates_calibration_and_time(self):
        calibration=[(i/10,(9,0,0)) for i in range(80)]
        frames=[(i/10,(9,0,0)) for i in range(80)]
        self.assertIn(LABELS[0],replay('A',calibration,frames)[0])
        self.assertFalse(replay('B',calibration,frames)[0])
        frames[20]=(2,(24,0,0))
        self.assertIn(LABELS[0],replay('B',calibration,frames)[0])
        self.assertFalse(replay('B2',calibration,frames)[0])

    def test_linked_shift_and_adaptive(self):
        cal=[(i/10,((-1)**i*2,0,0)) for i in range(80)]
        frames=[(i/10,(19,0,.21)) for i in range(80)]
        self.assertEqual(len(replay('B2',cal,frames)[0]),2)
        self.assertEqual(set(replay('C',cal,frames)[0]),{LABELS[0]})
        self.assertEqual(replay('D',cal,frames)[1][0],8)

    def test_multilabel_and_missing(self):
        def row(truth,pred):
            return dict(truth=truth,predicted=pred,first={p:1 for p in pred},coverage=1)
        result=metrics([row(['a'],['a','b']),row([],['b']),row(['a'],[])])
        self.assertEqual(result[:4],[3,1,2,1])
        self.assertEqual(result[7:10],[1,1,1])
        self.assertEqual(coverage([(0,None),(1,(0,0,0)),(3,(0,0,0))]),0)
        self.assertEqual(len(schedule(1)),10)
