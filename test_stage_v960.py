import pandas as pd
import numpy as np
from staged_research import weights,staged_research,MODES

def sample():
    return pd.DataFrame([{'구간':'재현','신호일':'2025-12-19','진입일':'2025-12-22','종료일':'2025-12-29','종목코드':str(i).zfill(6),'추세20':20,'개별RS5':0,'국내가격대용8':8 if i<2 else 0,'미국동시신호대용8':8 if i==1 else 0,'순수익률_%':float(i)} for i in range(20)])

def test_tie_expected_and_cash():
    f=sample();w,_=weights(f,'추세 단독',5,'동점 균등 기대');assert np.allclose(w,1/20)
    w,n=weights(f,'국내 및 미국→추세',5,'동점 균등 기대');assert n==1 and np.isclose(w.sum(),.2)
    w,n=weights(f,'국내 강세→추세',5,'코드 오름차순');assert n==2 and np.isclose(w.sum(),.4)

def test_order_independent_expected_and_outcome_blind():
    f=sample();w,_=weights(f,'추세 단독',5,'동점 균등 기대');g=f.sample(frac=1,random_state=1);g['순수익률_%']=99
    x,_=weights(g,'추세 단독',5,'동점 균등 기대');assert np.allclose(w,x.reindex(w.index))
    a,_=weights(f,'추세 단독',5,'코드 오름차순');b,_=weights(f,'추세 단독',5,'코드 내림차순');assert not a.equals(b)

def test_matched_missing_and_regime():
    f=sample();r=[{'KR일':'2025-12-22','판정기준일':'2025-12-19','시장국면':'상승'}];a=staged_research(f,r)
    assert len(a['stage_daily'])==54 and all(x['시장국면']=='상승' for x in a['stage_daily'])
    f.loc[19,'순수익률_%']=np.nan;b=staged_research(f,r)
    assert all(np.isnan(x['평균순수익_%']) for x in b['stage_daily'])
    assert [x['선정가중치'] for x in a['stage_daily']]==[x['선정가중치'] for x in b['stage_daily']]
    r[0]['판정기준일']='2025-12-22';assert all(x['시장국면']=='미산정' for x in staged_research(f,r)['stage_daily'])

def test_no_signal_is_cash_not_missing():
    f=sample();f['미국동시신호대용8']=0
    a=staged_research(f,[]);rows=[x for x in a['stage_daily'] if x['방식']=='미국 동시강세→추세'];assert all(x['평균순수익_%']==0 and x['투자비중_%']==0 for x in rows)
