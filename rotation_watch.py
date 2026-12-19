"""Completed-close watch signals; never orders or historical fills."""
import numpy as np
import pandas as pd
from backtest_research import _flags, valid_bars, EXPLICIT_COST
from pattern_strategy import structural_plan
from scoring_engine import krx_tick_size, _wilder_atr

def watch(bars, meta, day):
    rows=[]
    for code,raw in bars.items():
        a=raw.loc[:day].copy(); a=a.where(valid_bars(a))
        if len(a)<144 or not a.close.tail(144).notna().all():continue
        blank=pd.Series(np.nan,index=a.index); reg=pd.DataFrame({'시장국면':blank,'시장5일_%':blank})
        if not _flags(a,blank,blank,reg)['눌림목형'].iloc[-1]:continue
        q=a.loc[a.close.isna().cumsum()==a.close.isna().cumsum().iloc[-1]].dropna()
        atr=float(_wilder_atr(q.high,q.low,q.close,14).iloc[-1]); price=float(a.close.iloc[-1]); tick=krx_tick_size(price)/price*100
        plan=structural_plan({'ATR14':round(atr,2),'예상왕복비용_%':round(EXPLICIT_COST+tick,3),'호가경계주의':tick>=.20},'눌림목형',a.tail(61))
        name,sector=meta[code]; rows.append({'종목코드':code,'종목명':name,'섹터':sector,'신호일':day,'ATR':atr,**plan})
    return pd.DataFrame(rows)
