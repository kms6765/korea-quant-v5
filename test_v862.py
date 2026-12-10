import ast
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
import exchange_calendars as xc
from delay_engine import build_delayed_linkage, _fit
from linkage_engine import build_us_links, build_us_sector_leaders, build_supply_rankings, attach_supply_to_targets
from universe import US_SECTOR_CONFIG


def fixture(lag=3):
    kc=xc.get_calendar('XKRX'); uc=xc.get_calendar('XNYS')
    ks=kc.schedule.loc['2024-01-02':'2025-12-30']; us=uc.schedule.loc['2023-11-01':'2025-12-30']
    dates=pd.DatetimeIndex(ks.index).tz_localize(None)
    opens=pd.DatetimeIndex(ks.open); stamps=pd.DatetimeIndex(us.close)
    vals=np.zeros(len(stamps)); kr=pd.Series(-.1,index=dates); market=pd.Series(0.,index=dates); breadth=pd.Series(30.,index=dates)
    events=[]
    for j in range(20,len(stamps)-2,8):
        i=opens.searchsorted(stamps[j],side='right')
        if 5 <= i < len(dates)-5:
            vals[j]=1.1; events.append((j,i))
            kr.iloc[i+lag-1]=1.5; breadth.iloc[i+lag-1]=80
    u=pd.DataFrame({'US':vals,'SPY':0.,'US상대':vals,'US상승비율':np.where(vals>0,100.,45.),'US상승비율_3일':70.,'US상승비율_5일':70.},index=stamps)
    return u,kr,breadth,market,ks,events


def decision(f,i):
    u,kr,b,m,ks,e=f
    now=ks.open.iloc[i]-pd.Timedelta(minutes=30)
    return build_delayed_linkage(u,kr,b,m,now)

@pytest.mark.parametrize('lag',[1,2,3,4,5])
def test_exact_lag(lag):
    f=fixture(lag); _,_,_,_,ks,events=f
    i=events[-2][1]
    out=decision(f,i)
    assert out['시차유효일']==lag
    assert out['시차검증통과'] and out['시차점수반영']
    assert out['시차경과일']==1
    assert 0<=out['시차선행점수']<=100


def test_persistence_and_completion():
    f=fixture(); i=f[-1][-2][1]
    a,b,c,d=[decision(f,i+k) for k in range(4)]
    assert [a['시차경과일'],b['시차경과일'],c['시차경과일']]==[1,2,3]
    assert len({a['시차신호시각'],b['시차신호시각'],c['시차신호시각']})==1
    assert all(x['시차점수반영'] for x in (a,b,c))
    assert d['시차신호상태']=='국내 반영 확인' and d['시차선행점수'] is None


def test_no_lookahead():
    f=fixture(); i=f[-1][-2][1]; a=decision(f,i)
    u,kr,b,m,ks,e=f; u=u.copy(); kr=kr.copy(); b=b.copy(); m=m.copy()
    now=ks.open.iloc[i]-pd.Timedelta(minutes=30)
    u.loc[u.index>=now,'US']=99; kr.iloc[i:]=99; b.iloc[i:]=100; m.iloc[i:]=99
    z=decision((u,kr,b,m,ks,e),i)
    assert a==z


def test_missing_kr_bar_does_not_shift():
    f=fixture(); u,kr,b,m,ks,e=f; i=e[-2][1]
    kr=kr.drop(kr.index[i]); out=decision((u,kr,b,m,ks,e),i+2)
    assert out['시차경과일']==3 and not out['시차점수반영']
    assert out['시차신호상태']=='국내 중간 데이터 누락'


def test_stale_us_and_missing_kr_prior():
    u,kr,b,m,ks,e=fixture(); i=e[-2][1]; now=ks.open.iloc[i]-pd.Timedelta(minutes=30)
    last=u.index[u.index<now][-1]; a=decision((u.drop(last),kr,b,m,ks,e),i)
    assert not a['시차점수반영'] and a['시차선행점수'] is None
    a=decision((u,kr.drop(kr.index[i-1]),b,m,ks,e),i)
    assert a['시차신호상태']=='국내 확정 일봉 지연' and not a['시차점수반영']


def test_coverage_gate():
    u,kr,b,m,ks,e=fixture(); i=e[-2][1]
    a=build_delayed_linkage(u,kr,b,m,ks.open.iloc[i]-pd.Timedelta(minutes=30),False)
    assert not a['시차검증통과'] and not a['시차점수반영']


def test_fit_does_not_select_using_holdout():
    n=200; age=np.tile([0,1,2,3,4,5,0,0],25); elig=age>0; neutral=age==0
    ret=np.where(age==3,1.,-.1); ex=ret.copy(); hit=ret>0
    ret[140:]=np.where(age[140:]==2,2.,-.1); ex[140:]=ret[140:]; hit=ret>0
    selected,passed,detail=_fit(age,elig,neutral,hit,ret,ex,n)
    assert selected['시차']==3 and not passed


def test_empty_data():
    a=build_delayed_linkage(pd.DataFrame(),pd.Series(dtype=float),pd.Series(dtype=float),pd.Series(dtype=float),'2025-01-01')
    assert not a['시차점수반영'] and a['시차선행점수'] is None


def test_target_score_integration():
    row={'종목코드':'000001','기술점수60':40.,'개별RS점수5':5.,'과열감점':0,'기준일':'2025-12-01'}
    supply={'종목코드':'000001','수급비교가능':True,'종목수급점수':40.,'국내섹터수급점수':35.,'미국선행연계점수60':48.,'시차점수반영':True,'시차직전국내기준일':'2025-12-01'}
    a=attach_supply_to_targets([row.copy()],[supply])[0]
    assert a['미국섹터배점12']==9.6 and a['점수커버리지_점']==100
    assert a['타깃종합점수']==77.6
    b=attach_supply_to_targets([row.copy()],[dict(supply,시차점수반영=False)])[0]
    assert b['미국섹터배점12'] is None and b['점수커버리지_점']==88


def test_all_configured_sectors_diagnosed():
    links=build_us_links([],{}, {},asof='2025-12-01 12:00+09:00')
    assert len(links)==len(US_SECTOR_CONFIG)==19
    assert all(not x['시차점수반영'] for x in links)
    leaders=build_us_sector_leaders({},links)
    assert len(leaders)==19 and all('시차유효일' in r for r in leaders)


def test_supply_pipeline_and_stale_stock():
    days=['2025-11-27','2025-11-28','2025-12-01']
    charts={c:[{'date':d,'volume':10000} for d in days] for c in ('000001','000002')}
    rows=[{'섹터':'반도체','종목코드':c,'종목명':c,'기준일':days[-1],'수급기준일':days[-1],
           '수급일자목록':days,'외인3일':1200,'기관3일':1000,'순매수일수':3,
           '기술점수60':40.,'개별RS점수5':5.,'과열감점':0} for c in charts]
    link={'섹터':'반도체','시차검증통과':True,'시차점수반영':True,'시차선행점수':80.,'시차경과일':2,'시차유효일':3,'시차직전국내기준일':days[-1]}
    stocks,sectors=build_supply_rankings(rows,charts,[{'섹터':'반도체','가격순환점수':60,'점유율변화배수':1.4}],{'기준일':days[-1],'비교종목코드':list(charts)},[link])
    assert sectors[0]['미국선행연계점수60']==48 and stocks[0]['시차경과일']==2
    results=attach_supply_to_targets(rows,stocks)
    assert all(r['미국섹터배점12']==9.6 for r in results)
    stale=dict(rows[0],기준일=days[-2]); attach_supply_to_targets([stale],stocks)
    assert stale['미국섹터배점12'] is None


def test_chart_real_plotly_with_stub_streamlit():
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    class Stub:
        fig=None
        def columns(self,n): return [self]*n
        def metric(self,*a,**k): pass
        def caption(self,*a,**k): pass
        def warning(self,*a,**k): pass
        def checkbox(self,*a,**k): return False
        def plotly_chart(self,fig,**kwargs): self.fig=fig
    st=Stub()
    root=ast.parse(Path('app.py').read_text())
    funcs=[node for node in root.body if isinstance(node,ast.FunctionDef) and node.name in ('render_stock_chart','_safe_int','_safe_float')]
    ns={'pd':pd,'go':go,'make_subplots':make_subplots,'st':st}
    exec(compile(ast.Module(body=funcs,type_ignores=[]),'chart-test','exec'),ns)
    dates=['2025-11-27','2025-11-28','2025-12-01']
    charts={'1':[dict(date=d,open=100,high=105,low=99,close=103,volume=1000,ma20=101,bb_up=110,bb_lo=90) for d in dates]}
    delay={'반도체':{'시차선행점수':80.,'시차유효일':3,'시차경과일':2,'시차이력':[{'시차관찰기준일':d,'시차미국강도':70.,'시차선행점수':v} for d,v in zip(dates,[None,80.,None])]}}
    ns['render_stock_chart']('1',pd.Series({'종목명':'test','섹터':'반도체','손절가':95,'목표가':110,'목표2가':115}),charts,delay_map=delay)
    assert st.fig is not None
    traces={t.name:t for t in st.fig.data}
    assert '일봉 캔들' in traces and '거래량' in traces and '검증 시차점수' in traces
    assert traces['검증 시차점수'].yaxis=='y3' and np.isnan(traces['검증 시차점수'].y[0])
    assert traces['검증 시차점수'].y[1]==80 and len(st.fig.layout.shapes)==3


def test_pending_us_close_blocks_next_day():
    f=fixture(); u,kr,b,m,ks,e=f; i=e[-2][1]
    now=ks.close.iloc[i]+pd.Timedelta(hours=1)
    out=build_delayed_linkage(u,kr,b,m,now)
    assert out['시차경과일']==2 and not out['시차점수반영']
    assert out['시차신호상태']=='다음 미국 종가 대기 (신호 유지)'


def test_conditional_backtest_comparison():
    from delay_engine import compare_technical_trades
    trades=[{'종목코드':'1','진입일':d} for d in ['2025-01-02','2025-01-03','2025-01-06']]
    history=[{'시차관찰기준일':'2025-01-02','시차검증통과':True,'시차신호상태':'유효 시차 도달','시차점수반영':True},
             {'시차관찰기준일':'2025-01-03','시차검증통과':True,'시차신호상태':'신호 없음','시차점수반영':False}]
    base,active=compare_technical_trades(trades,[('반도체','1','KS','test')],{'반도체':{'시차이력':history}})
    assert base==trades[:2] and active==trades[:1]


def test_real_linkage_builder_with_synthetic_prices():
    u,kr,b,m,ks,e=fixture(); i=e[-2][1]; now=ks.open.iloc[i]-pd.Timedelta(minutes=30)
    prices=100*(1+kr.iloc[:i]/100).cumprod(); market_prices=100*(1-kr.iloc[:i]/100).cumprod()
    charts={}; rows=[]
    for code,sector,series in [('1','반도체',prices),('2','반도체',prices),('3','로봇',market_prices),('4','로봇',market_prices)]:
        charts[code]=[{'date':str(d.date()),'close':float(v),'volume':1000} for d,v in series.items()]
        rows.append({'섹터':sector,'종목코드':code})
    hist={sym:u['US'].loc[u.index<now] for sym,_ in US_SECTOR_CONFIG['반도체']['leaders']}
    hist['SPY']=u['SPY'].loc[u.index<now]
    links=build_us_links(rows,charts,hist,asof=now)
    link=next(x for x in links if x['섹터']=='반도체')
    assert link['시차유효일']==3 and link['시차점수반영']
    assert link['시차이력'] and len(link['시차일별검증'])==5
    leaders=build_us_sector_leaders(hist,links)
    lead=next(x for x in leaders if x['섹터']=='반도체')
    assert lead['시차선행점수']==link['시차선행점수']
