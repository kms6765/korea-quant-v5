from forward_research import *
from pattern_strategy import _calendar
from io import BytesIO
from zipfile import ZipFile
from export_bundle import build_zip

START='2026-12-11 07:10Z'; STAMP='2026-12-11 07:20Z'; LOCK='2026-12-11 07:22Z'; MON='2026-12-14 07:10Z'
def fixture(stamp=STAMP,signal='2026-12-11',end=False,missing=False):
    x={'종목코드':'000001','종목명':'가상','섹터':'반도체','전략':'추세전환형','가격기준일':signal,'관측시각':stamp,'패턴상태':'패턴 충족','OHLC상태':'확정 OHLCV 일치','전략위험상태':'위험 산술 충족','전략기준가':10000,'전략손절가':9700,'전략저항목표':10600}
    bars=[{'종목코드':'000001','date':'2026-12-11','open':10000,'high':10100,'low':9900,'close':10000,'volume':1000}]
    if end and not missing:bars.append({'종목코드':'000001','date':'2026-12-14','open':10000,'high':10700,'low':9600,'close':10100,'volume':1000})
    return {'pattern_rows':[x],'pattern_ohlcv':bars,'kr_all':[{'종목코드':'000001','ATR14':200,'기준일':signal}],'market_risk':True,'market_known':True}

def test_close_buffer_and_next_session():
    assert _calendar('2026-12-11 06:38Z')[0][-1]=='2026-12-10'
    assert _calendar('2026-12-11 06:38Z')[1] is None
    assert _calendar('2026-12-11 07:01Z')[1]=='2026-12-14'
    assert _calendar('2026-12-14 00:01Z')[1] is None

def test_empty_and_roundtrip():
    s=new_state(START);assert len(summary(s))==7 and all(x['청산수']==0 and x['승률_%'] is None for x in summary(s))
    assert load_state(dump_state(s))==s

def test_lock_before_open_and_duplicate():
    s,info=update(new_state(START),fixture(),LOCK)
    assert info['queued']==2 and len(s['plans'])==2
    assert all(p['entry_day']=='2026-12-14' for p in s['plans'])
    assert all(p['market_risk'] is True for p in s['plans']) # context only
    u,info=update(s,fixture(),'2026-12-11 07:23Z');assert len(u['plans'])==2 and info['queued']==0 and len(u['observations'])==1

def test_no_late_entry():
    s,info=update(new_state(START),fixture(),'2026-12-14 00:01Z');assert not s['plans']
    s,info=update(new_state('2026-12-11 06:31Z'),fixture('2026-12-11 06:38Z','2026-12-10'),'2026-12-11 06:39Z');assert not s['plans']

def test_settle_once_stop_before_target():
    s,_=update(new_state(START),fixture(),LOCK)
    s,info=update(s,fixture(MON,'2026-12-14',True),'2026-12-14 07:12Z')
    assert len(s['trades'])==2 and all(p['exit_reason']=='동일봉양측·손절우선' for p in s['trades'])
    assert all(p['net_pnl']<0 for p in s['trades']) and s['last_session']=='2026-12-14'
    for a in s['accounts']:
        assert abs(s['accounts'][a]['cash']-CAPITAL-sum(p['net_pnl'] for p in s['trades'] if p['account']==a))<1e-6
    u,_=update(s,fixture(MON,'2026-12-14',True),'2026-12-14 07:13Z');assert len(u['trades'])==2 and len(u['equity'])==7

def test_missing_bar_blocks_then_recovers():
    s,_=update(new_state(START),fixture(),LOCK)
    u,info=update(s,fixture(MON,'2026-12-14',True,True),'2026-12-14 07:12Z')
    assert info['blocked'] and not u['trades'] and u['last_session'] is None
    v,_=update(u,fixture(MON,'2026-12-14',True),'2026-12-14 07:13Z');assert len(v['trades'])==2

def test_us_filter_preopen_only():
    d=fixture();d['pattern_rows'][0]['전략']='돌파형'
    s,_=update(new_state(START),d,LOCK);assert {p['account'] for p in s['plans']}=={'기준:돌파형'}
    # Monday latest completed US close must follow Friday KRX close.
    stamp='2026-12-13 23:30Z';d=fixture(stamp);d['pattern_rows'][0]['전략']='돌파형'
    d['integration_current']=[{'섹터':'반도체','US기준시각':fmt(expected_us_close(stamp)),'ETF품질':'일봉/분봉 기반','대표기업품질':'일봉/분봉 기반','ETF강세':True,'대표기업강세':False}]
    u,_=update(s,d,'2026-12-13 23:31Z');assert {p['account'] for p in u['plans']}=={'기준:돌파형','후보:돌파형'}

def test_export():
    s=new_state(START);z=ZipFile(BytesIO(build_zip({'forward_state':s,'forward_summary':summary(s)})))
    assert 'forward_ledger_v1000.json' in z.namelist() and 'forward_summary_v1000.csv' in z.namelist() and z.testzip() is None
    assert load_state(z.read('forward_ledger_v1000.json'))==s
