from datetime import datetime,timedelta,timezone,date
from uuid import UUID
from sqlalchemy import select,func,or_,tuple_
from app.db.models import (Conversation,Message,FeedbackCase,Document,DocumentChunk,KnowledgeGap,
    KnowledgeCandidate,KnowledgePublication,KnowledgeIngestionState)
from app.knowledge.service import authorized
from app.scm.store import ConversationError
from app.ingestion.indexing import OWNER

def text_search(column,value):
    escaped=value.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
    return column.ilike('%'+escaped+'%',escape='\\')

def page(items,offset,limit):
    return {'items':items[:limit],'has_more':len(items)>limit,'next_offset':offset+min(limit,len(items))}

def document_view(d):
    return dict(document_id=d.document_id,version=d.version,title=d.title,category=d.category,source=d.source,
        approval_status=d.approval_status,branch_id=d.branch_id,effective_from=d.effective_from,effective_to=d.effective_to,last_verified_at=d.last_verified_at)

class AdminService:
    def __init__(self,store):self.store=store
    def overview(self,actor):
        now=datetime.now(timezone.utc);tz=timezone(timedelta(hours=7));today=now.astimezone(tz).date()
        first=today-timedelta(days=6);start=datetime.combine(first,datetime.min.time(),tz);end=start+timedelta(days=7)
        with self.store.sessions.begin() as db:
            authorized(db,actor,admin=True)
            def grouped(model,field):return dict(db.execute(select(field,func.count()).select_from(model).group_by(field)).all())
            conversations=grouped(Conversation,Conversation.status);feedback=grouped(FeedbackCase,FeedbackCase.status)
            gaps=grouped(KnowledgeGap,KnowledgeGap.status);approvals=grouped(KnowledgeCandidate,KnowledgeCandidate.approval_status)
            publications=grouped(KnowledgePublication,KnowledgePublication.status)
            day=func.date(func.timezone('Asia/Ho_Chi_Minh',Conversation.created_at))
            daily=dict(db.execute(select(day,func.count()).where(Conversation.created_at>=start,Conversation.created_at<end).group_by(day)).all())
            state=db.get(KnowledgeIngestionState,OWNER)
            return {'as_of':now,'timezone':'Asia/Ho_Chi_Minh','conversations':conversations,'feedback':feedback,'gaps':gaps,'approvals':approvals,'publications':publications,
                'document_versions':db.scalar(select(func.count()).select_from(Document)),
                'document_chunks':db.scalar(select(func.count()).select_from(DocumentChunk)),
                'messages':db.scalar(select(func.count()).select_from(Message)),
                'daily_conversations':[{'date':(first+timedelta(days=i)).isoformat(),'count':daily.get(first+timedelta(days=i),0)} for i in range(7)],
                'corpus':{'active_job_id':state.active_job_id,'updated_at':state.updated_at} if state else None}
    def documents(self,actor,q='',status=None,category=None,offset=0,limit=30):
        with self.store.sessions.begin() as db:
            authorized(db,actor,admin=True);query=select(Document)
            if q.strip():query=query.where(or_(text_search(Document.title,q),text_search(Document.document_id,q)))
            if status:query=query.where(Document.approval_status==status)
            if category:query=query.where(Document.category==category)
            rows=db.scalars(query.order_by(Document.document_id,Document.version.desc()).offset(offset).limit(limit+1)).all()
            result=page([document_view(d) for d in rows],offset,limit)
            result['categories']=list(db.scalars(select(Document.category).distinct().order_by(Document.category).limit(100)))
            return result
    def document(self,actor,key,version):
        with self.store.sessions.begin() as db:
            authorized(db,actor,admin=True);d=db.get(Document,(key,version))
            if not d:raise ConversationError(404,'document_not_found','Không tìm thấy phiên bản tài liệu.')
            query=select(DocumentChunk).where(DocumentChunk.document_id==key,DocumentChunk.document_version==version)
            chunks=db.scalars(query.order_by(DocumentChunk.chunk_index,DocumentChunk.chunk_id).limit(41)).all()
            state=db.get(KnowledgeIngestionState,OWNER)
            indexed=bool(state and any(x.get('postgres_row',{}).get('document_id')==key and x.get('postgres_row',{}).get('version')==version for x in state.snapshot.get('bundle',{}).get('documents',[])))
            result=document_view(d);budget=64000;content=[]
            for c in chunks[:40]:
                if budget<=0:break
                text=c.content[:budget];budget-=len(text);content.append({'chunk_id':c.chunk_id,'chunk_index':c.chunk_index,'content':text})
            result.update(chunks=content,truncated=len(chunks)>40 or budget<=0,indexed_in_active_corpus=indexed,
                versions=list(db.scalars(select(Document.version).where(Document.document_id==key).order_by(Document.version.desc()).limit(100))))
            return result
    def feedbacks(self,actor,q='',status=None,category=None,offset=0,limit=30):
        with self.store.sessions.begin() as db:
            authorized(db,actor,admin=True);query=select(FeedbackCase)
            if status:query=query.where(FeedbackCase.status==status)
            if category:query=query.where(or_(FeedbackCase.category==category,FeedbackCase.categories.contains([category])))
            if q.strip():query=query.where(text_search(FeedbackCase.summary,q))
            rows=db.scalars(query.order_by(FeedbackCase.updated_at.desc(),FeedbackCase.feedback_id).offset(offset).limit(limit+1)).all()
            return page([dict(feedback_id=str(r.feedback_id),conversation_id=str(r.conversation_id),categories=r.categories or [r.category],status=r.status,revision=r.revision,
                summary=(r.summary or '')[:600],updated_at=r.updated_at) for r in rows],offset,limit)
    def feedback(self,actor,key):
        with self.store.sessions.begin() as db:
            authorized(db,actor,admin=True);row=db.get(FeedbackCase,UUID(key))
            if not row:raise ConversationError(404,'feedback_not_found','Không tìm thấy hồ sơ phản hồi.')
            r=row.report or {};conversation=db.get(Conversation,row.conversation_id)
            completeness=r.get('completeness') or {};summary=r.get('summary') or {};resolution=r.get('resolution') or {}
            return dict(feedback_id=str(row.feedback_id),conversation_id=str(row.conversation_id),conversation_state=conversation.status if conversation else None,
                revision=row.revision,status=row.status,categories=row.categories or [row.category],updated_at=row.updated_at,
                summary=summary.get('text') or row.summary,verification_status=r.get('verification_status','unknown'),
                completeness={k:completeness.get(k) for k in ['score','ready','missing_required','filled_slots','excluded_not_applicable','interpretation']},
                decision=resolution.get('action'),suggested_actions=r.get('suggested_actions',[])[:10],
                slots=[{'slot':name,**{k:v.get(k) for k in ['status','quote','source_message_id','provenance','verified']},'value_text':(v.get('value') or {}).get('text')} for name,v in r.get('slots',{}).items()],
                policy_sources=[{k:s.get(k) for k in ['document_id','title']} for s in (r.get('policy') or {}).get('sources',[])[:20]])
    def gaps(self,actor,q='',status=None,kind=None,offset=0,limit=30):
        with self.store.sessions.begin() as db:
            authorized(db,actor,admin=True);query=select(KnowledgeGap)
            if q.strip():query=query.where(text_search(KnowledgeGap.question,q))
            if status:query=query.where(KnowledgeGap.status==status)
            if kind:query=query.where(KnowledgeGap.gap_type==kind)
            rows=db.scalars(query.order_by(KnowledgeGap.created_at.desc(),KnowledgeGap.gap_id).offset(offset).limit(limit+1)).all()
            return page([dict(gap_id=str(r.gap_id),question=r.question,gap_type=r.gap_type,status=r.status,revision=r.revision,created_at=r.created_at) for r in rows],offset,limit)
    def approvals(self,actor,q='',status=None,offset=0,limit=30):
        with self.store.sessions.begin() as db:
            authorized(db,actor,admin=True);query=select(KnowledgeCandidate)
            if q.strip():query=query.where(or_(text_search(KnowledgeCandidate.proposed_content,q),text_search(KnowledgeCandidate.details['title'].astext,q)))
            if status:query=query.where(KnowledgeCandidate.approval_status==status)
            rows=db.scalars(query.order_by(KnowledgeCandidate.created_at.desc(),KnowledgeCandidate.candidate_id).offset(offset).limit(limit+1)).all()
            jobs=db.execute(select(KnowledgePublication.candidate_id,KnowledgePublication.revision,KnowledgePublication.status).where(tuple_(KnowledgePublication.candidate_id,KnowledgePublication.revision).in_([(r.candidate_id,r.revision) for r in rows[:limit]]))).all() if rows else []
            current={}
            for j in jobs:current.setdefault((j.candidate_id,j.revision),j)
            items=[]
            for c in rows:
                job=current.get((c.candidate_id,c.revision));details=c.details or {}
                items.append(dict(candidate_id=str(c.candidate_id),gap_id=str(c.gap_id),revision=c.revision,approval_status=c.approval_status,
                    title=details.get('title') or 'Đề xuất chưa có tiêu đề',category=details.get('category'),preview=c.proposed_content[:400],effective_from=details.get('effective_from'),
                    publication_status=job.status if job else None,publication_revision=job.revision if job else None))
            return page(items,offset,limit)
    def evaluations(self,actor):
        with self.store.sessions.begin() as db:authorized(db,actor,admin=True)
        from app.admin.evaluations import evaluations
        return {'items':evaluations()}
