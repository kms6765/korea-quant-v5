from io import BytesIO
from zipfile import ZipFile
from unittest.mock import Mock
import pandas as pd
import numpy as np
import pytest
import exchange_calendars as xc
from freshness import expected_us_close, latest_valid, session_diagnostic, sector_reference, macro_diagnostics
from score_policy import apply_fixed_rank_basis
from entry_review import review_entry
from export_bundle import build_zip
import data_fetcher as df


def test_session_exact_dst_holiday_and_intraday():
    assert expected_us_close('2025-11-28 09:00-05:00')==pd.Timestamp('2025-11-26 21:00Z')
    assert expected_us_close('2025-11-28 14:00-05:00')==pd.Timestamp('2025-11-28 18:00Z')
    assert expected_us_close('2025-07-07 08:00+09:00')==pd.Timestamp('2025-07-03 17:00Z')
    t=pd.Timestamp('2026-12-11 10:05+09:00')
    h=pd.Series([1.,2.],index=pd.to_datetime(['2026-12-09 21:00Z','2026-12-11 21:00Z']))
    assert latest_valid(h,t)==h.index[0]
    assert session_diagnostic('SPY',h,t)['최신성상태']=='최신 종가 누락'


def test_retry_recovers_current_without_overwriting_training(monkeypatch):
    now=pd.Timestamp.now(tz='UTC'); end=expected_us_close(now)
    closes=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc[(end-pd.Timedelta(days=10)).date():end.date(),'close'])
    old=pd.Series([1.]*(len(closes)-1),index=closes[:-1]); short=pd.Series([9.,2.],index=closes[-2:])
    calls=[]
    def request(url,**kwargs):
        calls.append(url); r=Mock(); r.json.return_value={'chart':{'result':[{'which':len(calls)}]}}; return r
    monkeypatch.setattr(df,'http_get',request)
    monkeypatch.setattr(df,'_parse_us_history_from_result',lambda r:old if r['which']==1 else short)
    monkeypatch.setattr(df,'_parse_yahoo_quote_from_result',lambda item,r:{'티커':item[1],'시세시각':str(now),'상태':'OK'})
    q,h=df.fetch_us_chart_bundle(('반도체','SPY','test'))
    assert len(calls)==2 and 'query2' in calls[1]
    assert h.iloc[-2]==1. and h.iloc[-1]==2. and q['이력재수집상태']=='재수집 성공'


def test_retry_exhaustion_keeps_stale_and_no_future_fill(monkeypatch):
    end=expected_us_close(pd.Timestamp.now(tz='UTC'))
    old=pd.Series([1.],index=[end-pd.Timedelta(days=1)])
    calls=[]
    def request(url,**kwargs):
        calls.append(url); r=Mock();r.json.return_value={'chart':{'result':[{}]}};return r
    monkeypatch.setattr(df,'http_get',request)
    monkeypatch.setattr(df,'_parse_us_history_from_result',lambda r:old)
    monkeypatch.setattr(df,'_parse_yahoo_quote_from_result',lambda *x:{'티커':'SPY','상태':'OK'})
    q,h=df.fetch_us_chart_bundle(('반도체','SPY','test'))
    assert len(calls)==3 and q['이력재수집상태']=='재수집 후 최신 누락' and end not in h.index


def test_stale_sector_only_reference():
    asof=pd.Timestamp('2026-12-11 10:05+09:00')
    idx=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc['2026-10-01':'2026-12-09','close'])
    b=pd.DataFrame({'US':.2,'SPY':.1,'US상승비율':100.,'US상승비율_3일':100.,'US상승비율_5일':100.},index=idx)
    r=sector_reference(b,asof)
    assert r['미국참고기초배점8']>0 and '최신 거래일 종가 누락' in r['미국최신성사유']
    assert r['미국참고종가시각']!=r['미국예상확정종가시각']
    assert '미국흐름배점12' not in r


def test_fixed_basis_no_missing_bonus_and_preserves_null():
    r={'섹터':'반도체','기술점수60':42.,'개별RS점수5':3.,'수급점수15':12.,'섹터점수20':8.,'과열감점':-2,'타깃종합점수':71.9,'점수커버리지_점':88,'미국섹터배점12':None}
    lk={'섹터':'반도체','미국참고기초배점8':6.,'미국참고종가시각':'old','미국예상확정종가시각':'new','미국최신성사유':'최신 거래일 종가 누락'}
    apply_fixed_rank_basis([r],[lk]); assert r['타깃종합점수']==63 and r['확인범위환산점수']==71.9 and r['미국섹터배점12'] is None and r['미국참고기초배점8']==6


def test_macro_stale_is_not_alert_and_trigger_reason_known():
    asof='2026-12-11 10:05+09:00'
    q=[{'티커':'^VIX','상태':'OK','현재가':30,'시세시각':'2026-12-10 06:00+09:00'}, {'티커':'NQ=F','상태':'OK','등락률_%':-1.7,'시세시각':'2026-12-11 10:00+09:00'}]
    a,b,c=macro_diagnostics(q,asof)
    assert not a['유효'] and not a['경보'] and b['경보'] and not c['유효']


def test_kr_close_publication_buffer_and_resistance_not_fake():
    dates=pd.to_datetime(['2025-12-01','2025-12-02']); bars=pd.DataFrame({'종가':[100,101]},index=dates)
    assert len(df.completed_daily_bars(bars,pd.Timestamp('2025-12-02 15:45+09:00')))==1
    assert len(df.completed_daily_bars(bars,pd.Timestamp('2025-12-02 16:00+09:00')))==2
    r={'기준진입가':10000,'손절가':9500,'목표가':10750,'ATR14':300,'예상왕복비용_%':.33,'근접저항':11000}
    x=review_entry(r); assert x['순1.5R필요가격']==10833 and x['실제저항순손익비']>1.5 and x['비용차감손익비']<1.5
    assert review_entry({**r,'근접저항':None})['실제저항순손익비'] is None


def test_new_diagnostics_export():
    z=ZipFile(BytesIO(build_zip({'kr_all':[],'us_freshness':[{'티커':'SPY'}],'macro_checks':[{'티커':'^VIX'}]})))
    assert z.testzip() is None and 'us_ticker_freshness_v8611.csv' in z.namelist() and 'market_risk_v8611.csv' in z.namelist()


def test_rss_429_classification_and_retry_after(monkeypatch):
    import news_engine as ne
    import requests
    a=Mock(status_code=429,headers={'Retry-After':'120'}); b=Mock(status_code=200,headers={})
    calls=[]
    monkeypatch.setattr(ne,'_RSS_NEXT',0.)
    monkeypatch.setattr(ne,'http_get',lambda *a,**k:(calls.append(1) or globals().get('_unused',None) or responses.pop(0)))
    responses=[a,b]
    assert ne.rss_get('test').status_code==429 and len(calls)==1
    exc=requests.HTTPError(response=a)
    assert ne.rss_error_state(exc)=='RATE_LIMITED'
