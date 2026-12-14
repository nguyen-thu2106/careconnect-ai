"""Local operator tool; no public role self-registration."""
import argparse,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sqlalchemy import select
from app.db.session import session_factory
from app.db.models import Employee
from app.knowledge.service import audit

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--email',required=True);parser.add_argument('--role',choices=['employee','admin'],required=True)
    args=parser.parse_args()
    with session_factory().begin() as db:
        row=db.scalar(select(Employee).where(Employee.email==args.email.strip().lower()).with_for_update())
        if not row:raise SystemExit('Không tìm thấy tài khoản.')
        old=row.role;row.role=args.role
        audit(db,None,row.employee_id,'role_changed_local_operator',dict(before=old,after=args.role))
    print('Đã cập nhật quyền. Tải lại dashboard để áp dụng.')

if __name__=='__main__':main()
