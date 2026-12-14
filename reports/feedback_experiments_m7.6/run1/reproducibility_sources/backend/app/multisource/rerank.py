"""Bounded local cross-encoder worker; timeout never leaves inference running in the API thread."""
import atexit
import hashlib
import json
import multiprocessing
from pathlib import Path
import threading
import time

from app.config import ENV_FILE,environment_value
from app.multisource.evidence import parent_text


def _worker(connection,path,spec):
    try:
        import numpy as np
        import torch
        import psutil
        from sentence_transformers import CrossEncoder
        start=time.perf_counter();torch.set_num_threads(spec['cpu_threads'])
        model=CrossEncoder(path,device='cpu',max_length=spec['max_length'],trust_remote_code=False,local_files_only=True,
            model_kwargs={'low_cpu_mem_usage':True})
        model.model=torch.ao.quantization.quantize_dynamic(model.model,{torch.nn.Linear},dtype=torch.qint8,inplace=True)
        model.model.eval()
        connection.send(dict(ready=True,load_ms=round((time.perf_counter()-start)*1000),rss_mib=round(psutil.Process().memory_info().rss/1048576,1),quantization=spec['quantization']))
        while True:
            pairs=connection.recv()
            if pairs is None:break
            start=time.perf_counter()
            with torch.inference_mode():
                scores=model.predict(pairs,batch_size=spec['batch_size'],show_progress_bar=False,activation_fn=torch.nn.Identity(),convert_to_numpy=True)
            scores=np.asarray(scores).reshape(-1)
            connection.send(dict(scores=[float(x) for x in scores],inference_ms=round((time.perf_counter()-start)*1000),rss_mib=round(psutil.Process().memory_info().rss/1048576,1)))
    except (EOFError,BrokenPipeError):pass
    except Exception as error:
        try:connection.send(dict(error_type=type(error).__name__))
        except (OSError,EOFError):pass
    finally:connection.close()


class CrossEncoderReranker:
    def __init__(self):
        self.spec=json.loads((ENV_FILE.parent/'config/reranker_model.json').read_text(encoding='utf-8'))
        self.path=ENV_FILE.parent/'.local/models/bge-reranker-v2-m3'/self.spec['revision']
        self._lock=threading.RLock();self.process=None;self.connection=None;self.info={};self.cooldown=0
        atexit.register(self.close)

    def close(self):
        if self.process is not None:
            if self.process.is_alive():self.process.terminate()
            self.process.join(timeout=3)
        if self.connection is not None:self.connection.close()
        self.process=None;self.connection=None;self.info={}

    def warm(self,timeout=0):
        if self.info.get('ready'):return True
        if time.monotonic()<self.cooldown:self.info={'reason':'cooldown'};return False
        if self.process is None:
            weights=self.path/'model.safetensors';provenance=self.path/'careconnect_model.json'
            if not weights.exists() or not provenance.exists():self.info={'reason':'model_not_installed'};return False
            manifest=json.loads(provenance.read_text())
            if manifest.get('revision')!=self.spec['revision'] or manifest.get('files_sha256',{}).get('model.safetensors')!=self.spec['weights_sha256']:
                self.info={'reason':'model_provenance_mismatch'};return False
            ctx=multiprocessing.get_context('spawn');parent,child=ctx.Pipe()
            self.connection=parent;self.process=ctx.Process(target=_worker,args=(child,str(self.path),self.spec),daemon=True)
            self.process.start();child.close()
        if self.connection.poll(timeout):
            try:info=self.connection.recv()
            except (OSError,EOFError):
                self.close();self.cooldown=time.monotonic()+60;self.info={'reason':'worker_unavailable'};return False
            if info.get('ready'):self.info=info;return True
            self.close();self.cooldown=time.monotonic()+60;self.info=dict(reason='worker_load_failed',**info);return False
        self.info={'reason':'warming'}
        return False

    def rank(self,query,candidates,view,limit,timeout=20):
        import math
        if environment_value('RERANK_ENABLED','true').lower() not in {'true','false'}:raise ValueError('RERANK_ENABLED must be true/false')
        if environment_value('RERANK_ENABLED','true').lower()=='false':return candidates,dict(executed=False,reason='disabled',fallback='rrf')
        if not candidates or limit<=0:return candidates,dict(executed=False,reason='no_candidates_or_budget',fallback='rrf')
        if not self._lock.acquire(timeout=0.1):return candidates,dict(executed=False,reason='reranker_busy',fallback='rrf')
        try:
            if not self.warm():return candidates,dict(executed=False,reason=self.info.get('reason','warming'),fallback='rrf')
            selected=candidates[:limit]
            pairs=[(query,parent_text(view,x.hit.document_id)) for x in selected]
            self.connection.send(pairs)
            if not self.connection.poll(timeout):
                self.close();self.cooldown=time.monotonic()+60
                return candidates,dict(executed=False,reason='rerank_timeout',fallback='rrf')
            result=self.connection.recv();scores=result.get('scores',[])
            if len(scores)!=len(selected) or any(not math.isfinite(x) for x in scores):
                self.close();return candidates,dict(executed=False,reason='invalid_rerank_response',fallback='rrf')
            for item,score in zip(selected,scores):item.rerank_score=score
            selected.sort(key=lambda x:(-x.rerank_score,-x.rrf_score,x.hit.chunk_id))
            return selected+candidates[limit:],dict(executed=True,model=self.spec['model_id'],revision=self.spec['revision'],
                candidates=len(selected),max_length=self.spec['max_length'],quantization=self.spec['quantization'],
                **result,worker_load_ms=self.info['load_ms'])
        except (OSError,EOFError,BrokenPipeError):
            self.close();self.cooldown=time.monotonic()+60
            return candidates,dict(executed=False,reason='worker_unavailable',fallback='rrf')
        finally:self._lock.release()
