import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from m7_quota_supervise import drive_with_recovery

class SupervisorTests(unittest.TestCase):
    def run_case(self,statuses,events,code=2):
        l=Mock();l.status.side_effect=[{'status':s} for s in statuses];l.events.return_value=events
        with tempfile.TemporaryDirectory() as folder:return drive_with_recovery(Path(folder),l,Mock(return_value=code),max_recoveries=0)
    def test_unknown_quota_never_executes_worker(self):
        l=Mock();l.status.return_value={'status':'waiting_for_today_usage'};execute=Mock()
        with tempfile.TemporaryDirectory() as folder:r=drive_with_recovery(Path(folder),l,execute)
        self.assertEqual(r['reason'],'waiting_for_today_usage');execute.assert_not_called()
    def test_daily_quota_never_auto_resumes(self):
        r=self.run_case(['provider_blocked'],[{'unit':'case','http_status':429}]);self.assertEqual(r['reason'],'non_temporary_provider_block')
    def test_third_failure_same_operation_stops(self):
        r=self.run_case(['provider_blocked'],[{'unit':'case','http_status':503}]*3);self.assertEqual(r['reason'],'bounded_provider_recovery_limit')
    def test_success_returns_without_extra_requests(self):
        l=Mock();l.status.return_value={'status':'ready'};execute=Mock(return_value=0)
        with tempfile.TemporaryDirectory() as folder:r=drive_with_recovery(Path(folder),l,execute)
        self.assertEqual(r['status'],'completed_compact_drive');execute.assert_called_once()
    def test_schema_or_selection_error_not_retried(self):
        l=Mock();l.status.return_value={'status':'ready'};execute=Mock(return_value=1)
        with tempfile.TemporaryDirectory() as folder:r=drive_with_recovery(Path(folder),l,execute)
        self.assertEqual(r['reason'],'worker_exit_1');execute.assert_called_once()
    def test_waits_cooldown_before_recovery(self):
        l=Mock();l.key='test';l.status.side_effect=[{'status':'provider_blocked'},{'status':'ready'}];l.events.return_value=[{'unit':'case','http_status':503}]
        db=Mock();db.execute.return_value.fetchone.return_value=(100,);l.db.return_value.__enter__=Mock(return_value=db);l.db.return_value.__exit__=Mock(return_value=False)
        tick=[0];sleeps=[]
        def sleep(n):sleeps.append(n);tick[0]+=n
        with tempfile.TemporaryDirectory() as folder:r=drive_with_recovery(Path(folder),l,Mock(return_value=0),sleeper=sleep,now=lambda:tick[0])
        self.assertEqual(sleeps,[45,45,10]);self.assertEqual(r['recoveries'],1)

if __name__=='__main__':unittest.main()
