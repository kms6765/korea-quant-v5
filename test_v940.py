from ledger_store import SQLiteStore,SupabaseStore,Conflict,StoreError,open_store,initialize,checkpoint,KEY
from forward_research import new_state,dump_state,load_state,summary
from test_v930 import fixture,START,STAMP,LOCK,MON
import json,pytest
from io import BytesIO
from zipfile import ZipFile
from export_bundle import build_zip

def test_sqlite_reopen_and_scan_idempotence(tmp_path):
    p=tmp_path/'ledger.sqlite3';store=SQLiteStore(p)
    assert store.read()==(None,None)
    rev,state=initialize(store,START);assert rev==1
    d=fixture();d['etf_holdings']=[{'ETF':'ABC','weight_pct':2.3}]
    rev,state,info=checkpoint(store,d,LOCK)
    assert rev==2 and info['queued']==2 and len(state['stock_observations'])==1 and len(state['etf_observations'])==1
    second=SQLiteStore(p);assert second.read()==(2,state)
    rev,s2,info=checkpoint(second,d,'2026-12-11 07:23Z');assert rev==2 and s2==state
    rev,s3,info=checkpoint(second,fixture(MON,'2026-12-14',True),'2026-12-14 07:12Z')
    assert rev==3 and len(s3['trades'])==2 and len(s3['equity'])==7
    assert SQLiteStore(p).read()==(3,s3)

def test_cas_and_no_overwrite(tmp_path):
    p=tmp_path/'s.db';a=SQLiteStore(p);b=SQLiteStore(p)
    r,s=initialize(a,START);rb,sb=b.read();assert rb==r
    a.write(s,r)
    with pytest.raises(Conflict):b.write(sb,rb)
    with pytest.raises(Conflict):initialize(b,LOCK,dump_state(s))
    assert b.read()[0]==2

def test_restore_legacy_and_future(tmp_path):
    p=tmp_path/'s.db';a=SQLiteStore(p);s=new_state(START)
    s.pop('stock_observations');s.pop('etf_observations')
    r,t=initialize(a,LOCK,dump_state(s));assert r==1 and t['stock_observations']==[] and t['etf_observations']==[]
    with pytest.raises(StoreError):initialize(SQLiteStore(tmp_path/'s2.db'),START,dump_state(new_state(LOCK)))

def test_no_implicit_init_and_no_stale_write(tmp_path):
    a=SQLiteStore(tmp_path/'s.db');assert checkpoint(a,fixture(),LOCK)[1] is None
    initialize(a,START)
    r,s,_=checkpoint(a,fixture(),LOCK)
    r2,s2,_=checkpoint(a,fixture('2026-12-11 07:19Z'),'2026-12-11 07:24Z');assert r2==r and s2==s
    with pytest.raises(StoreError):open_store({'QUANT_SUPABASE_URL':'https://example.supabase.co'})

def test_mock_supabase_revision_and_auth():
    class Response:
        def __init__(self,code,rows):self.status_code=code;self.rows=rows
        def json(self):return self.rows
    class Mock:
        row=None
        def request(self,method,url,headers,timeout,allow_redirects,**kw):
            assert url.startswith('https://') and headers['apikey']=='secret' and not allow_redirects
            if method=='GET':return Response(200,[self.row] if self.row else [])
            assert kw['params']['select']=='revision'
            if method=='POST':
                if self.row:return Response(409,[])
                self.row=kw['json'];return Response(201,[{'revision':self.row['revision']}])
            if kw['params']['revision']!='eq.'+str(self.row['revision']):return Response(200,[])
            self.row={**self.row,**kw['json']};return Response(200,[{'revision':self.row['revision']}])
    store=SupabaseStore('https://example.supabase.co','secret',Mock())
    r,s=initialize(store,START);assert store.read()==(1,s)
    r2,s2,_=checkpoint(store,fixture(),LOCK);assert r2==2 and len(s2['plans'])==2
    with pytest.raises(Conflict):store.write(s,1)
    with pytest.raises(Conflict):initialize(store,LOCK)
    with pytest.raises(StoreError):SupabaseStore('http://example.com','secret')

def test_remote_error_is_not_empty():
    class Bad:
        def request(self,*a,**kw):
            class Resp:status_code=401
            return Resp()
    s=SupabaseStore('https://example.supabase.co','secret',Bad())
    with pytest.raises(StoreError,match='HTTP 401'):s.read()

def test_missing_bar_atomic_and_new_scan_recovery(tmp_path):
    a=SQLiteStore(tmp_path/'s.db');initialize(a,START);checkpoint(a,fixture(),LOCK)
    r,s,info=checkpoint(a,fixture(MON,'2026-12-14',True,True),'2026-12-14 07:12Z')
    assert info['blocked'] and len(s['trades'])==0
    r,s,info=checkpoint(a,fixture('2026-12-14 07:13Z','2026-12-14',True),'2026-12-14 07:14Z')
    assert len(s['trades'])==2 and not info['blocked']

def test_export_persistent_state():
    s=new_state(START);z=ZipFile(BytesIO(build_zip({'forward_state':s,'forward_summary':summary(s),'persistence_status':[{'상태':'저장 완료'}]})))
    assert z.testzip() is None
    for n in ('persistence_status_v1000.csv','forward_ledger_v1000.json','forward_stock_observations_v1000.csv','forward_etf_observations_v1000.csv'):assert n in z.namelist()
