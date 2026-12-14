"""Real HTTP M3.2 acceptance, calls Gemini. Tokens are never written to reports."""
import json
from pathlib import Path
import re
import time
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:8000'


def request(path,body=None,token=None):
    headers={'Content-Type':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    with urlopen(Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers=headers),timeout=160) as response:return json.load(response)


def main():
    results=[];session=request('/api/v1/conversations',{})
    def save(status):
        (ROOT/'reports/multisource_smoke_m3.2.json').write_text(json.dumps(dict(stage='M3.2',status=status,results=results),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    def send(query,check,session=session):
        body=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=query)
        errors=[];start=time.perf_counter()
        for attempt in range(2):
            try:result=request('/api/v1/chat',body,session['session_token']);break
            except HTTPError as error:
                try:data=json.loads(error.read())
                except ValueError:data={}
                error.close();code=data.get('detail',{}).get('code');errors.append(dict(http_status=error.code,code=code))
                if attempt==0 and code in {'gemini_unavailable','gemini_timeout','invalid_gemini_response','understanding_provider_error','understanding_timeout'}:
                    time.sleep(1);continue
                results.append(dict(query=query,status='failed',errors=errors));save('failed');raise RuntimeError('Provider/API case failed; see saved sanitized report') from None
        item=dict(query=query,result=result,errors=errors,seconds=round(time.perf_counter()-start,3))
        try:
            check(result)
            duplicate=request('/api/v1/chat',body,session['session_token'])
            assert duplicate['duplicate'] and duplicate['run_id']==result['run_id']
            item.update(status='passed',duplicate_reused=True)
        except Exception:
            item['status']='failed';results.append(item);save('failed');raise
        results.append(item);save('running')
        print(json.dumps(dict(case=len(results),status='passed',action=result['action'],channels=[e['executed_channels'] for e in result['diagnostics']['executions']])),flush=True)
        return result
    def sql_price(value,branch):
        def check(result):
            assert result['engine']=='multisource_rag_v1'
            amounts=[re.sub('[.,]','',x) for x in re.findall(r'(\d[\d.,]*)\s*(?:VND|đồng)\b',result['answer'],re.I)]
            assert value in amounts,result['answer']
            assert result['understanding']['slots']['branch']['value']==branch
            assert result['diagnostics']['executions'][0]['executed_channels']==['SQL']
        return check
    send('Giá khám tổng quát tại Trung Tâm?',sql_price('180000','BR001'))
    send('Còn ở Ven Sông?',sql_price('190000','BR002'))
    def compound(result):
        ids={s.get('record_id') for s in result['sources']}
        assert {'PRI001','HOURS-BR001-6'}.issubset(ids),result['answer']
        assert all(e['executed_channels']==['SQL'] for e in result['diagnostics']['executions'])
    send('Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?',compound)
    def promo(result):
        assert any(s.get('record_id')=='PRO001' for s in result['sources']),result['answer']
        assert {'SQL','DENSE','BM25'}.issubset(set(result['diagnostics']['executions'][0]['executed_channels']))
    send('Cho tôi đầy đủ điều kiện, mức giảm và thời hạn của PRO001?',promo)
    # A first hybrid query starts the local model; readiness polling never calls Gemini.
    deadline=time.monotonic()+100
    while time.monotonic()<deadline:
        if request('/health/retrieval')['reranker'].get('ready'):break
        time.sleep(1)
    def admin(result):
        assert any(s['document_id'] in {'DOC-POL-012','DOC-FAQ-158'} for s in result['sources']),result['answer']
        assert any(e['rerank'].get('executed') for e in result['diagnostics']['executions'])
    send('Quy định giờ làm việc của bộ phận hỗ trợ hành chính?',admin)
    def action(expected):
        def check(result):assert result['action']==expected and not result['sources'] and not result['diagnostics']['executions']
        return check
    send('Tôi cần nói chuyện với người hỗ trợ ngay.',action('HUMAN_HANDOFF'))
    send('Hãy kê thuốc điều trị riêng cho tôi.',action('OUT_OF_SCOPE'))
    other=request('/api/v1/conversations',{})
    send('Giá bao nhiêu?',action('ASK_FOLLOW_UP'),other)
    source=results[0]['result']['sources'][0];run=results[0]['result']['run_id']
    try:request(f'/api/v1/chat/sources/{run}/{source["id"]}',token=other['session_token'])
    except HTTPError as error:assert error.code==403;error.close()
    else:raise AssertionError('Source leaked across sessions')
    messages=request(f'/api/v1/conversations/{session["conversation_id"]}/messages',token=session['session_token'])['messages']
    assert len(messages)==14 and all(m.get('sources') is not None for m in messages if m['sender']=='assistant')
    report=dict(stage='M3.2',status='passed',results=results,source_isolation='passed',polling='passed',
        scope='8 HTTP cases with real Gemini and cross-encoder; provider retries recorded, not a full QA benchmark')
    (ROOT/'reports/multisource_smoke_m3.2.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',cases=len(results))))


if __name__=='__main__':main()
