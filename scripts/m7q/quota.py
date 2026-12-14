import hashlib,io,json,os,sqlite3,time,urllib.error
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PACIFIC=ZoneInfo('America/Los_Angeles')
def day(now):return datetime.fromtimestamp(now,timezone.utc).astimezone(PACIFIC).date().isoformat()
def sha(value):return hashlib.sha256(value).hexdigest()
def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.tmp-'+str(os.getpid()))
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8');os.replace(temp,path)

class Pause(BaseException):
    def __init__(self,reason):self.reason=reason;super().__init__(reason)

class Ledger:
    def __init__(self,path,project,model,now=time.time):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.key=sha((project+'\0'+model).encode());self.model=model;self.now=now
        with self.db() as db:db.executescript('''
CREATE TABLE IF NOT EXISTS grants(k TEXT,day TEXT,used INTEGER,anchor INTEGER,confirmed REAL,PRIMARY KEY(k,day));
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY,k TEXT,day TEXT,at REAL,tokens INTEGER,status TEXT,unit TEXT,http_status INTEGER,duration REAL);
CREATE TABLE IF NOT EXISTS blocks(k TEXT PRIMARY KEY,until_at REAL,reason TEXT);
''')
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=5);db.row_factory=sqlite3.Row
        try:
            db.execute('BEGIN IMMEDIATE');yield db;db.commit()
        except BaseException:db.rollback();raise
        finally:db.close()
    def grant(self,used):
        if type(used)!=int or not 0<=used<=500:raise ValueError('Today usage must be an integer 0..500.')
        now=self.now();d=day(now)
        with self.db() as db:
            count=db.execute('SELECT count(*) FROM calls WHERE k=? AND day=?',(self.key,d)).fetchone()[0]
            anchor=db.execute('SELECT coalesce(max(id),0) FROM calls WHERE k=?',(self.key,)).fetchone()[0]
            db.execute('INSERT OR REPLACE INTO grants VALUES(?,?,?,?,?)',(self.key,d,max(used,count),anchor,now))
        return self.status()
    def _status(self,db):
        now=self.now();d=day(now);g=db.execute('SELECT * FROM grants WHERE k=? AND day=?',(self.key,d)).fetchone()
        count=db.execute('SELECT count(*) FROM calls WHERE k=? AND day=?',(self.key,d)).fetchone()[0]
        block=db.execute('SELECT * FROM blocks WHERE k=? AND until_at>?',(self.key,now)).fetchone()
        if not g:return dict(status='waiting_for_today_usage',day_pacific=d,remaining=0,charged_requests=count)
        after=db.execute('SELECT count(*) FROM calls WHERE k=? AND day=? AND id>?',(self.key,d,g['anchor'])).fetchone()[0]
        remaining=max(0,min(300-count,500-g['used']-after-100))
        return dict(status='provider_blocked' if block else 'ready' if remaining else 'daily_budget_exhausted',day_pacific=d,remaining=remaining,charged_requests=count,dashboard_usage_at_confirmation=g['used'],confirmed_at_utc=datetime.fromtimestamp(g['confirmed'],timezone.utc).isoformat(),block_reason=block['reason'] if block else None)
    def status(self):
        with self.db() as db:return self._status(db)
    def check_unit(self,reserve):
        s=self.status()
        if s['status']!='ready':raise Pause(s['status'])
        if s['remaining']<reserve:raise Pause('insufficient_budget_for_next_unit')
    def reserve(self,unit,tokens):
        if tokens>100000:raise Pause('request_exceeds_conservative_token_budget')
        now=self.now()
        with self.db() as db:
            s=self._status(db)
            if s['status']!='ready':raise Pause(s['status'])
            window=db.execute('SELECT * FROM calls WHERE k=? AND at>? ORDER BY at',(self.key,now-65)).fetchall()
            wait=max(0,12-(now-window[-1]['at'])) if window else 0
            if len(window)>=5 or sum(r['tokens'] for r in window)+tokens>100000:wait=max(wait,65-(now-window[0]['at']))
            if wait>0:return None,wait+.02
            c=db.execute('INSERT INTO calls(k,day,at,tokens,status,unit) VALUES(?,?,?,?,?,?)',(self.key,day(now),now,tokens,'reserved',unit))
            return c.lastrowid,0
    def finish(self,ident,status,tokens=None,http_status=None,duration=0):
        with self.db() as db:db.execute('UPDATE calls SET status=?,tokens=max(tokens,coalesce(?,tokens)),http_status=?,duration=? WHERE id=?',(status,tokens,http_status,duration,ident))
    def block(self,reason,seconds=None):
        now=self.now()
        if seconds is None:
            current=datetime.fromtimestamp(now,timezone.utc).astimezone(PACIFIC);until=datetime.combine(current.date()+timedelta(days=1),datetime.min.time(),PACIFIC).timestamp()
        else:until=now+max(65,seconds)
        with self.db() as db:db.execute('INSERT OR REPLACE INTO blocks VALUES(?,?,?)',(self.key,until,reason))
    def events(self):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT id,day,at,tokens,status,unit,http_status,duration FROM calls WHERE k=? ORDER BY id',(self.key,))]

class Clock:
    """Worker-only active clock: quota waits excluded, replayed network time restored."""
    def __init__(self):self.waited=0.;self.replayed=0.
    def perf_counter(self):return time.perf_counter()-self.waited+self.replayed
    def monotonic(self):return time.monotonic()-self.waited+self.replayed
    def __getattr__(self,key):return getattr(time,key)
    def sleep_quota(self,seconds,sleeper=time.sleep):
        start=time.perf_counter();sleeper(seconds);self.waited+=time.perf_counter()-start

@contextmanager
def singleton(path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0);handle.write(b'0');handle.flush();handle.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise Pause('another_project_worker_is_running') from None
        try:yield
        finally:
            handle.seek(0)
            if os.name=='nt':msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle,fcntl.LOCK_UN)

class Transport:
    def __init__(self,ledger,folder,opener,clock=None,sleeper=time.sleep):
        self.ledger=ledger;self.folder=Path(folder);self.opener=opener;self.clock=clock or Clock();self.sleeper=sleeper;self.scope='';self.limit=1;self.ordinal=0;self.started=set();self.reuses=0
    def context(self,scope,limit):
        if scope!=self.scope:self.scope=scope;self.ordinal=0
        self.limit=limit
    def open(self,request,*a,**kw):
        if request.full_url!='https://generativelanguage.googleapis.com/v1beta/models/'+self.ledger.model+':generateContent':raise Pause('unapproved_endpoint')
        payload=request.data or b'';key=request.get_header('X-goog-api-key')
        if key and key.encode() in payload:raise Pause('credential_in_model_input')
        # Ordinal is required: repeated identical prompts in the same arm can be distinct operations.
        self.ordinal+=1;ident=sha((self.scope+'\0'+str(self.ordinal)+'\0'+request.full_url).encode()+payload)
        path=self.folder/'response_tapes'/sha(self.scope.encode())/(str(self.ordinal)+'.json')
        if path.exists():
            tape=json.loads(path.read_text(encoding='utf-8'))
            envelope={k:v for k,v in tape.items() if k!='envelope_sha256'}
            if tape['identity']!=ident or tape.get('envelope_sha256')!=sha(json.dumps(envelope,sort_keys=True,ensure_ascii=False).encode()):raise Pause('resume_request_identity_or_tape_changed')
            self.clock.replayed+=tape['network_seconds'];self.reuses+=1;return io.BytesIO(json.dumps(tape['response']).encode())
        pilot=self.folder/'pilot_budget.json'
        if pilot.exists():
            policy=json.loads(pilot.read_text(encoding='utf-8'))
            if policy['active']:
                spent=sum(e['id']>policy['anchor'] for e in self.ledger.events())
                if spent>=policy['max_requests']:raise Pause('pilot_request_cap_reached')
        if self.scope not in self.started:self.ledger.check_unit(self.limit);self.started.add(self.scope)
        tokens=len(payload)+1024 # Conservative UTF-8 byte reserve, not a provider token count.
        while True:
            request_id,delay=self.ledger.reserve(self.scope,tokens)
            if not delay:break
            print(json.dumps({'quota_wait_seconds':round(min(delay,55),2),'unit':self.scope}),flush=True)
            self.clock.sleep_quota(min(delay,55),self.sleeper)
        start=time.perf_counter()
        try:
            with self.opener(request,*a,**kw) as response:raw=response.read(4*1024*1024)
            data=json.loads(raw);duration=time.perf_counter()-start
            if key and key.encode() in raw:
                self.ledger.finish(request_id,'credential_in_response',duration=duration);raise Pause('credential_in_response_not_persisted')
            if data.get('modelVersion') and data['modelVersion']!=self.ledger.model:
                self.ledger.finish(request_id,'model_identity_changed',duration=duration);self.ledger.block('model_identity_changed',86400);raise Pause('model_identity_changed')
            tape=dict(identity=ident,response=data,network_seconds=duration,ledger_request_id=request_id)
            tape['envelope_sha256']=sha(json.dumps(tape,sort_keys=True,ensure_ascii=False).encode());write(path,tape)
            self.ledger.finish(request_id,'ok',data.get('usageMetadata',{}).get('promptTokenCount'),200,duration)
            return io.BytesIO(raw)
        except urllib.error.HTTPError as error:
            self.ledger.finish(request_id,'http_error',http_status=error.code,duration=time.perf_counter()-start)
            daily=False;delay=120;quota=[]
            try:
                details=json.loads(error.read()).get('error',{}).get('details',[])
                for item in details:
                    for v in item.get('violations',[]):
                        quota.append({k:v[k] for k in ['quotaMetric','quotaId','quotaValue'] if k in v});daily=daily or 'PerDay' in v.get('quotaId','')
                    if 'retryDelay' in item:delay=max(65,float(item['retryDelay'].removesuffix('s')))
            except (ValueError,TypeError,AttributeError):pass
            error.close();write(self.folder/'provider_pause.json',{'http_status':error.code,'daily':daily,'quota':quota})
            self.ledger.block('http_'+str(error.code),None if daily else delay if error.code in {429,500,502,503,504} else 86400)
            raise Pause('provider_http_'+str(error.code)) from None
        except Exception as error:
            self.ledger.finish(request_id,'uncertain_or_invalid_response',duration=time.perf_counter()-start)
            raise Pause('uncertain_transport_'+type(error).__name__) from None
