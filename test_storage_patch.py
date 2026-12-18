import pytest
from research_archive import Remote,ArchiveError
from ledger_store import SupabaseStore,StoreError
class Response:
    def __init__(self,status,content=b'',obj=None):
        self.status_code=status;self.content=content;self.obj=obj
    def json(self):return self.obj
class Session:
    def __init__(self,responses):self.responses=iter(responses);self.calls=[]
    def request(self,method,url,**kw):
        self.calls.append(method);return next(self.responses)
def test_existing_object_no_post():
    s=Session([Response(200,b'abc')])
    assert Remote('https://example.com','key',s).put('objects/a.gz',b'abc','application/gzip')==(b'abc',False)
    assert s.calls==['GET']
@pytest.mark.parametrize('status',[201,409])
def test_new_or_racing_object(status):
    s=Session([Response(404),Response(status),Response(200,b'abc')])
    assert Remote('https://example.com','key',s).put('objects/a.gz',b'abc','application/gzip')==(b'abc',status==201)
    assert s.calls==['GET','POST','GET']
def test_permission_failure_no_post():
    s=Session([Response(403)])
    with pytest.raises(ArchiveError):Remote('https://example.com','key',s).put('objects/a.gz',b'abc','application/gzip')
    assert s.calls==['GET']
def test_safe_sql_code(capsys):
    s=Session([Response(500,obj={'code':'57014','message':'private secret'})])
    with pytest.raises(StoreError):SupabaseStore('https://example.com','key',s).read()
    out=capsys.readouterr().out
    assert '57014' in out and 'private secret' not in out
