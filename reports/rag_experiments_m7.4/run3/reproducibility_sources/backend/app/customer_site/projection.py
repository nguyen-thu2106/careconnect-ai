"""Customer transport projections. Full engine audit remains in PostgreSQL for staff tooling."""
def case_receipt(value):
 if not value or not value.get('case_id'):return None
 return dict(case_id=value['case_id'],revision=value.get('revision'),saved=bool(value.get('saved')),status='received')

def customer_reply(value):
 allowed=('engine','conversation_id','client_message_id','message_id','reply_id','duplicate','run_id','answer','action','sources','source_ids','as_of','state','delivery')
 result={k:value[k] for k in allowed if k in value}
 if 'feedback_case' in value:result['feedback_case']=case_receipt(value['feedback_case'])
 return result

def customer_messages(value):
 result={k:v for k,v in value.items() if k!='messages'}
 allowed=('id','sender','content','created_at','client_message_id','in_reply_to_client_message_id','action','sources','run_id','delivery','processing_status')
 result['messages']=[]
 for row in value['messages']:
  message={k:row[k] for k in allowed if k in row}
  if 'feedback_case' in row:message['feedback_case']=case_receipt(row['feedback_case'])
  result['messages'].append(message)
 return result
