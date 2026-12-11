"""V9.3.0 prospective paper portfolios. No broker, no live rank changes.
A plan must be recorded before its entry session opens. Future OHLC is used only
for settlement, after the 30-minute completed-bar buffer. User-owned JSON ledger.
"""
import copy, json, math
import pandas as pd
import exchange_calendars as xc
from freshness import utc, expected_us_close, fmt
from backtest_research import CAPITAL,SLOTS,FIELDS,valid_bars,entry_terms,exit_price
from optimization_research import POLICIES,variant,passes_mode
from pattern_strategy import HOLD
from entry_review import number

VERSION='V930_FROZEN_1'
CUTOFF='2026-12-11'
# Freeze all three V920 selected candidates, including disappointing replays.
CONFIGS={**{f'기준:{s}':(s,POLICIES[0],'단독',h) for s,h in HOLD.items()},
 '후보:돌파형':('돌파형',POLICIES[2],'혼합강세',5),
 '후보:눌림목형':('눌림목형',POLICIES[3],'동시강세',10),
 '후보:추세전환형':('추세전환형',POLICIES[2],'단독',10)}

def clean(obj):
    if obj is pd.NA or obj is pd.NaT:return None
    if isinstance(obj,dict):return {str(k):clean(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple)):return [clean(v) for v in obj]
    if hasattr(obj,'item'):return clean(obj.item())
    if isinstance(obj,float) and not math.isfinite(obj):return None
    if isinstance(obj,pd.Timestamp):return obj.isoformat()
    return obj

def new_state(now):
    t=utc(now)
    return {'schema':VERSION,'created':str(t),'last_action':str(t),'last_session':None,'plans':[], 'decisions':[], 'trades':[], 'equity':[], 'observations':[], 'supply':[], 'sector_observations':[], 'news_observations':[], 'stock_observations':[], 'etf_observations':[], 'accounts':{k:{'cash':float(CAPITAL),'positions':{}} for k in CONFIGS}}

def dump_state(state):return json.dumps(clean(state),ensure_ascii=False,allow_nan=False,sort_keys=True).encode('utf-8')

def load_state(raw):
    if len(raw)>100_000_000:raise ValueError('기록 파일 크기 제한 100MB')
    s=json.loads(raw,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
    if s.get('schema')!=VERSION or set(s.get('accounts',{}))!=set(CONFIGS):raise ValueError('전략 버전 또는 계좌 구성 불일치')
    if utc(s['last_action'])<utc(s['created']):raise ValueError('기록 시각 오류')
    for k in ('plans','decisions','trades','equity','observations','supply','sector_observations','news_observations'):
        if not isinstance(s.get(k),list):raise ValueError('기록 형식 오류: '+k)
    for a in s['accounts'].values():
        if not math.isfinite(a['cash']) or a['cash']<-.001 or len(a['positions'])>SLOTS:raise ValueError('현금 또는 보유한도 오류')
        for p in a['positions'].values():
            if p['qty']<=0 or not 0<p['stop']<p['target'] or not p['entry']>0:raise ValueError('보유 기록 오류')
    for k in ('stock_observations','etf_observations'):
        if not isinstance(s.setdefault(k,[]),list):raise ValueError('기록 형식 오류: '+k)
    ids=[x['id'] for x in s['plans']]
    if len(set(ids))!=len(ids):raise ValueError('중복 계획')
    return s

def schedule(now,created):
    t=utc(now); c=utc(created)
    x=xc.get_calendar('XKRX').schedule.loc[(min(c,t)-pd.Timedelta(days=20)).date():(t+pd.Timedelta(days=20)).date()].copy()
    x.index=x.index.strftime('%Y-%m-%d');return x

def scan_stamp(data):
    # Actual source scan asof, not just the time the cached screen was opened.
    rows=data.get('pattern_rows',[])
    stamps={str(x.get('관측시각')) for x in rows}
    if len(stamps)!=1:raise ValueError('스캔 관측시각 불일치/미확보')
    return utc(next(iter(stamps)))

def flag(v):return v is True or str(v).lower()=='true'

def record_context(s,data,stamp):
    key=str(stamp)
    if any(x['scan']==key for x in s['observations']):return
    s['observations'].append({'scan':key,'market_risk':data.get('market_risk'),'market_known':data.get('market_known'),'macro':clean(data.get('macro_checks',[])),'price_dates':sorted({str(x.get('기준일')) for x in data.get('kr_all',[])})})
    s['supply'].extend({'scan':key,**clean(x)} for x in data.get('supply_observations',[]))
    s['sector_observations'].extend({'scan':key,**clean(x)} for x in data.get('integration_current',[]))
    stock_fields=('종목코드','종목명','섹터','기준일','현재가','통합점수','미국섹터배점12','국내섹터배점8','수급점수15','점수커버리지_점','리스크상태')
    s.setdefault('stock_observations',[]).extend({'scan':key,**clean({k:x.get(k) for k in stock_fields})} for x in data.get('kr_all',[]))
    # Record actual holdings observations; do not infer past membership or overwrite old observations.
    s.setdefault('etf_observations',[]).extend({'scan':key,**clean(x)} for x in data.get('etf_holdings',[]))
    for kind in ('us_news','kr_main_news','kr_policy_news'):
        s['news_observations'].extend({'scan':key,'kind':kind,'news_updated_at':data.get('news_updated_at'),**clean(x)} for x in data.get(kind,[]))

def update(state,data,now):
    s=copy.deepcopy(state); t=utc(now); stamp=scan_stamp(data)
    if t<utc(s['last_action']) or stamp>t:raise ValueError('시각 역행 또는 미래 스캔')
    sched=schedule(t,s['created']); days=list(sched.index); ix={d:i for i,d in enumerate(days)}
    completed=[d for d in days if sched.loc[d,'close']+pd.Timedelta(minutes=30)<=min(t,stamp)]
    future=[d for d in days if sched.loc[d,'open']>t]
    f=pd.DataFrame(data.get('pattern_ohlcv',[]))
    if f.empty:raise ValueError('OHLCV 원본 미확보')
    f['종목코드']=f['종목코드'].astype(str).str.zfill(6);f['date']=f.date.astype(str)
    if f.duplicated(['종목코드','date']).any():raise ValueError('OHLCV 중복')
    for col in FIELDS:f[col]=pd.to_numeric(f[col],errors='coerce')
    f=f[f.date.isin(completed)&valid_bars(f)]
    bars={(r['종목코드'],r['date']):[r[k] for k in FIELDS] for r in f.to_dict('records')}
    record_context(s,data,stamp)
    # Never replay any period preceding account creation. A session is settled only once.
    eligible=[d for d in completed if d>CUTOFF and sched.loc[d,'open']>utc(s['created']) and (s['last_session'] is None or d>s['last_session'])]
    blocked=None
    for day in eligible:
        pending=[p for p in s['plans'] if p['entry_day']==day and p['status']=='대기']
        needed={p['code'] for p in pending}|{code for a in s['accounts'].values() for code in a['positions']}
        missing=sorted(c for c in needed if (c,day) not in bars)
        if missing:
            blocked=f'{day} OHLCV 미확보: '+', '.join(missing);break
        # Entries first; do not assume proceeds of same-day exits are available at open.
        for p in sorted(pending,key=lambda x:(x['account'],x['code'])):
            a=s['accounts'][p['account']];code=p['code'];bar=bars[code,day];price=float(bar[0])
            terms=entry_terms(price,p['stop'],p['target'],p['atr'])
            reason='중복보유' if code in a['positions'] else '보유한도' if len(a['positions'])>=SLOTS else '시가 위험조건 미충족' if terms is None else None
            if reason is None:
                fee,rr=terms; qty=int(min(CAPITAL/SLOTS,a['cash'])//(price*(1+fee)))
                if qty<1:reason='현금 부족'
            if reason is None:
                debit=qty*price*(1+fee);a['cash']-=debit
                a['positions'][code]={**p,'entry':price,'qty':qty,'fee':fee,'debit':debit,'last':price,'rr':rr};p['status']='가상체결'
            else:p['status']='미체결'
            s['decisions'].append({'id':p['id'],'account':p['account'],'date':day,'code':code,'decision':reason or '가상체결','open':price})
        for name,a in s['accounts'].items():
            for code,p in list(a['positions'].items()):
                bar=bars[code,day]; age=ix[day]-ix[p['entry_day']]+1
                price,reason=exit_price(bar,p['stop'],p['target'],timed=age>=p['hold'],overdue=age>p['hold'])
                if price is None:p['last']=bar[3];continue
                credit=p['qty']*price*(1-p['fee']);a['cash']+=credit
                s['trades'].append({**p,'exit_day':day,'exit':price,'exit_reason':reason,'holding_days':age,'net_pnl':credit-p['debit'],'net_return_pct':(credit/p['debit']-1)*100})
                del a['positions'][code]
            equity=a['cash']+sum(p['qty']*p['last'] for p in a['positions'].values())
            s['equity'].append({'account':name,'date':day,'equity':equity,'cash':a['cash'],'positions':len(a['positions'])})
        s['last_session']=day
    # Current snapshot only. No retroactive signal from history. After close or before next open.
    queued=0; why=blocked or '다음 개장 또는 확정 일봉 미확인'
    if future and not blocked:
        day=future[0];prev=days[ix[day]-1]; opening=sched.loc[day,'open'];prev_close=sched.loc[prev,'close']
        if prev_close+pd.Timedelta(minutes=30)<=stamp<=t<opening and day>CUTOFF:
            why='패턴 또는 위험조건 충족 신호 없음'
            current={x['섹터']:x for x in data.get('integration_current',[])}
            for x in data.get('pattern_rows',[]):
                if x.get('가격기준일')!=prev or x.get('패턴상태')!='패턴 충족' or x.get('OHLC상태')!='확정 OHLCV 일치':continue
                code=str(x['종목코드']).zfill(6)
                if (code,prev) not in bars:continue
                for name,(typ,policy,mode,hold) in CONFIGS.items():
                    if x['전략']!=typ:continue
                    k=f'{name}|{day}|{code}'
                    if any(p['id']==k for p in s['plans']):continue
                    sector=current.get(x.get('섹터'),{}); flags=None
                    if mode!='단독':
                        expected=expected_us_close(stamp)
                        # Pre-open observations only; same US session, no quote-only overlays.
                        if expected is None or expected<=prev_close or expected!=expected_us_close(t) or sector.get('US기준시각')!=fmt(expected) or sector.get('ETF품질')!='일봉/분봉 기반' or sector.get('대표기업품질')!='일봉/분봉 기반' or sector.get('ETF강세') is None or sector.get('대표기업강세') is None:continue
                        flags=(flag(sector['ETF강세']),flag(sector['대표기업강세']))
                    if not passes_mode(flags,mode):continue
                    # ATR observed in original snapshot; keep exact policy, not future-selected.
                    row=next((r for r in data.get('kr_all',[]) if str(r.get('종목코드')).zfill(6)==code),{})
                    atr=number(row.get('ATR14'))
                    if atr is None or atr<=0:continue
                    q=variant({**x,'ATR':atr},policy)
                    if q is None:continue
                    stop=number(q.get('전략손절가'));target=number(q.get('전략저항목표'));price=number(q.get('전략기준가'))
                    if None in (stop,target,price) or entry_terms(price,stop,target,atr) is None:continue
                    s['plans'].append({'id':k,'account':name,'code':code,'name':x.get('종목명'),'sector':x.get('섹터'),'signal_day':prev,'entry_day':day,'locked_at':str(t),'scan':str(stamp),'policy':policy,'mode':mode,'hold':hold,'stop':stop,'target':target,'atr':atr,'reference':price,'status':'대기','market_risk':data.get('market_risk'),'supply3':number(x.get('3일수급강도_%'))});queued+=1
            if queued:why=f'{queued}개 사전 기록 완료'
            elif any(p['entry_day']==day for p in s['plans']):why='기존 사전 기록 유지 · 중복 생성 안 함'
        else:why='장중/장마감 갱신 대기 또는 직전 확정일 스캔 미확보 · 신호 생성 안 함'
    s['last_action']=str(t)
    return clean(s),{'status':why,'queued':queued,'settled_through':s['last_session'],'blocked':blocked}

def summary(s):
    out=[]
    for name,a in s['accounts'].items():
        tr=[p for p in s['trades'] if p['account']==name];eq=[CAPITAL]+[p['equity'] for p in s['equity'] if p['account']==name]
        vals=[p['net_pnl'] for p in tr];positive=sum(v for v in vals if v>0);negative=-sum(v for v in vals if v<0)
        out.append({'계좌':name,'정책':CONFIGS[name][1],'미국조건':CONFIGS[name][2],'청산수':len(tr),'보유수':len(a['positions']),'대기수':sum(p['account']==name and p['status']=='대기' for p in s['plans']),'평가자산':eq[-1],'누적수익률_%':(eq[-1]/CAPITAL-1)*100,'승률_%':100*sum(v>0 for v in vals)/len(vals) if vals else None,'거래평균_%':sum(p['net_return_pct'] for p in tr)/len(tr) if tr else None,'PF':positive/negative if negative else None,'MDD_%':min(v/max(eq[:i+1])-1 for i,v in enumerate(eq))*100,'상태':'표본 부족 · 연구 전용' if len(tr)<30 else '전진 관측 · 독립 검토 필요'})
    return out
