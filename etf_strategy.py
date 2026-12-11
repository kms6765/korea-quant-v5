"""ETF research only: current observation, matched historical comparison, no rank input."""
import math, re, io, os, threading, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
import exchange_calendars as xc
from freshness import utc, expected_us_close, fmt, latest_valid
from score_policy import components
from universe import US_SECTOR_CONFIG

HORIZONS=(1,3,5,10,20)
# Scope is a research classification, not proof of predictive quality.
SCOPE={'SOXX':'미국 상장 반도체','BOTZ':'글로벌 로봇·AI','CIBR':'사이버보안','CARZ':'글로벌 미래차·기술(2022 지수 변경)','XBI':'바이오텍(대형 제약과 차이)','NLR':'글로벌 원전·우라늄','GRID':'글로벌 스마트그리드','ITA':'항공우주·방산','ARKX':'우주·항공우주 혼합','XLI':'산업재 광역 대용','XLF':'금융 광역','IYZ':'통신','XTL':'통신 광역','XLY':'경기소비재 광역 대용','LIT':'글로벌 리튬·배터리','AIQ':'글로벌 AI·기술 광역','TAN':'글로벌 태양광','XLE':'에너지 광역','XLB':'소재 광역'}
ISHARES={'SOXX':(239705,'ishares-semiconductor-etf'),'ITA':(239502,'ishares-us-aerospace-defense-etf'),'IYZ':(239523,'ishares-us-telecommunications-etf')}
FIRST_TRUST={'CARZ':True,'CIBR':True,'GRID':True}
GLOBAL_X={'BOTZ','LIT','AIQ'}
SPDR={'XBI','XTL','XLI','XLY','XLF','XLE','XLB'}
_ARCHIVE_LOCK=threading.Lock()
COLS=['etf','snapshot_date','observed_at','ticker','name','weight_pct','location','exchange','source','scope']

def _weight(v):
    try:
        n=float(str(v).replace('%','').replace(',','').strip()); return n if math.isfinite(n) and 0<n<=100 else None
    except (ValueError,TypeError): return None

def _row(etf, day, now, ticker, name, weight, location, exchange, source, scope):
    ticker=str(ticker).strip().upper(); w=_weight(weight)
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9./\-]{0,19}',ticker) or ticker in {'NAN','NONE','CASH','USD','-'} or w is None: return None
    return dict(zip(COLS,[etf,day,utc(now).isoformat(),ticker,str(name),w,str(location),str(exchange),source,scope]))

def _validate(rows, now):
    if not rows: raise ValueError('유효 구성종목 없음')
    f=pd.DataFrame(rows,columns=COLS)
    if f.ticker.duplicated().any() or f.weight_pct.sum()>100.5: raise ValueError('중복 또는 비중합 오류')
    for d in f.snapshot_date.dropna().unique():
        if pd.Timestamp(d).date()>utc(now).date(): raise ValueError('미래 구성 기준일')
    return f.to_dict('records')

def parse_ishares(etf, text, now, source):
    lines=text.lstrip('\ufeff').splitlines(); start=next((i for i,line in enumerate(lines) if re.match(r'^\s*"?Ticker"?\s*,',line,re.I) and 'Weight (%)' in line),None)
    if start is None: raise ValueError('iShares CSV 헤더 미확인 · HTML/리디렉션 또는 형식 변경')
    # Provider header carries holdings as-of, not publication time.
    day=None
    for line in lines[:start]:
        if 'as of' in line.lower():
            raw=line.split(',',1)[-1].strip(' "'); day=pd.to_datetime(raw,errors='coerce'); day=None if pd.isna(day) else str(day.date()); break
    f=pd.read_csv(io.StringIO('\n'.join(lines[start:])),on_bad_lines='skip'); rows=[]
    for _,r in f.iterrows():
        if str(r.get('Asset Class','')).lower()!='equity': continue
        x=_row(etf,day,now,r.get('Ticker'),r.get('Name'),r.get('Weight (%)'),r.get('Location',''),r.get('Exchange',''),source,'공식 주식 구성(현금 등 제외)')
        if x: rows.append(x)
    return _validate(rows,now)

def parse_first_trust(etf, text, now, source):
    # The page may change format; refuse unknown schema rather than infer weight.
    tables=pd.read_html(io.StringIO(text)); rows=[]
    day=None
    m=re.search(r'(?i)(?:as of|holdings as of)\s*(?:</?[^>]+>\s*)*([A-Za-z]+\s+\d{1,2},\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})',text)
    if m:
        d=pd.to_datetime(m.group(1),errors='coerce'); day=None if pd.isna(d) else str(d.date())
    for f in tables:
        if isinstance(f.columns,pd.MultiIndex): f.columns=[' '.join(map(str,c)) for c in f.columns]
        cols={re.sub(r'\s+',' ',str(c).lower()).strip():c for c in f.columns}
        ticker=next((c for k,c in cols.items() if k in ('ticker','symbol','identifier','ticker symbol','security identifier')),None)
        weight=next((c for k,c in cols.items() if '% of net assets' in k or '% of fund' in k or 'weight' in k or '% of portfolio' in k or 'net assets (%)' in k or 'portfolio weight' in k or '% of total' in k),None)
        name=next((c for k,c in cols.items() if 'name' in k or 'holding' in k or 'security' in k),None)
        if ticker is None or weight is None: continue
        for _,r in f.iterrows():
            x=_row(etf,day,now,r[ticker],r[name] if name is not None else '',r[weight],'','',source,'공식 표(거래소 미확인)')
            if x: rows.append(x)
        if rows: break
    return _validate(rows,now)

def parse_global_x(etf, text, now, source):
    # Issuer fund HTML may expose only top holdings. No unverified date or exchange inference.
    rows=parse_first_trust(etf,text,now,source)
    for row in rows:
        row['snapshot_date']=None
        row['scope']='공식 페이지 공개 구성 일부 · 기준일/거래소 미확인'
    return rows

def parse_spdr(etf, content, now, source):
    from openpyxl import load_workbook
    ws=load_workbook(io.BytesIO(content),read_only=True,data_only=True).active
    cell_rows=list(ws.iter_rows()); raw=pd.DataFrame([[c.value for c in rr] for rr in cell_rows])
    day=None; header=None
    for i,r in raw.iterrows():
        keys=[str(v).strip().lower() for v in r]
        if 'ticker' in keys and any('weight' in v for v in keys): header=i; break
        for v in r:
            if isinstance(v,str) and 'as of' in v.lower():
                d=pd.to_datetime(re.split('as of',v,flags=re.I)[-1].strip(' :'),errors='coerce'); day=None if pd.isna(d) else str(d.date())
    if header is None: raise ValueError('보유 종목 헤더 미확인')
    f=raw.iloc[header+1:].copy(); f.columns=[str(v).strip().lower() for v in raw.iloc[header]]
    weight=next(c for c in f.columns if 'weight' in c); name=next((c for c in f.columns if 'name' in c),None)
    rows=[]
    for _,r in f.iterrows():
        w=r[weight]; fmt_cell=cell_rows[int(r.name)][list(f.columns).index(weight)].number_format
        if isinstance(w,(int,float)) and '%' in str(fmt_cell): w=w*100
        x=_row(etf,day,now,r['ticker'],r[name] if name else '',w,'','',source,'공식 일별 구성 · 거래소 미확인')
        if x: rows.append(x)
    return _validate(rows,now)

def parse_yahoo_holdings(etf, payload, now, source):
    h=payload['quoteSummary']['result'][0]['topHoldings']['holdings']; rows=[]
    for r in h:
        w=r.get('holdingPercent'); w=w.get('raw') if isinstance(w,dict) else w
        if not isinstance(w,(int,float)) or not 0<w<=1: continue
        x=_row(etf,None,now,r.get('symbol'),r.get('holdingName'),w*100,'','',source,'상위 일부 · 기준일/거래소 미확인')
        if x: rows.append(x)
    return _validate(rows,now)

def fetch_holdings(etf, getter=None):
    if getter is None:
        from data_fetcher import http_get
        getter=http_get
    now=pd.Timestamp.now(tz='UTC'); attempts=[]
    paths=[]
    if etf in ISHARES:
        ident,slug=ISHARES[etf]; paths.append((f'https://www.ishares.com/us/products/{ident}/{slug}/1467271812596.ajax?fileType=csv&fileName={etf}_holdings&dataType=fund',parse_ishares))
    if FIRST_TRUST.get(etf): paths.append((f'https://www.ftportfolios.com/Retail/Etf/EtfHoldings.aspx?Ticker={etf}',parse_first_trust))
    if etf in GLOBAL_X: paths.append((f'https://www.globalxetfs.com/funds/{etf.lower()}',parse_global_x))
    if etf in SPDR: paths.append((f'https://www.ssga.com/library-content/products/fund-data/etfs/us/holdings-daily-us-en-{etf.lower()}.xlsx',parse_spdr))
    paths.append((f'https://query1.finance.yahoo.com/v10/finance/quoteSummary/{etf}?modules=topHoldings',parse_yahoo_holdings))
    for url,parser in paths:
        try:
            response=getter(url,timeout=(3,6),headers={'User-Agent':'Mozilla/5.0','Accept':'*/*'}); response.raise_for_status()
            observed=pd.Timestamp.now(tz='UTC'); rows=parser(etf,response.json() if parser is parse_yahoo_holdings else (response.content if parser is parse_spdr else response.text),observed,url)
            return rows,{'ETF':etf,'구성수집상태':'수집 성공','상세':' | '.join(attempts) or '정상','구성종목수':len(rows),'공시비중합_%':round(sum(r['weight_pct'] for r in rows),3),'구성기준일':rows[0]['snapshot_date'],'관측시각':observed.isoformat(),'범위':rows[0]['scope']}
        except Exception as e: attempts.append(f'{url.split("/")[2]}: {type(e).__name__} {str(e)[:90]}')
    return [],{'ETF':etf,'구성수집상태':'미수집','상세':' | '.join(attempts),'구성종목수':0,'관측시각':now.isoformat()}

def collect_holdings(etfs, fetcher=fetch_holdings):
    with ThreadPoolExecutor(max_workers=4) as ex: results=list(ex.map(fetcher,sorted(set(etfs))))
    return [r for rows,_ in results for r in rows],[d for _,d in results]

def archive_observations(rows,path=None):
    """Observation time is never backdated. Separate from curated historical weights."""
    p=Path(path or os.environ.get('ETF_OBSERVATION_PATH') or Path(__file__).with_name('etf_observations.csv'))
    with _ARCHIVE_LOCK:
        return _archive_locked(rows,p)

def _archive_locked(rows,p):
    try:
        old=pd.read_csv(p,dtype=str) if p.exists() else pd.DataFrame(columns=COLS)
        if not set(COLS)<=set(old): raise ValueError('기존 관측 파일 스키마 불일치')
        new=pd.DataFrame(rows,columns=COLS)
        if new.empty: return old.to_dict('records'),'신규 구성 없음 · 기존 관측 유지'
        combined=pd.concat([old[COLS],new],ignore_index=True); combined['weight_pct']=pd.to_numeric(combined.weight_pct,errors='raise')
        # Deduplicate entire snapshots, not individual rows (otherwise a changed weight destroys snapshot completeness).
        kept=[]; seen=set(); identity=[c for c in COLS if c!='observed_at']
        for _,group in combined.groupby(['etf','observed_at'],sort=True,dropna=False):
            key=tuple(sorted(tuple(str(v) if pd.notna(v) else '' for v in row) for row in group[identity].itertuples(index=False,name=None)))
            if key not in seen: kept.append(group); seen.add(key)
        combined=pd.concat(kept,ignore_index=True) if kept else pd.DataFrame(columns=COLS)
        # Save atomically. Cloud filesystem is not durable; export is authoritative.
        with tempfile.NamedTemporaryFile(dir=p.parent,prefix=p.name+'.',suffix='.tmp',delete=False) as f: tmp=Path(f.name)
        try: combined.to_csv(tmp,index=False,encoding='utf-8-sig'); tmp.replace(p)
        finally: tmp.unlink(missing_ok=True)
        return combined.to_dict('records'),'로컬 기록 저장 · ZIP 백업 필요'
    except Exception as e: return rows,'관측 저장 실패: '+type(e).__name__+' '+str(e)[:100]+' · 현재 관측 ZIP 제공'

def _series(h):
    if h is None or len(h)==0: return pd.Series(dtype=float,index=pd.DatetimeIndex([],tz='UTC'))
    s=pd.Series(pd.to_numeric(h,errors='coerce').to_numpy(),index=pd.to_datetime(h.index,utc=True)).sort_index()
    return s[~s.index.duplicated(keep='last')].replace([np.inf,-np.inf],np.nan)

def _comp(s,h):
    x=s.tail(h); return float(((1+x/100).prod()-1)*100) if len(x)==h and x.notna().all() else None

def daily_volume_observation(result,asof):
    try:
        end=expected_us_close(asof); cal=xc.get_calendar('XNYS'); idx=pd.DatetimeIndex(cal.schedule.loc[(end-pd.Timedelta(days=45)).date():end.date(),'close']); days=idx.tz_convert('America/New_York').tz_localize(None).normalize()
        stamps=pd.to_datetime(result['timestamp'],unit='s',utc=True).tz_convert('America/New_York').tz_localize(None).normalize(); q=result['indicators']['quote'][0]
        v=pd.Series(q['volume'],index=stamps,dtype=float); v=v[~v.index.duplicated(keep='last')].reindex(days); c=pd.Series(q['close'],index=stamps,dtype=float); c=c[~c.index.duplicated(keep='last')].reindex(days)
        if not (pd.notna(v.iloc[-1]) and v.iloc[-1]>0 and pd.notna(c.iloc[-1]) and c.iloc[-1]>0): raise ValueError('최신 일봉 가격/거래량 없음')
        prior=v.iloc[-21:-1]; ratio=float(v.iloc[-1]/prior.mean()) if len(prior)==20 and prior.notna().all() and (prior>0).all() else None
        return {'ETF거래량':float(v.iloc[-1]),'ETF거래량20일배수':round(ratio,3) if ratio is not None else None,'ETF거래량기준시각':fmt(end),'ETF거래량사유':'일봉 거래량 · 자금 순유입 아님' if ratio is not None else '직전 20일 거래량 부족'}
    except Exception: return {'ETF거래량':None,'ETF거래량20일배수':None,'ETF거래량기준시각':None,'ETF거래량사유':'최신 일봉 거래량 미확인'}

def _us_listed(r):
    return bool(re.search(r'NASDAQ|NEW YORK STOCK EXCHANGE|NYSE|CBOE',str(r.get('exchange','')),re.I)) and bool(re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,9}',str(r.get('ticker',''))))

def extra_holdings_symbols(rows, existing, cap=18):
    # Only explicit US exchange; avoid ticker collisions for global holdings.
    ordered=sorted((r for r in rows if _us_listed(r)),key=lambda r:(-r['weight_pct'],r['ticker']))
    return list(dict.fromkeys(r['ticker'].replace('.','-') for r in ordered if r['ticker'].replace('.','-') not in existing))[:cap]

def breadth_observation(rows, histories, asof):
    end=expected_us_close(asof); valid=[r for r in rows if _us_listed(r) and r.get('snapshot_date') and pd.Timestamp(r['snapshot_date']).date()<=utc(asof).date() and (utc(asof).date()-pd.Timestamp(r['snapshot_date']).date()).days<=7]
    total=sum(r['weight_pct'] for r in valid); out={'ETF확인미국상장비중_%':round(total,3),'ETF구성가격커버리지_%':None,'ETF구성상승1일_%':None,'ETF구성상승3일_%':None,'ETF구성상승5일_%':None,'ETF구성확산배점3':None,'ETF구성확산사유':'최근 7일 이내 기준일·미국 거래소 확인 구성 부족 (전체 ETF 비중 60% 이상 필요)'}
    if total<60 or len(valid)<3 or end is None: return out
    idx=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc[(end-pd.Timedelta(days=15)).date():end.date(),'close']); weights=[]; results=[]
    for h in (1,3,5):
        good=[]
        for r in valid:
            v=_comp(_series(histories.get(r['ticker'].replace('.','-'))).reindex(idx),h)
            if v is not None: good.append((r['weight_pct'],v))
        covered=sum(w for w,_ in good); weights.append(covered/total*100)
        results.append(sum(w for w,v in good if v>0)/covered*100 if len(good)>=3 and covered/total>=.8 else None)
    out['ETF구성가격커버리지_%']=round(min(weights),3)
    for h,v in zip((1,3,5),results): out[f'ETF구성상승{h}일_%']=round(v,3) if v is not None else None
    if all(v is not None for v in results): out.update({'ETF구성확산배점3':round(sum(results)/100,3),'ETF구성확산사유':'현재 관측 미국 상장 구성 비중가중 · 과거 분석 미사용'})
    else: out['ETF구성확산사유']='가격 비중 커버리지 80% 또는 3종목 부족'
    return out

def compare_historical(etf, sector, histories, kr, benchmark, asof):
    """Identical next KRX open, same dates, fixed signal, chronological held-out 30%.
    Close-to-close outcome includes overnight gap, not an executable P&L.
    """
    from linkage_engine import _build_us_sector_basket_series
    end=expected_us_close(asof); columns=['KR일','US종가','ETF수익률_%','바스켓수익률_%','SPY수익률_%','KR초과_%p']
    empty=pd.DataFrame(columns=columns)
    if end is None or len(kr)==0 or len(benchmark)==0: return empty,[]
    basket,_=_build_us_sector_basket_series(sector,histories); e=_series(histories.get(etf)); spy=_series(histories.get('SPY'))
    if basket.empty or e.empty or spy.empty: return empty,[]
    kc=xc.get_calendar('XKRX'); uc=xc.get_calendar('XNYS'); k=kc.schedule.loc[pd.Timestamp(kr.index.min()).date():pd.Timestamp(kr.index.max()).date()]
    if k.empty: return empty,[]
    u=pd.DatetimeIndex(uc.schedule.loc[(pd.Timestamp(k.index[0])-pd.Timedelta(days=10)).date():end.date(),'close']); records=[]; used=set()
    for d,r in k.iterrows():
        if r['close']>utc(asof): continue
        j=u.searchsorted(r['open'],side='left')-1
        if j<0: continue
        stamp=u[j]
        if etf=='CARZ' and stamp < pd.Timestamp('2022-01-26',tz='UTC'): continue
        day=pd.Timestamp(d).tz_localize(None).normalize()
        if stamp in used: continue
        used.add(stamp) # don't reuse a signal on a later holiday/missing day
        vals=[e.get(stamp),basket.US.get(stamp),spy.get(stamp),kr.get(day),benchmark.get(day)]
        if not all(v is not None and np.isfinite(v) for v in vals): continue
        a,b,s,y,m=map(float,vals); records.append([str(day.date()),stamp.isoformat(),a,b,s,y-m])
    f=pd.DataFrame(records,columns=columns); cut=int(len(f)*.7); f['구간']=['학습' if i<cut else '검증' for i in range(len(f))]; stats=[]
    for part in ('학습','검증'):
        sub=f[f['구간']==part]
        for typ,col in [('ETF','ETF수익률_%'),('대표기업','바스켓수익률_%')]:
            sig=(sub[col]>0)&(sub[col]>sub['SPY수익률_%']); a=sub.loc[sig,'KR초과_%p']; b=sub.loc[~sig,'KR초과_%p']; enough=len(a)>=20 and len(b)>=20
            stats.append({'섹터':sector,'ETF':etf,'구간':part,'방식':typ,'공통표본수':len(sub),'신호수':len(a),'비신호수':len(b),'신호초과수익평균_%p':float(a.mean()) if len(a) else None,'비신호초과수익평균_%p':float(b.mean()) if len(b) else None,'강세율개선_pp':float((a.gt(0).mean()-b.gt(0).mean())*100) if enough else None,'평균개선_pp':float(a.mean()-b.mean()) if enough else None,'상태':'표본 기준 충족 · 탐색적 비교' if enough else '신호/비신호 각각 20표본 부족'})
    return f,stats

def build_etf_research(links,histories,live_histories,quotes,holdings,kr_rows,charts,asof,extra_histories=None):
    from linkage_engine import _build_us_sector_basket_series,_build_kr_universe_benchmark,_build_sector_kr_return_series
    end=expected_us_close(asof); quote_map={q.get('티커'):q for q in quotes}; out=[]; all_stats=[]; pairs=[]; bench,_,_= _build_kr_universe_benchmark(charts)
    prices=dict(live_histories)
    for symbol,h in (extra_histories or {}).items():
        prices[symbol]=_series(prices.get(symbol)).combine_first(_series(h)).sort_index()
    idx=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc[(end-pd.Timedelta(days=45)).date():end.date(),'close']) if end is not None else pd.DatetimeIndex([],tz='UTC')
    for link in links:
        sec=link['섹터']; etf=US_SECTOR_CONFIG.get(sec,{}).get('etf',('',))[0]; e=_series(live_histories.get(etf)).reindex(idx); spy=_series(live_histories.get('SPY')).reindex(idx)
        strict=end is not None and latest_valid(histories.get(etf),asof)==end and latest_valid(histories.get('SPY'),asof)==end
        row={'섹터':sec,'ETF':etf,'ETF매핑범위':SCOPE.get(etf,'미매핑'),'ETF연구배점반영':False,'ETF기준시각':fmt(end),'ETF현재품질':'일봉/분봉 기반' if strict else '마감시세 보완 또는 미확인','ETF추세배점5':None,'대표기업추세배점5':link.get('미국추세배점5'),'ETF비교기초배점8':None,'ETF연구상태':'최신 ETF/SPY 연속 수익률 부족'}
        rel={}
        for h in HORIZONS:
            a,b=_comp(e,h),_comp(spy,h); rel[h]=a-b if a is not None and b is not None else None
            row[f'ETF{h}일_%']=round(a,4) if a is not None else None; row[f'ETF{h}일상대_%p']=round(rel[h],4) if rel[h] is not None else None
            row[f'대표기업{h}일상대_%p']=link.get(f'미국흐름{h}일상대_%p')
        trend,_=components(rel,[0,0,0]); row['ETF추세배점5']=trend
        if trend is not None:
            row['ETF연구상태']='추세 관찰 가능 · 실제 배점 미반영'
            row['ETF현재품질']='일봉/분봉 기반' if strict else '마감시세 보완 · 일봉 확인 대기'
        else: row['ETF현재품질']='미산정'
        members=[r for r in holdings if r['etf']==etf]
        row['ETF한국상장표기비중_%']=round(sum(r['weight_pct'] for r in members if re.search(r'\.(KS|KQ)$',r['ticker'])),3) if any(re.search(r'\.(KS|KQ)$',r['ticker']) for r in members) else None
        row.update(breadth_observation(members,prices,asof)); broad=row['ETF구성확산배점3']
        row['ETF구성확산품질']='미산정' if broad is None else ('마감시세 보완 포함 가능 · 현재 관찰만' if any(latest_valid(histories.get(r['ticker'].replace('.','-')),asof)!=end and latest_valid(live_histories.get(r['ticker'].replace('.','-')),asof)==end for r in members if _us_listed(r)) else '일봉/분봉 기반 · 현재 관찰만')
        if trend is not None and broad is not None: row['ETF비교기초배점8']=round(trend+broad,3)
        row.update({'ETF거래량':None,'ETF거래량20일배수':None,'ETF거래량기준시각':None,'ETF거래량사유':'최신 일봉 거래량 미확인'})
        row.update({k:v for k,v in quote_map.get(etf,{}).items() if k.startswith('ETF거래량')})
        kr,_,_= _build_sector_kr_return_series([r for r in kr_rows if r.get('섹터')==sec],charts,include_breadth=True)
        f,stats=compare_historical(etf,sec,histories,kr,bench,asof); all_stats.extend(stats)
        if not f.empty: pairs.extend(f.assign(섹터=sec,ETF=etf).to_dict('records'))
        row['ETF검증사유']='ETF·대표기업·SPY·국내 시장 공통표본 없음' if not stats else '공통 거래일 고정 신호 비교 · 현재 유니버스 생존편향 가능'
        row['ETF공통검증표본수']=sum(x['공통표본수'] for x in stats if x['구간']=='검증' and x['방식']=='ETF')
        for x in stats:
            if x['구간']=='검증': row[f"{x['방식']}검증평균개선_pp"]=x['평균개선_pp']; row[f"{x['방식']}검증상태"]=x['상태']
        out.append(row)
    return out,all_stats,pairs


def append_etf_quality(quality,research,collection,archive_status):
    """Merge research-only diagnostics without changing existing score/rank checks."""
    count=max(len(US_SECTOR_CONFIG),len(research)); acquired=sum(r.get('구성수집상태')=='수집 성공' for r in collection); trend=sum(r.get('ETF추세배점5') is not None for r in research); breadth=sum(r.get('ETF구성확산배점3') is not None for r in research)
    valid=sum(r.get('ETF검증평균개선_pp') is not None and r.get('대표기업검증평균개선_pp') is not None for r in research)
    checks=[]
    for name,n,den,detail in [('ETF 구성 수집',acquired,len(US_SECTOR_CONFIG),'일부 응답은 상위 구성만 제공 또는 기준일/거래소 미확인'),('최신 ETF/SPY 추세',trend,count,'연속 거래일 및 최신 종가 필요'),('구성종목 비중가중 확산',breadth,count,'미국 상장 확인 비중 60%·가격 80%·3종목·7일 이내 기준일'),('공통표본 검증 비교',valid,count,'두 방식 모두 검증 구간 신호·비신호 20개 이상'),('관측 기록 저장',int(not archive_status.startswith('관측 저장 실패')),1,archive_status)]:
        passed=den>0 and n==den
        checks.append({'영역':'ETF 전략 연구','검사항목':name,'현재값':f'{n}/{den}','기준':'연구 데이터 확보','판정':'PASS' if passed else 'WARN','상세':detail,'미산정 사유':'해당 없음' if passed else detail,'권장조치':'수집 상세 및 ETF 연구 CSV 확인'})
    quality.setdefault('검사결과',[]).extend(checks); quality.setdefault('문제목록',[]).extend(r.copy() for r in checks if r['판정']!='PASS')
    summary=quality.setdefault('요약',{}); n_pass=sum(r['판정']=='PASS' for r in checks); n_warn=len(checks)-n_pass
    summary['PASS']=summary.get('PASS',0)+n_pass; summary['WARN']=summary.get('WARN',0)+n_warn; summary.setdefault('FAIL',0)
    quality.setdefault('영역별요약',[]).append({'영역':'ETF 전략 연구','판정':'WARN' if n_warn else 'PASS','통과':n_pass,'주의':n_warn,'오류':0,'검사항목':len(checks)})
    quality['전체판정']='FAIL' if summary['FAIL'] else ('WARN' if summary['WARN'] else 'PASS')
    return quality
