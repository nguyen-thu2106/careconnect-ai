"""Opaque employee cookies, revocable server sessions and bounded password verification."""
from datetime import timedelta
import hashlib
import hmac
import secrets
from uuid import UUID
from sqlalchemy import select, func, text
from app.db.models import Employee, EmployeeSession, EmployeeLoginAttempt
from app.scm.postgres_store import utcnow
from app.scm.store import ConversationError

COOKIE='careconnect_employee'
ITERATIONS=600_000

def digest(value):return hashlib.sha256(value.encode()).hexdigest()

def hash_password(password):
    if not 12<=len(password)<=128:raise ValueError('Mật khẩu cần từ 12 đến 128 ký tự.')
    salt=secrets.token_hex(16)
    result=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),ITERATIONS).hex()
    return f'pbkdf2_sha256${ITERATIONS}${salt}${result}'

def verify_password(password,encoded):
    try:
        algorithm,iterations,salt,expected=encoded.split('$')
        if algorithm!='pbkdf2_sha256' or not 100_000<=int(iterations)<=2_000_000 or len(password)>128:return False
        actual=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),int(iterations)).hex()
        return hmac.compare_digest(actual,expected)
    except (ValueError,TypeError):return False

DUMMY='pbkdf2_sha256$600000$'+'00'*16+'$'+'00'*32

def csrf(token):return hmac.new(token.encode(),b'careconnect-employee-csrf-v1','sha256').hexdigest()

def check_origin(request):
    from urllib.parse import urlsplit
    origin=request.headers.get('origin')
    if origin:
        parsed=urlsplit(origin)
        base=str(request.base_url).rstrip('/')
        if origin!=base and not (parsed.scheme=='http' and parsed.netloc in {'127.0.0.1:5173','localhost:5173'} and request.url.hostname in {'127.0.0.1','localhost'}):
            raise ConversationError(403,'origin_forbidden','Nguồn truy cập không được phép.')

def authenticate(db,token,*,write_csrf=None,write=False):
    if not token or len(token)>256:raise ConversationError(401,'employee_login_required','Vui lòng đăng nhập nhân viên.')
    session=db.scalar(select(EmployeeSession).where(EmployeeSession.token_hash==digest(token)))
    if session is None or session.revoked_at or session.expires_at<=utcnow():
        raise ConversationError(401,'employee_session_expired','Phiên nhân viên đã hết hạn. Vui lòng đăng nhập lại.')
    employee=db.get(Employee,session.employee_id)
    if employee is None or not employee.active:raise ConversationError(401,'employee_inactive','Tài khoản nhân viên không còn hoạt động.')
    if write and not hmac.compare_digest(write_csrf or '',csrf(token)):
        raise ConversationError(403,'csrf_invalid','Phiên xác nhận không hợp lệ. Vui lòng tải lại trang.')
    return employee,session

def principal(request,store,write=False):
    check_origin(request)
    token=request.cookies.get(COOKIE)
    if request.headers.get('authorization'):
        raise ConversationError(400,'ambiguous_identity','API nhân viên chỉ nhận phiên đăng nhập nhân viên.')
    with store.sessions.begin() as db:
        employee,_=authenticate(db,token,write_csrf=request.headers.get('x-csrf-token'),write=write)
        return str(employee.employee_id)

def login(store,email,password,address):
    email=email.strip().lower();now=utcnow()
    with store.sessions.begin() as db:
        employee=db.scalar(select(Employee).where(Employee.email==email))
        encoded=employee.password_hash if employee else DUMMY
    valid=verify_password(password,encoded)
    token=None;result=None;limited=False
    with store.sessions.begin() as db:
        db.execute(text('SELECT pg_advisory_xact_lock(6342026)'))
        account=digest(email);ip=digest(address)
        recent=select(EmployeeLoginAttempt).where(EmployeeLoginAttempt.created_at>=now-timedelta(minutes=5))
        account_count=db.scalar(select(func.count()).select_from(recent.where(EmployeeLoginAttempt.account_hash==account).subquery()))
        ip_count=db.scalar(select(func.count()).select_from(recent.where(EmployeeLoginAttempt.address_hash==ip).subquery()))
        limited=account_count>=10 or ip_count>=30
        if not limited:
            db.add(EmployeeLoginAttempt(account_hash=account,address_hash=ip,created_at=now))
            current=db.get(Employee,employee.employee_id) if employee else None
            if valid and current and current.active and current.password_hash==encoded:
                token=secrets.token_urlsafe(32)
                db.add(EmployeeSession(employee_id=current.employee_id,token_hash=digest(token),expires_at=now+timedelta(hours=8)))
                result=dict(employee_id=str(current.employee_id),full_name=current.full_name,email=current.email,role=current.role,csrf_token=csrf(token))
    if limited:raise ConversationError(429,'employee_login_limited','Đăng nhập quá nhiều lần. Vui lòng thử lại sau 5 phút.')
    if token is None:raise ConversationError(401,'employee_login_failed','Email hoặc mật khẩu không đúng.')
    return token,result
