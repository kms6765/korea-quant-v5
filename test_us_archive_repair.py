from unittest.mock import patch,Mock
import pandas as pd
import pytest
from data_fetcher import fetch_us_chart_bundle
from us_archive_repair import restore
from freshness import fmt

def inputs():
    end=pd.Timestamp('2025-12-23 21:00Z')
    prior=pd.Timestamp('2025-12-22 21:00Z')
    anchor=pd.Timestamp('2025-12-19 21:00Z')
    close=[98.,99.,None,102.]
    r={'timestamp':[int(t.timestamp()) for t in [anchor-pd.Timedelta(days=1),anchor,prior,end]],
       'indicators':{'quote':[{'close':close}],'adjclose':[{'adjclose':close}]},
       'meta':{'regularMarketPrice':102.,'regularMarketTime':int(end.timestamp()),'instrumentType':'EQUITY'}}
    response=Mock()
    response.json.return_value={'chart':{'result':[r]}}
    with patch('freshness.expected_us_close',return_value=end),patch('data_fetcher.http_get',return_value=response):
        q,h=fetch_us_chart_bundle(('test','TEST','sample'))
    saved={'티커':'TEST','수집미국확정종가':fmt(prior),'원본마지막봉일':'2025-12-22','원본최신일봉종가':100.,'원본최신수정종가':100.}
    records=[{'index':str(anchor),'value':(99/98-1)*100},{'index':str(prior),'value':(100/99-1)*100}]
    return q,{'TEST':h},end,lambda _:([saved],{'TEST':records})

def test_missing_previous():
    q,h,end,load=inputs()
    assert q['보관복구검증']
    assert restore(h,[q],end,load)==1
    assert h['TEST'].iloc[-1]==pytest.approx(2.)
    assert h['TEST'].iloc[-2]==pytest.approx((100/99-1)*100)
    assert restore(h,[q],end,load)==0

@pytest.mark.parametrize('field,value',[('기업행사주의',True),('마감시세원본',110),('보관복구검증',False),('원본최신수정종가',70),('원본마지막봉일','2025-12-22')])
def test_reject_conflicts(field,value):
    q,h,end,load=inputs()
    q[field]=value
    assert restore(h,[q],end,load)==0
    assert end not in h['TEST'].index

def test_conflicting_history():
    q,h,end,load=inputs()
    load(end)[1]['TEST'][0]['value']=15
    assert restore(h,[q],end,load)==0

def test_reference_date_and_coverage():
    from us_archive_repair import reference_scores, market_cache
    expected=fmt(pd.Timestamp(market_cache()['end']))
    assert len(reference_scores(expected))==19
    assert not reference_scores('2026-12-25 03:00 KST')

def test_prior_only_request():
    end=pd.Timestamp('2025-12-23 21:00Z')
    prior=pd.Timestamp('2025-12-22 21:00Z')
    anchor=pd.Timestamp('2025-12-19 21:00Z')
    def response(days,closes):
        result={'timestamp':[int(t.timestamp()) for t in days],
          'indicators':{'quote':[{'close':closes}],'adjclose':[{'adjclose':closes}]},
          'meta':{'symbol':'TEST','regularMarketPrice':102.,'regularMarketTime':int(end.timestamp()),'instrumentType':'EQUITY'}}
        r=Mock()
        r.json.return_value={'chart':{'result':[result]}}
        return r
    days=[anchor-pd.Timedelta(days=1),anchor,prior]
    broken=response(days+[end],[98.,99.,None,102.])
    previous=response(days,[98.,99.,100.])
    with patch('freshness.expected_us_close',return_value=end),patch('data_fetcher.http_get',side_effect=[broken]*3+[previous]):
        q,h=fetch_us_chart_bundle(('test','TEST','sample'))
    assert q['이력재수집상태']=='직전 거래일 단독 보완 성공'
    assert h.loc[prior]==pytest.approx((100/99-1)*100)
    assert h.loc[end]==pytest.approx(2)
