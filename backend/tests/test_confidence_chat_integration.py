import unittest
from sqlalchemy import select,func
from sqlalchemy.exc import IntegrityError
from app.db.models import ConfidenceScore,ProcessedMessage
from app.rag.chat import RagChatService
import test_understanding_chat_integration as previous

class FakeConfidence(previous.FakeUnderstanding):
    engine_version='confidence_estimation_v1'
    def answer_turn(self,*args,**kwargs):
        r=super().answer_turn(*args,**kwargs)
        r['_confidence_record']=dict(status='assessed',policy_version='fixture-m41',relevance=1,coverage=1,grounding=1,reliability=1,freshness=1,overall=1,
            details={'draft_text':'PRIVATE_DRAFT_ONLY','claims':[{'text':'PRIVATE_DRAFT_ONLY'}],'weights':{'relevance':.25,'coverage':.3,'grounding':.3,'reliability':.1,'freshness':.05}})
        r['confidence']={'status':'assessed','overall':1,'threshold_selected':False}
        return r

class ConfidenceChatTests(previous.UnderstandingChatTests):
    def setUp(self):
        super().setUp();self.fake=FakeConfidence();self.service=RagChatService(self.store,self.fake,handoff_enabled=False)
    def test_duplicate_completed_message_one_private_assessment(self):
        a=self.send();b=self.send();self.assertTrue(b['duplicate']);self.assertEqual(a['run_id'],b['run_id'])
        self.assertNotIn('_confidence_record',a);self.assertNotIn('PRIVATE_DRAFT_ONLY',str(a))
        with self.store.sessions.begin() as db:
            rows=db.scalars(select(ConfidenceScore)).all();self.assertEqual(len(rows),1)
            self.assertIn('PRIVATE_DRAFT_ONLY',str(rows[0].details));self.assertEqual(rows[0].overall,1)
    def test_private_claims_not_in_polling_or_processed_response(self):
        self.send();messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
        self.assertNotIn('PRIVATE_DRAFT_ONLY',str(messages))
        with self.store.sessions.begin() as db:
            row=db.scalar(select(ProcessedMessage));self.assertNotIn('_confidence_record',row.response)
    def test_failed_upstream_run_has_unknown_null_scores(self):
        from app.rag.retrieval import RagError
        self.fake.answer_turn=lambda *a,**kw:(_ for _ in ()).throw(RagError('corrective_provider_error','Temporary',503))
        with self.assertRaises(RagError):self.send()
        with self.store.sessions.begin() as db:
            r=db.scalar(select(ConfidenceScore));self.assertEqual(r.status,'unknown');self.assertIsNone(r.overall);self.assertIsNone(r.grounding)
    def test_database_rejects_assessed_row_with_missing_components(self):
        r=self.send()
        with self.assertRaises(IntegrityError):
            with self.store.sessions.begin() as db:
                row=db.scalar(select(ConfidenceScore));row.grounding=None
    def test_database_preserves_unknown_and_not_applicable_null(self):
        self.send()
        with self.store.sessions.begin() as db:
            row=db.scalar(select(ConfidenceScore));row.status='not_applicable'
            for k in ['relevance','coverage','grounding','reliability','freshness','overall']:setattr(row,k,None)
        with self.store.sessions.begin() as db:
            row=db.scalar(select(ConfidenceScore));self.assertIsNone(row.overall);self.assertEqual(row.status,'not_applicable')

if __name__=='__main__':unittest.main()
