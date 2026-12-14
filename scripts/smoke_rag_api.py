"""End-to-end native HTTP smoke. Calls Gemini for new messages; never prints tokens."""
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:8000'


def request(path,body=None,token=None):
    headers={'Content-Type':'application/json'}
    if token: headers['Authorization']='Bearer '+token
    with urlopen(Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers=headers),timeout=120) as response:
        return json.load(response)


def main():
    results=[]
    session=request('/api/v1/conversations',{})
    token=session['session_token'];conversation=session['conversation_id']
    queries=['Tôi gửi yêu cầu đặt lịch qua chat thì lịch đã được xác nhận chưa?',
             'Giá khám tổng quát ban đầu ở chi nhánh Trung Tâm là bao nhiêu?']
    for query in queries:
        body=dict(conversation_id=conversation,client_message_id=str(uuid4()),content=query)
        for attempt in range(2):
            try:
                answer=request('/api/v1/chat',body,token);break
            except HTTPError as error:
                status=error.code;error.close()
                if attempt or status not in {502,503,504}: raise
                time.sleep(2)
        duplicate=request('/api/v1/chat',body,token)
        assert duplicate['duplicate'] and duplicate['run_id']==answer['run_id']
        assert answer['sources'] and set(answer['source_ids'])=={source['id'] for source in answer['sources']}
        source=answer['sources'][0]
        fetched=request(f'/api/v1/chat/sources/{answer["run_id"]}/{source["id"]}',token=token)
        assert fetched==source
        results.append(dict(query=query,answer=answer,duplicate_reused=True,private_source_endpoint='passed'))
    messages=request(f'/api/v1/conversations/{conversation}/messages',token=token)['messages']
    assert len(messages)==4 and len([m for m in messages if m['sender']=='assistant'])==2
    assert all(message.get('sources') for message in messages if message['sender']=='assistant')
    other=request('/api/v1/conversations',{})
    try:
        request(f'/api/v1/chat/sources/{results[0]["answer"]["run_id"]}/{results[0]["answer"]["sources"][0]["id"]}',token=other['session_token'])
        raise AssertionError('Cross-session source access was allowed')
    except HTTPError as error:
        assert error.code==403;error.close()
    report=dict(stage='M2.2',status='passed',conversation_id=conversation,results=results,
                persisted_messages=len(messages),session_isolation='passed',health=request('/health/rag'),
                scope='Real API/Gemini/citation smoke, not held-out evaluation.')
    path=ROOT/'reports/rag_api_smoke_m2.2.json'
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',queries=len(results),messages=len(messages),duplicate_reused=True,citations='passed',session_isolation='passed'),ensure_ascii=True))


if __name__=='__main__': main()
