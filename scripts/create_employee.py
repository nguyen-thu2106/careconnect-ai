"""Create a native staff account interactively; never accepts passwords in command arguments."""
import argparse
from getpass import getpass
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sqlalchemy import select
from app.db.session import session_factory
from app.db.models import Employee,EmployeeSession
from app.employees.auth import hash_password
from app.scm.postgres_store import utcnow

def main():
    parser=argparse.ArgumentParser(description='Create a CareConnect employee; password is entered privately.')
    parser.add_argument('--email',required=True);parser.add_argument('--name',required=True)
    parser.add_argument('--reset-password',action='store_true')
    args=parser.parse_args();email=args.email.strip().lower();name=args.name.strip()
    if '@' not in email or len(email)>254 or not 1<=len(name)<=160:parser.error('Email hoặc tên không hợp lệ.')
    password=getpass('Mat khau (12-128 ky tu): ')
    if password!=getpass('Nhap lai mat khau: '):raise SystemExit('Mat khau khong khop.')
    try:encoded=hash_password(password)
    except ValueError as error:raise SystemExit(str(error)) from None
    with session_factory().begin() as db:
        employee=db.scalar(select(Employee).where(Employee.email==email).with_for_update())
        if employee and not args.reset_password:raise SystemExit('Tai khoan da ton tai. Dung --reset-password neu can doi mat khau.')
        if employee:
            employee.password_hash=encoded
            for session in db.scalars(select(EmployeeSession).where(EmployeeSession.employee_id==employee.employee_id,EmployeeSession.revoked_at.is_(None))):
                session.revoked_at=utcnow()
        else:db.add(Employee(email=email,full_name=name,password_hash=encoded,active=True))
    print('Da luu tai khoan. Dang nhap tai http://127.0.0.1:5173/#/employee')

if __name__=='__main__':main()
