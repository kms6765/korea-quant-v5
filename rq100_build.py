"""python rq100_build.py RESTORE.zip --asof 2026-12-22T18:00:00+09:00"""
from pathlib import Path
from zipfile import ZipFile
import argparse,json
import pandas as pd
from backtest_research import build_inputs,simulate,MODES
from rotation_research import rotation
from rq100 import annotate

def build(archive,asof,root):
    with ZipFile(archive) as z:
        def read(key):
            return pd.read_csv(z.open(key+'_v1000.csv'),dtype={'종목코드':str})
        f=read('pattern_ohlcv')
        days,bars,plans,_,_=build_inputs(f,read('regime_calendar'),read('etf_pairs'),asof)
    sectors=f.groupby('종목코드')['섹터'].last().to_dict()
    s=annotate(pd.DataFrame([x for x in plans if x['전략']=='눌림목형']),bars,sectors)
    candidates=s[s['전략위험상태']=='위험 산술 충족']
    cut=days.index('2026-01-02')
    results=[]
    for label,start,end in [('학습',0,cut-1),('검증',cut,len(days)-1)]:
        for n in [0,5,7,10]:
            sel=candidates[candidates['초기 눌림']=='해당'] if n else candidates
            a,_,_,_=simulate(days,bars,sel.to_dict('records'),'눌림목형',MODES[0],label,start,end,hold_days=n or 5,with_benchmark=False)
            results.append(dict(조건=f'초기 {n}일' if n else '기존 5일',**{k:a[k] for k in ['구간','시작일','종료일','청산수','승률_%','평균순수익률_%','포트폴리오수익률_%','MDD_%','평균종가보유비중_%']}))
    from rotation_watch import watch
    meta={k:(g['종목명'].iloc[-1],sectors[k]) for k,g in f.groupby('종목코드')}
    last=annotate(watch(bars,meta,days[-1]),bars,sectors)
    s=pd.concat([s.drop(columns=['미국동시강세','시장국면']),last],ignore_index=True)
    idx=pd.read_csv(root.parent/'indices.csv').pivot(index='Date',columns='market',values='Close')
    rot=rotation(bars,sectors,idx)
    from rq228 import stock_history
    stock_history(bars,meta,rot).to_csv(root/'rq228.csv.gz',index=False)
    snapshot=root/'live'/'2026-12-22.json'
    if snapshot.exists():
        saved=pd.DataFrame(json.loads(snapshot.read_text(encoding='utf-8'))['rotation'])
        saved=saved[saved.date>idx.index.max()].set_index(['date','sector'])
        rot=rot.set_index(['date','sector'])
        for key in ['phase','rs20','momentum']:
            rot[key]=saved[key].reindex(rot.index).combine_first(rot[key])
        rot=rot.reset_index()
    for name,df in [('hold',pd.DataFrame(results)),('signals',s),('rotation',rot)]:
        df.to_csv(root/f'rq100_{name}.csv',index=False,encoding='utf-8-sig')
    print(pd.DataFrame(results).round(3).to_string(index=False),len(s))
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('archive')
    parser.add_argument('--asof',required=True)
    args=parser.parse_args()
    build(args.archive,args.asof,Path(__file__).resolve().parent/'rotation_data')
