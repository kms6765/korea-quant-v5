import pandas as pd
from us_score_replay import rerank,missing_scores
from us_archive_repair import market_cache, fill_verified_sessions

def test_known_zero_is_not_missing():
    assert not missing_scores({'kr_all':[{'미국섹터배점12':0}]})

def test_actual_rank():
    stock=dict(종목코드='123456',섹터='A',기준일='2026-12-23',기술점수60=40,국내섹터배점8=3.2,
               개별RS점수5=2,수급점수15=7.5,기술환산점수=60,수급평가점수=60,거래량배수=1)
    stock['종목RS20_%p']=2
    link=dict(섹터='A',미국흐름기준일='2026-12-23',미국흐름배점12=7.292,미국추세배점5=4.292,
              미국확산배점3=3,미국시차배점2=0,미국배점품질='일봉/분봉 기반')
    result=rerank([stock],[link],{},False,True)[0]
    assert result['미국섹터배점12']==7.3 and result['통합점수']==60.
    assert '통합점수' not in stock
    stock['기준일']='2026-12-22'
    assert rerank([stock],[link],{},False,True)[0]['미국섹터배점12'] is None

def test_cache_date_and_overlap():
    data=market_cache()
    end=pd.Timestamp(data['end'])
    series=data['series']['SPY']
    price=data['prices']['SPY'][0]*(1+series[-1][1]/100)
    h={'SPY':pd.Series({pd.Timestamp(k):v for k,v in series[:-2]})}
    q=dict(티커='SPY',기업행사주의=False,마감시세확인=True,기업행사조회요청=True,마감시세시각=str(end),
           원본마지막봉일=str(end.date()),원본최신일봉종가=price,원본최신수정종가=price,마감시세원본=price)
    assert fill_verified_sessions(h,[q],end-pd.Timedelta(days=1))==0
    assert fill_verified_sessions(h,[dict(q,마감시세원본=1)],end)==0
    assert fill_verified_sessions(h,[dict(q,기업행사주의=True)],end)==0
    assert fill_verified_sessions(h,[q],end)==1
    assert h['SPY'].iloc[-1]==series[-1][1]
