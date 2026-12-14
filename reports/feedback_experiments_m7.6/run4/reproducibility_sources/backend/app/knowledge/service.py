from copy import deepcopy
from datetime import date
import re
from uuid import UUID
from sqlalchemy import select,func
from app.db.models import (Employee,Conversation,Message,KnowledgeGap,KnowledgeCandidate,KnowledgeAudit,
                           KnowledgePublication,VerifiedResolution,KnowledgeIngestionState,Document)
from app.scm.postgres_store import utcnow
from app.scm.store import ConversationError
from app.ingestion.indexing import OWNER

TYPES={'MISSING_KNOWLEDGE','RETRIEVAL_FAILURE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE','INSUFFICIENT_CONTEXT','OUT_OF_SCOPE'}
ELIGIBLE={'MISSING_KNOWLEDGE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE'}
EMAIL=re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}')
PHONE=re.compile(r'(?<!\w)(?:\+?84|0)(?:[ .-]?\d){8,10}(?!\w)')
IDENTITY=re.compile(r'(?<!\d)\d{9,12}(?!\d)')
PERSONAL=re.compile(r'(?i)(?:tên khách(?: hàng)?|họ và tên|địa chỉ|số căn cước|CCCD|CMND)\s*[:：]\s*[^\n;.]+')

def clean(value):
    for pattern in [EMAIL,PHONE,IDENTITY,PERSONAL]:value=pattern.sub('[ĐÃ ẨN THÔNG TIN RIÊNG]',value)
    return value

def audit(db,actor,entity,action,details):
    db.add(KnowledgeAudit(actor_id=UUID(actor) if actor else None,entity_id=entity,action=action,details=deepcopy(details)))

def authorized(db,actor,admin=False):
    person=db.get(Employee,UUID(actor))
    if not person or not person.active:raise ConversationError(401,'employee_inactive','Cần đăng nhập nhân viên.')
    if admin and person.role!='admin':raise ConversationError(403,'admin_required','Chức năng này dành cho quản trị viên.')
    return person

def record_event(db,conversation,run_id,question,answer):
    kind=answer.get('knowledge_gap_type')
    if kind not in TYPES:
        # Human intent, greeting, low confidence or a provider error alone is not proof of a knowledge gap.
        return
    existing=db.scalar(select(KnowledgeGap).where(KnowledgeGap.run_id==run_id))
    if existing:return existing
    gap=KnowledgeGap(conversation_id=conversation.conversation_id,run_id=run_id,question=question,gap_type=kind,status='open',
        details=dict(corpus_job_id=answer.get('corpus_job_id'),decision_reason=answer.get('decision',{}).get('reason'),
            action=answer.get('action'),sources=[{key:s.get(key) for key in ('id','document_id','record_id','title')} for s in answer.get('sources',[])],
            classification_reviewed=False,resolution_verified=False))
    db.add(gap);db.flush();audit(db,None,gap.gap_id,'gap_logged',dict(type=kind,run_id=str(run_id)))
    return gap

def candidate_view(row):
    return dict(candidate_id=str(row.candidate_id),gap_id=str(row.gap_id),revision=row.revision,approval_status=row.approval_status,
                proposed_content=row.proposed_content,details=row.details,submitted_by=str(row.submitted_by) if row.submitted_by else None)

class KnowledgeService:
    def __init__(self,store):self.store=store

    def manual_gap(self,actor,conversation_id,sequence):
        with self.store.sessions.begin() as db:
            authorized(db,actor)
            conv=db.scalar(select(Conversation).where(Conversation.conversation_id==UUID(conversation_id)).with_for_update())
            if not conv or str(conv.employee_id)!=actor:raise ConversationError(403,'gap_forbidden','Chỉ ghi nhận vấn đề thuộc ca của bạn.')
            message=db.scalar(select(Message).where(Message.conversation_id==conv.conversation_id,Message.sequence==sequence,Message.sender_type=='CUSTOMER'))
            if not message:raise ConversationError(404,'message_not_found','Cần chọn một tin khách có thật.')
            existing=db.scalar(select(KnowledgeGap).where(KnowledgeGap.conversation_id==conv.conversation_id,KnowledgeGap.details['source_sequence'].astext==str(sequence)))
            if existing:return dict(gap_id=str(existing.gap_id),duplicate=True)
            gap=KnowledgeGap(conversation_id=conv.conversation_id,question=message.content,gap_type=None,status='open',details=dict(source_sequence=sequence,classification_reviewed=False,origin='employee_reported'))
            db.add(gap);db.flush();audit(db,actor,gap.gap_id,'gap_reported',dict(source_sequence=sequence))
            return dict(gap_id=str(gap.gap_id),duplicate=False)

    def gap(self,db,key,actor,lock=False):
        person=authorized(db,actor)
        query=select(KnowledgeGap).where(KnowledgeGap.gap_id==UUID(key))
        gap=db.scalar(query.with_for_update() if lock else query)
        if not gap:raise ConversationError(404,'gap_not_found','Không tìm thấy vấn đề tri thức.')
        if person.role!='admin':
            conv=db.get(Conversation,gap.conversation_id) if gap.conversation_id else None
            if not conv or str(conv.employee_id)!=actor:raise ConversationError(403,'gap_forbidden','Chỉ xem được vấn đề thuộc ca của bạn.')
        return gap

    def list_gaps(self,actor,status=None,kind=None,offset=0):
        with self.store.sessions.begin() as db:
            person=authorized(db,actor);q=select(KnowledgeGap)
            if person.role!='admin':q=q.join(Conversation,Conversation.conversation_id==KnowledgeGap.conversation_id).where(Conversation.employee_id==UUID(actor))
            if status:q=q.where(KnowledgeGap.status==status)
            if kind:q=q.where(KnowledgeGap.gap_type==kind)
            rows=db.scalars(q.order_by(KnowledgeGap.created_at.desc(),KnowledgeGap.gap_id).offset(offset).limit(31)).all()
            return dict(items=[dict(gap_id=str(g.gap_id),question=g.question,gap_type=g.gap_type,status=g.status,revision=g.revision,
                 conversation_id=str(g.conversation_id) if g.conversation_id else None) for g in rows[:30]],has_more=len(rows)>30,next_offset=offset+min(30,len(rows)))

    def detail(self,key,actor):
        with self.store.sessions.begin() as db:
            g=self.gap(db,key,actor)
            resolution=db.scalar(select(VerifiedResolution).where(VerifiedResolution.conversation_id==g.conversation_id)) if g.conversation_id else None
            candidates=db.scalars(select(KnowledgeCandidate).where(KnowledgeCandidate.gap_id==g.gap_id).order_by(KnowledgeCandidate.created_at.desc())).all()
            ids=[g.gap_id]+[c.candidate_id for c in candidates]
            jobs=db.scalars(select(KnowledgePublication).where(KnowledgePublication.candidate_id.in_([c.candidate_id for c in candidates]))).all() if candidates else []
            audits=db.scalars(select(KnowledgeAudit).where(KnowledgeAudit.entity_id.in_(ids)).order_by(KnowledgeAudit.created_at.desc()).limit(100)).all()
            return dict(gap_id=str(g.gap_id),question=g.question,gap_type=g.gap_type,status=g.status,revision=g.revision,details=g.details,
                conversation_id=str(g.conversation_id) if g.conversation_id else None,
                resolution=None if not resolution else dict(revision=resolution.revision,content=resolution.content,evidence=resolution.evidence,verified=resolution.verified),
                candidates=[candidate_view(c) for c in candidates],jobs=[dict(publication_id=str(j.publication_id),candidate_id=str(j.candidate_id),revision=j.revision,status=j.status,gate_active=j.gate_active,progress={k:v for k,v in j.progress.items() if k in {'phase','error','recovery','target_job_id','summary','regression'}}) for j in jobs],
                audit=[dict(action=a.action,details=a.details,created_at=a.created_at.isoformat()) for a in audits])

    def classify(self,key,actor,revision,kind,reason,status):
        with self.store.sessions.begin() as db:
            authorized(db,actor,True);g=self.gap(db,key,actor,True)
            if g.revision!=revision:raise ConversationError(409,'revision_conflict','Dữ liệu đã thay đổi. Vui lòng tải lại.')
            previous=dict(type=g.gap_type,status=g.status,revision=g.revision)
            g.gap_type=kind;g.status=status;g.revision+=1;g.details={**g.details,'classification_reviewed':True,'review_reason':reason}
            audit(db,actor,g.gap_id,'gap_classified',dict(before=previous,after=dict(type=kind,status=status,revision=g.revision),reason=reason))
        return self.detail(key,actor)

    def resolution(self,key,actor,revision,content,evidence,verified):
        with self.store.sessions.begin() as db:
            g=self.gap(db,key,actor,True)
            conv=db.scalar(select(Conversation).where(Conversation.conversation_id==g.conversation_id).with_for_update()) if g.conversation_id else None
            if not conv or conv.status!='RESOLVED' or str(conv.employee_id)!=actor:
                raise ConversationError(409,'resolution_not_ready','Nhân viên phụ trách cần kết thúc ca trước khi xác minh kết quả.')
            row=db.scalar(select(VerifiedResolution).where(VerifiedResolution.conversation_id==conv.conversation_id).with_for_update())
            if (row.revision if row else 0)!=revision:raise ConversationError(409,'revision_conflict','Kết quả xử lý đã thay đổi.')
            if row is None:row=VerifiedResolution(conversation_id=conv.conversation_id,employee_id=UUID(actor),revision=1);db.add(row)
            else:row.revision+=1
            row.content=content;row.evidence=evidence;row.verified=verified
            audit(db,actor,g.gap_id,'resolution_recorded',dict(revision=row.revision,verified=verified))
        return self.detail(key,actor)

    def create_candidate(self,key,actor,resolution_revision):
        with self.store.sessions.begin() as db:
            g=self.gap(db,key,actor,True)
            if g.gap_type not in ELIGIBLE or g.status=='closed':raise ConversationError(409,'candidate_not_eligible','Loại vấn đề này không tạo tri thức mới; xử lý truy xuất hoặc hỏi thêm trước.')
            resolution=db.scalar(select(VerifiedResolution).where(VerifiedResolution.conversation_id==g.conversation_id))
            if not resolution or not resolution.verified or resolution.revision!=resolution_revision:
                raise ConversationError(409,'verified_resolution_required','Cần kết quả xử lý đã xác minh ở phiên bản hiện tại.')
            previous=db.scalar(select(KnowledgeCandidate).where(KnowledgeCandidate.gap_id==g.gap_id))
            if previous:return candidate_view(previous)
            row=KnowledgeCandidate(gap_id=g.gap_id,submitted_by=UUID(actor),proposed_content=clean(resolution.content),
                details=dict(title=clean(g.question)[:200],category='faq',branch_id=None,effective_from=utcnow().date().isoformat(),effective_to=None,
                    references=[],resolution_id=str(resolution.resolution_id),resolution_revision=resolution.revision,pii_reviewed=False,review_note=None))
            db.add(row);db.flush();audit(db,actor,row.candidate_id,'candidate_extracted',dict(revision=1,resolution_revision=resolution.revision))
            return candidate_view(row)

    def candidate(self,db,key,actor,lock=False):
        query=select(KnowledgeCandidate).where(KnowledgeCandidate.candidate_id==UUID(key))
        row=db.scalar(query.with_for_update() if lock else query)
        if not row:raise ConversationError(404,'candidate_not_found','Không tìm thấy bản nháp.')
        self.gap(db,str(row.gap_id),actor)
        return row

    def edit_candidate(self,key,actor,revision,content,metadata):
        with self.store.sessions.begin() as db:
            row=self.candidate(db,key,actor,True)
            if row.revision!=revision:raise ConversationError(409,'revision_conflict','Bản nháp đã thay đổi.')
            before=deepcopy(candidate_view(row))
            # Submitted publication snapshots remain immutable even if a later revision is drafted.
            row.proposed_content=content;row.details={**row.details,**metadata,'pii_reviewed':False,'review_note':None}
            row.revision+=1;row.approval_status='draft';row.reviewed_by=None
            resolution=db.get(VerifiedResolution,UUID(row.details['resolution_id']))
            if resolution and resolution.verified:row.details={**row.details,'resolution_revision':resolution.revision}
            audit(db,actor,row.candidate_id,'candidate_edited',dict(before=before,after=candidate_view(row)))
            return candidate_view(row)

    def validate(self,db,row):
        body=row.proposed_content;meta=row.details
        if clean(body)!=body or clean(meta['title'])!=meta['title'] or '[ĐÃ ẨN' in body or '[ĐÃ ẨN' in meta['title']:
            raise ConversationError(422,'personal_information','Cần loại thông tin riêng và viết lại thành hướng dẫn tổng quát.')
        if re.search(r'\d[\d., ]*\s*(?:đồng|vnd|nghìn|ngàn|triệu|%|giờ|phút)|\d{1,2}:\d{2}',body,re.I):
            raise ConversationError(422,'structured_fact_review','Giá, thời gian và ưu đãi định lượng cần cập nhật qua nguồn dữ liệu cấu trúc đã kiểm tra.')
        if meta['category'] not in {'faq','policy'}:raise ConversationError(422,'category_invalid','Chỉ hỗ trợ FAQ và quy trình hành chính.')
        if meta.get('effective_to') and meta['effective_to']<meta['effective_from']:raise ConversationError(422,'date_invalid','Ngày kết thúc phải sau ngày bắt đầu.')
        if not meta['references']:raise ConversationError(422,'evidence_reference_required','Cần ít nhất một nguồn KB làm căn cứ.')
        state=db.get(KnowledgeIngestionState,OWNER)
        if not state:raise ConversationError(409,'knowledge_not_ready','KB chưa sẵn sàng.')
        from app.multisource.corpus import CorpusView
        # Validate source identity, current approval and scope from the canonical snapshot.
        documents={d['postgres_row']['document_id']:d for d in state.snapshot['bundle']['documents']}
        for reference in meta['references']:
            doc=documents.get(reference)
            if not doc or doc['postgres_row']['approval_status']!='approved':raise ConversationError(422,'reference_invalid','Nguồn không thuộc corpus đã duyệt.')
            d=doc['postgres_row']
            if d['effective_from']>meta['effective_from'] or d['effective_to'] and d['effective_to']<meta['effective_from']:
                raise ConversationError(422,'reference_expired','Nguồn không có hiệu lực ở ngày áp dụng.')
            if meta.get('branch_id') and d['branch_id'] not in {None,meta['branch_id']}:raise ConversationError(422,'reference_scope','Nguồn thuộc chi nhánh khác.')
        if meta.get('branch_id'):
            branches={r['row']['branch_id'] for r in state.snapshot['bundle']['structured_records'] if r['table']=='branches'}
            if meta['branch_id'] not in branches:raise ConversationError(422,'branch_invalid','Chi nhánh không tồn tại.')

    def review(self,key,actor,revision,decision,note,pii_reviewed):
        with self.store.sessions.begin() as db:
            authorized(db,actor,True);row=self.candidate(db,key,actor,True)
            if row.revision!=revision:raise ConversationError(409,'revision_conflict','Bản nháp đã thay đổi.')
            if row.approval_status!='draft':
                if row.approval_status==decision and str(row.reviewed_by)==actor:return candidate_view(row)
                raise ConversationError(409,'review_conflict','Phiên bản đã có quyết định. Chỉnh sửa thành phiên bản mới để duyệt lại.')
            if decision=='approved':
                if not pii_reviewed:raise ConversationError(422,'pii_review_required','Cần xác nhận đã rà soát thông tin cá nhân và nội dung tổng quát.')
                g=db.get(KnowledgeGap,row.gap_id)
                resolution=db.get(VerifiedResolution,UUID(row.details['resolution_id']))
                if g.gap_type not in ELIGIBLE or not g.details.get('classification_reviewed') or not resolution or not resolution.verified or resolution.revision!=row.details['resolution_revision']:
                    raise ConversationError(409,'verification_changed','Kết quả xác minh hoặc phân loại đã thay đổi; tạo/chỉnh lại bản nháp.')
                self.validate(db,row)
            row.approval_status=decision;row.reviewed_by=UUID(actor);row.details={**row.details,'pii_reviewed':pii_reviewed,'review_note':note,'reviewed_at':utcnow().isoformat()}
            audit(db,actor,row.candidate_id,'candidate_'+decision,dict(revision=row.revision,note=note,snapshot=candidate_view(row)))
            return candidate_view(row)

    def publish(self,key,actor,revision):
        with self.store.sessions.begin() as db:
            authorized(db,actor,True);row=self.candidate(db,key,actor,True)
            existing=db.scalar(select(KnowledgePublication).where(KnowledgePublication.candidate_id==row.candidate_id,KnowledgePublication.revision==revision))
            if existing:return dict(publication_id=str(existing.publication_id),status=existing.status,duplicate=True)
            if row.revision!=revision or row.approval_status!='approved':raise ConversationError(409,'approval_required','Cần phê duyệt đúng phiên bản trước khi xuất bản.')
            gap=db.get(KnowledgeGap,row.gap_id)
            if gap.gap_type not in ELIGIBLE or gap.status=='closed':raise ConversationError(409,'classification_changed','Phân loại vấn đề đã thay đổi; cần rà soát lại.')
            resolution=db.get(VerifiedResolution,UUID(row.details['resolution_id']))
            if not resolution or not resolution.verified or resolution.revision!=row.details['resolution_revision']:raise ConversationError(409,'verification_changed','Kết quả xử lý đã thay đổi; cần duyệt lại.')
            self.validate(db,row)
            today=utcnow().date().isoformat()
            if row.details['effective_from']>today or row.details.get('effective_to') and row.details['effective_to']<today:
                raise ConversationError(409,'publication_date_invalid','Chỉ xuất bản nội dung đang có hiệu lực; chưa hỗ trợ hẹn lịch xuất bản.')
            job=KnowledgePublication(candidate_id=row.candidate_id,revision=revision,payload=deepcopy(dict(content=row.proposed_content,metadata=row.details,reviewed_by=str(row.reviewed_by))))
            db.add(job);db.flush();audit(db,actor,row.candidate_id,'publication_queued',dict(revision=revision,publication_id=str(job.publication_id)))
            return dict(publication_id=str(job.publication_id),status='queued',duplicate=False)

    def retry(self,key,actor):
        with self.store.sessions.begin() as db:
            authorized(db,actor,True);job=db.scalar(select(KnowledgePublication).where(KnowledgePublication.publication_id==UUID(key)).with_for_update())
            if not job:raise ConversationError(404,'publication_not_found','Không tìm thấy job.')
            if job.status!='failed':raise ConversationError(409,'publication_not_failed','Chỉ thử lại job đang lỗi.')
            job.status='queued';job.updated_at=utcnow();audit(db,actor,job.candidate_id,'publication_retry',dict(publication_id=key))
            return dict(publication_id=key,status='queued')
