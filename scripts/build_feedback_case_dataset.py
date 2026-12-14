"""Synthetic controlled state fixtures; this is not customer-population accuracy."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 import sys
 sys.path.insert(0,str(ROOT/'backend'))
 from app.feedback.collection_schema import collection_policy,normalize_value
 from app.feedback.schema import span
 from app.understanding.catalog import load_catalog
 from app.db.session import database_engine
 cat=load_catalog(database_engine());p=collection_policy()
 values=dict(branch='Trung Tâm',incident_time='Hôm qua',booking_type='đã đặt lịch trước',waiting_duration='90 phút',service='Tư vấn dinh dưỡng',quoted_price='200.000 đồng',description='Khách mô tả trải nghiệm tại quầy',booking_time='2026-12-09 lúc 14h',refund_request='Tôi yêu cầu hoàn khoản đã thanh toán',refund_status='Tôi chưa nhận được tiền hoàn',function='nút gửi biểu mẫu',error_description='Báo lỗi khi bấm gửi',desired_change='Thêm biển hướng dẫn tới quầy tiếp nhận')
 cases=[]
 for category,fields in p['schemas'].items():
  slots={};messages={}
  for i,name in enumerate(fields):
   q=values[name];seq=2*i+1;slots[name]=dict(status='provided',value=normalize_value(name,q,'2026-12-10',cat),**span(q,q),source_message_id=seq,provenance='customer_reported',verified=False);messages[str(seq)]=q
  for condition in ['full','collect_missing','stop','limit_missing']:
   data=json.loads(json.dumps(slots));missing=condition.endswith('missing')
   if missing:data.pop(fields[0])
   status={'full':'READY_FOR_REVIEW','collect_missing':'COLLECTING_INFORMATION','stop':'STOPPED_CUSTOMER','limit_missing':'LIMIT_REACHED'}[condition]
   expected='ASK_FOLLOW_UP' if condition=='collect_missing' else 'RECORD_PARTIAL' if condition=='stop' else 'HUMAN_REVIEW' if condition=='limit_missing' else 'RECORD' if category in {'positive_feedback','suggestion','other'} else 'AI_SUPPORT' if category in {'website_issue','booking_issue'} else 'HUMAN_REVIEW'
   score=(.8 if category=='waiting_time' else (len(fields)-1)/len(fields)) if missing else 1.0
   cases.append(dict(id=category+'-'+condition,group_id=category+'-'+condition,split='development' if condition in {'full','collect_missing'} else 'test',
    draft=dict(id='00000000-0000-0000-0000-000000000001',categories=[category],status=status,slots=data,collection_turns=4 if condition=='limit_missing' else 1),messages=messages,
    policy_status='verified',expected=dict(score=round(score,8),ready=not missing,action=expected,missing_required=[fields[0]] if missing else [])))
 path=ROOT/'evaluation/feedback_decision_m5.3.json';path.write_text(json.dumps(dict(stage='M5.3',scope='controlled_state_acceptance',synthetic=True,cases=cases),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(dict(cases=len(cases))))
if __name__=='__main__':main()
