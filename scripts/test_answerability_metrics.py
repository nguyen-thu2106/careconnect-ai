import unittest
from copy import deepcopy
from answerability_metrics import accepted,classification,curve_point,choose,split_summary

def record(score=1,cosine=.6,correct=True,answerable=True,group='g'):
    return dict(case=dict(group=group,cohort='factual',answerable=answerable,expected_action='ANSWER' if answerable else 'HUMAN_HANDOFF'),review=dict(correct=correct,critical_error=not correct),
        run=dict(status='succeeded',draft={'answer':'draft'},cosine=cosine,result={'action':'ANSWER'},assessment=dict(status='assessed',overall=score,
            grounding=1,reliability=1,freshness=1,details={'gates':[]})))
class MetricTests(unittest.TestCase):
    def test_escalation_positive_class_is_needs_human(self):
        m=classification([True,False,True,False],[True,True,False,False]);self.assertEqual([m[k] for k in ['tp','fp','fn','tn']],[1,1,1,1]);self.assertEqual(m['f1'],.5)
    def test_empty_denominators_are_null_not_perfect(self):
        self.assertIsNone(classification([],[])['f1']);self.assertIsNone(curve_point([],1)['risk'])
    def test_unknown_and_failed_never_become_zero_scores(self):
        r=record();r['run']['assessment']['overall']=None;self.assertFalse(accepted(r['run'],0))
        r['run']['status']='failed';self.assertFalse(accepted(r['run'],-1,'cosine'))
    def test_hard_gate_blocks_even_score_one(self):
        r=record();r['run']['assessment']['details']['gates']=['unsupported_critical_claim'];self.assertFalse(accepted(r['run'],.1))
    def test_sql_without_cosine_is_not_a_low_dense_score(self):
        r=record(cosine=None);self.assertFalse(accepted(r['run'],-1,'cosine'));m=split_summary([r]);self.assertEqual(m['paired_dense_cases'],0);self.assertEqual(m['cosine_not_applicable'],1)
    def test_group_interval_acknowledges_paraphrase_dependence(self):
        rows=[record(group='a'),record(group='a'),record(group='b')];p=curve_point(rows,.85)
        self.assertEqual(p['answered_groups'],2);self.assertGreater(p['zero_error_group_upper95'],.5)
    def test_selection_keeps_current_threshold_when_scores_degenerate(self):
        rows=[record(group=str(i)) for i in range(8)];rule=dict(minimum_answered_queries=5,minimum_answered_groups=3,maximum_empirical_error_rate=.05,maximum_critical_errors=0)
        selected=choose(rows,'weighted',rule,.85);self.assertFalse(selected['identifiable']);self.assertEqual(selected['threshold'],.85)
    def test_selection_can_reject_low_incorrect_scores(self):
        rows=[record(.9,group=str(i)) for i in range(6)]+[record(.7,correct=False,group='bad')]
        rule=dict(minimum_answered_queries=5,minimum_answered_groups=3,maximum_empirical_error_rate=.05,maximum_critical_errors=0)
        chosen=choose(rows,'weighted',rule,.85);self.assertTrue(chosen['identifiable']);self.assertEqual(chosen['selected']['errors'],0)
    def test_unreviewed_accepted_draft_is_an_error(self):
        r=record();r['review']['correct']=None
        with self.assertRaises(ValueError):curve_point([r],.85)
    def test_factual_question_misrouted_to_greeting_is_not_a_correct_answer(self):
        r=record();r['run'].pop('draft');r['review']['correct']=None
        result=split_summary([r]);self.assertEqual(result['live_policy_errors'],1);self.assertEqual(result['factual_direct_answers_without_candidate'],1)
if __name__=='__main__':unittest.main()
