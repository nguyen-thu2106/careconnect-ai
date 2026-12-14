"""Restart only project-owned databases and a disposable backend; verify durability.

Run after setup/migrations. The currently open frontend/backend need not be stopped.
Uses synthetic messages/vectors and deletes only its own probe rows/collection.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from app.db.check import qdrant_client
from app.db.models import Conversation
from app.db.session import database_engine
from qdrant_client import models
from sqlalchemy import delete

FLAGS = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0


def main():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    process = None
    conversation_id = None
    collection = '__careconnect_restart_'+uuid4().hex
    vector_created = False
    log_path = ROOT/'.run/persistence-backend.log'
    log_path.parent.mkdir(exist_ok=True)

    def start_backend():
        with log_path.open('ab') as log:
            child = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(port)],
                                     cwd=ROOT/'backend', stdout=log, stderr=log, creationflags=FLAGS)
        deadline = time.monotonic()+25
        while time.monotonic() < deadline:
            try:
                with urlopen(base+'/health/ready', timeout=2) as response:
                    if response.status == 200:
                        return child
            except (URLError, TimeoutError, OSError):
                time.sleep(.2)
        child.terminate()
        child.wait(timeout=10)
        raise RuntimeError('Disposable backend did not become ready.')

    def request(path, token=None, payload=None, method=None):
        headers = {'Content-Type':'application/json'}
        if token:
            headers['Authorization'] = 'Bearer '+token
        body = json.dumps(payload).encode() if payload is not None else None
        with urlopen(Request(base+path, data=body, headers=headers, method=method), timeout=5) as response:
            return json.load(response)

    try:
        process = start_backend()
        session = request('/api/v1/conversations', method='POST')
        conversation_id = session['conversation_id']
        token = session['session_token']
        path = f'/api/v1/conversations/{conversation_id}/messages'
        payload = {'client_message_id': str(uuid4()), 'content':'Kiểm tra dữ liệu giữ lại sau restart M1.2'}
        request(path, token, payload)
        with closing(qdrant_client()) as client:
            client.create_collection(collection, vectors_config=models.VectorParams(size=3, distance=models.Distance.COSINE))
            vector_created = True
            client.upsert(collection, points=[models.PointStruct(id=1, vector=[1.,0.,0.])], wait=True)
        process.terminate()
        process.wait(timeout=10)
        process = None
        subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/stop-databases.ps1')], check=True, creationflags=FLAGS)
        subprocess.run([sys.executable,str(ROOT/'scripts/setup_databases.py')], check=True, creationflags=FLAGS)
        process = start_backend()
        result = request(path+'?after_id=0', token)
        assert len(result['messages']) == 2 and result['messages'][0]['content'] == payload['content']
        assert request(path, token, payload)['duplicate'] is True
        assert len(request(path+'?after_id=0', token)['messages']) == 2
        with closing(qdrant_client()) as client:
            assert client.query_points(collection, query=[1.,0.,0.], limit=1).points[0].id == 1
        print('PASS: PostgreSQL conversation, token authorization and idempotency survive database/backend restart.')
        print('PASS: Qdrant vector survives native server restart.')
    finally:
        if process is not None:
            process.terminate()
            process.wait(timeout=10)
        if vector_created:
            with closing(qdrant_client()) as client:
                client.delete_collection(collection)
        if conversation_id:
            with database_engine().begin() as connection:
                connection.execute(delete(Conversation).where(Conversation.conversation_id == conversation_id))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Persistence verification failed: '+type(error).__name__+'. Check .run/persistence-backend.log; credentials were not printed.', file=sys.stderr)
        sys.exit(1)
