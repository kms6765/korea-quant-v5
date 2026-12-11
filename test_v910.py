import numpy as np
import pandas as pd
import exchange_calendars as xc
from backtest_research import exit_price,entry_terms,simulate,build_inputs,build_backtest,_us_map,CAPITAL,append_backtest_quality
from zipfile import ZipFile
from io import BytesIO
from export_bundle import build_zip

def test_conservative_exit_and_gaps():
    assert exit_price([10000,12000,9000,11000,100],9500,11500)==(9500,"동일봉양측·손절우선")
    assert exit_price([9000,11000,8900,10500,100],9500,11500)==(9000,"갭손절")
    assert exit_price([12000,12500,11900,12300,100],9500,11500)==(11500,"갭목표(보수적)")
    assert exit_price([10000,11000,9800,10500,100],9500,11500,timed=True)==(10500,"기간만료")
    assert exit_price([np.nan]*5,9500,11500)==(None,None)
    assert exit_price([10000,12000,9000,11000,100],9500,11500,overdue=True)==(10000,"만료후거래재개")

def test_open_recheck():
    assert entry_terms(10000,9500,11500,300) is not None
    assert entry_terms(11200,9500,11500,300) is None
    assert entry_terms(9500,9500,11500,300) is None
    assert entry_terms(11600,9500,11500,300) is None

def test_us_no_future_or_reuse():
    sched=xc.get_calendar("XKRX").schedule.loc["2026-12-07":"2026-12-11"]
    base={"KR일":"2026-12-09","섹터":"a","ETF수익률_%":2,"바스켓수익률_%":3,"SPY수익률_%":1}
    assert _us_map([{**base,"US종가":"2026-12-08T21:00Z"}],sched)[("2026-12-09","a")]
    assert not _us_map([{**base,"US종가":"2026-12-09T21:00Z"}],sched)
    assert not _us_map([{**base,"US종가":"2026-12-07T21:00Z"}],sched)

def _fixture():
    days=list(xc.get_calendar("XKRX").sessions_in_range("2026-11-02","2026-11-20").strftime("%Y-%m-%d"))
    f=pd.DataFrame([[10000,10100,9900,10000,1000]]*len(days),index=days,columns=["open","high","low","close","volume"])
    base={"전략":"돌파형","종목명":"가상","섹터":"a","시장국면":"상승","신호일":days[0],"진입예정일":days[1],"전략손절가":9500,"전략저항목표":11500,"ATR":300,"미국동시강세":True}
    return days,f,base

def test_portfolio_cap_cost_and_no_cross_split():
    days,f,base=_fixture()
    bars={str(i):f.copy() for i in range(12)}
    c=[{**base,"종목코드":k} for k in bars]
    s,t,e,d=simulate(days,bars,c,"돌파형","패턴 단독","검증",0,len(days)-1)
    assert s["체결수"]==10 and len(t)==10 and s["미청산수"]==0
    assert max(x["보유수"] for x in e)<=10 and min(x["현금"] for x in e)>=0
    assert s["포트폴리오수익률_%"]<0 and s["승률_%"]==0
    assert abs(e[-1]["평가자산"]-CAPITAL-sum(x["순손익"] for x in t))<1e-6
    s,t,e,d=simulate(days,bars,c,"돌파형","패턴 단독","검증",0,3)
    assert not t and s["승률_%"] is None and s["포트폴리오수익률_%"]==0

def test_missing_exit_not_fake_fill():
    days,f,base=_fixture()
    f.loc[days[2]:days[6],:]=np.nan
    s,t,e,d=simulate(days,{"a":f},[{**base,"종목코드":"a"}],"돌파형","패턴 단독","검증",0,len(days)-1)
    assert len(t)==1 and t[0]["청산일"]==days[7] and t[0]["청산사유"]=="만료후거래재개"
    assert any(x["가격미확인보유수"] for x in e)

def test_us_filter_unknown_not_zero():
    days,f,base=_fixture()
    s,t,e,d=simulate(days,{"a":f},[{**base,"종목코드":"a","미국동시강세":None}],"돌파형","미국 동시강세","검증",0,len(days)-1)
    assert not t and d[0]["판정"]=="미국 신호 미확인/미충족"

def test_signal_no_future_and_data_gap():
    dates=xc.get_calendar("XKRX").sessions_in_range("2024-01-02","2024-12-30").strftime("%Y-%m-%d").tolist()
    close=np.full(len(dates),10000.)
    close[150:]=10200
    volume=np.full(len(dates),1000.);volume[150]=2000
    f=pd.DataFrame({"종목코드":"000001","종목명":"가상","섹터":"a","date":dates,"open":close,"high":close+100,"low":close-100,"close":close,"volume":volume})
    _,_,signals,_,_=build_inputs(f,[],[],"2025-01-01T00:00Z")
    assert any(x["신호일"]==dates[150] and x["전략"]=="돌파형" for x in signals)
    changed=f.copy();changed.loc[151:,"close"]*=2;changed.loc[151:,"high"]*=2;changed.loc[151:,"low"]*=2;changed.loc[151:,"open"]*=2
    _,_,signals2,_,_=build_inputs(changed,[],[],"2025-01-01T00:00Z")
    a=[x for x in signals if x["신호일"]<=dates[150]]; b=[x for x in signals2 if x["신호일"]<=dates[150]]
    assert pd.DataFrame(a).equals(pd.DataFrame(b))
    _,_,s3,_,_=build_inputs(f.drop(index=149),[],[],"2025-01-01T00:00Z")
    assert not any(x["신호일"]==dates[150] for x in s3)

def test_exports_and_quality():
    q={};append_backtest_quality(q,{"backtest_summary":[{}]*16,"backtest_status":"연구"})
    assert q["요약"]["PASS"]==1
    z=ZipFile(BytesIO(build_zip({"backtest_summary":[{"전략":"돌파"}],"backtest_status":"연구"})))
    assert z.testzip() is None and "backtest_summary_v1000.csv" in z.namelist()
