from datetime import date
import os,unittest
from sqlalchemy import update
from app.db.models import Document
from app.corrective.evaluation import EvidenceEvaluator
from app.corrective.validity import validate_sources
from app.corrective.planner import CorrectivePlanner
from app.multisource.sql import SQLRetriever
from app.multisource.evidence import aggregate
from app.understanding.catalog import load_catalog
from unittest.mock import MagicMock
import test_multisource_native as previous

@unittest.skipUnless(os.getenv('RUN_MULTISOURCE_TESTS')=='1','Owned dedicated native test namespace')
class NativeCorrectiveTests(unittest.TestCase):
    setUpClass=classmethod(previous.NativeTests.setUpClass.__func__)
    @classmethod
    def tearDownClass(cls):
        cls.base.dispose()
        from app.db.session import database_engine
        database_engine().dispose()
    setUp=previous.NativeTests.setUp
    tearDown=previous.NativeTests.tearDown
    def plan(self,query,branch=None):
        turn=dict(state={},messages=[],before_sequence=1,truncated=False,anchor_date='2026-12-09')
        return CorrectivePlanner().plan(query,turn,load_catalog(self.engine),branch)
    def evidence(self,p):
        rows=[]
        for sub in p.subqueries:
            sources,trace=SQLRetriever().retrieve(self.view,sub,date.fromisoformat(sub.requested_date or p.anchor_date))
            rows.append(dict(sub=sub,as_of=date.fromisoformat(sub.requested_date or p.anchor_date),sql_sources=sources,candidates=[]))
        return aggregate(self.view,rows)
    def test_CR001_exact_current_price_is_sufficient_without_Gemini(self):
        p=self.plan('Giá khám tổng quát tại Trung Tâm?');c,coverage=self.evidence(p);semantic=MagicMock()
        _,r=EvidenceEvaluator(semantic).evaluate(self.view,c,p,coverage,8)
        self.assertEqual(r['status'],'sufficient');semantic.evaluate.assert_not_called()
        self.assertEqual(c.sources[0]['record']['price'],'180000')
    def test_CR003_compound_sql_covers_both_parts(self):
        p=self.plan('Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?');c,coverage=self.evidence(p)
        _,r=EvidenceEvaluator(MagicMock()).evaluate(self.view,c,p,coverage,8)
        self.assertEqual(r['status'],'sufficient');self.assertEqual(len(r['parts']),2)
    def test_CR011_future_month_does_not_reuse_current_promotions(self):
        p=self.plan('Tôi muốn chắc chắn ưu đãi nào sẽ có trong tháng 01/2027.');c,coverage=self.evidence(p)
        self.assertFalse(c.sources);self.assertEqual(p.subqueries[0].requested_date,'2027-01-01')
    def test_explicit_day_after_promotion_expiry_does_not_use_month_start(self):
        p=self.plan('Mã ưu đãi PRO006 tại Ven Sông ngày 20/12/2026 còn hiệu lực không?');c,_=self.evidence(p)
        self.assertEqual(p.subqueries[0].requested_date,'2026-12-20');self.assertFalse(c.sources)
    def test_CR012_promotion_context_has_all_required_fields(self):
        p=self.plan('Cho tôi đầy đủ điều kiện, mức giảm và thời hạn PRO001?');c,coverage=self.evidence(p);semantic=MagicMock()
        _,r=EvidenceEvaluator(semantic).evaluate(self.view,c,p,coverage,8)
        self.assertEqual(r['status'],'sufficient');self.assertEqual(len(r['parts'][0]['requirements']),6);semantic.evaluate.assert_not_called()
    def test_tampered_sql_price_cannot_pass_using_a_valid_record_id(self):
        p=self.plan('Giá khám tổng quát tại Trung Tâm?');c,_=self.evidence(p);c.sources[0]['record']['price']='1'
        valid,rejected=validate_sources(self.view,c,p.subqueries,p.anchor_date)
        self.assertFalse(valid.sources);self.assertEqual(len(rejected),1)
    def test_fresh_corpus_read_detects_same_job_metadata_drift(self):
        with self.engine.begin() as connection:connection.execute(update(Document).where(Document.document_id=='DOC-POL-012').values(approval_status='draft'))
        from app.multisource.corpus import CorpusView
        from app.rag.retrieval import RagError
        with self.assertRaises(RagError):CorpusView.load(self.engine)
    def test_CR023_actual_Qdrant_sparse_retry_supplies_missing_policy(self):
        from app.corrective.loop import CorrectiveLoop
        from unittest.mock import patch
        p=self.plan('Quy định giờ làm việc của bộ phận hỗ trợ hành chính?')
        calls=[];lexical=self.lexical
        class Retriever:
            dense=type('Dense',(),{'engine':self.engine})()
            def retrieve(inner,view,sub,effective):
                calls.append(sub.query)
                hits=[] if len(calls)==1 else lexical.retrieve(view,sub.query,effective,sub.branch_id,20)[0]
                from app.multisource.fusion import reciprocal_rank_fusion
                return dict(sub=sub,as_of=effective,sql_sources=[],candidates=reciprocal_rank_fusion({'bm25':hits}),
                    trace=dict(timings={},degraded=[],executed_channels=['BM25']))
        class Evaluator:
            def evaluate(inner,view,context,plan,coverage,timeout):
                found=any(s['document_id'] in {'DOC-POL-012','DOC-FAQ-158'} for s in context.sources)
                return context,dict(status='sufficient' if found else 'insufficient',missing=[] if found else [dict(part=1,requirement='answer_to_question')],
                    irrelevant_parts=[],conflicts=[],semantic={'http_attempts':0})
        worker=MagicMock();worker.rank.side_effect=lambda q,c,*a,**kw:(c,dict(executed=False,reason='test_sparse_only'))
        result=CorrectiveLoop(Retriever(),worker,Evaluator()).run(p)
        self.assertEqual(result['trace']['stop_reason'],'sufficient');self.assertEqual(len(calls),2)
        self.assertIn('Thông tin cần tìm bổ sung',calls[1]);self.assertIsNone(result['knowledge_gap_type'])

if __name__=='__main__':unittest.main()
