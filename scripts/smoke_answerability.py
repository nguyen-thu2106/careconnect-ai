"""Post-evaluation live API checks; deterministic workflow, no additional Gemini cost."""
import sys,json
from pathlib import Path
from uuid import uuid4,UUID
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from smoke_multisource import request
from app.db.session import database_engine
from app.db.models import ConfidenceScore
from app.decision.policy import load_policy
from sqlalchemy import select
def main():
    health=request('/health/decision');policy=load_policy()
    assert health['active'] and health['policy_sha256']==policy['sha256'] and health['answer_threshold']==.85
    assert not health['validation_threshold_selected']
    results=[]
    for query,action in [('Xin chào','ANSWER'),('Giá bao nhiêu?','ASK_FOLLOW_UP'),('Tôi cần nói chuyện với nhân viên ngay.','HUMAN_HANDOFF')]:
        session=request('/api/v1/conversations',{});body=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=query)
        r=request('/api/v1/chat',body,session['session_token']);assert r['engine']=='decision_engine_v1' and r['action']==action
        assert r['confidence']['status']=='not_applicable' and r['confidence']['overall'] is None
        assert '_confidence_record' not in r and 'claims' not in r['decision']
        duplicate=request('/api/v1/chat',body,session['session_token']);assert duplicate['duplicate'] and duplicate['run_id']==r['run_id']
        messages=request(f'/api/v1/conversations/{session["conversation_id"]}/messages',token=session['session_token'])['messages']
        assert messages[-1]['decision']==r['decision'] and messages[-1]['confidence']==r['confidence']
        with database_engine().connect() as con:
            a=con.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(r['run_id']))).mappings().one()
            assert a['details']['decision']['final']==r['decision'] and a['status']=='not_applicable'
        results.append(dict(query=query,action=action,run_id=r['run_id'],status='passed',idempotency='passed',polling='passed'))
    report=dict(stage='M4.3',status='passed',checks=results,health=health,gemini_calls=0,scope='Post-study native API/persistence/unchanged policy checks; factual Gemini measurements are offline in the180-case study.')
    (ROOT/'reports/answerability_live_m4.3.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',checks=len(results))))
if __name__=='__main__':main()
