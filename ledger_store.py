"""V9.4.0 persistent paper ledger. SQLite local / optional Supabase PostgREST.
Single-record optimistic concurrency; no automatic fallback on remote errors.
Never log credentials or HTTP response bodies. Existing V930 schema is preserved.
"""
MODULE_RELEASE = 'V10.0.0'
import json, os, sqlite3, re, gzip, base64, hashlib, io
from contextlib import closing
from pathlib import Path
from urllib.parse import urlparse
import requests
import pandas as pd
from forward_research import dump_state, load_state, new_state, scan_stamp, update, utc

KEY='forward_v930_frozen_1'
class StoreError(RuntimeError): pass
class Conflict(StoreError): pass

def payload(state):
    raw=dump_state(state)
    load_state(raw)
    return raw.decode('utf-8')

CODEC='quant-gzip-v1'
MAX_RAW=100_000_000

def encode_compact(state):
    raw=payload(state).encode('utf-8')
    return {'codec':CODEC,'sha256':hashlib.sha256(raw).hexdigest(),
            'raw_bytes':len(raw),'data':base64.b64encode(gzip.compress(raw,compresslevel=6,mtime=0)).decode('ascii')}

def decode_remote(obj):
    if not isinstance(obj,dict):raise StoreError('Invalid ledger object')
    if 'codec' not in obj:return load_state(json.dumps(obj,ensure_ascii=False).encode())
    try:
        if obj['codec']!=CODEC or not 0<obj['raw_bytes']<=MAX_RAW:raise ValueError('codec or size')
        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(obj['data'],validate=True))) as f:
            raw=f.read(MAX_RAW+1)
        if len(raw)!=obj['raw_bytes'] or hashlib.sha256(raw).hexdigest()!=obj['sha256']:raise ValueError('integrity')
        return load_state(raw)
    except (ValueError,KeyError,TypeError,OSError,EOFError,OverflowError) as exc:
        raise StoreError('Compressed ledger integrity failure') from None

class SQLiteStore:
    kind='SQLite · 서버 로컬 (Cloud 재배포 보존 미보장)'
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS quant_ledger (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, state TEXT NOT NULL)')
    def connect(self):return sqlite3.connect(str(self.path),timeout=20)
    def read(self):
        with closing(self.connect()) as db, db: row=db.execute('SELECT revision,state FROM quant_ledger WHERE id=?',(KEY,)).fetchone()
        return (int(row[0]),load_state(row[1].encode())) if row else (None,None)
    def write(self,state,revision):
        raw=payload(state)
        with closing(self.connect()) as db, db:
            if revision is None:
                cur=db.execute('INSERT OR IGNORE INTO quant_ledger VALUES (?,?,?)',(KEY,1,raw))
                rev=1
            else:
                rev=revision+1
                cur=db.execute('UPDATE quant_ledger SET revision=?,state=? WHERE id=? AND revision=?',(rev,raw,KEY,revision))
            if cur.rowcount!=1:raise Conflict('다른 기록이 먼저 저장됨 · 다시 읽기 필요')
        return rev

class SupabaseStore:
    kind='Supabase PostgreSQL · 외부 영구 저장'
    def __init__(self,url,key,session=None):
        u=urlparse(str(url).rstrip('/'))
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):
            raise StoreError('Supabase 프로젝트 HTTPS URL 확인 필요')
        if not key:raise StoreError('Supabase 서버 전용 키 필요')
        self.url=str(url).rstrip('/')+'/rest/v1/quant_paper_ledger'
        self.headers={'apikey':str(key),'Content-Type':'application/json','Prefer':'return=representation'}
        if str(key).count('.')==2:self.headers['Authorization']='Bearer '+str(key)
        self.session=session or requests.Session()
        self.compact=False
    def request(self,method,**kw):
        try:r=self.session.request(method,self.url,headers=self.headers,timeout=30,allow_redirects=False,**kw)
        except requests.RequestException as exc:
            print(f'::error::Ledger {method} transport failure: {type(exc).__name__}', flush=True)
            raise StoreError('외부 저장 연결 실패: '+type(exc).__name__) from None
        if r.status_code==409:
            print(f'::warning::Ledger {method} HTTP 409', flush=True)
            raise Conflict('외부 저장 충돌')
        if not 200<=r.status_code<300:
            code=''
            try:
                candidate=r.json().get('code','')
                if isinstance(candidate,str) and re.fullmatch(r'(?:[A-Z0-9]{5}|PGRST[0-9]{3})',candidate):code=candidate
            except (ValueError,AttributeError):pass
            print(f'::error::Ledger {method} HTTP {r.status_code}'+(f' code={code}' if code else ''), flush=True)
            raise StoreError(f'외부 저장 HTTP {r.status_code} · 설정/권한/테이블 확인')
        try:rows=r.json()
        except ValueError:raise StoreError('외부 저장 응답 형식 오류') from None
        if not isinstance(rows,list):raise StoreError('외부 저장 응답 형식 오류')
        return rows
    def read(self):
        rows=self.request('GET',params={'id':'eq.'+KEY,'select':'revision,state','limit':1})
        if not rows:return None,None
        r=rows[0];state=decode_remote(r['state']);self.compact=r['state'].get('codec')==CODEC
        return int(r['revision']),state
    def write(self,state,revision):
        body={'revision':1 if revision is None else revision+1,'state':encode_compact(state) if self.compact else json.loads(payload(state))}
        if revision is None:rows=self.request('POST',params={'select':'revision'},json={'id':KEY,**body})
        else:rows=self.request('PATCH',params={'id':'eq.'+KEY,'revision':'eq.'+str(revision),'select':'revision'},json=body)
        if len(rows)!=1 or rows[0].get('revision')!=body['revision']:raise Conflict('다른 기록이 먼저 저장됨 · 다시 읽기 필요')
        return body['revision']

def config(get=None):
    get=get or (lambda k:None)
    return {k:os.environ.get(k) or get(k) for k in ('QUANT_SUPABASE_URL','QUANT_SUPABASE_KEY','QUANT_LEDGER_PATH','QUANT_LEDGER_PASSWORD')}

def open_store(cfg):
    url,key=cfg.get('QUANT_SUPABASE_URL'),cfg.get('QUANT_SUPABASE_KEY')
    if url or key:
        if not (url and key):raise StoreError('외부 저장 URL과 키 모두 설정 필요 · 로컬 대체 저장하지 않음')
        return SupabaseStore(url,key)
    return SQLiteStore(cfg.get('QUANT_LEDGER_PATH') or '.quant_state/forward.sqlite3')

def initialize(store,now,raw=None):
    """Never overwrite an existing ledger via restore/start."""
    revision,state=store.read()
    if state is not None:raise Conflict('이미 저장된 계좌 존재 · 덮어쓰기 금지')
    state=load_state(raw) if raw is not None else new_state(now)
    if utc(state['last_action'])>utc(now):raise StoreError('미래 기록 복원 금지')
    return store.write(state,None),state

def checkpoint(store,data,now):
    """Persist once per new observation; retry CAS once using latest state.
    Cached identical scans can be revisited manually after time changes but do not
    create new records automatically. Settlement time is actual checkpoint time.
    """
    for attempt in range(2):
        revision,state=store.read()
        if state is None:return revision,state,{'status':'미초기화 · 명시적 시작 필요','queued':0}
        stamp=scan_stamp(data)
        if any(x['scan']==str(stamp) for x in state['observations']):
            return revision,state,{'status':'동일 스캔 이미 저장 · 중복 기록 생략','queued':0}
        if state['observations'] and stamp<max(utc(x['scan']) for x in state['observations']):
            return revision,state,{'status':'이전 캐시 스캔 · 저장 생략','queued':0}
        updated,status=update(state,data,now)
        try:return store.write(updated,revision),updated,status
        except Conflict:
            if attempt:raise
    raise Conflict('동시 기록 충돌')
