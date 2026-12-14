import hashlib
import unittest
from baseline_metrics import ranking_metrics,record_coverage,distribution,validate_grade


class BaselineMetricsTests(unittest.TestCase):
    def test_duplicate_documents_do_not_inflate_ranking(self):
        row=ranking_metrics(['x','x','a','b'],['a','b'])
        self.assertEqual(row,dict(recall_at_1=0,recall_at_3=1,recall_at_5=1,mrr_at_5=0.5))

    def test_missing_and_empty_labels_have_distinct_denominators(self):
        self.assertIsNone(ranking_metrics(['a'],[]))
        self.assertEqual(ranking_metrics([],['a'])['mrr_at_5'],0)
        self.assertEqual(ranking_metrics(['a'],['a','b'])['recall_at_5'],0.5)

    def test_mrr_cutoff(self):
        self.assertEqual(ranking_metrics(list('abcdef'),['f'])['mrr_at_5'],0)

    def test_sql_coverage_does_not_credit_prose_or_duplicate_records(self):
        sources=[dict(kind='document',record_id='x'),dict(kind='sql',record_id='y'),dict(kind='sql',record_id='y')]
        self.assertEqual(record_coverage(sources,['x','y']),0.5)
        self.assertIsNone(record_coverage(sources,[]))

    def test_latency_interpolation_and_no_observations(self):
        self.assertEqual(distribution([0,100])['p95'],95)
        self.assertIsNone(distribution([])['p50'])
        self.assertEqual(distribution([12])['p95'],12)

    def test_review_is_bound_to_exact_answer_and_attempt(self):
        attempt=dict(attempt=1,status='succeeded',result={'answer':'answer'})
        grade=dict(attempt=1,answer_sha256=hashlib.sha256(b'answer').hexdigest(),correctness=1,faithfulness=1,
                   correctness_reason='supported',faithfulness_reason='S1')
        validate_grade(grade,attempt)
        with self.assertRaises(ValueError): validate_grade(dict(grade,attempt=2),attempt)
        with self.assertRaises(ValueError): validate_grade(dict(grade,answer_sha256='wrong'),attempt)

    def test_failures_have_zero_correctness_but_no_faithfulness(self):
        attempt=dict(attempt=1,status='failed')
        grade=dict(attempt=1,answer_sha256=hashlib.sha256(b'').hexdigest(),correctness=0,faithfulness=None,
                   correctness_reason='timeout',faithfulness_reason='no answer')
        validate_grade(grade,attempt)
        with self.assertRaises(ValueError): validate_grade(dict(grade,faithfulness=0),attempt)


if __name__=='__main__': unittest.main()
