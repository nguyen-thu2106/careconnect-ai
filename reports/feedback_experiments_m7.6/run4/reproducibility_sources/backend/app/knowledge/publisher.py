"""Durable native publication worker. Uses existing ingestion, BKAI cache and update journal."""
from contextlib import closing
from copy import deepcopy
from datetime import date
import hashlib,json,shutil,threading,re
from pathlib import Path
from uuid import UUID
from sqlalchemy import select,text
from app.db.models import KnowledgePublication,KnowledgeIngestionState,KnowledgeCandidate,KnowledgeGap
from app.db.session import session_factory,database_engine
from app.ingestion.indexing import OWNER
from app.scm.postgres_store import utcnow

ROOT=Path(__file__).resolve().parents[3]

class Publisher:
    def __init__(self,store=None,root=None,collection=None,client_factory=None,embedding=None):
        self.sessions=store.sessions if store else session_factory()
        self.engine=self.sessions.kw.get('bind')
        self.root=Path(root or ROOT/'.local/knowledge_publications')
        from app.config import environment_value
        from app.db.check import qdrant_client
        self.collection=collection or environment_value('QDRANT_COLLECTION','clinic_knowledge')
        self.client_factory=client_factory or qdrant_client;self.embedding=embedding

    def progress(self,key,**values):
        with self.sessions.begin() as db:
            job=db.get(KnowledgePublication,key);job.progress={**job.progress,**values};job.updated_at=utcnow()

    def validate_snapshot(self,db,job):
        from app.db.models import VerifiedResolution,Employee
        from app.knowledge.service import ELIGIBLE
        metadata=job.payload['metadata']
        resolution=db.get(VerifiedResolution,UUID(metadata['resolution_id']))
        candidate=db.get(KnowledgeCandidate,job.candidate_id)
        gap=db.get(KnowledgeGap,candidate.gap_id)
        reviewer=db.get(Employee,UUID(job.payload['reviewed_by']))
        if not reviewer or not reviewer.active or reviewer.role!='admin':raise ValueError('reviewer_permission_changed')
        if not resolution or not resolution.verified or resolution.revision!=metadata['resolution_revision']:raise ValueError('verification_changed')
        if gap.gap_type not in ELIGIBLE or not gap.details.get('classification_reviewed'):raise ValueError('classification_changed')
        if not metadata.get('pii_reviewed'):raise ValueError('privacy_review_required')

    def dataset(self,key,payload,base,folder):
        from app.ingestion.embedding import sha256_file,write_json
        artifact=json.loads((Path(base['artifact_dir'])/'artifact_manifest.json').read_text(encoding='utf-8'))
        with self.sessions.begin() as db:
            parent=db.scalar(select(KnowledgePublication).where(KnowledgePublication.status=='completed',
                    KnowledgePublication.progress['target_job_id'].astext==base['job_id']).order_by(KnowledgePublication.created_at.desc()).limit(1))
            source=Path(parent.progress['dataset_dir']) if parent else ROOT/'datasets'
        if sha256_file(source/'source_manifest.json')!=artifact['source_manifest_sha256']:raise ValueError('base_dataset_not_verified')
        dataset=folder/'dataset'
        if dataset.exists() and (folder/'input.json').exists():
            # Input is immutable and checkpointed; validate it when loading the index artifact below.
            marker=folder/'input.json'
            if not marker.exists() or json.loads(marker.read_text(encoding='utf-8'))!=payload:raise ValueError('publication_input_mismatch')
            return dataset
        dataset.mkdir(parents=True,exist_ok=True)
        manifest=json.loads((source/'source_manifest.json').read_text(encoding='utf-8'))
        for entry in manifest['sources']:
            relative=Path(entry['path']);origin=(source/relative).resolve()
            if not origin.is_relative_to(source.resolve()) or sha256_file(origin)!=entry['sha256']:raise ValueError('source_provenance_mismatch')
            target=dataset/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(origin,target)
        metadata=payload['metadata'];today=utcnow().date().isoformat()
        if today!=manifest['snapshot_date']:
            for entry in manifest['sources']:
                if entry['kind']=='csv':entry['version']+=1
        manifest['snapshot_date']=today;manifest['dataset_version']='m71-'+str(key)
        document_id='DOC-KC-'+str(payload['candidate_id']).replace('-','').upper()
        path='knowledge_base/candidates/'+document_id.lower()+'.md'
        existing=next((entry for entry in manifest['sources'] if entry['source_id']==document_id),None)
        version=existing['version']+1 if existing else 1
        front=dict(document_id=document_id,version=version,title=metadata['title'],category=metadata['category'],source=path,
            branch_id=metadata.get('branch_id'),related_service_ids=[],approval_status='approved',approval_kind='synthetic_fixture',
            is_synthetic=manifest['is_synthetic'],effective_from=metadata['effective_from'],effective_to=metadata.get('effective_to'),
            last_verified_at=today,references=metadata['references'],knowledge_candidate_id=payload['candidate_id'],candidate_revision=payload['revision'])
        content='---\n'+json.dumps(front,ensure_ascii=False,indent=2)+'\n---\n\n# '+metadata['title']+'\n\n> Dữ liệu phòng khám giả lập; nội dung đã được quản trị viên phê duyệt.\n\n'+payload['content']+'\n'
        target=dataset/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(content,encoding='utf-8')
        entry=dict(source_id=document_id,path=path,kind='markdown',version=version,category=metadata['category'],approval_status='approved',sha256=sha256_file(target))
        manifest['sources']=[e for e in manifest['sources'] if e['source_id']!=document_id]+[entry]
        # expected_counts describe the original fixture, not the extensible validated source allowlist.
        manifest.pop('expected_counts',None)
        write_json(dataset/'source_manifest.json',manifest);write_json(folder/'input.json',payload)
        return dataset

    def prepare(self,key,payload,base,folder):
        from app.ingestion.embedding import DocumentEmbeddingJob,build_embedding_space,sha256_file
        from app.embeddings.service import EmbeddingSettings,get_embedding_service
        from app.ingestion.chunking import RecursiveChunker,TokenBudget
        from app.ingestion.cleaning import clean_document
        from app.ingestion.normalization import normalize_document
        from app.ingestion.loader import load_manifest
        from app.ingestion.metadata import MetadataExtractor,day
        from app.ingestion.indexing import load_index_artifact
        dataset=self.dataset(key,payload,base,folder)
        sources,errors=load_manifest(dataset)
        if errors:raise ValueError('publication_source_validation_failed')
        manifest=json.loads((dataset/'source_manifest.json').read_text(encoding='utf-8'))
        settings=EmbeddingSettings.from_environment();budget=TokenBudget.local_bkai();chunker=RecursiveChunker(budget)
        extractor=MetadataExtractor(manifest,sources,day(manifest['snapshot_date'],'snapshot_date'))
        chunks=[]
        for source in sources:chunks.extend(chunker.chunk_document(normalize_document(clean_document(source))))
        bundle=extractor.extract(chunks)
        embedding=self.embedding or get_embedding_service()
        cache=self.root/'cache' if self.embedding is not None else ROOT/'.local/embeddings'
        job=DocumentEmbeddingJob(embedding,budget,build_embedding_space(settings),cache,folder/'artifacts',folder/'embedding_checkpoint.json')
        report=job.run(bundle,sha256_file(dataset/'source_manifest.json'))
        target=load_index_artifact(report['artifact_dir'],dataset,settings)
        return target,Path(report['artifact_dir']),dataset,settings

    def sparse(self,client,snapshot,root):
        from types import SimpleNamespace
        from qdrant_client import models
        from app.multisource.bm25 import BM25Retriever,build_data,POLICY
        from app.multisource.corpus import sha
        from app.ingestion.embedding import write_json
        documents={d['postgres_row']['document_id']:d for d in snapshot['bundle']['documents']}
        data=build_data(SimpleNamespace(job=snapshot['job_id'],points=snapshot['points'],documents=documents))
        fingerprint=sha(data);collection=self.collection+'_bm25_'+fingerprint[:24]
        bm25=BM25Retriever(root=root,prefix=self.collection+'_bm25')
        if not client.collection_exists(collection):client.create_collection(collection,vectors_config={},sparse_vectors_config={'bm25':models.SparseVectorParams()},on_disk_payload=True)
        offset=None
        while True:
            points,offset=client.scroll(collection,limit=128,offset=offset,with_payload=True,with_vectors=False)
            if any(str(p.id) not in data['vectors'] or p.payload!=bm25.payload(data,str(p.id)) for p in points):raise ValueError('sparse_collection_not_owned')
            if offset is None:break
        ids=list(data['vectors'])
        for start in range(0,len(ids),64):
            client.upsert(collection,points=[models.PointStruct(id=cid,vector={'bm25':models.SparseVector(**data['vectors'][cid])},payload=bm25.payload(data,cid)) for cid in ids[start:start+64]],wait=True)
        bm25.verify(client,collection,data)
        write_json(root/fingerprint/'manifest.json',dict(status='ready',fingerprint=fingerprint,data_sha256=sha(data),corpus_job_id=data['job'],
            collection=collection,points=len(ids),policy=POLICY,index_data=data,embedding_calls=0))
        return collection,data

    def process(self,key,hook=None):
        from app.ingestion.updates import KnowledgeUpdater,plan_update
        from app.multisource.bm25 import BM25Retriever
        folder=self.root/str(key);folder.mkdir(parents=True,exist_ok=True)
        try:
            with self.sessions.begin() as db:
                job=db.get(KnowledgePublication,key);job.status='running';job.updated_at=utcnow()
                # Once activation has started, finish recovery before permitting a newer publication.
                if not job.gate_active:self.validate_snapshot(db,job)
                state=db.get(KnowledgeIngestionState,OWNER)
                if not state:raise ValueError('no_active_corpus')
                if not job.progress.get('base_snapshot'):job.progress={**job.progress,'base_snapshot':deepcopy(state.snapshot)}
                base=deepcopy(job.progress['base_snapshot']);payload={**deepcopy(job.payload), 'candidate_id':str(job.candidate_id),'revision':job.revision}
            target,artifact_dir,dataset,settings=self.prepare(key,payload,base,folder)
            plan=plan_update(base,target,artifact_dir)
            expected='DOC-KC-'+payload['candidate_id'].replace('-','').upper()
            if not any(p['document_id']==expected for p in plan['target']['points'].values()):raise ValueError('candidate_not_eligible_for_retrieval')
            if plan['summary']['withdrawn_records'] or plan['summary']['changed_records']:raise ValueError('structured_records_changed')
            if hook:hook('prepared')
            with closing(self.client_factory()) as client:
                sparse_collection,data=self.sparse(client,plan['target'],ROOT/'.local/lexical' if self.root==ROOT/'.local/knowledge_publications' else self.root/'lexical')
                self.progress(key,target_job_id=target.manifest['job_id'],dataset_dir=str(dataset.resolve()),artifact_dir=str(artifact_dir.resolve()),sparse_collection=sparse_collection,phase='staged')
                with self.sessions.begin() as db:
                    job=db.get(KnowledgePublication,key)
                    current=db.get(KnowledgeIngestionState,OWNER)
                    if current.active_job_id not in {base['job_id'],target.manifest['job_id']}:raise ValueError('publication_base_changed')
                    if not job.gate_active:self.validate_snapshot(db,job)
                    job.gate_active=True
                if hook:hook('gated')
                updater=KnowledgeUpdater(self.engine,client,self.collection,settings,folder/'update_checkpoint.json')
                updater.run(target,artifact_dir,apply=True,expected_base_job=base['job_id'])
                updater.verify()
                BM25Retriever().verify(client,sparse_collection,data)
                updater._verify_points(plan['target']['points'],dict(zip(target.chunk_ids,target.vectors)),{'ready'})
                if hook:hook('verified')
                # Structural regression: old business records retained; candidate actually indexed in SQL/dense/sparse.
                assert any(p['document_id']==expected for p in plan['target']['points'].values())
                assert plan['summary']['withdrawn_records']==0 and plan['summary']['changed_records']==0
                with self.sessions.begin() as db:
                    job=db.get(KnowledgePublication,key);job.status='completed';job.gate_active=False
                    job.progress={**job.progress,'phase':'completed','summary':plan['summary'],'regression':'passed','error':None}
                    job.updated_at=utcnow()
                    candidate=db.get(KnowledgeCandidate,job.candidate_id);gap=db.get(KnowledgeGap,candidate.gap_id)
                    gap.status='closed';gap.details={**gap.details,'published_job_id':target.manifest['job_id']}
                    from app.knowledge.service import audit
                    audit(db,None,candidate.candidate_id,'publication_completed',dict(publication_id=str(key),revision=job.revision,target_job_id=target.manifest['job_id']))
        except Exception as error:
            with self.sessions.begin() as db:
                job=db.get(KnowledgePublication,key);job.status='failed';job.updated_at=utcnow()
                # Do not expose exception strings that might include source text or credentials.
                safe=str(error) if re.fullmatch(r'[a-z_]{1,80}',str(error)) else type(error).__name__
                job.progress={**job.progress,'error':safe,'phase':'failed','recovery':'Kiểm tra lỗi và thử lại cùng job. Nếu căn cứ xác minh/quyền duyệt thay đổi, cần bản nháp và phê duyệt mới.'}
            raise

    def once(self):
        # Session lock spans model/index work, but no row lock/transaction spans it.
        with self.engine.connect() as connection:
            locked=connection.scalar(text('SELECT pg_try_advisory_lock(71012026)'));connection.commit()
            if not locked:return False
            try:
                with self.sessions.begin() as db:
                    blocker=db.scalar(select(KnowledgePublication).where(KnowledgePublication.gate_active.is_(True)))
                    if blocker and blocker.status=='failed':return False
                    job=blocker or db.scalar(select(KnowledgePublication).where(KnowledgePublication.status.in_(['queued','running'])).order_by(KnowledgePublication.created_at).limit(1))
                    key=job.publication_id if job else None
                if key is None:return False
                self.process(key);return True
            finally:connection.execute(text('SELECT pg_advisory_unlock(71012026)'));connection.commit()

def start_worker():
    stop=threading.Event()
    def run():
        publisher=Publisher()
        while not stop.is_set():
            try:publisher.once()
            except Exception:pass  # State/error type is durably recorded; retry is explicit after a caught failure.
            stop.wait(3)
    thread=threading.Thread(target=run,name='knowledge-publication',daemon=True);thread.start()
    return stop,thread
