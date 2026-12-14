from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import threading
from unittest.mock import patch
from uuid import UUID,uuid4
from sqlalchemy import select
from fastapi.testclient import TestClient
import test_rag_chat_integration as fixture
from app.db.models import (Employee,Conversation,KnowledgeGap,KnowledgeCandidate,KnowledgePublication,KnowledgeAudit,
                           KnowledgeIngestionState,VerifiedResolution,Message)
from app.knowledge.service import KnowledgeService,clean,record_event
from app.employees.auth import hash_password
from app.scm.store import ConversationError
from app.main import app

class KnowledgeTests(fixture.RagChatTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass();cls.password='KnowledgeFixture-'+uuid4().hex;cls.encoded=hash_password(cls.password)

    def setUp(self):
        super().setUp();self.staff=uuid4();self.admin=uuid4();self.other=uuid4()
        self.kb=KnowledgeService(self.store)
        with self.store.sessions.begin() as db:
            for key,role in [(self.staff,'employee'),(self.admin,'admin'),(self.other,'employee')]:
                db.add(Employee(employee_id=key,email=str(key)+'@example.invalid',full_name='Nhân viên fixture',password_hash=self.encoded,active=True,role=role))
            state=db.get(KnowledgeIngestionState,fixture.OWNER)
            state.snapshot=dict(bundle=dict(documents=[dict(postgres_row=dict(document_id='DOC-POL-001',approval_status='approved',branch_id=None,effective_from='2026-01-01',effective_to=None))],structured_records=[]))

    def gap(self):
        with self.store.sessions.begin() as db:
            conv=db.get(Conversation,UUID(self.session['conversation_id']));conv.employee_id=self.staff;conv.status='RESOLVED';conv.last_message_seq=1
            db.add(Message(conversation_id=conv.conversation_id,sequence=1,sender_type='CUSTOMER',content='Quy trình xác nhận lịch hẹn được thực hiện thế nào?',client_message_id=uuid4()))
        g=self.kb.manual_gap(str(self.staff),self.session['conversation_id'],1)
        self.key=g['gap_id'];return g

    def candidate(self):
        self.gap();self.kb.classify(self.key,str(self.admin),1,'MISSING_KNOWLEDGE','Đã đối chiếu nguồn hiện tại.','investigating')
        self.kb.resolution(self.key,str(self.staff),0,'Nhân viên đối chiếu yêu cầu và phản hồi kết quả xác nhận.','Đã kiểm tra quy trình hành chính DOC-POL-001.',True)
        c=self.kb.create_candidate(self.key,str(self.staff),1)
        metadata=dict(title='Quy trình xác nhận lịch hẹn trong dữ liệu giả lập',category='faq',branch_id=None,effective_from='2026-12-11',effective_to=None,references=['DOC-POL-001'])
        c=self.kb.edit_candidate(c['candidate_id'],str(self.staff),1,'Nhân viên tiếp nhận thông tin và đối chiếu yêu cầu trước khi phản hồi kết quả xác nhận.',metadata)
        return c

    def approved(self):
        c=self.candidate();return self.kb.review(c['candidate_id'],str(self.admin),c['revision'],'approved','Đã kiểm tra nguồn và thông tin riêng.',True)

    def test_manual_gap_same_message_is_idempotent_and_unclassified(self):
        first=self.gap();second=self.kb.manual_gap(str(self.staff),self.session['conversation_id'],1)
        self.assertEqual(first['gap_id'],second['gap_id']);self.assertTrue(second['duplicate'])
        self.assertIsNone(self.kb.detail(self.key,str(self.staff))['gap_type'])
        with self.assertRaises(ConversationError):self.kb.detail(self.key,str(self.other))

    def test_customer_or_nonadmin_cannot_classify_review_publish(self):
        c=self.candidate()
        for call in [lambda:self.kb.classify(self.key,str(self.staff),2,'MISSING_KNOWLEDGE','Not admin','open'),
                     lambda:self.kb.review(c['candidate_id'],str(self.staff),c['revision'],'approved','Not admin',True),
                     lambda:self.kb.publish(c['candidate_id'],str(self.staff),c['revision'])]:
            with self.assertRaises(ConversationError) as error:call()
            self.assertEqual(error.exception.status,403)

    def test_verified_resolution_required_and_closed_is_not_verified(self):
        self.gap();self.kb.classify(self.key,str(self.admin),1,'MISSING_KNOWLEDGE','Confirmed classification.','investigating')
        with self.assertRaises(ConversationError):self.kb.create_candidate(self.key,str(self.staff),1)
        self.kb.resolution(self.key,str(self.staff),0,'Đã ghi nhận phản hồi của khách.','Chưa có xác minh từ nguồn nghiệp vụ.',False)
        with self.assertRaises(ConversationError):self.kb.create_candidate(self.key,str(self.staff),1)

    def test_retrieval_context_and_out_of_scope_are_not_candidates(self):
        self.gap()
        for revision,kind in enumerate(['RETRIEVAL_FAILURE','INSUFFICIENT_CONTEXT','OUT_OF_SCOPE'],1):
            self.kb.classify(self.key,str(self.admin),revision,kind,'Cần xử lý theo đúng loại vấn đề.','investigating')
            with self.assertRaises(ConversationError):self.kb.create_candidate(self.key,str(self.staff),1)

    def test_edit_invalidates_approval_and_preserves_audit_snapshot(self):
        c=self.approved();metadata={k:v for k,v in c['details'].items() if k in {'title','category','branch_id','effective_from','effective_to','references'}}
        edited=self.kb.edit_candidate(c['candidate_id'],str(self.staff),c['revision'],c['proposed_content']+' Nội dung bổ sung.',metadata)
        self.assertEqual(edited['approval_status'],'draft');self.assertEqual(edited['revision'],c['revision']+1)
        with self.assertRaises(ConversationError):self.kb.publish(c['candidate_id'],str(self.admin),edited['revision'])
        detail=self.kb.detail(self.key,str(self.admin));self.assertTrue(any(a['details'].get('before',{}).get('proposed_content')==c['proposed_content'] for a in detail['audit']))

    def test_pii_and_unreviewed_content_cannot_be_approved(self):
        c=self.candidate()
        with self.assertRaises(ConversationError):self.kb.review(c['candidate_id'],str(self.admin),c['revision'],'approved','Reviewed but no attestation.',False)
        with self.store.sessions.begin() as db:db.get(KnowledgeCandidate,UUID(c['candidate_id'])).proposed_content='Liên hệ khách qua test@example.com hoặc 0912345678.'
        with self.assertRaises(ConversationError) as e:self.kb.review(c['candidate_id'],str(self.admin),c['revision'],'approved','Reviewed private details.',True)
        self.assertEqual(e.exception.code,'personal_information')
        self.assertNotIn('0912345678',clean('Tên khách: Nguyễn Văn A; email test@example.com; số 0912345678'))

    def test_unknown_source_and_structured_price_claim_are_blocked(self):
        c=self.candidate()
        with self.store.sessions.begin() as db:
            row=db.get(KnowledgeCandidate,UUID(c['candidate_id']));row.details={**row.details,'references':['DOC-NOT-REAL']}
        with self.assertRaises(ConversationError):self.kb.review(c['candidate_id'],str(self.admin),c['revision'],'approved','Checked references.',True)
        with self.store.sessions.begin() as db:
            row=db.get(KnowledgeCandidate,UUID(c['candidate_id']));row.details={**row.details,'references':['DOC-POL-001']};row.proposed_content='Giá dịch vụ được thay đổi thành 999.000 đồng.'
        with self.assertRaises(ConversationError) as e:self.kb.review(c['candidate_id'],str(self.admin),c['revision'],'approved','Checked price claim.',True)
        self.assertEqual(e.exception.code,'structured_fact_review')

    def test_publish_double_click_snapshots_one_job_and_later_edits_do_not_mutate_it(self):
        c=self.approved();first=self.kb.publish(c['candidate_id'],str(self.admin),c['revision']);second=self.kb.publish(c['candidate_id'],str(self.admin),c['revision'])
        self.assertEqual(first['publication_id'],second['publication_id']);self.assertTrue(second['duplicate'])
        with self.store.sessions.begin() as db:
            row=db.get(KnowledgeCandidate,UUID(c['candidate_id']));row.proposed_content='A later edit'
        with self.store.sessions.begin() as db:
            job=db.get(KnowledgePublication,UUID(first['publication_id']));self.assertEqual(job.payload['content'],c['proposed_content'])

    def test_parallel_review_and_revision_conflicts(self):
        c=self.candidate();barrier=threading.Barrier(2)
        with self.store.sessions.begin() as db:db.get(Employee,self.other).role='admin'
        def review(person):
            barrier.wait()
            try:self.kb.review(c['candidate_id'],str(person),c['revision'],'approved','Concurrent verification.',True);return True
            except ConversationError:return False
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(review,[self.admin,self.other]))
        self.assertEqual(results.count(True),1)
        with self.assertRaises(ConversationError):self.kb.classify(self.key,str(self.admin),1,'OUT_OF_SCOPE','Stale classification.','closed')

    def test_changed_verification_blocks_publish_until_candidate_is_revised(self):
        c=self.approved()
        self.kb.resolution(self.key,str(self.staff),1,'Kết quả xác minh thay đổi và cần đối chiếu lại.','Nguồn nghiệp vụ đã cập nhật cách xử lý.',True)
        with self.assertRaises(ConversationError):self.kb.publish(c['candidate_id'],str(self.admin),c['revision'])

    def test_verification_revoked_after_enqueue_fails_before_any_index_write(self):
        from app.knowledge.publisher import Publisher
        from types import SimpleNamespace
        import tempfile
        c=self.approved();job=self.kb.publish(c['candidate_id'],str(self.admin),c['revision'])
        self.kb.resolution(self.key,str(self.staff),1,'Kết quả đang được kiểm tra lại.','Cần xác nhận lại với người phụ trách.',False)
        with tempfile.TemporaryDirectory() as root:
            publisher=Publisher(SimpleNamespace(sessions=self.store.sessions),root=root)
            with patch.object(publisher,'prepare',side_effect=AssertionError('Must not write indexes')):
                with self.assertRaises(ValueError):publisher.process(UUID(job['publication_id']))
        with self.store.sessions.begin() as db:
            stored=db.get(KnowledgePublication,UUID(job['publication_id']))
            self.assertEqual(stored.status,'failed');self.assertFalse(stored.gate_active);self.assertEqual(stored.progress['error'],'verification_changed')

    def test_gate_blocks_corpus_and_final_AI_reply(self):
        from app.knowledge.ready import assert_ready
        c=self.approved();job=self.kb.publish(c['candidate_id'],str(self.admin),c['revision'])
        with self.store.sessions.begin() as db:db.get(KnowledgePublication,UUID(job['publication_id'])).gate_active=True
        with self.engine.connect() as db:
            with self.assertRaises(fixture.RagError):assert_ready(db)

    def test_http_cookie_csrf_and_customer_denial(self):
        self.gap()
        with patch('app.scm.api.store',self.store),TestClient(app) as client:
            self.assertEqual(client.get('/api/v1/knowledge/gaps').status_code,401)
            self.assertEqual(client.get('/api/v1/knowledge/gaps',headers={'Authorization':'Bearer '+self.session['session_token']}).status_code,400)
            result=client.post('/api/v1/employees/login',headers={'X-Requested-With':'CareConnect'},json=dict(email=str(self.admin)+'@example.invalid',password=self.password))
            self.assertEqual(result.json()['role'],'admin')
            body=dict(revision=1,gap_type='MISSING_KNOWLEDGE',reason='Verified current sources.',status='investigating')
            self.assertEqual(client.post(f'/api/v1/knowledge/gaps/{self.key}/classify',json=body).status_code,403)
            self.assertEqual(client.post(f'/api/v1/knowledge/gaps/{self.key}/classify',json=body,headers={'X-CSRF-Token':result.json()['csrf_token']}).status_code,200)
