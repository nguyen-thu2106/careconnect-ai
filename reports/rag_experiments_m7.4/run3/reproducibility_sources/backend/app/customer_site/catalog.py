"""Public, allowlisted DTOs from the same verified adopted corpus as RAG. No model calls."""
from datetime import datetime
from collections import defaultdict
import re
from fastapi import APIRouter
from app.db.session import database_engine
from app.multisource.corpus import CorpusView,assert_current
from app.ingestion.metadata import LOCAL_TZ

router=APIRouter(prefix='/api/v1/public',tags=['Customer website'])
FAQ_IDS=('DOC-FAQ-001','DOC-FAQ-003','DOC-FAQ-142','DOC-FAQ-146','DOC-FAQ-175','DOC-FAQ-160')

def public_catalog(view,as_of):
 services=[];branches=[];prices=[];faq=[];hours=defaultdict(list);candidates=defaultdict(list);warnings=[]
 eligible={rid:(table,row,item) for rid,(table,row,item) in view.records.items() if view.valid_record(rid,as_of)}
 for rid,(table,row,_) in sorted(eligible.items()):
  source=dict(document_id='REC-'+rid,version=view.documents['REC-'+rid]['postgres_row']['version'])
  if table=='services':services.append(dict(service_id=row['service_id'],name=row['name'],description=row['description'],category=row['category'],source=source))
  elif table=='branches':branches.append(dict(branch_id=row['branch_id'],name=row['name'],address=row['address'],phone=row.get('phone'),source=source))
  elif table=='working_hours':hours[row['branch_id']].append(dict(day_of_week=row['day_of_week'],closed=row['closed'],open_time=row['open_time'].strftime('%H:%M') if row['open_time'] else None,close_time=row['close_time'].strftime('%H:%M') if row['close_time'] else None,source=source))
  elif table=='service_prices':candidates[(row['service_id'],row['branch_id'])].append(dict(price_id=row['price_id'],service_id=row['service_id'],branch_id=row['branch_id'],price=int(row['price']),currency=row['currency'],effective_from=row['effective_from'].isoformat(),effective_to=row['effective_to'].isoformat() if row['effective_to'] else None,source=source))
 service_ids={s['service_id'] for s in services};branch_ids={b['branch_id'] for b in branches}
 for key,rows in sorted(candidates.items()):
  if key[0] not in service_ids or key[1] not in branch_ids:continue
  if len(rows)!=1:
   warnings.append('Một số mức giá cần được xác minh thêm và chưa được hiển thị.');continue
  prices.extend(rows)
 for branch in branches:branch['working_hours']=sorted(hours[branch['branch_id']],key=lambda h:h['day_of_week'])
 for did in FAQ_IDS:
  if not view.valid_document(did,as_of):continue
  doc=view.documents[did]['postgres_row'];content='\n'.join(payload['content'] for _,payload in view.by_document.get(did,[]))
  match=re.search(r'##\s*Trả lời\s+(.+?)\s*##\s*Nguồn đối chiếu',content,re.S)
  if match:faq.append(dict(id=did,question=doc['title'],answer=match[1].strip(),source=dict(document_id=did,version=doc['version'])))
 return dict(as_of=as_of.isoformat(),timezone='Asia/Ho_Chi_Minh',synthetic=True,services=services,branches=branches,prices=prices,faq=faq,warnings=list(dict.fromkeys(warnings)))

@router.get('/catalog')
def catalog():
 view=CorpusView.load(database_engine());result=public_catalog(view,datetime.now(LOCAL_TZ).date());assert_current(view.engine,view.job)
 return result
