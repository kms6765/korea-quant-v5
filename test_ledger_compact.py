import pytest
from ledger_store import encode_compact,decode_remote,StoreError
from ledger_compact import migrate
from forward_research import new_state,dump_state
from test_v930 import START

def sample():
    s=new_state(START);s['news_observations']=[{'scan':str(i),'title':'반복 뉴스 '*100} for i in range(1000)];return s

def test_roundtrip():
    s=sample();assert dump_state(decode_remote(encode_compact(s)))==dump_state(s)
    assert decode_remote(s)==s

def test_corrupt():
    e=encode_compact(sample());e['sha256']='0'*64
    with pytest.raises(StoreError):decode_remote(e)

class Store:
    compact=False
    rev=26
    def __init__(self):self.s=sample()
    def read(self):return self.rev,self.s
    def write(self,s,rev):assert rev==self.rev;self.rev+=1;self.s=decode_remote(encode_compact(s));return self.rev
class Remote:
    def check(self):pass
    def put(self,p,b,c):self.b=b;return b,True
    def get(self,p):return self.b

def test_migrate():
    s=Store();raw=dump_state(s.s);r=Remote();assert migrate(s,r)==27;assert dump_state(s.s)==raw;assert migrate(s,r)==27

def test_bad_backup():
    s=Store();r=Remote();r.get=lambda p:b'bad'
    with pytest.raises(StoreError):migrate(s,r)
    assert s.rev==26 and not s.compact
