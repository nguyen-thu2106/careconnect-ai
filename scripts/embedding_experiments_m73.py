"""M7.3 isolated, exact dense retrieval benchmark. No application settings are mutated."""
import os
for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[key]='2'
os.environ['HF_HUB_OFFLINE']='1';os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
import argparse,hashlib,importlib.metadata,json,math,platform,sys,threading,time
from collections import Counter
from pathlib import Path
import numpy as np
import psutil
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
DATA=ROOT/'evaluation/m7.2/v1';OUT=ROOT/'reports/embedding_experiments_m7.3';LOCAL=ROOT/'.run/embedding_m73'
METRICS=['recall_at_5','mrr_at_10','ndcg_at_10']
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        while block:=f.read(8*1024*1024):h.update(block)
    return h.hexdigest()
def metrics(ranked,groups,grades):
    if not groups:raise ValueError('Empty gold has no recall denominator')
    positions=[next((i+1 for i,k in enumerate(ranked[:10]) if k in group),None) for group in groups]
    recall=sum(p is not None and p<=5 for p in positions)/len(groups)
    mrr=1/min(p for p in positions if p is not None) if any(p is not None for p in positions) else 0.
    gain=lambda g:2**g-1
    dcg=sum(gain(grades.get(key,0))/math.log2(i+2) for i,key in enumerate(ranked[:10]))
    ideal=sum(gain(g)/math.log2(i+2) for i,g in enumerate(sorted(grades.values(),reverse=True)[:10]))
    return dict(recall_at_5=recall,mrr_at_10=mrr,ndcg_at_10=dcg/ideal if ideal else 0.)
def rank(scores,owners):
    values={}
    for key,score in zip(owners,scores):values[key]=max(values.get(key,-math.inf),float(score))
    return sorted(values,key=lambda k:(-values[k],k)),values
def frozen_rows():
    corpus=read(DATA/'corpus_snapshot.json');qa=read(DATA/'qa.json')
    chunks=[dict(id=k,**v) for k,v in sorted(corpus['chunks'].items()) if v['indexed']]
    eligible=[];excluded=[]
    for q in qa:
        dense=q['retrieval']['scorable'] and all(any(corpus['chunks'][cid]['indexed'] for s in q['sources'] if s['key'] in group for cid in s['chunk_ids']) for group in q['retrieval']['required_groups'])
        if dense:eligible.append(q)
        else:excluded.append(dict(id=q['id'],reason='no_answerable_gold' if not q['retrieval']['scorable'] else 'structured_SQL_target_not_dense'))
    assert len(chunks)==1014 and len(eligible)==100
    return corpus,chunks,eligible,excluded
def prepare():
    from m72.validate import validate_files
    validate_files(DATA);corpus,chunks,qa,excluded=frozen_rows()
    assert dict(Counter(q['split'] for q in qa))=={'development':50,'validation':25,'test':25}
    bkai=read(ROOT/'config/embedding_model.json')
    specs={'bkai':{'model_id':bkai['model_id'],'revision':bkai['revision'],'path':str(ROOT/'.local/models/bkai-vietnamese-bi-encoder'/bkai['revision']),'dimension':768,'max_tokens':256,'segmentation':'pyvi','weights_sha256':bkai['weights_sha256']},
        'bge_m3':{'model_id':'BAAI/bge-m3','revision':'5617a9f61b028005a4858fdac845db406aefb181','path':str(ROOT/'.local/models/bge-m3/5617a9f61b028005a4858fdac845db406aefb181'),'dimension':1024,'max_tokens':8192,'segmentation':'none'}}
    protocol={'version':'m73-v1','date':'2026-12-12','corpus_job_id':corpus['job_id'],'dataset_manifest_sha256':digest(DATA/'manifest.json'),'worker_sha256':digest(__file__),'models':specs,
        'device':'cpu','precision':'float32','threads':2,'batch_size_documents':2,'batch_size_queries':1,'warmups':3,'query_repetitions':3,'seed':7312,
        'search':'exact cosine; max chunk score per document; stable ID tie break','primary_metric':'recall_at_5','secondary_metrics':['mrr_at_10','ndcg_at_10'],
        'selection':'validation lexicographic quality; quality ties prefer lower p95 query total latency; test cannot change choice',
        'ndcg_interpretation':'Conditional on frozen qrels: unjudged results have zero credited gain, not proven irrelevant. Incomplete pooling can penalize valid alternative sources.',
        'chunk_ids':[c['id'] for c in chunks],'cases':[{k:q[k] for k in ['id','split','group_id','category','language_style']} for q in qa],'excluded':excluded,
        'hardware':{'cpu':platform.processor(),'logical_cpus':psutil.cpu_count(),'physical_cpus':psutil.cpu_count(logical=False),'ram_bytes':psutil.virtual_memory().total,'free_ram_at_prepare':psutil.virtual_memory().available,'platform':platform.platform()},
        'versions':{n:importlib.metadata.version(n) for n in ['torch','sentence-transformers','transformers','numpy','pyvi','psutil','safetensors']}}
    if (OUT/'protocol.json').exists():raise RuntimeError('Protocol already exists; use the frozen one')
    write(OUT/'protocol.json',protocol)
    paths=[]
    for folder in ['backend/app','frontend/src','config','datasets','evaluation','reports']:
        paths.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and OUT not in p.parents)
    paths.append(ROOT/'.env')
    write(OUT/'before_sha256.json',{p.relative_to(ROOT).as_posix():digest(p) for p in paths})
    print(json.dumps({'status':'PREPARED','cases':len(qa),'chunks':len(chunks),'splits':dict(Counter(q['split'] for q in qa))}),flush=True)
def worker(name,stage):
    protocol=read(OUT/'protocol.json');assert digest(__file__)==protocol['worker_sha256'],'Worker changed after protocol lock'
    assert digest(DATA/'manifest.json')==protocol['dataset_manifest_sha256']
    if stage=='test':assert read(OUT/'validation_decision.json')['protocol_sha256']==digest(OUT/'protocol.json')
    path=OUT/f'{name}_{stage}.json'
    if path.exists():raise RuntimeError('Run already recorded; preserve it')
    corpus,chunks,qa,_=frozen_rows();qa=[q for q in qa if q['split'] in (['development','validation'] if stage=='validation' else ['test'])]
    spec=protocol['models'][name];modelpath=Path(spec['path']);actual_hash=digest(modelpath/'model.safetensors')
    if name=='bkai':assert actual_hash==spec['weights_sha256']
    else:assert actual_hash==read(modelpath/'m73_provenance.json')['files']['model.safetensors']['sha256']
    process=psutil.Process();peak=[process.memory_info().rss];stop=threading.Event()
    def monitor():
        while not stop.wait(.1):peak[0]=max(peak[0],process.memory_info().rss)
    thread=threading.Thread(target=monitor,daemon=True);thread.start()
    import torch
    torch.set_num_threads(2);torch.set_num_interop_threads(1);torch.manual_seed(protocol['seed'])
    from sentence_transformers import SentenceTransformer
    start=time.perf_counter();model=SentenceTransformer(str(modelpath),device='cpu',local_files_only=True,trust_remote_code=False,model_kwargs={'use_safetensors':True,'torch_dtype':torch.float32});model.max_seq_length=spec['max_tokens'];model.eval()
    load_seconds=time.perf_counter()-start
    assert model.get_sentence_embedding_dimension()==spec['dimension']
    from app.text_preprocessing import prepare_embedding_text
    def preprocess(text):return prepare_embedding_text(text,spec['segmentation'])
    def encode(texts):
        result=model.encode(texts,batch_size=2,normalize_embeddings=True,convert_to_numpy=True,show_progress_bar=False)
        result=np.asarray(result,dtype=np.float32)
        assert result.shape==(len(texts),spec['dimension']) and np.isfinite(result).all() and np.allclose(np.linalg.norm(result,axis=1),1,atol=1e-4)
        return result
    start=time.perf_counter();texts=[preprocess(c['content']) for c in chunks]
    token_counts=[len(model.tokenizer.encode(t,add_special_tokens=True,truncation=False)) for t in texts]
    if max(token_counts)>spec['max_tokens']:raise RuntimeError('Chunk overflow; no silent truncation allowed')
    query_texts={q['id']:preprocess(q['query']) for q in qa}
    query_tokens={key:len(model.tokenizer.encode(t,add_special_tokens=True,truncation=False)) for key,t in query_texts.items()}
    assert max(query_tokens.values())<=spec['max_tokens']
    preprocessing_seconds=time.perf_counter()-start
    for _ in range(protocol['warmups']):encode([preprocess('Kiểm tra truy xuất thông tin tiếng Việt.')])
    LOCAL.mkdir(parents=True,exist_ok=True);vectorpath=LOCAL/f'{name}_vectors.npy';metapath=LOCAL/f'{name}_vectors.json'
    if stage=='validation':
        start=time.perf_counter();batches=[];last=start
        for i in range(0,len(texts),2):
            batches.append(encode(texts[i:i+2]))
            if time.perf_counter()-last>20:print(f'{name}: corpus {i+2}/{len(texts)}',flush=True);last=time.perf_counter()
        vectors=np.concatenate(batches);encode_seconds=time.perf_counter()-start
        np.save(vectorpath,vectors,allow_pickle=False)
        write(metapath,{'sha256':digest(vectorpath),'chunk_ids':[c['id'] for c in chunks],'weights_sha256':actual_hash,'protocol_sha256':digest(OUT/'protocol.json'),'encode_seconds':encode_seconds,'bytes':vectorpath.stat().st_size})
    else:
        meta=read(metapath);assert meta['sha256']==digest(vectorpath) and meta['protocol_sha256']==digest(OUT/'protocol.json') and meta['chunk_ids']==[c['id'] for c in chunks] and meta['weights_sha256']==actual_hash
        vectors=np.load(vectorpath,allow_pickle=False);encode_seconds=None
    owners=[c['document_id'] for c in chunks];rows=[];last=time.perf_counter()
    for q in qa:
        reps=[];ranked=None;document_scores=None
        for repeat in range(protocol['query_repetitions']):
            start=time.perf_counter();text=preprocess(q['query']);v=encode([text])[0];middle=time.perf_counter()
            scores=vectors@v
            eligible=[i for i,c in enumerate(chunks) if corpus['documents'][c['document_id']]['approval_status']=='approved' and corpus['documents'][c['document_id']]['effective_from']<=q['as_of'] and (not corpus['documents'][c['document_id']]['effective_to'] or q['as_of']<=corpus['documents'][c['document_id']]['effective_to']) and (q['branch_id'] is None or corpus['documents'][c['document_id']]['branch_id'] in [None,q['branch_id']])]
            ranked,document_scores=rank(scores[eligible],[owners[i] for i in eligible]);end=time.perf_counter()
            reps.append({'embedding_ms':(middle-start)*1000,'search_ms':(end-middle)*1000,'total_ms':(end-start)*1000})
        groups=q['retrieval']['required_groups'];assert all(set(group)&document_scores.keys() for group in groups)
        grades={s['key']:s['grade'] for s in q['sources'] if s['role']=='answer'}
        rows.append({'id':q['id'],'split':q['split'],'group_id':q['group_id'],'category':q['category'],'language_style':q['language_style'],'token_count':query_tokens[q['id']],'top_10':[{'document_id':k,'score':document_scores[k],'judgment':'gold' if k in grades else 'unjudged'} for k in ranked[:10]],'gold_groups':groups,'metrics':metrics(ranked,groups,grades),'timings':reps})
        if time.perf_counter()-last>20:print(f'{name}: {stage} queries {len(rows)}/{len(qa)}',flush=True);last=time.perf_counter()
    stop.set();thread.join();report={'status':'completed','model':name,'model_spec':spec,'stage':stage,'protocol_sha256':digest(OUT/'protocol.json'),'weights_sha256':actual_hash,'load_seconds':load_seconds,'preprocessing_seconds':preprocessing_seconds,'corpus_encode_seconds':encode_seconds,'corpus_token_max':max(token_counts),'corpus_token_p95':float(np.percentile(token_counts,95)),'peak_rss_mib':peak[0]/1024**2,'vector_artifact':read(metapath),'queries':rows}
    write(path,report);print(json.dumps({'status':'completed','model':name,'stage':stage,'queries':len(rows),'peak_rss_mib':report['peak_rss_mib']}),flush=True)
def aggregate(rows):
    result={'queries':len(rows),'groups':len({r['group_id'] for r in rows})}
    result.update({m:float(np.mean([r['metrics'][m] for r in rows])) for m in METRICS})
    for field in ['embedding_ms','search_ms','total_ms']:
        values=[t[field] for r in rows for t in r['timings']]
        result[field]={'p50':float(np.percentile(values,50)),'p95':float(np.percentile(values,95))}
    result['group_macro']={m:float(np.mean([np.mean([r['metrics'][m] for r in rows if r['group_id']==g]) for g in sorted({r['group_id'] for r in rows})])) for m in METRICS}
    return result
def decide():
    values={name:aggregate([r for r in read(OUT/f'{name}_validation.json')['queries'] if r['split']=='validation']) for name in ['bkai','bge_m3']}
    chosen=max(values,key=lambda n:tuple(values[n]['group_macro'][m] for m in METRICS)+(-values[n]['total_ms']['p95'],))
    path=OUT/'validation_decision.json'
    if path.exists():raise RuntimeError('Selection already locked')
    write(path,{'protocol_sha256':digest(OUT/'protocol.json'),'selection_basis':'validation only; group macro quality then p95 latency','selected_model':chosen,'validation':values,'test_opened':False})
    print(json.dumps({'selected_model':chosen,'basis':'validation_only'}),flush=True)
def summarize():
    decision=read(OUT/'validation_decision.json');output={'protocol_sha256':digest(OUT/'protocol.json'),'selection':decision,'models':{},'test_does_not_reselect':True,'limitations':['Synthetic single-author data, shared templates and corpus; 25 test queries in 10 groups.','Metrics conditional on incomplete frozen qrels; unjudged does not mean irrelevant.','Existing BKAI chunk boundaries favor a deployment comparison, not a full long-document model comparison.','Sequential CPU measurements include background system load; no claim of statistical superiority.']}
    for name in ['bkai','bge_m3']:
        val=read(OUT/f'{name}_validation.json');test=read(OUT/f'{name}_test.json');rows=val['queries']+test['queries']
        output['models'][name]={'splits':{split:aggregate([r for r in rows if r['split']==split]) for split in ['development','validation','test']},'categories':{c:aggregate([r for r in rows if r['category']==c]) for c in sorted({r['category'] for r in rows})},'language_styles':{c:aggregate([r for r in rows if r['language_style']==c]) for c in sorted({r['language_style'] for r in rows})},'resources':{key:val[key] for key in ['load_seconds','corpus_encode_seconds','peak_rss_mib','corpus_token_max','corpus_token_p95','vector_artifact']}}
    write(OUT/'summary.json',output)
    before=read(OUT/'before_sha256.json');changed=[p for p,h in before.items() if not (ROOT/p).is_file() or digest(ROOT/p)!=h]
    write(OUT/'preservation.json',{'status':'PASS' if not changed else 'FAIL','files_checked':len(before),'changed':changed,'gemini_calls':0,'application_configuration_changes':0})
    assert not changed
    print(json.dumps({'status':'completed','selected_on_validation':decision['selected_model'],'preserved_files':len(before)}))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['prepare','worker','decide','summarize']);parser.add_argument('--model',choices=['bkai','bge_m3']);parser.add_argument('--stage',choices=['validation','test']);args=parser.parse_args()
    if args.action=='prepare':prepare()
    elif args.action=='worker':worker(args.model,args.stage)
    elif args.action=='decide':decide()
    else:summarize()
