"""Native isolated-schema tests for M3.1 reservation/history/state; no Gemini calls."""
import unittest
from unittest.mock import MagicMock
from uuid import uuid4
from sqlalchemy import select
from app.db.models import ConversationState,Message,ProcessedMessage
from app.rag.chat import RagChatService
from app.rag.retrieval import RagError
from app.scm.store import ConversationError
from app.understanding.models import QueryPlan
from app.understanding.planner import QueryPlanner
import test_rag_chat_integration as baseline
from test_understanding import catalog


class FakeUnderstanding(baseline.FakeRag):
    supports_understanding=True

    def __init__(self):
        super().__init__();self.plans=0;self.turns=[];self.last_plan=None
        semantic=MagicMock();semantic.classify.return_value=(['POLICY'],{'http_attempts':1})
        self.planner=QueryPlanner(semantic)

    def answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None):
        self.turns.append(turn)
        if cached_plan: plan=QueryPlan.model_validate(cached_plan)
        else:
            self.plans+=1;plan=self.planner.plan(query,turn,catalog(),branch_id)
            if on_plan: on_plan(plan.model_dump(mode='json'))
        self.last_plan=plan
        result=self.answer(query)
        return dict(result,understanding=plan.model_dump(mode='json'),action=plan.requested_action,
                    diagnostics={'analysis_reused':cached_plan is not None})


class UnderstandingChatTests(baseline.RagChatTests):
    def setUp(self):
        super().setUp()
        self.fake=FakeUnderstanding();self.service=RagChatService(self.store,self.fake,handoff_enabled=False)

    def new(self,text): return self.send(client_id=str(uuid4()),content=text)

    def current_state(self):
        with self.store.sessions.begin() as db:
            row=db.get(ConversationState,self.session['conversation_id'])
            return (row.state or {}).get('query_understanding_v1',{}) if row else {}

    def test_multiturn_correction_persists_provenance_and_poll_sources(self):
        first=self.new('Giá khám tổng quát tại Trung Tâm?')
        second=self.new('Còn ở Ven Sông?')
        self.assertEqual(second['understanding']['slots']['service']['value'],'SVC001')
        self.assertEqual(second['understanding']['slots']['branch']['value'],'BR002')
        self.assertEqual(second['understanding']['slots']['service']['source_message_id'],first['message_id'])
        self.assertEqual(self.current_state()['slots']['branch']['value'],'BR002')
        messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
        self.assertEqual(messages[-1]['sources'][0]['id'],'S1')
        self.assertEqual(messages[-1]['in_reply_to_client_message_id'],second['client_message_id'])

    def test_cached_analysis_survives_failure_and_same_id_retry(self):
        self.fake.fail=True
        with self.assertRaises(RagError):self.send(content='Giá khám tổng quát tại Trung Tâm?')
        self.assertFalse(self.current_state())
        self.assertEqual(self.fake.plans,1)
        self.fake.fail=False
        result=self.send(content='Giá khám tổng quát tại Trung Tâm?')
        self.assertTrue(result['diagnostics']['analysis_reused'])
        self.assertEqual(self.fake.plans,1);self.assertEqual(self.count(Message),2)
        self.assertEqual(self.fake.turns[0],self.fake.turns[1])

    def test_stale_failed_turn_cannot_overwrite_newer_state(self):
        self.fake.fail=True
        with self.assertRaises(RagError):self.send(content='Giá khám tổng quát tại Trung Tâm?')
        self.fake.fail=False;self.new('Giá tư vấn dinh dưỡng tại Ven Sông?')
        with self.assertRaises(ConversationError) as error:self.send(content='Giá khám tổng quát tại Trung Tâm?')
        self.assertEqual(error.exception.code,'stale_turn')
        self.assertEqual(self.current_state()['slots']['service']['value'],'SVC007')

    def test_history_is_bounded_and_does_not_include_current_question(self):
        for _ in range(7):self.new('Giá khám tổng quát ở Trung Tâm?')
        last=self.fake.turns[-1]
        self.assertLessEqual(len(last['messages']),10)
        self.assertLessEqual(last['characters'],6000)
        self.assertTrue(last['truncated'])
        self.assertTrue(all(x['id']<last['before_sequence'] for x in last['messages']))

    def test_other_session_does_not_inherit_entities(self):
        self.new('Giá khám tổng quát tại Trung Tâm?')
        other=self.store.create('isolated-'+uuid4().hex)
        result=self.service.send(other['conversation_id'],other['session_token'],str(uuid4()),'Giá bao nhiêu?')
        self.assertEqual(result['understanding']['missing'],['service'])
        self.assertEqual(self.fake.turns[-1]['messages'],[])

    def test_legacy_completed_customer_history_bootstraps_without_ai_facts(self):
        RagChatService(self.store,baseline.FakeRag(),handoff_enabled=False).send(self.session['conversation_id'],self.session['session_token'],str(uuid4()),'Giá khám tổng quát tại Trung Tâm?')
        result=self.new('Còn ở Ven Sông?')
        # Intent can be inferred from the prior customer turn, not the fabricated AI answer.
        self.assertEqual(result['understanding']['slots']['service']['value'],'SVC001')
        self.assertEqual(result['understanding']['slots']['branch']['value'],'BR002')

    def test_failed_customer_history_not_used_for_future_turn(self):
        self.fake.fail=True
        with self.assertRaises(RagError):self.send(content='Giá khám tổng quát tại Trung Tâm?')
        self.fake.fail=False
        result=self.new('Giá bao nhiêu?')
        self.assertEqual(result['understanding']['missing'],['service'])
        self.assertFalse(self.fake.turns[-1]['messages'])


if __name__=='__main__':unittest.main()
