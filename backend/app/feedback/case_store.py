"""Scoped atomic upsert and provenance verification; called inside chat transaction."""
from uuid import UUID,uuid5
from sqlalchemy import select
from app.db.models import FeedbackCase,FeedbackSlot,Message
from app.rag.retrieval import RagError
from app.feedback.case_engine import digest
from app.feedback.case_schema import validate_report

def persist_case(db,conversation,record,run_id):
 case_id=UUID(record['case_id']);draft_id=UUID(record['draft_id'])
 if case_id!=uuid5(conversation.conversation_id,str(record['draft_id'])):raise RagError('invalid_case_identity','Feedback case identity mismatch.')
 try:report=validate_report(record['report'])
 except ValueError:raise RagError('invalid_case_report','Invalid structured feedback report.') from None
 from copy import deepcopy
 stable=deepcopy(report);stable.pop('source_message_sequence');stable['policy'].pop('http_calls',None)
 if digest(stable)!=record['report_sha256']:raise RagError('invalid_case_report','Feedback report hash mismatch.')
 expected={v['source_message_id'] for v in report['slots'].values()}
 rows=db.scalars(select(Message).where(Message.conversation_id==conversation.conversation_id,Message.sender_type=='CUSTOMER',Message.sequence.in_(expected))).all() if expected else []
 sources={m.sequence:m for m in rows}
 for value in report['slots'].values():
  row=sources.get(value['source_message_id']);a=value.get('start');b=value.get('end')
  if row is None or type(a) is not int or type(b) is not int or not 0<=a<b<=len(row.content) or row.content[a:b]!=value['quote']:
   raise RagError('invalid_case_evidence','Feedback evidence does not match this conversation.')
 case=db.scalar(select(FeedbackCase).where(FeedbackCase.conversation_id==conversation.conversation_id,FeedbackCase.draft_id==draft_id).with_for_update())
 if case is None:
  if record['revision']!=1:raise RagError('invalid_case_revision','Initial case revision must be one.')
  case=FeedbackCase(feedback_id=case_id,conversation_id=conversation.conversation_id,draft_id=draft_id,category=report['categories'][0] if report['categories'] else 'unclassified',categories=report['categories'],summary=report['summary']['text'],status=record['status'],report=report,revision=1,report_sha256=record['report_sha256'],last_run_id=run_id)
  db.add(case);db.flush()
 else:
  if case.feedback_id!=case_id:raise RagError('invalid_case_identity','Case identity differs from stored draft.')
  revision=case.revision+(case.report_sha256!=record['report_sha256'])
  if revision!=record['revision']:raise RagError('invalid_case_revision','Feedback revision differs from stored report.')
  case.category=report['categories'][0] if report['categories'] else 'unclassified';case.categories=report['categories'];case.summary=report['summary']['text'];case.report=report;case.status=record['status'];case.revision=revision;case.report_sha256=record['report_sha256'];case.last_run_id=run_id
 slots={s.slot_name:s for s in db.scalars(select(FeedbackSlot).where(FeedbackSlot.feedback_id==case_id)).all()}
 for name,value in report['slots'].items():
  item=slots.get(name)
  if item is None:item=FeedbackSlot(feedback_id=case_id,slot_name=name);db.add(item)
  item.slot_value=value;item.source_message_id=sources[value['source_message_id']].message_id
 return case
