from datetime import timedelta
import hashlib
from uuid import UUID,uuid4

from sqlalchemy import func,select

from app.db.models import (Conversation,ConversationState,Message,ProcessedMessage,RagRun,RetrievalLog,
                           KnowledgeIngestionRun,KnowledgeIngestionState,KnowledgeGap,ConfidenceScore)
from app.ingestion.indexing import OWNER
from app.rag.engine import rag_engine
from app.rag.retrieval import RagError
from app.scm.postgres_store import utcnow
from app.scm.store import ConversationError


class RagChatService:
    def __init__(self,store,engine=None,*,handoff_enabled=True):
        self.store=store
        self.handoff_enabled=handoff_enabled
        self.engine=None
        if engine is not None:self._initialize_engine(engine)

    def _initialize_engine(self,engine=None):
        if engine is None:
            from app.config import environment_value
            selected=environment_value('RAG_ENGINE','feedback_decision_v1')
            if selected=='feedback_decision_v1':
                from app.feedback.case_engine import feedback_case_engine
                engine=feedback_case_engine()
            elif selected=='information_collection_v1':
                from app.feedback.collection_engine import collection_engine
                engine=collection_engine()
            elif selected=='feedback_router_v1':
                from app.feedback.engine import feedback_engine
                engine=feedback_engine()
            elif selected=='decision_engine_v1':
                from app.decision.engine import decision_engine
                engine=decision_engine()
            elif selected=='confidence_estimation_v1':
                from app.confidence.engine import confidence_engine
                engine=confidence_engine()
            elif selected=='corrective_rag_v1':
                from app.corrective.engine import corrective_engine
                engine=corrective_engine()
            elif selected=='multisource_rag_v1':
                from app.multisource.engine import multisource_engine
                engine=multisource_engine()
            elif selected=='query_understanding_v1':
                from app.understanding.engine import understanding_engine
                engine=understanding_engine()
            elif selected=='baseline_rag_v1': engine=rag_engine()
            else: raise RagError('invalid_rag_engine','Cấu hình RAG_ENGINE không hợp lệ.')
        self.engine=engine
        self.adaptive=getattr(engine,'supports_understanding',False) is True
        self.version=getattr(engine,'engine_version','query_understanding_v1') if self.adaptive else 'baseline_rag_v1'
        if self.version not in {'baseline_rag_v1','query_understanding_v1','multisource_rag_v1','corrective_rag_v1','confidence_estimation_v1','decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'}:raise RagError('invalid_rag_engine','Engine version không hợp lệ.')

    def reserve(self,conversation_id,token,client_id,content,k,branch_id):
        fingerprint=hashlib.sha256((content+'\0'+str(k)+'\0'+str(branch_id)).encode()).hexdigest()
        with self.store.sessions.begin() as db:
            conversation=self.store.authorize(db,conversation_id,token,lock=True)
            existing_message=db.scalar(select(Message).where(Message.conversation_id==conversation.conversation_id,
                Message.client_message_id==UUID(client_id)))
            if existing_message is not None and existing_message.sender_type!='CUSTOMER':
                raise ConversationError(409,'idempotency_conflict','Mã tin nhắn đã thuộc về người gửi khác.')
            previous=db.scalar(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,
                                                              ProcessedMessage.client_message_id==UUID(client_id)))
            if previous:
                if db.get(Message,previous.message_id).sender_type!='CUSTOMER':
                    raise ConversationError(409,'idempotency_conflict','Mã tin nhắn đã thuộc về người gửi khác.')
                legacy=(previous.processing_status=='completed' and 'engine' not in previous.response and
                        k is None and branch_id is None and previous.content_hash==hashlib.sha256(content.encode()).hexdigest())
                if previous.content_hash!=fingerprint and not legacy:
                    raise ConversationError(409,'idempotency_conflict','Mã tin nhắn đã được dùng cho nội dung hoặc tùy chọn khác.')
                if previous.processing_status=='completed': return dict(previous.response,duplicate=True),None
                if conversation.status=='AI_HANDLING' and previous.processing_status=='processing' and previous.response.get('lease_until','')>utcnow().isoformat():
                    raise ConversationError(409,'request_in_progress','Yêu cầu này đang được xử lý; đợi phản hồi hoặc gửi lại cùng mã tin.')
            if conversation.status=='RESOLVED':
                raise ConversationError(409,'conversation_resolved','Hội thoại đã kết thúc. Hãy tạo phiên mới.')
            generate_reply=conversation.status=='AI_HANDLING'
            pending=db.scalars(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,
                                                             ProcessedMessage.processing_status=='processing')).all()
            for item in pending:
                if previous is not None and item.message_id==previous.message_id: continue
                if generate_reply and item.response.get('lease_until','')>utcnow().isoformat():
                    raise ConversationError(409,'conversation_busy','Hãy đợi câu trả lời hiện tại trước khi gửi câu mới.')
                item.processing_status='failed'
                item.response={**item.response,'error':'processing_lease_expired'}
            now=utcnow()
            if previous is None:
                recent=db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id==conversation.conversation_id,
                    Message.sender_type=='CUSTOMER',Message.created_at>=now-timedelta(minutes=1)))
                if recent>=30: raise ConversationError(429,'rate_limited','Gửi quá nhanh; thử lại sau một phút.')
                if conversation.last_message_seq+(2 if generate_reply else 1)>self.store.max_messages:
                    raise ConversationError(409,'message_limit','Phiên đã đầy; hãy tạo phiên mới.')
                message=Message(conversation_id=conversation.conversation_id,sequence=conversation.last_message_seq+1,
                                sender_type='CUSTOMER',content=content,client_message_id=UUID(client_id),created_at=now)
                db.add(message);db.flush()
                conversation.last_message_seq+=1;conversation.updated_at=now
                previous=ProcessedMessage(message_id=message.message_id,conversation_id=conversation.conversation_id,
                    client_message_id=UUID(client_id),content_hash=fingerprint,processing_status='processing',response={})
                db.add(previous)
            if not generate_reply:
                customer=db.get(Message,previous.message_id)
                result=dict(conversation_id=conversation_id,client_message_id=client_id,message_id=customer.sequence,
                            reply_id=None,duplicate=False,state=conversation.status,delivery='stored')
                previous.processing_status='completed';previous.response=result
                return result,None
            if self.engine is None:self._initialize_engine()
            attempt=previous.response.get('attempt',0)+1
            if attempt>5: raise ConversationError(429,'retry_limit','Yêu cầu đã thử nhiều lần; kiểm tra kết nối trước khi gửi câu mới.')
            turn=None;cached_plan=None
            if self.adaptive:
                from app.understanding.history import snapshot
                customer=db.get(Message,previous.message_id)
                newer=db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id==conversation.conversation_id,
                    Message.sender_type=='CUSTOMER',Message.sequence>customer.sequence))
                if newer: raise ConversationError(409,'stale_turn','Đã có câu hỏi mới hơn; hãy gửi nội dung cần hỏi bằng mã tin mới.')
                turn=previous.response.get('turn_snapshot') or snapshot(db,conversation.conversation_id,customer.sequence)
                if self.version=='feedback_decision_v1':turn=dict(turn,conversation_id=str(conversation.conversation_id))
                cached_plan=previous.response.get('understanding_plan')
            lease=str(uuid4());run_id=uuid4()
            previous.processing_status='processing'
            previous.response=dict(engine=self.version,lease_id=lease,lease_until=(now+timedelta(seconds=240 if self.adaptive else 180)).isoformat(),
                                   run_id=str(run_id),attempt=attempt,message_id=previous.message_id)
            if self.adaptive: previous.response.update(turn_snapshot=turn,understanding_plan=cached_plan)
            db.add(RagRun(run_id=run_id,conversation_id=conversation.conversation_id,query=content))
            return None,dict(lease=lease,run_id=run_id,client_id=UUID(client_id),turn=turn,cached_plan=cached_plan)

    def save_plan(self,conversation_id,reservation,plan):
        with self.store.sessions.begin() as db:
            item=db.scalar(select(ProcessedMessage).where(ProcessedMessage.conversation_id==UUID(conversation_id),
                ProcessedMessage.client_message_id==reservation['client_id']).with_for_update())
            if (item is None or item.processing_status!='processing' or item.response.get('lease_id')!=reservation['lease'] or
                item.response.get('lease_until','')<=utcnow().isoformat()):
                raise ConversationError(409,'lease_lost','Lượt xử lý đã được thay thế.')
            item.response={**item.response,'understanding_plan':plan}

    def fail(self,conversation_id,reservation,error):
        with self.store.sessions.begin() as db:
            previous=db.scalar(select(ProcessedMessage).where(ProcessedMessage.conversation_id==UUID(conversation_id),
                ProcessedMessage.client_message_id==reservation['client_id']).with_for_update())
            if previous and previous.response.get('lease_id')==reservation['lease']:
                previous.processing_status='failed'
                previous.response={**previous.response,'error':getattr(error,'code','rag_failed')}
                run=db.get(RagRun,reservation['run_id'])
                if run: run.latency_ms=max(0,round((utcnow()-run.created_at).total_seconds()*1000))
                if run and self.version in {'confidence_estimation_v1','decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'} and db.get(ConfidenceScore,reservation['run_id']) is None:
                    from app.confidence.policy import load_policy
                    policy=load_policy()
                    details=dict(stage='upstream_failure',reason=getattr(error,'code','rag_failed'),policy_sha256=policy['sha256'],weights=policy['weights'],answer_threshold=None)
                    if self.version in {'decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'}:
                        from app.decision.policy import load_policy as decision_policy
                        p=getattr(getattr(self.engine,'decider',None),'policy',None) or decision_policy()
                        details['decision']=dict(policy=p,history=[],final=None,stage='upstream_failure',reason=getattr(error,'code','rag_failed'))
                    db.add(ConfidenceScore(run_id=reservation['run_id'],status='unknown',policy_version=policy['version'],details=details))

    def send(self,conversation_id,token,client_id,content,k=None,branch_id=None):
        existing,reservation=self.reserve(conversation_id,token,client_id,content,k,branch_id)
        if existing is not None: return existing
        try:
            if self.adaptive:
                answer=self.engine.answer_turn(content,k,branch_id,reservation['turn'],reservation['cached_plan'],
                    on_plan=lambda plan:self.save_plan(conversation_id,reservation,plan))
            else: answer=self.engine.answer(content,k,branch_id)
            confidence_record=answer.pop('_confidence_record',None)
            collection_state=answer.pop('_collection_state',None)
            case_record=answer.pop('_case_record',None)
            with self.store.sessions.begin() as db:
                conversation=self.store.authorize(db,conversation_id,token,lock=True)
                previous=db.scalar(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,
                    ProcessedMessage.client_message_id==UUID(client_id)).with_for_update())
                if (previous is None or previous.response.get('lease_id')!=reservation['lease'] or previous.processing_status!='processing' or
                    previous.response.get('lease_until','')<=utcnow().isoformat()):
                    raise ConversationError(409,'lease_lost','Lượt xử lý đã được thay thế; hãy kiểm tra lịch sử tin nhắn.')
                state=db.scalar(select(KnowledgeIngestionState).where(KnowledgeIngestionState.owner==OWNER).with_for_update())
                from app.knowledge.ready import assert_ready
                assert_ready(db)
                updating=db.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
                if state is None or state.active_job_id!=answer['corpus_job_id'] or updating:
                    raise RagError('knowledge_changed','Knowledge Base vừa thay đổi; gửi lại cùng mã để dùng nguồn mới.')
                if conversation.status!='AI_HANDLING' or conversation.last_message_seq+1>self.store.max_messages:
                    raise ConversationError(409,'conversation_changed','Trạng thái hoặc dung lượng phiên vừa thay đổi.')
                customer=db.get(Message,previous.message_id)
                reply_id=conversation.last_message_seq+1
                db.add(Message(conversation_id=conversation.conversation_id,sequence=reply_id,sender_type='AI',content=answer['answer'],created_at=utcnow()))
                conversation.last_message_seq=reply_id;conversation.updated_at=utcnow()
                result=dict(engine=self.version,conversation_id=conversation_id,client_message_id=client_id,
                            message_id=customer.sequence,reply_id=reply_id,duplicate=False,state=conversation.status,
                            delivery='answered',run_id=str(reservation['run_id']),**answer)
                previous.processing_status='completed';previous.response=result
                if self.adaptive:
                    conversation_state=db.get(ConversationState,conversation.conversation_id)
                    if conversation_state is None:
                        conversation_state=ConversationState(conversation_id=conversation.conversation_id,state={})
                        db.add(conversation_state)
                    plan=answer['understanding']
                    next_state={key:plan[key] for key in ('version','slots','intents','missing')}
                    next_state.update(topic_query=plan.get('topic_query'),topic_source_message_id=plan.get('topic_source_message_id'))
                    next_state.update(last_customer_sequence=customer.sequence,last_reply_sequence=reply_id)
                    updated=dict(conversation_state.state or {})
                    if self.version not in {'feedback_router_v1','information_collection_v1','feedback_decision_v1'} or answer['feedback']['route'] not in {'FEEDBACK','UNCERTAIN'}:
                        updated['query_understanding_v1']=next_state
                    if self.version in {'feedback_router_v1','information_collection_v1','feedback_decision_v1'}:
                        updated['feedback_classification_v1']=answer['feedback']
                    if self.version in {'information_collection_v1','feedback_decision_v1'}:
                        if collection_state is None or confidence_record is None or confidence_record['details'].get('collection',{}).get('summary')!=answer.get('collection') or confidence_record['details']['collection'].get('next_state')!=collection_state:
                            raise RagError('invalid_collection_record','Collection state and audit must match.')
                        updated['feedback_collection_v1']=collection_state
                    conversation_state.state=updated
                    conversation_state.updated_at=utcnow()
                run=db.get(RagRun,reservation['run_id']);run.answer=answer['answer'];run.latency_ms=answer['latency_ms']
                if self.version in {'confidence_estimation_v1','decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'}:
                    if confidence_record is None:raise RagError('missing_confidence_record','Chưa có kết quả kiểm chứng cho lượt trả lời.')
                    if self.version in {'decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'}:
                        final=confidence_record['details'].get('decision',{}).get('final')
                        if not final or final!=answer.get('decision') or final.get('published_action')!=answer['action']:
                            raise RagError('invalid_decision_record','Quyết định chưa được ghi nhất quán.')
                    if self.version in {'feedback_router_v1','information_collection_v1','feedback_decision_v1'} and confidence_record['details'].get('feedback',{}).get('summary')!=answer.get('feedback'):
                        raise RagError('invalid_feedback_record','Kết quả phân loại chưa được ghi nhất quán.')
                    db.add(ConfidenceScore(run_id=reservation['run_id'],**confidence_record))
                if self.version=='feedback_decision_v1':
                    audit=confidence_record['details'].get('feedback_case',{})
                    if audit.get('summary')!=answer.get('feedback_case') or audit.get('record')!=case_record:
                        raise RagError('invalid_case_record','Feedback case public summary and private report differ.')
                    if case_record is not None:
                        from app.feedback.case_store import persist_case
                        persist_case(db,conversation,case_record,reservation['run_id'])
                from app.knowledge.service import record_event
                record_event(db,conversation,reservation['run_id'],content,answer)
                for rank,hit in enumerate(answer['retrieval'],1):
                    db.add(RetrievalLog(run_id=reservation['run_id'],source=hit.get('retriever','qdrant_dense'),document_id=hit['document_id'],
                        document_version=hit['version'],rank=rank,score=hit['score']))
                if self.handoff_enabled and answer['action']=='HUMAN_HANDOFF':
                    from app.employees.service import ensure_handoff
                    reason=answer.get('decision',{}).get('reason') or 'ai_requested_human_review'
                    ensure_handoff(db,conversation,reason,answer=answer,run_id=reservation['run_id'])
                    result=dict(result,state=conversation.status)
                    previous.response=result
                return result
        except (RagError,ConversationError) as exc:
            self.fail(conversation_id,reservation,exc);raise
        except Exception:
            error=RagError('rag_failed','Chưa hoàn tất câu trả lời; có thể gửi lại cùng mã tin.',503)
            self.fail(conversation_id,reservation,error)
            raise error from None
