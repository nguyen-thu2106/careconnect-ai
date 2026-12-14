"""Opt-in local native test runner with an outbound socket guard. No external provider access."""
import argparse,ipaddress,os,socket,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser();p.add_argument('--native',action='store_true',help='Use isolated careconnect_test schemas and owned temporary Qdrant collections.');args=p.parse_args()
    os.environ['KNOWLEDGE_WORKER_ENABLED']='false'
    if args.native:
        for flag in ['RUN_ADMIN_TESTS','RUN_RAG_TESTS','RUN_DATABASE_TESTS','RUN_MULTISOURCE_TESTS','RUN_INDEXING_TESTS','RUN_UPDATE_TESTS']:os.environ[flag]='1'
    original=socket.socket.connect
    def guarded(sock,address):
        if isinstance(address,tuple):
            try:allowed=ipaddress.ip_address(address[0]).is_loopback
            except ValueError:allowed=address[0]=='localhost'
            if not allowed:raise OSError('Release test runner blocks external network access.')
        return original(sock,address)
    socket.socket.connect=guarded
    sys.path.insert(0,str(ROOT/'backend'));os.chdir(ROOT/'backend')
    try:
        suite=unittest.defaultTestLoader.discover(str(ROOT/'backend/tests'))
        result=unittest.TextTestRunner(verbosity=2).run(suite)
    finally:socket.socket.connect=original
    return 0 if result.wasSuccessful() else 1
if __name__=='__main__':sys.exit(main())
