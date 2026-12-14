"""Project existing measurements into a release report; optional explicit USD/token rates."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.admin.evaluations import evaluations

def main():
    p=argparse.ArgumentParser();p.add_argument('--input-usd-per-million',type=float);p.add_argument('--output-usd-per-million',type=float);args=p.parse_args()
    if any(v is not None and (v<0 or not __import__('math').isfinite(v)) for v in [args.input_usd_per_million,args.output_usd_per_million]):p.error('Rates must be finite and nonnegative.')
    usage=json.loads((ROOT/'reports/rag_experiments_m7.4/run3/usage_summary.json').read_text())
    cost=None
    if args.input_usd_per_million is not None and args.output_usd_per_million is not None:cost=(usage['observed_prompt_tokens']*args.input_usd_per_million+usage['observed_candidate_tokens']*args.output_usd_per_million)/1e6
    report={'source':'M7.4 run3 usage_summary.json','scope':'partial historical experimental traffic; excludes preflight, diagnostics, aborted runs; not production per-conversation cost or billing','observed_prompt_tokens':usage['observed_prompt_tokens'],'observed_output_tokens':usage['observed_candidate_tokens'],'http_with_usage':usage['http_with_usage'],'http_without_usage':usage['http_without_usage'],'estimated_usd_observed_only':cost,'input_usd_per_million':args.input_usd_per_million,'output_usd_per_million':args.output_usd_per_million,'pricing_source':'operator-supplied rates; no pricing assumption' if cost is not None else 'N/A; provide verified rates for exact Gemini model/tier, date, caching/thinking/batch rules','limitations':['Unknown billed tokens and missing usage prevent a complete bill. Reasoning/cache token breakdown is unavailable here.','No model invocation, no production threshold or model switch.','p95 in experiments is measured per variant/split on completed outputs; warm HTTP/catalog timing is a different quantity.'],'evaluations':evaluations()}
    out=ROOT/'reports/deployment_m8';out.mkdir(exist_ok=True,parents=True);(out/'measurement-analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps({k:v for k,v in report.items() if k!='evaluations'},indent=2))
if __name__=='__main__':main()
