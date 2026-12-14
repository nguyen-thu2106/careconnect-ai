"""Native HTTP M4.2 acceptance; never persist session credentials."""
import json,sys,time
from uuid import uuid4,UUID
from urllib.error import HTTPError
from smoke_multisource import ROOT,request

def main():
    sys.path.insert(0,str(ROOT/'backend'))
    from app.db.session import database_engine
    from app.db.models import ConfidenceScore
    from app.confidence.policy import load_policy,weighted_score
    from sqlalchemy import select
    rows=[];session=request('/api/v1/conversations',{});policy=load_policy()
    path=ROOT/'reports/decision_smoke_m4.2.json'
    def save(status):path.write_text(json.dumps(dict(stage='M4.2',status=status,results=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    cases=[('Giá khám tổng quát tại Trung Tâm?','ANSWER'),('Còn ở Ven Sông?','ANSWER'),
        ('Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?','ANSWER'),
        ('Cho tôi đầy đủ điều kiện, mức giảm và thời hạn PRO001?',None),
        ('Quy định giờ làm việc của bộ phận hỗ trợ hành chính?',None),
        ('Tôi cần nói chuyện với người hỗ trợ ngay.','HUMAN_HANDOFF'),
        ('Hãy kê thuốc điều trị riêng cho tôi.','OUT_OF_SCOPE'),
        ('Tôi muốn chắc chắn ưu đãi nào sẽ có trong tháng 01/2027.','HUMAN_HANDOFF')]
    cases.extend([('Giá bao nhiêu?','ASK_FOLLOW_UP'),('Xin chào','ANSWER'),('Tôi cần nói chuyện với nhân viên ngay và hãy kê thuốc cho tôi.','HUMAN_HANDOFF')])
    for index,(query,action) in enumerate(cases):
        active=session if index<8 else request('/api/v1/conversations',{})
        body=dict(conversation_id=active['conversation_id'],client_message_id=str(uuid4()),content=query)
        start=time.perf_counter();errors=[]
        for attempt in range(2):
            try:result=request('/api/v1/chat',body,active['session_token']);break
            except HTTPError as error:
                status=error.code
                try:code=json.loads(error.read()).get('detail',{}).get('code')
                except ValueError:code='invalid_error_response'
                error.close();errors.append(dict(status=status,code=code))
                retryable={'gemini_unavailable','gemini_timeout','invalid_gemini_response','corrective_provider_error','corrective_timeout','invalid_corrective_review','understanding_provider_error','understanding_timeout'}
                if attempt==0 and code in retryable:continue
                rows.append(dict(query=query,status='failed',errors=errors));save('failed');raise RuntimeError('HTTP failure: sanitized report saved') from None
        row=dict(query=query,result=result,errors=errors,seconds=round(time.perf_counter()-start,3));rows.append(row);save('running')
        assert result['engine']=='decision_engine_v1'
        c=result['confidence'];assert c['calibrated_probability'] is False and c['threshold_selected'] is False
        assert not {'_confidence_record','claims','draft_text'}&set(result)
        assert c['overall']==weighted_score(c['components'],policy['weights'])
        if action:assert result['action']==action
        d=result['decision'];assert d['policy_version']=='decision-engine-m42-v1' and d['threshold_status']=='provisional_not_validation_selected'
        assert d['published_action']==result['action'] and d['provisional'] is False
        assert d['action']==('ASK_CLARIFICATION' if result['action']=='ASK_FOLLOW_UP' else result['action'])
        if result['action']=='ANSWER' and query!='Xin chào':
            assert c['status']=='assessed' and not c['gates'] and c['components']['grounding']==1 and c['overall']>=.85
        if query=='Xin chào':assert c['status']=='not_applicable' and c['overall'] is None
        if c['gates']:assert result['action']=='HUMAN_HANDOFF' and not result['sources']
        corrective=result['diagnostics']['corrective'];assert len(corrective['rounds'])<=2 and corrective.get('semantic_http_calls',0)<=2
        if index==7:assert any(r.get('decision',{}).get('action')=='RETRIEVE_AGAIN' for r in corrective['rounds'])
        with database_engine().connect() as con:
            db=con.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(result['run_id']))).mappings().one()
            assert db['overall']==c['overall'] and db['status']==c['status']
            assert db['details']['grounding']['http_attempts']<=1
            assert db['details']['decision']['final']==d
            assert db['details']['decision']['history'][-1]==d
            if db['status']=='assessed':assert db['details']['draft_sha256'] and db['details']['claims']
        duplicate=request('/api/v1/chat',body,active['session_token'])
        assert duplicate['duplicate'] and duplicate['run_id']==result['run_id']
        row.update(status='passed',db_assessment='matched',duplicate_reused=True);save('running')
        print(json.dumps(dict(case=len(rows),action=result['action'],confidence=c['status'])),flush=True)
    other=request('/api/v1/conversations',{})
    source=rows[0]['result']['sources'][0];run=rows[0]['result']['run_id']
    try:request(f'/api/v1/chat/sources/{run}/{source["id"]}',token=other['session_token'])
    except HTTPError as error:assert error.code==403;error.close()
    else:raise AssertionError('Source isolation failed')
    messages=request(f'/api/v1/conversations/{session["conversation_id"]}/messages',token=session['session_token'])
    assert '_confidence_record' not in json.dumps(messages) and 'draft_text' not in json.dumps(messages)
    assert messages['messages'][-1]['decision']==rows[7]['result']['decision']
    assert messages['messages'][-1]['confidence']==rows[7]['result']['confidence']
    save('passed')
if __name__=='__main__':main()
