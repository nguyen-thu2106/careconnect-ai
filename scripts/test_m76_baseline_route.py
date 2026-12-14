import unittest
from unittest.mock import patch
from feedback_experiments_m76 import DATA,PREVIOUS,read
from m76_runtime import replay,OracleClassifier
from app.feedback.schema import span
from app.rag.retrieval import RagError

class BaselineRouteTests(unittest.TestCase):
    def record(self,query,turn):
        policy=OracleClassifier.policy
        return {'status':'classified','classification':{'is_feedback':False,'categories':[],'evidence':[],'questions':[span(query,query)],'needs_clarification':False},
            'metadata':{'http_attempts':0,'method':'controlled_route_misclassification'},'policy_version':policy['version'],'policy_sha256':policy['sha256']}
    def test_immediate_baseline_still_hands_off_if_classifier_misroutes_as_qa(self):
        case=read(DATA/'feedback.json')[0];p={'runtime_base':read(PREVIOUS/'protocol.json')}
        with patch('m76_runtime.OracleClassifier.classify',side_effect=self.record):
            result=replay(case,'baseline','controlled',PREVIOUS,p)
        self.assertEqual(result['status'],'terminal');self.assertTrue(result['metrics']['actual_handoff'])
        self.assertEqual(result['metrics']['observed_ai_collection_questions'],0)
        self.assertTrue(result['first_terminal']['handoff_raw_customer_messages']);self.assertFalse(result['turns'][0]['http'])
    def test_proposed_does_not_receive_fake_verified_qa_from_baseline_adapter(self):
        case=read(DATA/'feedback.json')[0];p={'runtime_base':read(PREVIOUS/'protocol.json')}
        with patch('m76_runtime.OracleClassifier.classify',side_effect=self.record):
            with self.assertRaises(RagError):replay(case,'proposed','controlled',PREVIOUS,p)
if __name__=='__main__':unittest.main()
