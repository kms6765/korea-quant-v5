import math
from unittest.mock import Mock
import pandas as pd
import pytest
import exchange_calendars as xc
from live_close import quote_overlay,apply_live_overlay,PROVISIONAL
from score_policy import apply_flow_policy,apply_fixed_rank_basis
from universe import US_SECTOR_CONFIG
from freshness import expected_us_close,latest_valid,session_diagnostic
from us_close_repair import daily_observation,recover_latest
from data_fetcher import _parse_yahoo_quote_from_result
from test_v8610 import payload,END,NOW

ASOF=pd.Timestamp('2026-12-11 10:44:14+09:00'); END=expected_us_close(ASOF)
KRDAY='2026-12-10'; SECTOR='반도체'; SYMBOLS=['SPY']+[s for s,_ in US_SECTOR_CONFIG[SECTOR]['leaders']]
IDX=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc['2026-09-01':'2026-12-09','close'])

def quote(sym,ret=-2.):
    return {'티커':sym,'마감시세원본':100*(1+ret/100),'원본직전일봉종가':100.,'원본직전수정종가':99.,'마감시세참고수익률_%':ret,'마감시세시각':str(END+pd.Timedelta(seconds=1)), '수집확인시각':str(ASOF-pd.Timedelta(seconds=1)), '마감시세확인':True,'기업행사조회요청':True,'기업행사주의':False,'마감시세일치응답수':3,'일봉수익률출처':'정규장 마감 시세만 확보 · 참고 전용'}

def inputs():
    return {s:pd.Series(.2,index=IDX) for s in SYMBOLS}, [quote(s,-2. if s=='SPY' else -1.) for s in SYMBOLS]

def link():
    return {'섹터':SECTOR,'국내섹터최신일':KRDAY,'국내유니버스벤치마크최신일':KRDAY,'국내섹터최신성확인':True,'국내섹터진단':{'커버리지통과':True},'미국흐름배점12':None,'시차이력':[{'sentinel':True}],'시차검증통과':True,'시차점수반영':False,'흐름누적검증통과':True,'미국참고종가시각':'old','미국예상확정종가시각':'new'}

def test_quote_overlay_has_no_mutation_and_uses_signed_returns():
    h,q=inputs(); out,accepted,status=quote_overlay(h,q,ASOF)
    assert len(accepted)==len(SYMBOLS) and accepted['SPY']==-2
    assert all(END not in s.index for s in h.values()) and all(END in s.index for s in out.values())
    assert all(v==PROVISIONAL for v in status.values())
    assert latest_valid(h['SPY'],ASOF)!=END

@pytest.mark.parametrize('patch',[{'마감시세일치응답수':1},{'기업행사주의':True},{'마감시세시각':str(END-pd.Timedelta(seconds=1))},{'수집확인시각':str(ASOF+pd.Timedelta(seconds=1))},{'원본직전수정종가':None},{'마감시세참고수익률_%':100}])
def test_bad_evidence_is_not_accepted(patch):
    h,q=inputs();q[0].update(patch); out,accepted,_=quote_overlay(h,q,ASOF)
    assert 'SPY' not in accepted and END not in out['SPY'].index
    lk=link();apply_live_overlay([lk],h,q,ASOF);assert lk['미국흐름배점12'] is None

def test_previous_day_gap_and_fresh_daily_priority():
    h,q=inputs();h['SPY']=h['SPY'].iloc[:-1];assert 'SPY' not in quote_overlay(h,q,ASOF)[1]
    h['SPY'].loc[END]=7.;out,a,_=quote_overlay(h,q,ASOF);assert 'SPY' not in a and out['SPY'].loc[END]==7

def test_live_base_only_and_date_gate():
    h,q=inputs(); lk=link();apply_live_overlay([lk],h,q,ASOF)
    assert lk['미국배점품질']==PROVISIONAL and lk['미국확정종가시각'] is None
    assert lk['미국배점기준시각']=='2026-12-11 06:00 KST' and lk['미국흐름기준일']==KRDAY
    assert 0<=lk['미국흐름배점12']<=8 and lk['미국시차배점2']==0 and lk['미국미반영예약2']==0
    assert lk['시차이력']==[{'sentinel':True}] and lk['시차검증통과'] and lk['흐름누적검증통과']
    row={'섹터':SECTOR,'기준일':KRDAY,'기술점수60':40.,'개별RS점수5':3.,'수급점수15':10.,'국내섹터배점8':4.,'점수커버리지_점':88,'과열감점':-2,'타깃종합점수':60.}
    stale={**row,'기준일':'2026-12-09'}
    apply_flow_policy([row,stale],[lk]); apply_fixed_rank_basis([row,stale],[lk])
    assert row['미국섹터배점12']==round(lk['미국흐름배점12'],1) and row['점수커버리지_점']==100 and row['미국종가적용상태']==PROVISIONAL
    assert stale['미국섹터배점12'] is None and stale['점수커버리지_점']==88
    bad=link();bad['국내섹터최신일']='2026-12-09';apply_live_overlay([bad],h,q,ASOF);assert bad['미국흐름배점12'] is None

def test_low_coverage_and_official_score_not_overwritten():
    h,q=inputs();lk=link();apply_live_overlay([lk],h,q[:3],ASOF);assert lk['미국흐름배점12'] is None
    lk=link();lk.update({'미국흐름배점12':7.2,'미국확정종가시각':str(END)});apply_live_overlay([lk],h,q,ASOF);assert lk['미국흐름배점12']==7.2 and lk['미국보완티커수']==0

def test_repeated_quote_provenance_and_wrong_previous_close():
    p=payload(raw=None,adj=None,stamp=END,price=104.)
    obs=daily_observation(p,END,True)
    _,ref,_,o=recover_latest([obs,obs,obs],END,ASOF)
    assert ref==pytest.approx(4.) and o['마감시세일치응답수']==3
