"""M2.1.08 plan/apply versioned updates from a freshly verified embedding artifact."""
import argparse
from contextlib import closing
import json
from pathlib import Path
from sqlalchemy import select

from app.config import environment_value
from app.db.check import check_databases,qdrant_client
from app.db.session import database_engine
from app.db.models import KnowledgeIngestionState
from app.embeddings.service import EmbeddingSettings
from app.ingestion.embedding import job_lock,write_json
from app.ingestion.indexing import load_index_artifact
from app.ingestion.indexing import OWNER
from app.ingestion.updates import KnowledgeUpdater,read_snapshot_artifact


def main():
    root=Path(__file__).resolve().parents[2]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root',type=Path,default=root/'datasets')
    parser.add_argument('--artifact-dir',type=Path)
    parser.add_argument('--baseline-artifact-dir',type=Path)
    parser.add_argument('--apply',action='store_true',help='Apply verified plan; default is read-only planning.')
    parser.add_argument('--report',type=Path,default=root/'.run/reports/ingestion_updates_m2.1.08.json')
    parser.add_argument('--checkpoint',type=Path,default=root/'.run/ingestion/update_checkpoint.json')
    args=parser.parse_args()
    if args.report.resolve()==args.checkpoint.resolve() or any(path.resolve().is_relative_to(args.dataset_root.resolve()) for path in (args.report,args.checkpoint)):
        parser.error('Report/checkpoint must be distinct and outside dataset.')
    engine=None
    try:
        folder=args.artifact_dir
        if folder is None:
            default=json.loads((root/'.run/deployment/embedding-report.json').read_text(encoding='utf-8'))
            folder=Path(default['artifact_dir'])
        settings=EmbeddingSettings.from_environment()
        with job_lock(root/'.local/ingestion/indexing.lock'):
            target=load_index_artifact(folder,args.dataset_root,settings)
            database=check_databases()
            engine=database_engine()
            with engine.connect() as connection:
                adopted=connection.scalar(select(KnowledgeIngestionState.owner).where(KnowledgeIngestionState.owner==OWNER)) is not None
            baseline_folder=args.baseline_artifact_dir or folder
            baseline=read_snapshot_artifact(baseline_folder,settings) if not adopted else None
            with closing(qdrant_client()) as client:
                updater=KnowledgeUpdater(engine,client,environment_value('QDRANT_COLLECTION','clinic_knowledge'),settings,args.checkpoint)
                result=updater.run(target,folder,baseline,baseline_folder,apply=args.apply)
                verification=updater.verify() if args.apply else None
                report=dict(stage='M2.1.08',status='passed' if args.apply else 'planned',result=result,
                            verification=verification,schema_revision=database['postgresql']['revision'],
                            target_job_id=target.manifest['job_id'],corpus_embedding_calls=0)
    except Exception as exc:
        report=dict(stage='M2.1.08',status='failed',error_type=type(exc).__name__,message=str(exc),
                    recovery='Rerun the same target artifact; durable journal resumes interrupted publication.')
    finally:
        if engine is not None: engine.dispose()
    write_json(args.report,report)
    print(json.dumps(report,ensure_ascii=True,indent=2))
    return 0 if report['status'] in {'passed','planned'} else 1


if __name__=='__main__':
    raise SystemExit(main())
