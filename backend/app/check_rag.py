"""Real baseline RAG smoke; calls Gemini and consumes API quota."""
import argparse
from datetime import date
import json
from pathlib import Path

from app.ingestion.embedding import write_json
from app.rag.engine import rag_engine


def main():
    root=Path(__file__).resolve().parents[2]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,default=root/'.run/reports/rag_smoke_m2.2.json')
    parser.add_argument('--query',action='append')
    args=parser.parse_args()
    if args.report.resolve().is_relative_to(root/'datasets'):
        parser.error('Report must be outside the source dataset.')
    queries=args.query or ['Tôi gửi yêu cầu đặt lịch qua chat thì lịch đã được xác nhận chưa?',
                          'Giá khám tổng quát ban đầu ở chi nhánh Trung Tâm là bao nhiêu?',
                          'Làm thế nào để gửi yêu cầu xóa dữ liệu cá nhân?']
    results=[]
    for query in queries:
        try:
            result=rag_engine().answer(query)
            results.append(dict(query=query,status='passed',**result))
            print(json.dumps(dict(query=query,action=result['action'],source_ids=result['source_ids'],answer=result['answer']),ensure_ascii=True),flush=True)
        except Exception as exc:
            results.append(dict(query=query,status='failed',code=getattr(exc,'code','rag_failed'),message=str(exc)))
            print(json.dumps(results[-1],ensure_ascii=True),flush=True)
    report=dict(stage='M2.2',status='passed' if all(row['status']=='passed' for row in results) else 'failed',results=results,
                scope='Real query/retrieval/Gemini/citation smoke; not baseline evaluation metrics.')
    write_json(args.report,report)
    return 0 if report['status']=='passed' else 1


if __name__=='__main__': raise SystemExit(main())
