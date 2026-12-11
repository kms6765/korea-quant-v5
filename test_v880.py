import pandas as pd
import numpy as np
import exchange_calendars as xc
from regime_research import build_regime_calendar,evaluate_regimes,build_regime_research,append_regime_quality
from etf_identity import verify_identity,choose_symbols,enrich_holdings
from etf_strategy import parse_ishares,breadth_observation
from export_bundle import build_zip
from zipfile import ZipFile
from io import BytesIO
NOW=pd.Timestamp('2026-12-11 05:00Z')
K=xc.get_calendar('XKRX').sessions_in_range('2026-01-02','2026-12-11').tz_localize(None)
U=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc['2026-11-01':'2026-12-10','close'])

def test_regime_no_same_day_future_and_gap():
    s=pd.Series(.2,index=K); a=build_regime_calendar(s,NOW); b=build_regime_calendar(s.where(s.index!=K[-1],99),NOW)
    pd.testing.assert_frame_equal(a,b); assert a.iloc[-1]['시장국면']=='상승' and a.iloc[-1]['판정기준일']=='2026-12-10'
    c=build_regime_calendar(s.drop(K[-2]),NOW); assert c.iloc[-1]['시장국면']=='미산정'
    assert (a.iloc[:19]['시장국면']=='미산정').all()

def test_four_regimes():
    for daily,label in [(.2,'상승'),(-.2,'하락'),(0.,'횡보')]:
        assert build_regime_calendar(pd.Series(daily,index=K),NOW).iloc[-1]['시장국면']==label
    s=pd.Series(-.6,index=K);s.iloc[-6:-1]=.5
    assert build_regime_calendar(s,NOW).iloc[-1]['시장국면']=='반등'

def test_regime_group_minimum_and_no_rank():
    days=K[-80:-1]; f=pd.DataFrame({'KR일':days.strftime('%Y-%m-%d'),'ETF':'SOXX','섹터':'반도체','구간':'검증','ETF수익률_%':np.where(np.arange(len(days))%2,1,-1),'바스켓수익률_%':1,'SPY수익률_%':0,'KR초과_%p':np.where(np.arange(len(days))%2,2,-1)})
    c=build_regime_calendar(pd.Series(.2,index=K),NOW); stats,pairs=evaluate_regimes(f,c); g=pd.DataFrame(stats); row=g[(g['구간']=='검증')&(g['시장국면']=='상승')&(g['방식']=='ETF')].iloc[0]; assert row['평균개선_pp']==3
    assert g[(g['방식']=='대표기업')]['평균개선_pp'].isna().all(); assert len(pairs)==len(f)
    q=append_regime_quality({}, {'시장국면':'상승'},stats,pairs); assert q['요약']['PASS']==2 and q['요약']['WARN']==1

def test_identity_requires_listing_type_name_currency():
    row={'ticker':'AMD','name':'ADVANCED MICRO DEVICES INC'}; meta={'symbol':'AMD','currency':'USD','instrumentType':'EQUITY','exchangeName':'NMS','longName':'Advanced Micro Devices, Inc.'}
    assert verify_identity(row,meta).startswith('NASDAQ')
    for key,value in [('symbol','A'),('currency','CAD'),('instrumentType','ETF'),('exchangeName','TOR'),('longName','Unrelated Company')]: assert verify_identity(row,{**meta,key:value}) is None

def test_enrichment_does_not_mutate_observation_and_breadth():
    rows=[{'etf':'XLB','ticker':s,'name':s+' MATERIALS','snapshot_date':'2026-12-09','weight_pct':25,'exchange':''} for s in ['AAA','BBB','CCC']]
    def fetch(s):return {'symbol':s,'currency':'USD','instrumentType':'EQUITY','exchangeName':'NYQ','longName':s+' MATERIALS'},pd.Series(1.,index=U)
    r,h,d=enrich_holdings(rows,NOW,fetcher=fetch); assert len(h)==3 and all(x['미국거래소확인'] for x in d) and all(x['exchange']=='' for x in rows)
    assert breadth_observation(r,h,NOW)['ETF구성확산배점3']==3
    r,h,d=enrich_holdings(rows,NOW,fetcher=lambda s: (_ for _ in ()).throw(ValueError('401'))); assert not h and not any(x['미국거래소확인'] for x in d)

def test_budget_and_quoted_csv_header():
    rows=[{'etf':e,'ticker':s,'name':s,'snapshot_date':'2026-12-09','weight_pct':w} for e,s,w in [('A','AAA',60),('A','BBB',40),('B','CCC',90)]]
    assert choose_symbols(rows,2)==['AAA','CCC'] and choose_symbols(rows,0)==[]
    s='Fund Holdings as of,"Dec 10, 2026"\n"Ticker",Name,Asset Class,"Weight (%)",Location,Exchange\nAMD,Advanced Micro Devices,Equity,50,United States,NASDAQ'
    assert len(parse_ishares('SOXX',s,NOW,'official'))==1

def test_regime_export_schema():
    b=build_zip({'regime_current':{'시장국면':'상승'},'regime_stats':[],'regime_pairs':[],'regime_calendar':[],'etf_identity_checks':[]}); z=ZipFile(BytesIO(b)); assert z.testzip() is None and 'regime_current_v1000.csv' in z.namelist() and 'etf_identity_checks_v1000.csv' in z.namelist()
