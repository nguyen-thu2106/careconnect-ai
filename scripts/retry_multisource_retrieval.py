"""One separate recovery attempt for failed provider-classification retrieval cases. No relabeling."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
from evaluate_multisource import freeze,warm,retrieve,read,MultiSourceEngine


def main():
    folder=ROOT/'reports/multisource_m3.2/validated';freeze(folder)
    engine=MultiSourceEngine()
    try:
        warm(engine,folder,'retrieval-recovery')
        for name,path in [('regression',ROOT/'datasets/evaluation/retrieval_dataset.json'),('new',ROOT/'evaluation/multisource_m3.2.json')]:
            for item in read(path)['items']:
                first=folder/'retrieval'/name/f'{item["id"]}.json'
                if not first.exists():continue
                row=read(first)
                if row['status']=='failed' and row.get('error_code') in {'understanding_provider_error','understanding_timeout','invalid_understanding'}:
                    retrieve(engine,item,folder/'recovery',name)
    finally:engine.reranker.close()


if __name__=='__main__':main()
