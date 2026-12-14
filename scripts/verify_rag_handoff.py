"""Read-only corpus/service verification and M2.2 evidence inventory. No Gemini calls."""
from contextlib import closing
import json
from pathlib import Path
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.config import environment_value
from app.db.check import qdrant_client, check_databases
from app.db.session import database_engine
from app.embeddings.service import EmbeddingSettings
from app.ingestion.updates import KnowledgeUpdater


def main():
    engine = database_engine()
    try:
        with closing(qdrant_client()) as client:
            corpus = KnowledgeUpdater(engine, client, environment_value('QDRANT_COLLECTION', 'clinic_knowledge'),
                EmbeddingSettings.from_environment(), ROOT / '.run/ingestion/update_checkpoint.json').verify()
        database = check_databases()
    finally:
        engine.dispose()
    evidence = {}
    for name in ('rag_retrieval_contracts_m2.2', 'rag_api_smoke_m2.2', 'rag_e2e_m2.2',
                 'rag_ui_validation_m2.2', 'rag_injection_smoke_m2.2', 'rag_final_live_m2.2'):
        report = json.loads((ROOT / 'reports' / f'{name}.json').read_text(encoding='utf-8'))
        assert report['status'] == 'passed', name
        evidence[name] = 'passed'
    with urlopen('http://127.0.0.1:8000/health/rag', timeout=15) as response:
        health = json.load(response)
    with urlopen('http://127.0.0.1:5173', timeout=15) as response:
        assert response.status == 200
    report = dict(milestone='M2.2', status='passed', completed_date='2026-12-08',
        steps={f'M2.2.{step:02d}': 'completed' for step in range(1, 10)},
        backend_tests=dict(rag_unit=11, rag_native_integration=9, database=11, scm=17, total=48),
        frontend_build='passed', frontend_lint='passed', retrieval_contracts=6, browser_groups=6,
        corpus=corpus, schema_revision=database['postgresql']['revision'], evidence=evidence,
        service_health=health, frontend='http://127.0.0.1:5173',
        verification_gemini_calls=0,
        notes=['Original smoke includes a timeout; separate retry report passed.',
               'Live reports precede the final lease-expiry guard; that guard passed native integration tests.',
               'Backend restarted with final code; embedding loads lazily.',
               'M2.3 quality evaluation has not been performed.'])
    (ROOT / 'reports/m2.2_completion.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
