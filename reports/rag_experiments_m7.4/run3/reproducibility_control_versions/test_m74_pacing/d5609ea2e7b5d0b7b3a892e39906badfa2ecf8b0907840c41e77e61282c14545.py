import collections,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from m74_paced import recent_transport,pacing_delay,next_case_reservation
from m74_io import write_atomic

class PacingTests(unittest.TestCase):
    def test_request_reservation_prevents_case_burst(self):
        self.assertEqual(pacing_delay(collections.deque([(100,100)]*5),110,7),0)
        self.assertEqual(pacing_delay(collections.deque([(100,100)]*6),110,7),55)
    def test_prior_phase_requests_count(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);write_atomic(folder/'review_http/QA001/request-1.json',{'usage':{'promptTokenCount':900}})
            self.assertEqual(len(recent_transport(folder,time.time())),1)
    def test_expired_requests_release_capacity(self):
        self.assertEqual(pacing_delay(collections.deque([(100,100)]*12),166,7),0)
    def test_prompt_budget_waits_between_operations(self):
        self.assertEqual(pacing_delay(collections.deque([(100,30000)]),110,1),55)
    def test_completed_attempts_skipped_when_reserving_next_variant(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);schedule=[('QA001','V1'),('QA001','V3'),('QA001','V5')]
            self.assertEqual(next_case_reservation(schedule,folder),1)
            write_atomic(folder/'cases/QA001/V1.json',{'status':'error'})
            self.assertEqual(next_case_reservation(schedule,folder),2)
            write_atomic(folder/'cases/QA001/V3.json',{'status':'completed'})
            self.assertEqual(next_case_reservation(schedule,folder),7)
if __name__=='__main__':unittest.main()
