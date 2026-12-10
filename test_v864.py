import numpy as np
import pandas as pd
from test_v862 import fixture, decision
from flow_research import gap_history, validate_windows, trend_series
from delay_engine import _metrics,_pass


def test_research_delay_excludes_first_day():
    n=500; age=np.zeros(n,int); eligible=np.zeros(n,bool); neutral=np.ones(n,bool)
    ret=np.full(n,-.1); bm=np.zeros(n); hit=np.zeros(n,bool)
    for i in range(5,n-5,10):
        age[i]=1; eligible[i]=True; neutral[i:i+5]=False
        ret[i+2]=2; hit[i+2]=True
    s, rows=validate_windows(age,eligible,neutral,hit,ret,bm,n,True,_metrics,_pass)
    assert s['흐름지연선택기간']==3 and s['흐름지연검증통과']
    for i in np.flatnonzero(eligible): hit[i]=True; ret[i]=2; ret[i+2]=-.1; hit[i+2]=False
    s,rows=validate_windows(age,eligible,neutral,hit,ret,bm,n,True,_metrics,_pass)
    assert s['흐름지연선택기간'] is None and not s['흐름지연검증통과']


def test_gap_is_prior_only():
    rng=np.random.default_rng(42); n=150
    x=rng.normal(1,2,n); r=rng.normal(0,.5,n); b=np.zeros(n)
    first=gap_history(x,r,b); r[100:]=20; x[101:]=99
    second=gap_history(x,r,b)
    assert first[:101]==second[:101] and first[100]['흐름격차Z'] is not None


def test_research_never_adds_points():
    f=fixture(3); i=f[-1][-2][1]; result=decision(f,i)
    assert result['흐름배점반영'] is False
    assert len(result['흐름검증상세'])==24
    assert result['시차점수반영'] and result['시차유효일']==3


def test_trend_pause_vs_break():
    rel={h:pd.Series([1.,1.,1.]) for h in (1,3,5,10,20)}
    rel[1].iloc[1]=-1; rel[3].iloc[1]=-1
    for h in (3,5,10,20): rel[h].iloc[2]=-1
    b=pd.Series([70.,70.,70.]); score,state=trend_series(rel,rel,b,b,b)
    assert list(state)==['지속 강세','일시적 조정','추세 붕괴']
    assert score.between(0,100).all()
