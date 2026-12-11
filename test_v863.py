import numpy as np
import pandas as pd
import pytest
from test_v862 import fixture, decision
from delay_engine import build_delayed_linkage, _walk_forward
from etf_engine import load_holdings, weighted_history, etf_observation


def test_renewal_after_five_not_before():
    u,kr,b,m,ks,e=fixture(); i=e[-2][1]; j=e[-2][0]
    u=u.copy(); kr=kr.copy(); b=b.copy()
    # Keep a continuous strong trend, but leave Korean response absent.
    u.iloc[j:j+10,u.columns.get_loc('US')]=1.2
    u.iloc[j:j+10,u.columns.get_loc('US상승비율')]=100
    kr.iloc[i:i+10]=-.1; b.iloc[i:i+10]=30
    f=(u,kr,b,m,ks,e)
    a=decision(f,i); c=decision(f,i+4); d=decision(f,i+5)
    assert a['시차신호시각']==c['시차신호시각'] and c['시차경과일']==5
    assert d['시차경과일']==1 and d['시차신호시각']!=a['시차신호시각']
    assert d['시차갱신유형']=='강세 재가속'


def test_evening_provisional_never_integrates():
    u,kr,b,m,ks,e=fixture(); i=e[-2][1]
    out=build_delayed_linkage(u,kr,b,m,ks.close.iloc[i]+pd.Timedelta(hours=1))
    assert out['시차잠정점수']>0 and out['시차선행점수'] is None
    assert not out['시차점수반영'] and out['시차워크포워드통과']


def test_rolling_blocks_and_cumulative_no_future():
    f=fixture(3); i=f[-1][-2][1]; a=decision(f,i)
    assert a['시차워크포워드통과구간']>=2 and len(a['시차워크포워드'])==3
    assert len(a['시차누적검증'])==10
    for r in a['시차워크포워드']:
        assert r['종료행']<=i and r['시작행']<r['종료행']


def test_short_history_is_observation_only():
    f=fixture(); i=180; a=decision(f,i)
    assert not a['시차점수반영'] and not a['시차워크포워드통과']


def test_etf_known_publication_and_country(tmp_path):
    p=tmp_path/'holdings.csv'; rows=[]
    for ticker,country,w in [('AAA','US',25),('BBB','US',25),('CCC','US',20),('KOR','KR',30)]:
        rows.append(dict(etf='SOXX',snapshot_date='2025-01-01',published_at='2025-01-03T22:00:00Z',ticker=ticker,country=country,weight_pct=w,source='synthetic fixture'))
    pd.DataFrame(rows).to_csv(p,index=False)
    f,status=load_holdings(p); assert len(f)==4
    ix=pd.to_datetime(['2025-01-02T21:00Z','2025-01-03T21:00Z','2025-01-06T21:00Z','2025-01-07T21:00Z','2025-06-02T21:00Z'],utc=True)
    hist={k:pd.Series(v,index=ix) for k,v in [('SPY',[0]*5),('AAA',[1]*5),('BBB',[2]*5),('CCC',[3]*5),('KOR',[90]*5)]}
    h=weighted_history('SOXX',f,hist)
    assert list(h.index)==[ix[3]]
    assert h.US.iloc[0]==pytest.approx((25+50+60)/70)
    assert etf_observation('SOXX',f,hist,status)['ETF가중1일_%'] is None
    hist.pop('CCC'); assert weighted_history('SOXX',f,hist).empty


def test_etf_empty_and_invalid(tmp_path):
    f,status=load_holdings(tmp_path/'not_here.csv'); assert f.empty
    assert etf_observation('SOXX',f,{},status)['ETF가중표본수']==0
    p=tmp_path/'bad.csv'; p.write_text('etf,ticker\nSOXX,A\n'); f,status=load_holdings(p); assert f.empty and '오류' in status


def test_history_gap_not_multi_day_return():
    from data_fetcher import _parse_us_history_from_result
    ts=[int(pd.Timestamp(s).timestamp()) for s in ['2025-01-02T15:00Z','2025-01-06T15:00Z','2025-01-07T15:00Z']]
    r={'timestamp':ts,'indicators':{'quote':[{'close':[100,120,126]}]}}
    out=_parse_us_history_from_result(r)
    assert len(out)==1 and out.iloc[0]==pytest.approx(5.)


def test_long_history_keeps_technical_180(monkeypatch):
    import scoring_engine as se
    idx=pd.bdate_range(end=pd.Timestamp.now(tz='Asia/Seoul').tz_localize(None).normalize(),periods=800)
    df=pd.DataFrame({'종가':np.arange(800)+100.,'거래량':1000},index=idx)
    monkeypatch.setattr(se,'fetch_naver_ohlcv',lambda ticker,count: df if count==800 else None)
    monkeypatch.setattr(se,'completed_daily_bars',lambda d,n:d)
    monkeypatch.setattr(se,'fetch_naver_investor_3d',lambda *a:{})
    def score(item,d,inv,source,history_len):
        assert len(d)==180 and history_len==180
        return {'종목코드':'1'},[{'date':str(x.date()),'close':float(y),'volume':1000} for x,y in d['종가'].items()]
    monkeypatch.setattr(se,'score_kr_history',score)
    row,chart=se.analyze_kr_item(('반도체','1','.KS','test'))
    assert row['장기일봉수']==800 and len(chart)==800
    assert np.isnan(chart[0]['open'])  # absent historical OHLC must remain missing
    df['시가']=df['종가']; df['고가']=df['종가']+2; df['저가']=df['종가']-2
    row,chart=se.analyze_kr_item(('반도체','1','.KS','test'))
    assert chart[0]['open']==100 and chart[0]['high']==102 and chart[0]['low']==98

