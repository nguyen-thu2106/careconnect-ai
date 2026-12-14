"""Validate frozen M7.2 files offline; no credentials or running server needed."""
import argparse,json
from pathlib import Path
from m72.source import ROOT
from m72.validate import validate_files

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',default=str(ROOT/'evaluation/m7.2/v1'));parser.add_argument('--report')
    args=parser.parse_args();report=validate_files(args.dataset)
    if args.report:
        target=Path(args.report);target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in {'qa_gap_links','within_split_normalized_duplicates','near_duplicate_audit','limitations'}},ensure_ascii=False))
