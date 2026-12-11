import numpy as np
import pandas as pd
import pytest
from rank_research import trend_points,current_audit,us_inputs,rank_research,MODES
from scoring_engine import score_kr_history
import exchange_calendars as xc

def test_trend_matches_live():
    idx=pd.bdate_range("2024-01-01",periods=160)
    c=pd.Series(np.linspace(100,180,160),index=idx)
    f=pd.DataFrame({"시가":c,"고가":c+1,"저가":c-1,"종가":c,"거래량":10000},index=idx)
    metrics,_=score_kr_history(("test","000001","","test"),f)
    assert trend_points(c).iloc[-1]==20
    assert metrics["점수상세"][0]["획득"]=="+20"
    assert trend_points(-c+300).iloc[-1]==0

def test_current_audit_no_stale_as_fresh():
    base={"기준일":"2026-12-11","수급기준일":"2026-12-10","기술점수60":20,"개별RS점수5":2,"수급점수15":3,"국내섹터배점8":4,"미국섹터배점12":5,"고정원점수100":34}
    r=current_audit([base])[0]
    assert r["원점수차"]==0 and not r["연구용당일수급확인"]
    assert current_audit([{**base,"수급기준일":"2026-12-11"}])[0]["연구용당일수급확인"]
    assert current_audit([{**base,"고정원점수100":99}])[0]["원점수검사"]=="불일치"

def test_us_before_open_only_and_weak_zero():
    sc=xc.get_calendar("XKRX").schedule.loc["2026-12-08":"2026-12-11"]
    base={"섹터":"A","ETF수익률_%":2,"바스켓수익률_%":2,"SPY수익률_%":1}
    r=us_inputs([{**base,"KR일":"2026-12-09","US종가":"2026-12-08T21:00Z"},{**base,"KR일":"2026-12-10","US종가":"2026-12-10T21:00Z"},{**base,"KR일":"2026-12-11","US종가":"2026-12-10T21:00Z","ETF수익률_%":-1}],sc)
    assert r.loc["2026-12-09","A"]==8
    assert np.isnan(r.loc["2026-12-10","A"])
    assert r.loc["2026-12-11","A"]==0

def test_no_future_ranking_and_missing_outcome():
    sc=xc.get_calendar("XKRX").schedule.loc["2025-01-02":"2026-01-10"]
    days=list(sc.index.strftime("%Y-%m-%d"))
    rows=[];pairs=[]
    for i,d in enumerate(days):
        for j in range(20):
            p=100+j+i*.1*(j+1)
            rows.append({"종목코드":str(j),"섹터":"A","date":d,"open":p,"high":p+1,"low":p-1,"close":p,"volume":100})
        if i:
            ts=pd.Timestamp(sc.close.iloc[i-1])+pd.Timedelta(hours=10)
            pairs.append({"KR일":d,"US종가":ts.isoformat(),"섹터":"A","ETF수익률_%":2,"바스켓수익률_%":2,"SPY수익률_%":0})
    a=rank_research(rows,pairs,"2026-01-11T00:00Z")
    assert len(a["rank_research_summary"])>0
    first=a["rank_research_daily"][0]
    day=first["종료일"];code=first["선정종목"].split(",")[0]
    altered=[r for r in rows if not (r["date"]==day and r["종목코드"].zfill(6)==code)]
    b=rank_research(altered,pairs,"2026-01-11T00:00Z")
    second=next(r for r in b["rank_research_daily"] if r["진입일"]==first["진입일"] and r["방식"]==first["방식"] and r["상위N"]==first["상위N"])
    assert second["선정종목"]==first["선정종목"]
    assert np.isnan(second["평균순수익_%"]) and second["결과누락수"]==1
