import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from recover_m74_reviews import recover
from m74_runtime import read
from m74_io import write_atomic

class RecoveryTests(unittest.TestCase):
    def setup_folder(self,folder,value):
        write_atomic(folder/'protocol.json',{'pilot':['QA001']})
        write_atomic(folder/'reviews/QA001.json',value)
    def call(self,folder):
        with patch('recover_m74_reviews.ROOT',folder.parent.parent):return recover(folder,'pilot')
    def test_preserves_failed_transport_without_replacing_grades(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)/'reports/run';value={'status':'review_error','http':[{'http_status':503}]};self.setup_folder(folder,value)
            self.assertEqual(self.call(folder),['QA001']);self.assertFalse((folder/'reviews/QA001.json').exists())
            self.assertEqual(read(next((folder/'review_transport_history').glob('*/*/review.json'))),value)
    def test_raw_judge_failure_not_retried(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)/'reports/run';self.setup_folder(folder,{'status':'review_error','raw_review':{'reviews':[]},'http':[{'http_status':503}]})
            self.assertEqual(self.call(folder),[])
    def test_invalid_schema_recovery_requires_explicit_mode_and_preserves_raw(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)/'reports/run';value={'status':'review_error','raw_review':{'reviews':[]},'http':[{'status':'ok'}]};self.setup_folder(folder,value)
            with patch('recover_m74_reviews.ROOT',folder.parent.parent):self.assertEqual(recover(folder,'pilot',True),['QA001'])
            self.assertEqual(read(next((folder/'review_transport_history').glob('*/*/review.json'))),value)
    def test_successful_review_not_retried(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)/'reports/run';self.setup_folder(folder,{'status':'reviewed','http':[]})
            self.assertEqual(self.call(folder),[])
    def test_selection_blocks_prior_split_mutation(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)/'reports/run';self.setup_folder(folder,{'status':'review_error'});write_atomic(folder/'validation_selection.json',{})
            with self.assertRaises(RuntimeError):self.call(folder)
if __name__=='__main__':unittest.main()
