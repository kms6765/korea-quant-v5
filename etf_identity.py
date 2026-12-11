"""Bounded US listing identity check. Never infer exchange from ticker alone."""
import re, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from freshness import latest_valid, expected_us_close
from etf_strategy import _us_listed

def _tokens(name):
    return set(re.findall(r'[A-Z0-9]{3,}',str(name).upper()))-{'INC','CORP','CORPORATION','COMPANY','PLC','LTD','CLASS','COMMON','HOLDINGS','GROUP','LIMITED','THE','STOCK','ORDINARY'}

def verify_identity(row,meta):
    symbol=str(row.get('ticker','')).replace('.','-').upper(); actual=str(meta.get('symbol','')).upper()
    exchange=str(meta.get('fullExchangeName',''))+' '+str(meta.get('exchangeName',''))
    if actual!=symbol or str(meta.get('currency','')).upper()!='USD' or str(meta.get('instrumentType','')).upper()!='EQUITY': return None
    if not re.search(r'NASDAQ|NYSE|NEW YORK STOCK EXCHANGE|NMS|NGM|NCM|NYQ|ASE|PCX|BATS|CBOE',exchange,re.I): return None
    names=_tokens(row.get('name')); provider=_tokens(str(meta.get('longName',''))+' '+str(meta.get('shortName','')))
    if not names or not provider or not names.intersection(provider): return None
    # Display normalized venue for downstream explicit-US exchange guard.
    return 'NASDAQ (시세 메타 확인)' if re.search(r'NASDAQ|NMS|NGM|NCM',exchange,re.I) else 'NYSE/CBOE (시세 메타 확인)'

def choose_symbols(rows,cap=60):
    if cap<=0: return []
    groups={}
    for r in rows:
        s=str(r.get('ticker','')).replace('.','-').upper()
        if not re.fullmatch(r'[A-Z][A-Z0-9-]{0,9}',s): continue
        if not r.get('snapshot_date'): continue
        groups.setdefault(r['etf'],[]).append((float(r['weight_pct']),s))
    # Priority: round robin by per-fund weight, so one large fund cannot consume entire budget.
    groups={k:sorted(v,reverse=True) for k,v in groups.items()}; result=[]
    for i in range(max(map(len,groups.values()),default=0)):
        for k in sorted(groups):
            if i<len(groups[k]) and groups[k][i][1] not in result: result.append(groups[k][i][1])
            if len(result)>=cap: return result
    return result

def fetch_identity(symbol):
    from data_fetcher import http_get,_parse_us_history_from_result
    url=f'https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range=3mo&interval=1d'
    r=http_get(url,timeout=(3,6)); r.raise_for_status(); result=r.json()['chart']['result'][0]
    return result.get('meta',{}),_parse_us_history_from_result(result)

def enrich_holdings(rows,asof,fetcher=fetch_identity,cap=60):
    selected=choose_symbols(rows,cap); found={}; diagnostics=[]; histories={}
    def call(s):
        try: return s,*fetcher(s),None
        except Exception as e: return s,{},None,f'{type(e).__name__}: {str(e)[:120]}'
    with ThreadPoolExecutor(max_workers=4) as ex:
        for s,m,h,err in ex.map(call,selected): found[s]=(m,h,err)
    enriched=[]
    for orig in rows:
        r=dict(orig); s=str(r.get('ticker','')).replace('.','-').upper(); m,h,err=found.get(s,({},None,None))
        venue=verify_identity(r,m) if m else None
        if venue and not _us_listed(r): r['exchange']=venue
        if venue or _us_listed(r):
            if venue and h is not None and len(h): histories[s]=h
        diagnostics.append({'ETF':r.get('etf'),'티커':r.get('ticker'),'비중_%':r.get('weight_pct'),'미국거래소확인':bool(_us_listed(r)),'메타검증상태':'공식 거래소' if _us_listed(orig) else ('메타 확인' if venue else ('조회 실패: '+err if err else ('미국 상장/명칭 일치 미확인' if s in found else '조회 예산 또는 식별자 제한'))),'시세거래소':m.get('fullExchangeName'),'시세종류':m.get('instrumentType'),'시세통화':m.get('currency'),'최신가격일치':bool(h is not None and latest_valid(h,asof)==expected_us_close(asof))})
        enriched.append(r)
    return enriched,histories,diagnostics
