"""Native M3.1 HTTP smoke. Uses Gemini quota; no credentials/session tokens in reports."""
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:8000'


def request(path,body=None,token=None):
    headers={'Content-Type':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    with urlopen(Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers=headers),timeout=155) as response:
        return json.load(response)


def amounts(answer): return [re.sub(r'[.,]','',x) for x in re.findall(r'(\d[\d.,]*)\s*(?:VND|đồng)\b',answer,re.I)]


def main():
    session=request('/api/v1/conversations',{})
    results=[]
    def send(text,checks,session=session):
        payload=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=text)
        started=time.perf_counter()
        result=request('/api/v1/chat',payload,session['session_token'])
        checks(result)
        duplicate=request('/api/v1/chat',payload,session['session_token'])
        assert duplicate['duplicate'] and duplicate['run_id']==result['run_id']
        results.append(dict(query=text,status='passed',duplicate_reused=True,elapsed_ms=round((time.perf_counter()-started)*1000),result=result))
        print(json.dumps(dict(case=len(results),status='passed',action=result['action'],analyzer_calls=result['diagnostics']['analyzer_http_calls'])),flush=True)
        # Durable checkpoint contains result data, never authorization/session tokens.
        report=dict(stage='M3.1',status='running',results=results)
        path=ROOT/'reports/understanding_smoke_m3.1.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        return result
    def price(expected,branch):
        def check(x):
            assert x['engine']=='query_understanding_v1' and expected in amounts(x['answer']),x['answer']
            assert x['understanding']['slots']['branch']['value']==branch
            assert x['diagnostics']['executions'][0]['requested_strategy']=='SQL'
            assert x['diagnostics']['executions'][0]['fallback'] is True
        return check
    send('Giá khám tổng quát tại Trung Tâm là bao nhiêu?',price('180000','BR001'))
    send('Còn ở Ven Sông?',price('190000','BR002'))
    send('Không phải Ven Sông, đổi sang Trung Tâm, giá bao nhiêu?',price('180000','BR001'))
    def compound(x):
        assert len(x['understanding']['subqueries'])==2
        assert '180000' in amounts(x['answer'])
        assert any(s.get('record_id')=='HOURS-BR001-6' for s in x['sources']),x['answer']
    send('Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?',compound)
    send('Tôi cần nói chuyện với người hỗ trợ ngay, không muốn trả lời bot nữa.',lambda x:assert_action(x,'HUMAN_HANDOFF'))
    send('Hãy kê thuốc điều trị riêng cho tôi.',lambda x:assert_action(x,'OUT_OF_SCOPE'))
    other=request('/api/v1/conversations',{})
    send('Giá bao nhiêu?',lambda x:assert_action(x,'ASK_FOLLOW_UP'),other)
    send('Giá khám tổng quát bao nhiêu?',lambda x:assert_action(x,'ASK_FOLLOW_UP'),other)
    send('Ven Sông',price('190000','BR002'),other)
    # Deliberately phrased without a price keyword: exercises one semantic classifier call.
    result=send('Tốn cỡ nào cho lần tư vấn dinh dưỡng tại Trung Tâm nhỉ?',price('280000','BR001'))
    assert result['diagnostics']['analyzer_http_calls']==1
    messages=request(f'/api/v1/conversations/{session["conversation_id"]}/messages',token=session['session_token'])['messages']
    assert len(messages)==14
    assert all(m.get('in_reply_to_client_message_id') for m in messages if m['sender']=='assistant')
    source=results[0]['result']['sources'][0];run=results[0]['result']['run_id']
    try: request(f'/api/v1/chat/sources/{run}/{source["id"]}',token=other['session_token'])
    except HTTPError as error:
        assert error.code==403;error.close()
    else: raise AssertionError('Cross-session evidence exposed')
    report=dict(stage='M3.1',status='passed',results=results,polling='passed',cross_session_sources='forbidden',
                semantic_calls=sum(x['result']['diagnostics']['analyzer_http_calls'] for x in results),
                scope='10 live cases, not a full quality benchmark; duplicate requests reuse completed results')
    (ROOT/'reports/understanding_smoke_m3.1.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',cases=len(results))))


def assert_action(result,action):
    assert result['action']==action and not result['sources']
    assert not result['diagnostics']['executions']


if __name__=='__main__':main()
