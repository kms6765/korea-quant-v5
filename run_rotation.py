import argparse
from pathlib import Path
from zipfile import ZipFile
import pandas as pd
from backtest_research import build_inputs
from rotation_research import rotation,compare
p=argparse.ArgumentParser(); p.add_argument('restore'); p.add_argument('external'); p.add_argument('--out',default='rotation_data'); a=p.parse_args(); out=Path(a.out); out.mkdir(exist_ok=True,parents=True)
with ZipFile(a.restore) as z:
    f=pd.read_csv(z.open('pattern_ohlcv_v1000.csv'),dtype={'종목코드':str}); reg=pd.read_csv(z.open('regime_calendar_v1000.csv')); us=pd.read_csv(z.open('etf_pairs_v1000.csv'))
with ZipFile(a.external) as z: idx=pd.read_csv(z.open('indices.csv')).pivot(index='Date',columns='market',values='Close')
days,bars,plans,candidates,diag=build_inputs(f,reg,us,'2026-12-15T06:00:00+09:00'); sectors=f.groupby('종목코드')['섹터'].last().to_dict(); rot=rotation(bars,sectors,idx); summary,trades,curves=compare(days,bars,candidates,rot)
for name,d in [('rotation',rot),('summary',summary),('trades',trades),('equity',curves),('signals',pd.DataFrame([x for x in plans if x['전략']=='눌림목형']))]: d.to_csv(out/(name+'.csv'),index=False,encoding='utf-8-sig')
print(summary[['variant','구간','청산수','승률_%','평균순수익률_%','포트폴리오수익률_%','MDD_%']].to_string(index=False)); print(diag)
