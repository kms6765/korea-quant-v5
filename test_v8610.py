from unittest.mock import Mock
import pandas as pd
import pytest
from freshness import expected_us_close, latest_valid, session_diagnostic
from us_close_repair import daily_observation,recover_latest,corroborate_minute_close
import data_fetcher as df
import exchange_calendars as xc

END=pd.Timestamp('2026-12-10 21:00Z'); NOW=END+pd.Timedelta(hours=4)
def payload(raw=104., adj=None, omit=False, event=False, stamp=END, price=104.):
    days=['2026-12-08 14:30Z','2026-12-09 14:30Z','2026-12-10 14:30Z']
    rawvals=[98.,100.,raw]; adjvals=[97.,99.,adj]
    if omit: days=days[:-1];rawvals=rawvals[:-1];adjvals=adjvals[:-1]
    r={'meta':{'instrumentType':'EQUITY','regularMarketPrice':price,'regularMarketTime':int(stamp.timestamp()),'previousClose':100.},'timestamp':[int(pd.Timestamp(x).timestamp()) for x in days],'indicators':{'quote':[{'close':rawvals}],'adjclose':[{'adjclose':adjvals}]}}
    if event:r['events']={'dividends':{'x':{'date':int(pd.Timestamp(days[-1]).timestamp()),'amount':1.}}}
    return r

def test_adjusted_null_recovers_raw_return_not_mixed_price_levels():
    o=daily_observation(payload(),END,True)
    r,q,_,_=recover_latest([o],END,NOW)
    assert r==pytest.approx(4.) and q is None
    assert o['원본최신수정종가'] is None and o['원본최신일봉종가']==104

def test_action_or_missing_previous_or_intraday_is_not_recovered():
    for p in (payload(event=True),payload(stamp=END-pd.Timedelta(seconds=1)),payload(price=106)):
        assert recover_latest([daily_observation(p,END,True)],END,NOW)[:2]==(None,None)
    p=payload();p['indicators']['quote'][0]['close'][1]=None
    assert recover_latest([daily_observation(p,END,True)],END,NOW)[:2]==(None,None)

def test_quote_only_requires_corroboration_and_final_minute():
    o=daily_observation(payload(omit=True),END,True)
    assert recover_latest([o],END,NOW)[:2]==(None,None)
    r,q,_,_=recover_latest([o,o],END,NOW)
    assert r is None and q==pytest.approx(4.)
    p={'meta':{'instrumentType':'EQUITY'},'timestamp':[int((END-pd.Timedelta(minutes=1)).timestamp()),int(END.timestamp())],'indicators':{'quote':[{'close':[104.,200.]}]}}
    assert corroborate_minute_close(p,END,o)[0]
    p['indicators']['quote'][0]['close'][0]=103
    assert not corroborate_minute_close(p,END,o)[0]

def test_conflicting_provider_responses_and_future_rejected():
    a=daily_observation(payload(),END,True); b=daily_observation(payload(raw=106,price=106),END,True)
    assert recover_latest([a,b],END,NOW)[:2]==(None,None)
    assert recover_latest([a],END,END-pd.Timedelta(seconds=1))[:2]==(None,None)
    assert recover_latest([daily_observation(payload(),END,False)],END,NOW)[:2]==(None,None)

def dynamic_payload(omit=False, event=False, minute=False, mismatch=False):
    end=expected_us_close(pd.Timestamp.now(tz='UTC')); cal=xc.get_calendar('XNYS')
    days=cal.sessions_in_range((end-pd.Timedelta(days=12)).date(),end.date())[-3:]
    if minute:return {'meta':{'instrumentType':'ETF'},'timestamp':[int((end-pd.Timedelta(minutes=1)).timestamp())],'indicators':{'quote':[{'close':[103. if mismatch else 104.]}]}}
    dates=[int(cal.session_open(day).timestamp()) for day in days]
    p={'meta':{'instrumentType':'ETF','regularMarketPrice':104.,'regularMarketTime':int(end.timestamp()),'previousClose':100.},'timestamp':dates,'indicators':{'quote':[{'close':[98.,100.,104.]}],'adjclose':[{'adjclose':[97.,99.,None]}]}}
    if omit:
        p['timestamp']=dates[:-1];p['indicators']['quote'][0]['close'].pop();p['indicators']['adjclose'][0]['adjclose'].pop()
    if event:p['events']={'dividends':{'x':{'date':dates[-1],'amount':1}}}
    return p

@pytest.mark.parametrize('omit,match,expected_state',[(False,True,'일반 종가 보완 성공'),(True,True,'분봉 마감가 보완 성공'),(True,False,'재수집 후 최신 누락')])
def test_bundle_end_to_end(monkeypatch,omit,match,expected_state):
    calls=[]
    def request(url,**kw):
        calls.append(url);r=Mock();r.json.return_value={'chart':{'result':[dynamic_payload(omit=omit,minute='interval=1m' in url,mismatch=not match)]}};return r
    monkeypatch.setattr(df,'http_get',request)
    q,h=df.fetch_us_chart_bundle(('매크로','SPY','test'))
    assert q['이력재수집상태']==expected_state
    assert 'period1=' in calls[1] and 'range=3mo' not in calls[1]
    end=expected_us_close(pd.Timestamp.now(tz='UTC'))
    if match: assert latest_valid(h,pd.Timestamp.now(tz='UTC'))==end and h.loc[end]==pytest.approx(4.)
    else: assert end not in h.index and q['마감시세참고수익률_%']==pytest.approx(4.)
    d=session_diagnostic('SPY',h,pd.Timestamp.now(tz='UTC'),q)
    assert d['원본최신봉존재']==(not omit) and d['원본응답수']==3
    assert len(calls)==(4 if omit else 3)
