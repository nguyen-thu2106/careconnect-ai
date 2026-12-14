import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from confidence_experiments_m75 import cosine,feature,harvest,self_payload,require_selection,gate,file_sha,ROOT
from confidence_metrics_m75 import auc,average_precision,calibration,unit,point,curves,summarize,fit_optional,METHODS
from m74_runtime import stable
from m74_io import write_atomic as write

def row(key='A',correct=True,score=.8,group='G'):
    return {'id':key,'split':'development','group_id':group,'state':'canonical_draft','draft':{'answer':'draft'},'binding':key,
        'features':{m:feature(score) for m in METHODS},'label':{'fully_correct':correct,'critical_error':False}}

class ConfidenceMetricsTests(unittest.TestCase):
    def test_auroc_perfect_and_reversed(self):
        self.assertEqual(auc([False,True],[.1,.9]),1);self.assertEqual(auc([False,True],[.9,.1]),0)
    def test_auroc_ties(self):self.assertEqual(auc([True,False],[.5,.5]),.5)
    def test_single_class_auc_not_fabricated(self):self.assertIsNone(auc([True,True],[.1,.9]))
    def test_ap_ties_not_order_dependent(self):
        self.assertEqual(average_precision([True,False],[.5,.5]),.5);self.assertEqual(average_precision([False,True],[.5,.5]),.5)
    def test_no_positives_ap_unknown(self):self.assertIsNone(average_precision([False],[.9]))
    def test_empty_acceptance_has_null_risk(self):
        self.assertIsNone(point([row()], 'weighted', .99)['risk'])
    def test_ties_stay_together(self):
        points=curves([row('A',True,1),row('B',False,1)],'weighted');self.assertEqual([p['accepted'] for p in points],[0,2]);self.assertEqual(points[-1]['risk'],.5)
    def test_unknown_is_not_zero(self):
        r=row();r['features']['weighted']=feature(reason='grounding_quota');s=summarize([r],'weighted')
        self.assertEqual(s['score_available'],0);self.assertIsNone(s['auroc']);self.assertEqual(s['risk_coverage'],[])
    def test_unknown_critical_remains_unknown(self):
        r=row();r['label']['critical_error']=None;self.assertEqual(point([r],'weighted',.5)['unknown_critical'],1)
    def test_unit_mappings_are_stable(self):
        self.assertEqual(unit('cosine',-1),0);self.assertEqual(unit('cosine',1),1);self.assertEqual(unit('reranker',-1000),0);self.assertEqual(unit('reranker',1000),1)
    def test_descriptive_calibration(self):
        self.assertEqual(calibration([True,False],[1,0],'llm_self')['brier'],0)
    def test_nonfinite_scores_rejected(self):
        with self.assertRaises(ValueError):feature(float('nan'))
    def test_rerank_and_rrf_not_used_as_cosine(self):
        c=[{'kind':'document','subquestion_ids':[1],'channel_scores':{'bm25':.9},'rrf_score':.8,'rerank_score':.7}]
        self.assertIsNone(cosine(c,{'subqueries':[{'strategy':'HYBRID'}]})['value'])
    def test_sql_only_cosine_is_na(self):self.assertIsNone(cosine([],{'subqueries':[{'strategy':'SQL'}]})['value'])
    def test_cosine_aggregation_across_parts(self):
        c=[{'kind':'document','subquestion_ids':[1],'channel_scores':{'dense':.8}},{'kind':'document','subquestion_ids':[1],'channel_scores':{'dense':.9}},{'kind':'document','subquestion_ids':[2],'channel_scores':{'dense':.4}}]
        self.assertEqual(cosine(c,{'subqueries':[{'strategy':'HYBRID'},{'strategy':'HYBRID'}]})['value'],.4)
    def test_assessed_draft_used_instead_of_raw_generation(self):
        q={'id':'QA001','split':'development','group_id':'G','query':'question','history':[],'as_of':'2026-12-12','category':'simple'}
        raw={'status':'completed','context':[],'generation':{'draft':{'answer':'raw before formatting','source_ids':[]}},'result':{'_confidence_record':{'overall':None,'details':{'stage':'post_draft','draft_text':'assessed after formatting','draft_sha256':hashlib.sha256(b'assessed after formatting').hexdigest()}}}}
        result=harvest(q,raw,'archive','hash');self.assertEqual(result['draft']['answer'],'assessed after formatting')
        raw['result']['_confidence_record']['details']['draft_sha256']='0'*64
        with self.assertRaises(AssertionError):harvest(q,raw,'archive','hash')
    def test_self_prompt_has_no_gold_or_other_scores(self):
        r={'query':'q','history':[],'draft':{'answer':'a'},'features':{'weighted':1},'label':{'fully_correct':True},'context':[{'id':'S1','kind':'document','content':'c','channel_scores':{'dense':.9},'rrf_score':.8}]}
        p=self_payload(r);self.assertNotIn('features',p);self.assertNotIn('label',p);self.assertNotIn('channel_scores',p['evidence'][0])
    def test_selection_binds_validation_data(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory);p={'version':1};r={'id':'VAL','value':1};write(folder/'protocol.json',p);write(folder/'cases/VAL.json',r)
            write(folder/'selection.json',{'protocol_sha256':stable(p),'validation_case_hashes':{'VAL':stable(r)}});require_selection(folder)
            write(folder/'cases/VAL.json',dict(r,value=2))
            with self.assertRaises(RuntimeError):require_selection(folder)
    def test_no_test_before_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            write(Path(directory)/'protocol.json',{'version':1})
            with self.assertRaises(FileNotFoundError):require_selection(Path(directory))
    def test_logistic_insufficient_classes_not_fitted(self):
        p={'logistic':{'minimum_class_count':5,'minimum_groups':6,'minimum_groups_each_class':3}}
        with tempfile.TemporaryDirectory() as d:self.assertEqual(fit_optional(Path(d),[row('A',True)],p)['status'],'not_fitted')
    def test_logistic_does_not_use_validation_or_test(self):
        p={'logistic':{'minimum_class_count':5,'minimum_groups':6,'minimum_groups_each_class':3,'C':1,'max_iter':1000}}
        dev=[row(str(i),i>=10,.9 if i>=10 else .1,'G'+str(i)) for i in range(20)]
        held=row('held',True,.99,'held');held['split']='test';other=copy.deepcopy(held);other['label']['fully_correct']=False
        with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory() as b:
            left=fit_optional(Path(a),dev+[held],p);right=fit_optional(Path(b),dev+[other],p)
            self.assertEqual(left['coef'],right['coef']);self.assertEqual(left['training_split'],'development_only')
    def test_known_daily_quota_causes_zero_network_calls(self):
        with tempfile.TemporaryDirectory() as d,tempfile.TemporaryDirectory() as parent:
            folder=Path(d);sha=file_sha(ROOT/'.env');write(folder/'protocol.json',{'locked_files':{},'environment_sha256':sha})
            write(Path(parent)/'protocol.json',{'environment_sha256':sha});write(Path(parent)/'daily_quota_block.json',{'estimated_retry_at_Asia_Saigon':'2099-12-12T15:00:00+07:00'})
            with patch('confidence_experiments_m75.PARENT',Path(parent)),patch('urllib.request.urlopen') as network:
                self.assertFalse(gate(folder));network.assert_not_called()

if __name__=='__main__':unittest.main()
