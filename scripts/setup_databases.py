"""Bootstrap project-owned PostgreSQL and Qdrant on Windows, without Docker.

Run with backend/.venv/Scripts/python.exe scripts/setup_databases.py.
Existing PostgreSQL services/clusters are never edited.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from urllib.error import HTTPError
import zipfile

from dotenv import dotenv_values, set_key
import psycopg
from psycopg import sql
from sqlalchemy import URL

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.local'
ENV = ROOT / '.env'
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
VERSION = '1.20.3'
DIGEST = '209ccb4f18e78d3b04f8b180658a6b9977261f4745a0f2bafc1425fe400c99b5'


def save(name, value):
    set_key(ENV, name, str(value), quote_mode='always')


def occupied(port):
    with socket.socket() as sock:
        return sock.connect_ex(('127.0.0.1', port)) == 0


def setup_postgres():
    values = dotenv_values(ENV)
    bindir = Path(values.get('POSTGRES_BIN_DIR') or 'D:/PostgreSQL/17/bin')
    cluster = LOCAL / 'postgres'
    cluster.mkdir(parents=True, exist_ok=True)
    pg_ctl = bindir / 'pg_ctl.exe'
    if not pg_ctl.is_file():
        raise RuntimeError('Set POSTGRES_BIN_DIR in .env to your PostgreSQL bin directory.')
    if not (cluster / 'PG_VERSION').exists():
        if occupied(5433):
            raise RuntimeError('Port 5433 is already in use; no existing cluster was modified.')
        if any(cluster.iterdir()):
            raise RuntimeError('PostgreSQL directory is not empty; inspect it before retrying setup.')
        admin_password = secrets.token_urlsafe(32)
        admin_url = URL.create('postgresql+psycopg', username='careconnect_admin', password=admin_password,
                               host='127.0.0.1', port=5433, database='postgres')
        # Save first so the generated password remains recoverable if bootstrap is interrupted.
        save('DATABASE_ADMIN_URL', admin_url.render_as_string(hide_password=False))
        password_file = LOCAL / 'initdb-password.txt'
        password_file.write_text(admin_password, encoding='utf-8')
        try:
            subprocess.run([str(bindir/'initdb.exe'), '-D', str(cluster), '-U', 'careconnect_admin',
                            '--pwfile', str(password_file), '--auth=scram-sha-256', '--encoding=UTF8', '--locale=C'],
                           check=True, creationflags=FLAGS, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            password_file.unlink(missing_ok=True)
    values = dotenv_values(ENV)
    if not values.get('DATABASE_ADMIN_URL'):
        raise RuntimeError('Project cluster exists but DATABASE_ADMIN_URL is missing; restore .env.')
    status = subprocess.run([str(pg_ctl), '-D', str(cluster), 'status'], creationflags=FLAGS,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if status.returncode:
        if occupied(5433):
            raise RuntimeError('Port 5433 belongs to another process; it was not stopped.')
        subprocess.run([str(pg_ctl), '-D', str(cluster), '-l', str(LOCAL/'postgres.log'),
                        '-o', '-h 127.0.0.1 -p 5433', '-w', 'start'], check=True,
                       creationflags=FLAGS, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    from sqlalchemy.engine import make_url
    admin = make_url(values['DATABASE_ADMIN_URL'])
    with psycopg.connect(host=admin.host, port=admin.port, user=admin.username, password=admin.password,
                         dbname='postgres', autocommit=True) as connection:
        role = connection.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', ('careconnect_app',)).fetchone()
        app_url = values.get('DATABASE_URL')
        if not role:
            password = secrets.token_urlsafe(32)
            app = URL.create('postgresql+psycopg', username='careconnect_app', password=password,
                             host='127.0.0.1', port=5433, database='careconnect')
            save('DATABASE_URL', app.render_as_string(hide_password=False))
            save('TEST_DATABASE_URL', app.set(database='careconnect_test').render_as_string(hide_password=False))
            # Parameters for values, composable SQL for SQL identifiers; no interpolated secrets.
            connection.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}').format(
                sql.Identifier('careconnect_app'), sql.Literal(password)))
        elif not app_url:
            raise RuntimeError('Application role exists but DATABASE_URL is missing; restore .env.')
        for name in ('careconnect', 'careconnect_test'):
            if not connection.execute('SELECT 1 FROM pg_database WHERE datname=%s', (name,)).fetchone():
                connection.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(name), sql.Identifier('careconnect_app')))
    save('POSTGRES_BIN_DIR', str(bindir))
    save('SCM_STORAGE', 'postgres')
    print('PostgreSQL: project cluster ready on 127.0.0.1:5433; app and test databases ready.')


def setup_qdrant():
    directory = LOCAL / 'qdrant'
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / f'qdrant-v{VERSION}.zip'
    if not archive.exists():
        url = f'https://github.com/qdrant/qdrant/releases/download/v{VERSION}/qdrant-x86_64-pc-windows-msvc.zip'
        with urllib.request.urlopen(url, timeout=60) as response, archive.open('wb') as output:
            while chunk := response.read(1024*1024):
                output.write(chunk)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise RuntimeError('Qdrant archive checksum mismatch; executable was not run.')
    if not (directory/'qdrant.exe').exists():
        with zipfile.ZipFile(archive) as bundle:
            if any(not (directory/item.filename).resolve().is_relative_to(directory.resolve()) for item in bundle.infolist()):
                raise RuntimeError('Unsafe archive member')
            bundle.extractall(directory)
    values = dotenv_values(ENV)
    key = values.get('QDRANT_API_KEY') or secrets.token_urlsafe(32)
    save('QDRANT_URL', 'http://127.0.0.1:6333')
    save('QDRANT_API_KEY', key)
    save('QDRANT_COLLECTION', 'clinic_knowledge')
    config = {
        'storage': {'storage_path': str(directory/'storage'), 'snapshots_path': str(directory/'snapshots')},
        'service': {'host': '127.0.0.1', 'http_port': 6333, 'grpc_port': 6334, 'api_key': key},
        'telemetry_disabled': True,
    }
    # The Windows build discovers YAML config files; JSON syntax is valid YAML.
    configuration = directory/'local-config.yaml'
    if not occupied(6333):
        configuration.write_text(json.dumps(config), encoding='utf-8')
        if occupied(6334):
            raise RuntimeError('Port 6334 is occupied; no process was stopped.')
        with (directory/'qdrant.log').open('ab') as log:
            subprocess.Popen([str(directory/'qdrant.exe'), '--config-path', configuration.as_posix(), '--disable-telemetry'], cwd=directory,
                             stdout=log, stderr=log, creationflags=FLAGS, close_fds=True)
        for _ in range(100):
            if occupied(6333):
                break
            time.sleep(.1)
        else:
            raise RuntimeError('Qdrant did not start; inspect .local/qdrant/qdrant.log.')
    request = urllib.request.Request('http://127.0.0.1:6333/collections', headers={'api-key': key})
    with urllib.request.urlopen(request, timeout=5) as response:
        if response.status != 200:
            raise RuntimeError('Qdrant authentication failed.')
    try:
        urllib.request.urlopen('http://127.0.0.1:6333/collections', timeout=3).close()
    except HTTPError as error:
        if error.code not in (401, 403):
            raise RuntimeError('Unexpected Qdrant authentication response.') from None
    else:
        raise RuntimeError('Qdrant does not require its configured API key. Inspect server configuration.')
    print('Qdrant: native Windows server ready on 127.0.0.1:6333, API key enabled.')


if __name__ == '__main__':
    LOCAL.mkdir(exist_ok=True)
    try:
        setup_postgres()
        setup_qdrant()
    except RuntimeError as error:
        print('Database setup failed: '+str(error), file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        # Connection exceptions may contain credentials; never dump raw exceptions.
        print('Database setup failed ('+type(error).__name__+'). Check native binaries, ports and .local service logs; credentials were not printed.', file=sys.stderr)
        sys.exit(1)
