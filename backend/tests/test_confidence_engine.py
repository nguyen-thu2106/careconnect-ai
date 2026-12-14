from copy import deepcopy
import hashlib,unittest
from unittest.mock import MagicMock,patch
from app.confidence.engine import ConfidenceEngine,TURN
from app.confidence.assessment import ConfidenceAssessor
from test_corrective import fixture,review
from test_understanding import turn

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.view,self.context,self.plan=fixture();self.plan.original_query='policy'
        self.draft=dict(answer=self.context.sources[0]['content']+' [S1]',source_ids=['S1'],sources=self.context.sources,action='ANSWER',
            corpus_job_id='job',as_of='2026-12-09',branch_id=None,retrieval=[],knowledge_gap_type=None,latency_ms=1,
            understanding=self.plan.model_dump(mode='json'),diagnostics={'corrective':{'stop_reason':'sufficient'},'timings':{}})
        self.retrieved=dict(view=self.view,context=self.context,review=dict(review().model_dump(),status='sufficient',conflicts=[]))
        self.engine=ConfidenceEngine(retriever=MagicMock(),reranker=MagicMock(),assessor=ConfidenceAssessor(MagicMock()))
        def parent(*args,**kwargs):TURN.get()['retrieved']=self.retrieved;return deepcopy(self.draft)
        self.patchers=[patch('app.corrective.engine.CorrectiveEngine.answer_turn',side_effect=parent),
            patch('app.confidence.engine.CorpusView.load',return_value=self.view),patch('app.confidence.engine.assert_current')]
        for p in self.patchers:p.start();self.addCleanup(p.stop)
    def ask(self):return self.engine.answer_turn('policy',None,None,turn())
    def test_scored_verified_draft_not_threshold_decision(self):
        r=self.ask();self.assertEqual(r['action'],'ANSWER');self.assertEqual(r['confidence']['overall'],1)
        self.assertFalse(r['confidence']['threshold_selected']);self.assertIn('_confidence_record',r)
    def test_holiday_draft_is_not_published_even_with_score_point85(self):
        content='Thời gian kiểm tra dự kiến là3 ngày làm việc. Không mô phỏng lịch nghỉ lễ.'
        self.view.points['a']['content']=content;self.context.sources[0]['content']=content
        self.draft['answer']='Thời gian kiểm tra dự kiến là3 ngày làm việc; không tính ngày lễ [S1].'
        r=self.ask();self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertNotIn('không tính ngày lễ',r['answer'])
        self.assertFalse(r['sources']);self.assertIsNone(r['knowledge_gap_type'])
        self.assertEqual(r['confidence']['overall'],.85);self.assertNotIn('claims',r['confidence'])
        self.assertIn('không tính ngày lễ',str(r['_confidence_record']['details']['claims']))
    def test_unknown_grounding_blocks_and_never_creates_KB_gap(self):
        self.draft['answer']='Nhóm hỗ trợ từ09:00 tới17:00 [S1]'
        self.engine.assessor.client.verify.side_effect=ValueError('grounding_timeout')
        r=self.ask();self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertIsNone(r['confidence']['overall']);self.assertIsNone(r['knowledge_gap_type'])
    def test_corpus_change_after_grounding_rejects_publication(self):
        from app.rag.retrieval import RagError
        with patch('app.confidence.engine.CorpusView.load',side_effect=RagError('knowledge_changed','Changed')):
            with self.assertRaises(RagError):self.ask()
    def test_contextvar_cleared_after_success_and_error(self):
        self.ask();self.assertIsNone(TURN.get())
        with patch('app.corrective.engine.CorrectiveEngine.answer_turn',side_effect=RuntimeError('test')):
            with self.assertRaises(RuntimeError):self.ask()
        self.assertIsNone(TURN.get())
    def test_direct_action_has_not_applicable_and_no_claim_check(self):
        def parent(*args,**kwargs):
            result=deepcopy(self.draft);result.update(action='ASK_FOLLOW_UP',answer='Bạn muốn dịch vụ nào?',source_ids=[],sources=[])
            result['diagnostics']['corrective']['stop_reason']='direct_action';return result
        with patch('app.corrective.engine.CorrectiveEngine.answer_turn',side_effect=parent):r=self.ask()
        self.assertEqual(r['confidence']['status'],'not_applicable');self.assertIsNone(r['confidence']['overall'])
    def test_concurrent_turns_capture_only_their_own_evidence(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        barrier=threading.Barrier(2)
        def parent(query,*args,**kwargs):
            view,context,plan=fixture();content='Hỗ trợ '+query+' hoạt động từ09:00 đến17:00.'
            view.points['a']['content']=content;context.sources[0]['content']=content
            TURN.get()['retrieved']=dict(view=view,context=context,review=self.retrieved['review'])
            result=deepcopy(self.draft);result.update(answer=content+' [S1]',sources=context.sources)
            result['understanding']=plan.model_dump(mode='json');barrier.wait(timeout=5);return result
        with patch('app.corrective.engine.CorrectiveEngine.answer_turn',side_effect=parent),patch('app.confidence.engine.CorpusView.load',side_effect=lambda engine:TURN.get()['retrieved']['view']):
            with ThreadPoolExecutor(2) as pool:
                futures=[pool.submit(self.engine.answer_turn,q,None,None,turn()) for q in ['ALPHA','BETA']]
                results=[f.result() for f in futures]
        self.assertIn('ALPHA',results[0]['_confidence_record']['details']['claims'][0]['text'])
        self.assertNotIn('BETA',str(results[0]['_confidence_record']['details']['claims']))
        self.assertIn('BETA',results[1]['_confidence_record']['details']['claims'][0]['text'])

if __name__=='__main__':unittest.main()
