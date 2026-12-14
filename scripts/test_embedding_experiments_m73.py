"""Metric and corpus contract tests, independent of model downloads."""
import math,unittest
import numpy as np
from embedding_experiments_m73 import metrics,rank,frozen_rows,aggregate

class MetricsTests(unittest.TestCase):
    def test_perfect(self):
        self.assertEqual(metrics(['A','B'],[['A']],{'A':2}),{'recall_at_5':1,'mrr_at_10':1,'ndcg_at_10':1})
    def test_missing(self):
        self.assertEqual(metrics(['B'],[['A']],{'A':2}),{'recall_at_5':0,'mrr_at_10':0,'ndcg_at_10':0})
    def test_rank_two(self):
        value=metrics(['B','A'],[['A']],{'A':2})
        self.assertEqual(value['mrr_at_10'],.5);self.assertAlmostEqual(value['ndcg_at_10'],1/math.log2(3))
    def test_multi_fact_recall(self):
        self.assertEqual(metrics(['A','X'],[['A'],['B']],{'A':2,'B':2})['recall_at_5'],.5)
    def test_alternative_gold_group(self):
        self.assertEqual(metrics(['B'],[['A','B']],{'A':2,'B':2})['recall_at_5'],1)
    def test_outside_cutoff(self):
        self.assertEqual(metrics(list('BCDEFA'),[['A']],{'A':2})['recall_at_5'],0)
    def test_empty_gold_rejected(self):
        with self.assertRaises(ValueError):metrics([],[],{})
    def test_graded_ndcg(self):
        self.assertLess(metrics(['B','A'],[['A'],['B']],{'A':2,'B':1})['ndcg_at_10'],1)
    def test_chunks_collapse_to_documents(self):
        ranked,scores=rank(np.array([.9,.8,.7]),['A','A','B'])
        self.assertEqual(ranked,['A','B']);self.assertAlmostEqual(scores['A'],.9)
    def test_stable_ties(self):self.assertEqual(rank([.5,.5],['B','A'])[0],['A','B'])
    def test_frozen_dense_subset(self):
        _,chunks,qa,excluded=frozen_rows()
        self.assertEqual((len(chunks),len(qa),len(excluded)),(1014,100,200))
        self.assertEqual(len({q['group_id'] for q in qa if q['split']=='test'}),10)
    def test_group_macro_not_variant_weighted(self):
        rows=[{'group_id':group,'metrics':{m:value for m in ['recall_at_5','mrr_at_10','ndcg_at_10']},'timings':[{'embedding_ms':1,'search_ms':1,'total_ms':2}]} for group,value in [('A',1),('A',1),('B',0)]]
        result=aggregate(rows)
        self.assertAlmostEqual(result['recall_at_5'],2/3);self.assertEqual(result['group_macro']['recall_at_5'],.5)

if __name__=='__main__':unittest.main()
