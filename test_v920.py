import numpy as np
import pandas as pd
import exchange_calendars as xc
from optimization_research import variant,POLICIES,passes_mode,select_from_folds,us_flags,optimize
from backtest_research import simulate
from test_v910 import _fixture
from zipfile import ZipFile
from io import BytesIO
from export_bundle import build_zip

def test_fixed_target_without_resistance():
    x={'전략기준가':10000,'ATR':300,'전략손절가':9500,'전략저항목표':None,'전략위험상태':'미산정'}
    assert variant(x,POLICIES[0]) is None
    q=variant(x,POLICIES[1]);assert q['전략저항목표']==11000 and q['전략손절가']==9500
    assert x['전략저항목표'] is None

def test_atr_plan_and_risk_limits():
    x={'전략기준가':10000,'ATR':300,'전략손절가':8000}
    assert variant(x,POLICIES[1]) is None
    q=variant(x,POLICIES[2]);assert q['전략손절가']==9550 and q['전략저항목표']==10900
    assert variant({**x,'ATR':2000},POLICIES[2]) is None

def test_filters_unknown_and_union():
    assert passes_mode(None,'단독') and not passes_mode(None,'혼합강세')
    assert passes_mode((True,False),'ETF') and passes_mode((True,False),'혼합강세') and not passes_mode((True,False),'동시강세')

def test_selection_only_development():
    r=[{'구간':f'개발{i+1}','청산수':8,'미청산수':0,'포트폴리오수익률_%':v} for i,v in enumerate([2,1,-.5])]
    assert select_from_folds(r)[0]
    assert not select_from_folds([*r[:2],{**r[2],'구간':'검증'}])[0]
    assert not select_from_folds([*r[:2],{**r[2],'청산수':0}])[0]
    assert not select_from_folds([{**x,'포트폴리오수익률_%':-1} for x in r])[0]

def test_us_no_future():
    days=xc.get_calendar('XKRX').sessions_in_range('2024-01-03','2024-01-05').strftime('%Y-%m-%d').tolist()
    r={'KR일':days[1],'섹터':'a','ETF수익률_%':2,'바스켓수익률_%':-1,'SPY수익률_%':1}
    assert us_flags([{**r,'US종가':'2024-01-03T21:00Z'}],days)=={(days[1],'a'):(True,False)}
    assert us_flags([{**r,'US종가':'2024-01-04T21:00Z'}],days)=={}

def test_empty_research_and_export():
    days=xc.get_calendar('XKRX').sessions_in_range('2024-01-02','2024-10-30').strftime('%Y-%m-%d').tolist()
    out=optimize(days,{},[],[])
    assert len(out['optimization_comparison'])==80 and len(out['optimization_folds'])==240
    assert len(out['optimization_walkforward'])==8 and len(out['optimization_replay'])==4
    assert not any(x['선정가능'] for x in out['optimization_comparison'])
    z=ZipFile(BytesIO(build_zip(out)));assert z.testzip() is None and 'optimization_walkforward_v1000.csv' in z.namelist()

def test_holding_override():
    days,f,base=_fixture(); f.loc[:,['open','high','low','close']]=[10000,10100,9900,10000]
    s,t,_,_=simulate(days,{'a':f},[{**base,'종목코드':'a'}],'돌파형','패턴 단독','검증',0,len(days)-1,hold_days=3,with_benchmark=False)
    assert len(t)==1 and t[0]['보유거래일']==3 and t[0]['청산사유']=='기간만료'

def test_quality_structure():
    from optimization_research import append_optimization_quality
    q={}; append_optimization_quality(q,{'optimization_comparison':[{}]*80,'optimization_folds':[{}]*240,'optimization_walkforward':[{}]*8,'optimization_selection':[{}]*4});assert q['요약']['PASS']==4
    q={};append_optimization_quality(q,{});assert q['요약']['WARN']==4
