"""Bind explicit reviewer decisions to immutable saved answer/context hashes. No scoring model."""
import argparse
import hashlib
import json
from pathlib import Path
from baseline_metrics import validate_grade

ROOT=Path(__file__).resolve().parents[1]


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/baseline_m2.3')
    args=parser.parse_args();folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets'): parser.error('Reviews must stay outside datasets')
    decisions=json.loads((folder/'review_decisions.json').read_text(encoding='utf-8'))
    reviews=[]
    for decision in decisions:
        attempt=json.loads((folder/'qa'/decision['id']/f'attempt-{decision["attempt"]}.json').read_text(encoding='utf-8'))
        review=dict(decision,answer_sha256=sha(attempt.get('result',{}).get('answer','')),
                    context_sha256=sha(json.dumps(attempt.get('context',{}),ensure_ascii=False,sort_keys=True)),
                    reviewer='Codex assistant qualitative review',rubric='docs/m2.3-methodology.md')
        validate_grade(review,attempt);reviews.append(review)
    keys={(x['id'],x['attempt']) for x in reviews}
    if len(keys)!=len(reviews): raise ValueError('Duplicate decision')
    (folder/'reviews.json').write_text(json.dumps(reviews,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(reviewed_attempts=len(reviews),gemini_judge_calls=0)))


if __name__=='__main__': main()
