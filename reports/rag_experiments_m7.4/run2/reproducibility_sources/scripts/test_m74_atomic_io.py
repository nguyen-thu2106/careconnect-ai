import json,tempfile,threading,unittest
from pathlib import Path
from m74_io import write_atomic,read_consistent

class AtomicJournalTest(unittest.TestCase):
    def test_concurrent_reader_never_observes_partial_json(self):
        with tempfile.TemporaryDirectory(prefix='careconnect-m74-io-') as directory:
            path=Path(directory)/'state.json';write_atomic(path,{'sequence':0,'payload':'x'*16000})
            stop=threading.Event();errors=[];reads=[]
            def reader():
                while not stop.is_set():
                    try:
                        value=read_consistent(path);reads.append(value['sequence'])
                        if len(value['payload'])!=16000:errors.append('partial payload')
                    except Exception as exc:errors.append(type(exc).__name__)
            thread=threading.Thread(target=reader);thread.start()
            try:
                for i in range(1,101):write_atomic(path,{'sequence':i,'payload':'x'*16000})
            finally:stop.set();thread.join()
            self.assertTrue(reads);self.assertFalse(errors);self.assertEqual(json.loads(path.read_text())['sequence'],100)

if __name__=='__main__':unittest.main()
