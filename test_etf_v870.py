import pandas as pd
import numpy as np
import exchange_calendars as xc
from etf_strategy import (parse_ishares,parse_first_trust,parse_yahoo_holdings, archive_observations, breadth_observation,compare_historical,daily_volume_observation,extra_holdings_symbols,build_etf_research,append_etf_quality,fetch_holdings)
from export_bundle import build_zip
from io import BytesIO
from zipfile import ZipFile
import pytest

NOW=pd.Timestamp('2026-12-11 02:00Z')
CSV='''Fund Holdings as of,"Dec 10, 2026"\nTicker,Name,Asset Class,Weight (%),Location,Exchange\nNVDA,Nvidia,Equity,30,United States,NASDAQ\nAMD,AMD,Equity,25,United States,NASDAQ\nMU,Micron,Equity,25,United States,NASDAQ\nCASH,Cash,Cash,20,United States,-\n'''

def test_issuer_schema_date_and_weight():
    r=parse_ishares('SOXX',CSV,NOW,'official'); assert len(r)==3 and sum(x['weight_pct'] for x in r)==80 and r[0]['snapshot_date']=='2026-12-10'
    with pytest.raises(ValueError): parse_ishares('SOXX',CSV.replace('Dec 10','Dec 12'),NOW,'official')

def test_first_trust_real_header_and_foreign_identifier():
    html='<p>Holdings of the Fund as of 12/9/2026</p><table><tr><th>Security Name</th><th>Identifier</th><th>Weighting</th></tr><tr><td>ABB</td><td>ABBN.SW</td><td>7.49%</td></tr><tr><td>Grid</td><td>NG/.LN</td><td>4.64%</td></tr></table>'
    r=parse_first_trust('GRID',html,NOW,'official'); assert len(r)==2 and r[0]['snapshot_date']=='2026-12-09' and r[1]['ticker']=='NG/.LN' and not extra_holdings_symbols(r,{})

def test_yahoo_partial_no_inferred_country_or_date():
    p={'quoteSummary':{'result':[{'topHoldings':{'holdings':[{'symbol':'AAPL','holdingName':'Apple','holdingPercent':{'raw':.05}}]}}]}}
    r=parse_yahoo_holdings('XLY',p,NOW,'yahoo'); assert r[0]['weight_pct']==5 and r[0]['snapshot_date'] is None and not extra_holdings_symbols(r,{})

def test_archive_preserves_whole_changed_snapshot(tmp_path):
    r=parse_ishares('SOXX',CSV,NOW,'official'); path=tmp_path/'obs.csv'
    a,_=archive_observations(r,path); assert len(a)==3
    b,_=archive_observations(parse_ishares('SOXX',CSV,NOW+pd.Timedelta(minutes=1),'official'),path); assert len(b)==3
    c,_=archive_observations(parse_ishares('SOXX',CSV.replace('Equity,30','Equity,29'),NOW+pd.Timedelta(minutes=2),'official'),path); assert len(c)==6
    assert set(pd.DataFrame(c).groupby('observed_at').size())=={3}

def dates():
    return pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc['2026-01-01':'2026-12-10','close'])

def test_breadth_coverage_and_zero_are_distinct():
    r=parse_ishares('SOXX',CSV,NOW,'official'); d=dates(); h={x:pd.Series(-1.,index=d) for x in ['NVDA','AMD','MU']}
    o=breadth_observation(r,h,NOW); assert o['ETF구성확산배점3']==0 and o['ETF구성가격커버리지_%']==100
    h.pop('MU'); assert breadth_observation(r,h,NOW)['ETF구성확산배점3'] is None
    assert breadth_observation(r,{x:pd.Series(1.,index=d[:-1]) for x in ['NVDA','AMD','MU']},NOW)['ETF구성확산배점3'] is None

def test_volume_is_prior_twenty_not_flow():
    d=dates()[-22:]; payload={'timestamp':[int(x.timestamp()) for x in d],'indicators':{'quote':[{'volume':[100]*21+[250],'close':[10]*22}]}}
    o=daily_volume_observation(payload,NOW); assert o['ETF거래량20일배수']==2.5
    payload['indicators']['quote'][0]['close'][-1]=None; assert daily_volume_observation(payload,NOW)['ETF거래량'] is None

def test_common_history_no_stale_fallback_no_future():
    d=dates(); vals=np.where(np.arange(len(d))%2,2.,-2.); h={x:pd.Series(vals,index=d) for x in ['NVDA','AMD','MU','LRCX','SOXX']}; h['SPY']=pd.Series(0.,index=d)
    k=xc.get_calendar('XKRX').sessions_in_range('2026-01-02','2026-12-11').tz_localize(None); kr=pd.Series(1.,index=k); bench=pd.Series(0.,index=k)
    full,stats=compare_historical('SOXX','반도체',h,kr,bench,NOW); assert len(full)>150 and len(stats)==4 and full['KR일'].max()<'2026-12-11' and full.US종가.is_unique
    missing=full.US종가.iloc[20]; h['SOXX']=h['SOXX'].drop(pd.Timestamp(missing)); f,_=compare_historical('SOXX','반도체',h,kr,bench,NOW); assert missing not in set(f.US종가) and len(f)==len(full)-1
    assert all(s['공통표본수']==len(full[full['구간']==s['구간']]) for s in stats)

def test_holdings_fail_closed_and_diagnostics():
    class R:
        def raise_for_status(self): raise RuntimeError('HTTP 401')
    rows,diag=fetch_holdings('SOXX',lambda *a,**k:R()); assert rows==[] and diag['구성수집상태']=='미수집' and 'HTTP 401' in diag['상세']
    q=append_etf_quality({},[{'ETF추세배점5':0}], [diag],'관측 저장 실패'); assert q['요약']=={'PASS':0,'WARN':5,'FAIL':0}

def test_research_current_overlay_not_historical_and_export():
    d=dates(); h={x:pd.Series(.3,index=d[:-1]) for x in ['SOXX','NVDA','AMD','MU','LRCX']}; h['SPY']=pd.Series(0.,index=d[:-1]); live={x:pd.concat([s,pd.Series([.5],index=d[-1:])]) for x,s in h.items()}; live['SPY'].iloc[-1]=0
    links=[{'섹터':'반도체','미국추세배점5':2}]; r,stats,pairs=build_etf_research(links,h,live,[],[],[],{},NOW)
    assert r[0]['ETF추세배점5']>0 and r[0]['ETF현재품질'].startswith('마감시세') and r[0]['ETF비교기초배점8'] is None and not r[0]['ETF연구배점반영'] and not stats and not pairs
    assert all(s.index[-1]==d[-2] for s in h.values()); assert links==[{'섹터':'반도체','미국추세배점5':2}]
    z=ZipFile(BytesIO(build_zip({'etf_research':r,'etf_collection':[],'etf_archive':[]}))); assert 'etf_research_v1000.csv' in z.namelist() and z.testzip() is None


def test_spdr_percent_cell_and_global_x_partial():
    from etf_strategy import parse_spdr,parse_global_x
    from openpyxl import Workbook
    w=Workbook(); a=w.active; a.append(['As of 12/10/2026']); a.append(['Name','Ticker','Weight']); a.append(['Apple','AAPL',.12]); a['C3'].number_format='0.00%'; b=BytesIO(); w.save(b)
    r=parse_spdr('XLY',b.getvalue(),NOW,'official'); assert r[0]['weight_pct']==12 and r[0]['snapshot_date']=='2026-12-10'
    html='<table><tr><th>Net Assets (%)</th><th>Ticker</th><th>Name</th></tr><tr><td>4.2%</td><td>NVDA</td><td>Nvidia</td></tr></table>'
    r=parse_global_x('AIQ',html,NOW,'official'); assert r[0]['weight_pct']==4.2 and r[0]['snapshot_date'] is None and '일부' in r[0]['scope']

def test_all_19_sectors_and_91_stock_shape():
    from universe import US_SECTOR_CONFIG, KR_UNIVERSE
    d=dates(); v=np.where(np.arange(len(d))%2,1.,-0.5); h={'SPY':pd.Series(0.,index=d)}
    for c in US_SECTOR_CONFIG.values():
        for t in [c['etf'][0]]+[x[0] for x in c['leaders']]: h[t]=pd.Series(v,index=d)
    k=xc.get_calendar('XKRX').sessions_in_range('2026-01-02','2026-12-10').tz_localize(None)
    rows=[{'섹터':sec,'종목코드':code} for sec,code,_,_ in KR_UNIVERSE]
    charts={r['종목코드']:[{'date':str(day.date()),'close':100*(1.001**i)} for i,day in enumerate(k)] for r in rows}
    links=[{'섹터':sec,'미국추세배점5':2.} for sec in US_SECTOR_CONFIG]
    result,stats,pairs=build_etf_research(links,h,h,[],[],rows,charts,NOW)
    assert len(rows)==91 and len(result)==19 and len(stats)==76 and len(pairs)>3000
    assert all(r['ETF추세배점5'] is not None and r['ETF현재품질']=='일봉/분봉 기반' and r['ETF비교기초배점8'] is None for r in result)
    assert all(r['미국추세배점5']==2 for r in links)
