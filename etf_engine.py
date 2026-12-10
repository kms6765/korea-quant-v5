"""Optional point-in-time ETF holdings, separate observational signal.
No current holdings backfill and no inferred domicile from ticker syntax.
"""
from pathlib import Path
import numpy as np
import pandas as pd
import exchange_calendars as xc

COLUMNS = ['etf','snapshot_date','published_at','ticker','country','weight_pct','source']

def load_holdings(path=None):
    path=Path(path or Path(__file__).with_name('etf_holdings_history.csv'))
    if not path.exists(): return pd.DataFrame(columns=COLUMNS), 'ETF 구성 이력 미제공'
    try:
        f=pd.read_csv(path, dtype={'ticker':str,'etf':str,'country':str,'source':str})
        if not set(COLUMNS)<=set(f): raise ValueError('필수 컬럼 누락')
        if f.empty: return f, 'ETF 구성 이력 미제공'
        f=f[COLUMNS].copy()
        f['snapshot_date']=pd.to_datetime(f.snapshot_date,errors='raise',utc=True)
        # An explicit timezone is required; dates alone cannot prove availability.
        if not f.published_at.astype(str).str.contains(r'(?:Z|[+-]\d\d:\d\d)$',regex=True).all(): raise ValueError('published_at timezone 필수')
        f['published_at']=pd.to_datetime(f.published_at,errors='raise',utc=True)
        f['weight_pct']=pd.to_numeric(f.weight_pct,errors='raise')
        for c in ['etf','ticker','country','source']:
            if f[c].isna().any() or f[c].str.strip().eq('').any(): raise ValueError('빈 필드')
        f['etf']=f.etf.str.strip().str.upper(); f['ticker']=f.ticker.str.strip().str.upper(); f['country']=f.country.str.strip().str.upper()
        if not np.isfinite(f.weight_pct).all() or (f.weight_pct<=0).any() or (f.published_at<f.snapshot_date).any(): raise ValueError('비중/공개일 오류')
        keys=['etf','snapshot_date','published_at']
        if f.duplicated(keys+['ticker']).any() or (f.groupby(keys).weight_pct.sum()>100.5).any(): raise ValueError('중복/비중 합계 오류')
        return f,'구성 이력 로드 완료'
    except Exception as e: return pd.DataFrame(columns=COLUMNS),f'ETF 구성 이력 오류: {e}'

def holdings_symbols(f):
    if f.empty: return set()
    return set(f.loc[(f.country=='US') & f.ticker.str.fullmatch(r'[A-Z][A-Z0-9-]{0,9}'),'ticker'])

def weighted_history(etf, f, histories):
    """Use latest snapshot publicly known before the previous close; expire after 120 days.
    Require >=3 US companies, >=60% of total fund in verified US names, and
    >=80% of the US weight with prices. No fill-forward of missing returns.
    """
    spy=histories.get('SPY',pd.Series(dtype=float))
    idx=pd.DatetimeIndex(spy.index).sort_values(); result=[]
    if f.empty or len(idx)<2: return pd.DataFrame()
    f=f[f.etf==etf]; groups=list(f.groupby(['snapshot_date','published_at'],sort=True))
    if not groups: return pd.DataFrame()
    panel=pd.DataFrame({sym:histories[sym] for sym in holdings_symbols(f) if sym in histories}).reindex(idx)
    calendar=xc.get_calendar('XNYS')
    expected=pd.DatetimeIndex(calendar.schedule.loc[idx[0].date():idx[-1].date(),'close'])
    # Require adjacent scheduled closes rather than adjacent available rows.
    for prev,stamp in zip(expected[:-1],expected[1:]):
        if prev not in idx or stamp not in idx: continue
        valid=[(k,g) for k,g in groups if k[1]<=prev and k[0]<=prev and (stamp-k[0]).days<=120]
        if not valid: continue
        key,g=max(valid,key=lambda x:x[0]); g=g[g.country.eq('US') & g.ticker.isin(holdings_symbols(g))]
        total=g.weight_pct.sum()
        if total<60 or len(g)<3: continue
        w=g.set_index('ticker').weight_pct; r=panel.loc[stamp].reindex(w.index); mask=r.notna(); covered=w[mask].sum()
        if mask.sum()<3 or covered/total<.8: continue
        result.append({'date':stamp,'US':float((r[mask]*w[mask]).sum()/covered),'US상승비율':float(w[mask & (r>0)].sum()/covered*100),'ETF미국비중_%':float(total),'ETF가격비중커버리지_%':float(covered/total*100),'ETF구성기준일':str(key[0].date())})
    return pd.DataFrame(result).set_index('date') if result else pd.DataFrame()

def etf_observation(etf, f, histories, status):
    h=weighted_history(etf,f,histories)
    etf_prices=histories.get(etf,pd.Series(dtype=float))
    def comp(s,n):
        return round(float(((1+s.tail(n)/100).prod()-1)*100),3) if len(s)>=n and s.tail(n).notna().all() else None
    out={'ETF구성상태':status,'ETF가중분석사유':('ETF 구성 이력 파일이 비어 있거나 제공되지 않아 과거 편입종목·비중을 확인할 수 없음' if f.empty else 'ETF 구성 이력은 있으나 최소 미국 구성종목 3개·미국 비중 60%·가격 커버리지 80% 조건을 충족하는 시점이 없음'),'ETF가중표본수':len(h),'ETF가중최근일':None,'ETF가중1일_%':None,'ETF가중5일_%':None,'ETF미국비중_%':None,'ETF가격비중커버리지_%':None,'ETF구성기준일':None,'ETF가격20일_%':comp(etf_prices,20)}
    if not h.empty:
        last=h.iloc[-1]; out.update({'ETF구성상태':'가중 바스켓 관찰용','ETF가중분석사유':'공개시점 기준 ETF 미국 구성종목·비중·가격 커버리지 조건 충족','ETF가중최근일':str(h.index[-1]),'ETF가중1일_%':round(float(last.US),3),'ETF가중5일_%':comp(h.US.reindex(etf_prices.index),5),**{k:last[k] for k in ('ETF미국비중_%','ETF가격비중커버리지_%','ETF구성기준일')}})
        spy=histories.get('SPY',pd.Series(dtype=float))
        if len(spy) and h.index[-1]!=spy.index[-1]: out.update({'ETF구성상태':'최신 가중 데이터 부족','ETF가중1일_%':None,'ETF가중5일_%':None})
    elif not f.empty:
        out['ETF구성상태']='유효 구성/가격 비중 부족 또는 이력 만료'
        out['ETF가중분석사유']='구성 이력은 있으나 공개시점·120일 유효기간·미국 비중·가격 커버리지 조건 중 하나 이상 미충족'
    return out
