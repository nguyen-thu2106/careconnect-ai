import tempfile,unittest
from pathlib import Path
from confidence_resume_m75 import restore_provider_errors
from m74_io import write_atomic
from confidence_experiments_m75 import read,feature

class ResumeTests(unittest.TestCase):
    def prepare(self,folder,status=429):
        row={'id':'QA001','split':'development','state':'canonical_draft','features':{'llm_self':feature(reason='provider_or_schema_error')}}
        write_atomic(folder/'cases/QA001.json',row)
        write_atomic(folder/'self/QA001.json',{'http':[{'http_status':status}]})
        return row
    def test_recovery_preserves_attempt_and_resets_only_failed_feature(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);before=self.prepare(folder)
            self.assertEqual(restore_provider_errors(folder,'development','self'),['QA001'])
            after=read(folder/'cases/QA001.json');self.assertEqual(after['features']['llm_self']['reason'],'not_computed')
            self.assertTrue(list((folder/'attempt_history').rglob('*.json')))
            self.assertEqual(after['state'],before['state'])
    def test_schema_failure_not_automatically_retried(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);self.prepare(folder,status=None)
            self.assertEqual(restore_provider_errors(folder,'development','self'),[])
    def test_other_split_not_modified(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);self.prepare(folder)
            self.assertEqual(restore_provider_errors(folder,'validation','self'),[])
    def test_frozen_validation_cannot_be_reset(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);self.prepare(folder);write_atomic(folder/'selection.json',{})
            with self.assertRaises(RuntimeError):restore_provider_errors(folder,'development','self')
if __name__=='__main__':unittest.main()
