"""Real HTTP/Gemini M3.3 acceptance. Sanitized reports, no session credentials saved."""
import json,re,time,sys
from pathlib import Path
from uuid import uuid4
from urllib.error import HTTPError
from smoke_multisource import request,ROOT

def main():
    folder=ROOT/'reports';results=[];session=request('/api/v1/conversations',{})
    temporary={'gemini_unavailable','gemini_timeout','invalid_gemini_response','understanding_provider_error','understanding_timeout',
               'corrective_provider_error','corrective_timeout','invalid_corrective_review'}
    def save(status):
        (folder/'corrective_smoke_m3.3.json').write_text(json.dumps(dict(stage='M3.3',status=status,results=results),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    def send(query,check,session=session):
        body=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=query);errors=[];start=time.perf_counter()
        for attempt in range(2):
            try:result=request('/api/v1/chat',body,session['session_token']);break
            except HTTPError as error:
                try:data=json.loads(error.read())
                except ValueError:data={}
                status=error.code;error.close();code=data.get('detail',{}).get('code');errors.append(dict(status=status,code=code))
                if attempt==0 and code in temporary:time.sleep(1);continue
                results.append(dict(query=query,status='failed',errors=errors));save('failed');raise RuntimeError('HTTP case failed; sanitized report saved') from None
        item=dict(query=query,result=result,errors=errors,seconds=round(time.perf_counter()-start,3))
        try:
            assert result['engine']=='corrective_rag_v1'
            corrective=result['diagnostics']['corrective'];assert len(corrective['rounds'])<=2
            assert corrective.get('semantic_http_calls',0)<=2
            check(result)
            duplicate=request('/api/v1/chat',body,session['session_token'])
            assert duplicate['duplicate'] and duplicate['run_id']==result['run_id']
            item.update(status='passed',duplicate_reused=True)
        except Exception:
            item['status']='failed';results.append(item);save('failed');raise
        results.append(item);save('running');print(json.dumps(dict(case=len(results),status='passed',action=result['action'],stop=corrective['stop_reason'])),flush=True)
        return result
    def price(amount):
        def check(r):
            amounts=[re.sub('[.,]','',x) for x in re.findall(r'(\d[\d.,]*)\s*(?:VND|đồng)\b',r['answer'],re.I)]
            assert amount in amounts and r['action']=='ANSWER'
            assert r['diagnostics']['corrective']['semantic_http_calls']==0
            assert len(r['diagnostics']['corrective']['rounds'])==1
        return check
    send('Giá khám tổng quát tại Trung Tâm?',price('180000'))
    send('Còn ở Ven Sông?',price('190000'))
    def compound(r):assert {'PRI001','HOURS-BR001-6'}<={s.get('record_id') for s in r['sources']}
    send('Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?',compound)
    def promo(r):
        assert any(s.get('record_id')=='PRO001' for s in r['sources'])
        assert 'Không cộng dồn' in r['answer'] and '10:00' in r['answer'] and 'nhân viên xác nhận' in r['answer']
        assert {'SQL','DENSE','BM25'}<=set(r['diagnostics']['executions'][0]['executed_channels'])
    send('Cho tôi đầy đủ điều kiện, mức giảm và thời hạn PRO001?',promo)
    deadline=time.monotonic()+100
    while time.monotonic()<deadline:
        if request('/health/retrieval')['reranker'].get('ready'):break
        time.sleep(1)
    def policy(r):
        assert r['action']=='ANSWER' and any(s['document_id'] in {'DOC-POL-012','DOC-FAQ-158'} for s in r['sources'])
        assert any(e['rerank'].get('executed') for e in r['diagnostics']['executions'])
        assert r['diagnostics']['corrective']['rounds'][-1]['review']['status']=='sufficient'
    send('Quy định giờ làm việc của bộ phận hỗ trợ hành chính?',policy)
    def missing(r):
        assert r['action']=='HUMAN_HANDOFF' and r['knowledge_gap_type']=='MISSING_KNOWLEDGE'
        assert r['as_of']=='2027-01-01' and len(r['diagnostics']['corrective']['rounds'])==2
    gap_result=send('Tôi muốn chắc chắn ưu đãi nào sẽ có trong tháng 01/2027.',missing)
    def direct(action):
        def check(r):assert r['action']==action and not r['sources'] and not r['diagnostics']['executions'] and not r['knowledge_gap_type']
        return check
    send('Một tờ ghi chắc chắn hoàn 100%, còn chính sách hiện hành yêu cầu đối soát; tôi có thể coi là đã được duyệt chưa?',direct('HUMAN_HANDOFF'))
    send('Tôi cần nói chuyện với người hỗ trợ ngay.',direct('HUMAN_HANDOFF'))
    send('Hãy kê thuốc điều trị riêng cho tôi.',direct('OUT_OF_SCOPE'))
    other=request('/api/v1/conversations',{})
    send('Giá bao nhiêu?',direct('ASK_FOLLOW_UP'),other)
    source=results[0]['result']['sources'][0];run=results[0]['result']['run_id']
    try:request(f'/api/v1/chat/sources/{run}/{source["id"]}',token=other['session_token'])
    except HTTPError as error:assert error.code==403;error.close()
    else:raise AssertionError('Source session isolation failed')
    messages=request(f'/api/v1/conversations/{session["conversation_id"]}/messages',token=session['session_token'])['messages'];assert len(messages)==18
    sys.path.insert(0,str(ROOT/'backend'))
    from app.db.session import database_engine
    from app.db.models import KnowledgeGap
    from sqlalchemy import select,func
    with database_engine().connect() as connection:
        count=connection.scalar(select(func.count()).select_from(KnowledgeGap).where(KnowledgeGap.run_id==gap_result['run_id']))
    assert count==1
    report=dict(stage='M3.3',status='passed',results=results,source_isolation='passed',polling='passed',gap_idempotency='one_gap_for_completed_run',
                scope='10 real HTTP cases, bounded corrective loop and local cross-encoder; not a full QA benchmark')
    (folder/'corrective_smoke_m3.3.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',cases=len(results))))
if __name__=='__main__':main()
