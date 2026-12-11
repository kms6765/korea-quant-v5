import pandas as pd
import numpy as np
from integration_research import response_research,supply_observation,current_integration,append_integration_quality
from export_bundle import build_zip
from zipfile import ZipFile
from io import BytesIO
import exchange_calendars as xc

def fixture():
    days=pd.bdate_range('2026-01-05',periods=100).strftime('%Y-%m-%d'); cal=pd.DataFrame({'KR일':days}); f=pd.DataFrame({'KR일':days,'섹터':'반도체','ETF':'SOXX','구간':['학습']*50+['검증']*50,'시장국면':'상승','ETF수익률_%':np.where(np.arange(100)%2,2,-1),'바스켓수익률_%':np.where(np.arange(100)%3,1,-1),'SPY수익률_%':0,'KR초과_%p':np.where(np.arange(100)%2,2,-1)})
    return f,cal

def test_no_cross_split_or_missing_session():
    f,c=fixture(); s,r=response_research(f,c); d=pd.DataFrame(r); assert not ((d['구간']=='학습')&(d['결과종료일']>=f.iloc[50]['KR일'])).any()
    assert not ((d['구간']=='검증')&(d['결과종료일']>f.iloc[-1]['KR일'])).any()
    _,r=response_research(f.drop(4),c); assert not any(x['KR일']==f.iloc[2]['KR일'] and x['기간']==3 for x in r)

def test_delayed_uses_only_after_d1():
    f,c=fixture(); _,r=response_research(f,c); a=next(x for x in r if x['KR일']==f.iloc[0]['KR일'] and x['기간']==3 and x['유형']=='D1미반영후'); assert a['결과초과합_%p']==1 and a['D1초과_%p']==-1
    assert all(x['D1초과_%p']<=0 for x in r if x['유형']=='D1미반영후')

def test_combination_counts_and_minimum():
    f,c=fixture(); s,r=response_research(f,c); d=pd.DataFrame(s); a=d[(d['구간']=='학습')&(d['유형']=='누적')&(d['기간']==1)&(d['시장국면']=='전체')]; assert len(a)==4; assert a.loc[a['방식']=='ETF','평균개선_pp'].iloc[0]==3; assert a.loc[a['방식']=='동시강세','평균개선_pp'].isna().all()

def supply_fixture():
    dates=xc.get_calendar('XKRX').sessions_in_range('2026-11-20','2026-12-10').strftime('%Y-%m-%d').tolist(); bars=[{'date':d,'volume':1000} for d in dates]; r={'기준일':dates[-1],'수급기준일':dates[-1],'수급비교가능':True,'섹터':'반도체','종목코드':'000001','외인1일':10,'기관1일':20,'외인3일':60,'기관3일':30,'외인5일':80,'기관5일':20,'5일등락_%':-1}; return r,bars

def test_supply_no_missing_to_zero_or_future():
    r,b=supply_fixture(); a=supply_observation(r,b,'2026-12-11 05:00Z'); assert a['합산3일_거래량대비_%']==3 and a['합산10일_거래량대비_%'] is None and a['5일가격수급괴리']=='가격 하락·합산 순매수'; assert supply_observation(r,b,'2026-12-10 00:00Z')['합산3일_거래량대비_%'] is None
    assert supply_observation(r,b[:-2]+b[-1:],'2026-12-11 05:00Z')['합산3일_거래량대비_%'] is None
    assert supply_observation({**r,'수급기준일':'2026-12-09'},b,'2026-12-11 05:00Z')['합산3일_거래량대비_%'] is None

def test_current_no_score_change_and_same_session():
    r,b=supply_fixture(); l={'섹터':'반도체','미국확정종가시각':'2026-12-11 06:00:00+09:00','미국흐름1일상대_%p':2}; e={'섹터':'반도체','ETF':'SOXX','ETF기준시각':'2026-12-11 06:00 KST','ETF1일_%':1,'ETF1일상대_%p':2}; a,s=current_integration([r],{'000001':b},[l],[e],{},'2026-12-11 05:00Z'); assert a[0]['동시강세'] is True and a[0]['국내3일순매수확산_%']==100 and not a[0]['연구배점반영'] and '통합점수' not in r
    e['ETF기준시각']='2026-12-10 06:00 KST'; a,s=current_integration([r],{'000001':b},[l],[e],{},'2026-12-11 05:00Z'); assert a[0]['동시강세'] is None

def test_export_and_quality():
    z=ZipFile(BytesIO(build_zip({'integration_stats':[],'integration_pairs':[],'integration_current':[],'supply_observations':[],'integration_status':'연구 전용'}))); assert z.testzip() is None and 'integration_stats_v1000.csv' in z.namelist() and 'supply_observations_v1000.csv' in z.namelist(); q=append_integration_quality({},[],[],[],'연구 처리 실패'); assert q['요약']['WARN']==3


def test_d1_retains_original_common_sample_without_regime():
    f,c=fixture(); _,r=response_research(f,c.iloc[1:]); assert sum(x['기간']==1 for x in r)==len(f); assert not any(x['KR일']==f.iloc[0]['KR일'] and x['기간']>1 for x in r)
