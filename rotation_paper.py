"""Prospective independent paper accounts, close signals / next open fills."""
import math
STRATEGIES='ABCDEF'
INITIAL=100_000_000
FEE=.00165

def simulate(snapshots,bars,dates):
    dates=sorted(set(dates)); accounts=[]; equity=[]; trades=[]
    for strategy in STRATEGIES:
        cash=INITIAL; positions={}; peak=INITIAL; mdd=0; pending=[]; closed=[]
        for i,day in enumerate(dates):
            def bar(code):
                b=bars.get(code)
                if b is None or day not in b.index:raise ValueError(f'missing bar {code} {day}')
                r=b.loc[day]; vals=[float(r[k]) for k in ('open','high','low','close')]
                if not all(math.isfinite(v) and v>0 for v in vals) or vals[2]>min(vals[0],vals[3]) or vals[1]<max(vals[0],vals[3]):raise ValueError(f'invalid bar {code} {day}')
                return vals
            # Prior close equity only; no same-day close sizing.
            base=equity[-1]['equity'] if i else INITIAL
            for x in pending:
                code=x['code']
                if code in positions or len(positions)>=10:continue
                o,h,l,c=bar(code); stop=x.get('stop'); target=x.get('target')
                if stop is not None and not stop<o<target:continue
                weight=.10 if stop is None else min(.10,.005/((o-stop)/o+2*FEE))
                qty=int(min(cash,base*weight)/(o*(1+FEE)))
                if qty<=0:continue
                cost=qty*o*(1+FEE); cash-=cost; positions[code]=dict(qty=qty,cost=cost,entry=day,idx=i,stop=stop,target=target)
            for code,p in list(positions.items()):
                o,h,l,c=bar(code); stop=p['stop']; target=p['target']; price=None; reason=None
                if stop is not None:
                    if o<=stop:price,reason=o,'gap_stop'
                    elif o>=target:price,reason=o,'gap_target'
                    elif l<=stop:price,reason=stop,'stop' # conservative when both touched
                    elif h>=target:price,reason=target,'target'
                if price is None and i-p['idx']>=19:price,reason=c,'20_sessions'
                if price is not None:
                    proceeds=p['qty']*price*(1-FEE); cash+=proceeds; net=proceeds-p['cost']; closed.append(net); trades.append(dict(strategy=strategy,code=code,entry=p['entry'],exit=day,reason=reason,net=net)); del positions[code]
            value=cash+sum(p['qty']*bar(code)[3] for code,p in positions.items()); peak=max(peak,value); mdd=min(mdd,value/peak-1)
            equity.append(dict(strategy=strategy,date=day,equity=value,cash=cash,positions=len(positions)))
            pending=[x for x in snapshots.get(day,[]) if strategy in x['strategies']]
        accounts.append(dict(strategy=strategy,equity=value if dates else INITIAL,return_pct=((value if dates else INITIAL)/INITIAL-1)*100,mdd_pct=mdd*100,closed=len(closed),win_pct=100*sum(x>0 for x in closed)/len(closed) if closed else None,positions=len(positions)))
    return dict(accounts=accounts,equity=equity,trades=trades)
