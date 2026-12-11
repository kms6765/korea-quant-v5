from io import BytesIO
from zipfile import ZipFile
import pytest
from operations_audit import persistence_record, audit
from forward_research import new_state, summary, dump_state
from export_bundle import build_verified_review
from release_contract import RELEASE, ReleaseError, verify_review
from ledger_store import SQLiteStore,initialize,checkpoint
from test_v930 import fixture,START,LOCK

def base(p,state=None):
    d={'release_id':RELEASE,'version':RELEASE+' Cloud','updated_at':'now','persistence_status':[p]}
    if state is not None:d.update(forward_state=state,forward_summary=summary(state))
    return d

def test_locked_state_is_unknown_and_private():
    s=new_state(START);p=persistence_record(configured=True,authorized=False,state=s,revision=1,read_ok=True)
    assert p['계좌수'] is None and p['계좌초기화'] is None and p['원장SHA256'] is None and p['운영상태']=='인증 필요'
    with ZipFile(BytesIO(build_verified_review(base(p)))) as z:
        assert 'forward_ledger_v1000.json' not in z.namelist() and 'operations_audit_v1000.csv' in z.namelist()
    with pytest.raises(ReleaseError):build_verified_review(base(p,s))

def test_uninitialized_and_failed_distinct():
    p=persistence_record(configured=True,authorized=True,read_ok=True,checkpoint_ok=True)
    assert p['운영상태']=='미초기화' and p['계좌초기화'] is False and p['청산수'] is None
    p=persistence_record(configured=True,authorized=True,read_ok=False)
    assert p['운영상태']=='저장소 확인 실패' and p['계좌초기화'] is None

def test_initialized_zero_trades_and_sha(tmp_path):
    store=SQLiteStore(tmp_path/'test.db');initialize(store,START)
    rev,s,info=checkpoint(store,fixture(),LOCK)
    p=persistence_record(configured=True,authorized=True,read_ok=True,checkpoint_ok=True,state=s,revision=rev,message=info['status'])
    assert p['계좌수']==7 and p['청산수']==0 and p['전진관측수']==1 and p['대기수']==2
    raw=build_verified_review(base(p,s));assert verify_review(raw)
    assert SQLiteStore(tmp_path/'test.db').read()==(rev,s)
    with ZipFile(BytesIO(raw)) as z:assert z.read('forward_ledger_v1000.json')==dump_state(s)
    with pytest.raises(ReleaseError):build_verified_review(base({**p,'원장SHA256':'bad'},s))
    with pytest.raises(ReleaseError):build_verified_review(base(p))
    b=BytesIO()
    with ZipFile(BytesIO(raw)) as src,ZipFile(b,'w') as dst:
        for n in src.namelist():dst.writestr(n,b'{}' if n=='forward_ledger_v1000.json' else src.read(n))
    with pytest.raises(ReleaseError,match='해시'):verify_review(b.getvalue())

def test_existing_record_not_new_settlement():
    s=new_state(START);p=persistence_record(configured=True,authorized=True,read_ok=True,checkpoint_ok=True,state=s,message='동일 스캔 이미 저장')
    assert p['운영상태']=='기존 기록 조회' and p['마지막정산일'] is None
    p=persistence_record(configured=True,authorized=True,read_ok=True,checkpoint_ok=False,state=s,message='정산 보류')
    assert p['운영상태']=='저장/정산 보류'

def test_join_and_score_preservation():
    d={'kr_all':[{'종목코드':'000001','통합점수':42}], 'decision_rows':[{'종목코드':'1','기존종합점수':42,'당일수급확인':False}]}
    m={r['항목']:r for r in audit(d)};assert m['종목코드 일대일 일치']['판정']=='PASS' and m['기존 점수 보존']['판정']=='PASS' and m['동일일 수급']['판정']=='WARN'
    d['decision_rows'][0]['기존종합점수']=43
    assert next(r for r in audit(d) if r['항목']=='기존 점수 보존')['판정']=='FAIL'
    d['decision_rows']*=2
    assert next(r for r in audit(d) if r['항목']=='종목코드 일대일 일치')['판정']=='FAIL'
