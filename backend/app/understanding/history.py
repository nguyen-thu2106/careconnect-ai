"""Bounded server-side history. Never use failed turns or AI claims as slot facts."""
from sqlalchemy import select
from app.db.models import Message,ProcessedMessage,ConversationState

ENGINES=('baseline_rag_v1','query_understanding_v1','multisource_rag_v1','corrective_rag_v1','confidence_estimation_v1','decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1')
MAX_MESSAGES=10
MAX_CHARACTERS=6000


def snapshot(db,conversation_id,before_sequence):
    from datetime import datetime
    from app.ingestion.metadata import LOCAL_TZ
    completed=db.scalars(select(ProcessedMessage).where(
        ProcessedMessage.conversation_id==conversation_id,
        ProcessedMessage.processing_status=='completed',
        ProcessedMessage.response['engine'].astext.in_(ENGINES))
        .order_by(ProcessedMessage.message_id.desc()).limit(MAX_MESSAGES)).all()
    sequences=set()
    for item in completed:
        for key in ('message_id','reply_id'):
            seq=item.response.get(key)
            if type(seq) is int and seq<before_sequence: sequences.add(seq)
    rows=db.scalars(select(Message).where(Message.conversation_id==conversation_id,
        Message.sequence.in_(sequences),Message.sender_type.in_(['CUSTOMER','AI']))
        .order_by(Message.sequence.desc()).limit(MAX_MESSAGES+1)).all()
    history=[];spent=0
    for row in rows:
        if len(history)>=MAX_MESSAGES or spent+len(row.content)>MAX_CHARACTERS: break
        history.append(dict(id=row.sequence,role='customer' if row.sender_type=='CUSTOMER' else 'assistant',content=row.content))
        spent+=len(row.content)
    state=db.get(ConversationState,conversation_id)
    result=dict(messages=list(reversed(history)),characters=spent,anchor_date=datetime.now(LOCAL_TZ).date().isoformat(),
        truncated=len(history)<len(rows) or len(completed)==MAX_MESSAGES,
        state=(state.state or {}).get('query_understanding_v1',{}) if state else {},
        before_sequence=before_sequence)


    if state and (state.state or {}).get('feedback_classification_v1'):
        result['feedback_state']=state.state['feedback_classification_v1']
    if state and (state.state or {}).get('feedback_collection_v1'):
        result['collection_state']=state.state['feedback_collection_v1']
    return result
