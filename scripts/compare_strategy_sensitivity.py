"""Validation-only strategy sensitivity; preserve .65 unless evidence supports deployment."""
import argparse,json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from summarize_answerability import read,write,cases,sha
from answerability_metrics import canonical_sha
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/confidence_m4.3/validated')
    folder=parser.parse_args().run_dir.resolve()
    if not folder.is_relative_to(ROOT/'reports/confidence_m4.3'):parser.error('Use an M4.3 report directory')
    if (folder/'selection.json').exists():raise RuntimeError('Do not alter strategy evaluation after test selection')
    plan=read(folder/'strategy_plan.json');dataset={r['id']:r for r in cases('validation')};results={};hashes={}
    for variant,info in plan.items():
        rows=[]
        for cid in info['rerun_ids']:
            path=folder/'runs'/variant/'validation'/(cid+'.json');data=read(path)
            assert data['strategy_threshold']==info['threshold'] and data['variant']==variant
            run=data['attempts'][0];base_path=folder/'runs/base/validation'/(cid+'.json');base=read(base_path)['attempts'][0]
            # If a rerun generated a candidate, require a separate source-based review bound to that candidate.
            review=None
            if run.get('draft'):
                path_review=folder/'reviews'/f'{variant}.json'
                mapping={r['id']:r for r in read(path_review)['items']};review=mapping[cid]
                assert review['draft_sha256']==canonical_sha(run['draft']) and review['context_sha256']==canonical_sha(run.get('context',run.get('retrieved_context')))
            action=run.get('result',{}).get('action');original=base.get('result',{}).get('action');expected=dataset[cid]['expected_action']
            rows.append(dict(id=cid,source_answerable=dataset[cid]['answerable'],expected_action=expected,base_action=original,variant_action=action,
                rerun_reason='unknown_trace_after_technical_failure' if cid in info.get('unknown_trace_requires_rerun',[]) else 'known_strategy_branch_change',
                base_matches=original==expected,variant_matches=action==expected,base_status=base['status'],variant_status=run['status'],
                base_ms=base['total_ms'],variant_ms=run['total_ms'],draft_correct=review['correct'] if review else None,critical_error=review['critical_error'] if review else False,
                technical_http_failures=sum(c.get('http_status')!=200 for a in data['attempts'] for c in a['provider_attempts'])))
            hashes[str(path.relative_to(ROOT))]=sha(path)
        assert len(rows)+len(info['branch_equivalent_ids'])==60
        results[variant]=dict(threshold=info['threshold'],rerun_cases=len(rows),branch_equivalent_cases=len(info['branch_equivalent_ids']),rows=rows,
            originally_correct=sum(r['base_matches'] for r in rows),variant_correct=sum(r['variant_matches'] for r in rows),
            known_branch_improvements=sum(not r['base_matches'] and r['variant_matches'] for r in rows if r['rerun_reason']=='known_strategy_branch_change'),
            known_branch_regressions=sum(r['base_matches'] and not r['variant_matches'] for r in rows if r['rerun_reason']=='known_strategy_branch_change'),
            critical_draft_errors=sum(r['critical_error'] for r in rows))
    report=dict(status='complete',selection_data='validation only',retained_threshold=.65,conclusion='sensitivity_evaluated_keep_provisional',variants=results,
        rationale='Single stochastic reruns and provider failures do not establish a robust correctness improvement. Keep .65; .9 is counterfactual and not deployable with current .85 policy order.',
        variant_run_hashes=hashes,source_sha256=sha(Path(__file__)),
        provenance='Base config SHA remains in evaluator policy metadata; each row explicitly records the actual strategy override. No live policy changed.')
    write(folder/'strategy_summary.json',report);print(json.dumps({k:report[k] for k in ['status','retained_threshold','conclusion']},indent=2))
if __name__=='__main__':main()
