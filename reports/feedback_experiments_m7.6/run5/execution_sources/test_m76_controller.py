import tempfile,unittest
from pathlib import Path
from complete_feedback_m76 import drive

class ControllerTests(unittest.TestCase):
    def test_provider_block_does_not_start_validation_or_test(self):
        with tempfile.TemporaryDirectory() as name:
            calls=[]
            def execute(action,*parts):calls.append((action,*parts));return 2 if action=='live' else 0
            self.assertEqual(drive(Path(name),execute),2)
            self.assertEqual([c for c in calls if c[0]=='live'],[('live','--split','development')])
    def test_validation_freeze_precedes_test(self):
        with tempfile.TemporaryDirectory() as name:
            calls=[]
            def execute(action,*parts):calls.append((action,*parts));return 0
            self.assertEqual(drive(Path(name),execute),0)
            self.assertLess(calls.index(('freeze-validation',)),calls.index(('live','--split','test')))
    def test_invalid_freeze_prevents_test(self):
        with tempfile.TemporaryDirectory() as name:
            calls=[]
            def execute(action,*parts):calls.append((action,*parts));return 1 if action=='freeze-validation' else 0
            self.assertEqual(drive(Path(name),execute),1)
            self.assertNotIn(('live','--split','test'),calls)
if __name__=='__main__':unittest.main()
