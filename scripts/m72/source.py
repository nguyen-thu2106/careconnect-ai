import hashlib,json,re,unicodedata
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(value):return hashlib.sha256(canonical(value)).hexdigest()
def file_sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def norm(text):
    text=unicodedata.normalize('NFD',text.lower().replace('đ','d'))
    return ' '.join(re.findall(r'[a-z0-9]+',''.join(c for c in text if not unicodedata.combining(c))))
def no_accents(text):return ''.join(c for c in unicodedata.normalize('NFD',text.replace('đ','d').replace('Đ','D')) if not unicodedata.combining(c))

def freeze_corpus():
    from sqlalchemy import select
    from app.db.session import database_engine
    from app.db.models import KnowledgeIngestionState
    from app.ingestion.indexing import OWNER
    from app.multisource.corpus import CorpusView
    engine=database_engine();view=CorpusView.load(engine)
    with engine.connect() as db:state=db.execute(select(KnowledgeIngestionState.snapshot).where(KnowledgeIngestionState.owner==OWNER)).scalar_one()
    chunks={x['postgres_row']['chunk_id']:dict(document_id=x['postgres_row']['document_id'],version=x['postgres_row']['document_version'],
        content=x['postgres_row']['content'],locator=x['chunk']['locator'],indexed=x['postgres_row']['chunk_id'] in state['points']) for x in state['bundle']['chunks']}
    docs={}
    for d in state['bundle']['documents']:
        row=d['postgres_row'];ids=[cid for cid,c in chunks.items() if c['document_id']==row['document_id'] and c['version']==row['version']]
        docs[row['document_id']]=dict(**row,source_sha256=d['source_sha256'],record_id=d.get('record_id'),
            chunk_ids=ids,content='\n'.join(chunks[cid]['content'] for cid in ids),metadata=d['metadata'])
    records={r['record_id']:dict(table=r['table'],row=r['row'],source_path=r['source_path'],locator=r['locator'],document_id='REC-'+r['record_id']) for r in state['bundle']['structured_records']}
    return dict(version='m72-corpus-v1',job_id=view.job,snapshot_sha256=sha(state),documents=docs,records=records,chunks=chunks)

def historical_inventory(index):
    paths=sorted(list((ROOT/'evaluation').glob('*.json'))+list((ROOT/'datasets/evaluation').glob('*.json')))
    files=[];queries=[];concepts=set();records_seen=set()
    for path in paths:
        value=json.loads(path.read_text(encoding='utf-8'));relative=path.relative_to(ROOT).as_posix()
        units=[]
        if isinstance(value,dict):
            for key in ['items','cases','conversations','scenarios','qa']:
                if isinstance(value.get(key),list):units.append(dict(key=key,count=len(value[key])))
        def walk(node,pointer='',group=None):
            if isinstance(node,dict):
                group=node.get('case_group') or node.get('group_id') or node.get('group') or group
                if isinstance(group,str):concepts.add(group)
                for key,item in node.items():
                    if key in {'query','question'} and isinstance(item,str):queries.append(dict(ref=relative+'#'+pointer+'/'+key,text=item,normalized=norm(item),group=group))
                    if key=='role' and item=='customer' and isinstance(node.get('content'),str):queries.append(dict(ref=relative+'#'+pointer,text=node['content'],normalized=norm(node['content']),group=group))
                    walk(item,pointer+'/'+key,group)
            elif isinstance(node,list):
                for i,item in enumerate(node):walk(item,pointer+'/'+str(i),group)
        walk(value)
        records_seen.update(re.findall(r'PRI\d{3}',path.read_text(encoding='utf-8')))
        files.append(dict(path=relative,sha256=file_sha(path),units=units,exposure='previously_used_or_seen_not_new_holdout'))
    for rid in records_seen:
        if rid in index['records']:
            row=index['records'][rid]['row'];concepts.add('price:'+row['service_id']+':'+row['branch_id'])
    return dict(version='m72-history-v1',files=files,queries=queries,concepts=sorted(concepts),price_records_seen=sorted(records_seen),
        caveat='Conservative exposure inventory; no claim of independent human/blind review. Shared corpus exposure is distinct from reuse of a scored scenario.')

class Sources:
    def __init__(self,index):self.index=index;self.fixtures={}
    def document(self,key,quote=None,grade=2,role='answer'):
        d=self.index['documents'][key];quote=quote or d['content'].splitlines()[0]
        if quote not in d['content']:raise ValueError('Quote not found: '+key)
        return dict(key=key,kind='document',version=d['version'],sha256=d['source_sha256'],quote=quote,grade=grade,role=role,chunk_ids=d['chunk_ids'])
    def record(self,key,field,grade=2,role='answer'):
        r=self.index['records'][key];d=self.index['documents'][r['document_id']]
        display=json.loads(d['content'])
        quote=json.dumps(field,ensure_ascii=False)+': '+json.dumps(display[field],ensure_ascii=False)
        return dict(key=key,kind='record',version=d['version'],sha256=d['source_sha256'],quote=quote,grade=grade,role=role,chunk_ids=d['chunk_ids'])
    def fixture(self,value):
        value={**value,'not_for_ingestion':True,'synthetic':True};value['sha256']=sha(value);self.fixtures[value['id']]=value
        return dict(key=value['id'],kind='fixture',version=1,sha256=value['sha256'],quote=value['content'],grade=2,role='counterevidence',chunk_ids=[])
