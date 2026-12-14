from datetime import date
from copy import deepcopy
import importlib.util,os,unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import MagicMock
from sqlalchemy import text,inspect
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.db.models import ConfidenceScore,Base,RagRun
from app.confidence.assessment import ConfidenceAssessor
from app.corrective.contracts import requirements
from app.multisource.evidence import aggregate
from app.multisource.sql import SQLRetriever
import test_corrective_native as previous

@unittest.skipUnless(os.getenv('RUN_MULTISOURCE_TESTS')=='1','Owned native namespace required')
class NativeConfidenceTests(unittest.TestCase):
    setUpClass=classmethod(previous.NativeCorrectiveTests.setUpClass.__func__)
    tearDownClass=classmethod(previous.NativeCorrectiveTests.tearDownClass.__func__)
    setUp=previous.NativeCorrectiveTests.setUp
    tearDown=previous.NativeCorrectiveTests.tearDown
    plan=previous.NativeCorrectiveTests.plan
    evidence=previous.NativeCorrectiveTests.evidence
    def assess(self,plan,context,draft,review_override=None):
        review=dict(parts=[dict(part=i,relevance='relevant',requirements=[dict(id=r,status='supported',source_ids=[s['id'] for s in context.sources if i in s['subquestion_ids']],reason='Native exact SQL fixture') for r in requirements(sub)]) for i,sub in enumerate(plan.subqueries,1)],conflicts=[])
        return ConfidenceAssessor(MagicMock()).assess(dict(answer=draft,source_ids=[s['id'] for s in context.sources],action='ANSWER'),self.view,context,plan,review_override or review)
    def test_actual_SQL_price_scoped_rule_all_five_components(self):
        p=self.plan('Giá khám tổng quát tại Trung Tâm?');c,_=self.evidence(p)
        r=self.assess(p,c,'Giá Khám tổng quát ban đầu tại Trung Tâm là 180.000 VND [S1].')
        self.assertEqual(r['overall'],1);self.assertEqual(r['details']['grounding']['http_attempts'],0)
    def test_wrong_branch_cannot_borrow_another_price(self):
        p=self.plan('Giá khám tổng quát tại Trung Tâm?');c,_=self.evidence(p)
        r=self.assess(p,c,'Giá Khám tổng quát ban đầu tại Ven Sông là 180.000 VND [S1].')
        self.assertEqual(r['grounding'],0);self.assertIn('unsupported_critical_claim',r['details']['gates'])
    def test_wrong_amount_rejected_without_another_model_call(self):
        p=self.plan('Giá khám tổng quát tại Trung Tâm?');c,_=self.evidence(p)
        r=self.assess(p,c,'Giá Khám tổng quát ban đầu tại Trung Tâm là 190.000 VND [S1].')
        self.assertEqual(r['grounding'],0);self.assertEqual(r['details']['grounding']['http_attempts'],0)
    def test_closed_Sunday_SQL_template_supported(self):
        p=self.plan('Giờ mở cửa Chủ nhật tại Ven Sông?');c,_=self.evidence(p)
        self.assertEqual(self.assess(p,c,'Ven Sông đóng cửa vào Chủ nhật [S1].')['overall'],1)
    def test_compound_missing_part_is_not_hidden_by_complete_price(self):
        p=self.plan('Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?');c,_=self.evidence(p)
        review=dict(parts=[dict(part=i,relevance='relevant',requirements=[dict(id=r,status='supported' if i==1 else 'missing',source_ids=['S1'] if i==1 else [],reason='Fixture missing second answer') for r in requirements(sub)]) for i,sub in enumerate(p.subqueries,1)],conflicts=[])
        r=self.assess(p,c,'Giá Khám tổng quát ban đầu tại Trung Tâm là 180.000 VND [S1].',review)
        self.assertEqual(r['coverage'],.5);self.assertIn('missing_mandatory_requirement',r['details']['gates']);self.assertIsNone(r['overall'])

    def legacy_table(self,connection):
        assert self.base.url.database=='careconnect_test' and self.schema.startswith('__cc_m32_')
        connection.exec_driver_sql('SET LOCAL search_path TO "'+self.schema+'"')
        ConfidenceScore.__table__.drop(connection)
        fields=['relevance','coverage','grounding','reliability','freshness','overall']
        connection.exec_driver_sql('CREATE TABLE confidence_scores (run_id UUID PRIMARY KEY REFERENCES rag_runs(run_id), '+', '.join(f+' DOUBLE PRECISION NOT NULL' for f in fields)+', CONSTRAINT ck_confidence_scores_range CHECK ('+' AND '.join(f+' BETWEEN 0 AND 1' for f in fields)+'))')
        run=uuid4();connection.execute(RagRun.__table__.insert().values(run_id=run,query='Legacy confidence fixture'))
        connection.execute(text('INSERT INTO confidence_scores VALUES (:id,0.8,0.8,0.8,0.8,0.8,0.8)'),{'id':run})
        path=Path(__file__).resolve().parents[1]/'migrations/versions/0003_m41_confidence.py'
        spec=importlib.util.spec_from_file_location('m41_migration_fixture',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module,run
    def test_migration_preserves_legacy_scores_and_roundtrips_when_no_unknown(self):
        with self.engine.begin() as connection:
            migration,run=self.legacy_table(connection)
            with Operations.context(MigrationContext.configure(connection,opts={'target_metadata':Base.metadata})):migration.upgrade()
            row=connection.execute(text('SELECT * FROM confidence_scores WHERE run_id=:id'),{'id':run}).mappings().one()
            self.assertEqual(row['overall'],.8);self.assertEqual(row['status'],'assessed');self.assertEqual(row['policy_version'],'legacy-unversioned')
            with Operations.context(MigrationContext.configure(connection,opts={'target_metadata':Base.metadata})):migration.downgrade()
            self.assertFalse(next(c for c in inspect(connection).get_columns('confidence_scores',schema=self.schema) if c['name']=='overall')['nullable'])
    def test_downgrade_refuses_to_destroy_unknown_assessment(self):
        with self.engine.begin() as connection:
            migration,run=self.legacy_table(connection)
            with Operations.context(MigrationContext.configure(connection,opts={'target_metadata':Base.metadata})):migration.upgrade()
            connection.execute(text("UPDATE confidence_scores SET overall=NULL,status='unknown' WHERE run_id=:id"),{'id':run})
            with Operations.context(MigrationContext.configure(connection,opts={'target_metadata':Base.metadata})):
                with self.assertRaises(RuntimeError):migration.downgrade()
            self.assertIsNone(connection.scalar(text('SELECT overall FROM confidence_scores WHERE run_id=:id'),{'id':run}))

if __name__=='__main__':unittest.main()
