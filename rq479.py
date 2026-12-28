"""Causal observation only. No trade or score changes."""
import numpy as np

def sequence(f,a,minimum=19,threshold=16):
    names=list(f.columns)
    last=None
    active=None
    out={}
    prev=np.full(len(names),np.nan)
    for i,(date,r,t) in enumerate(zip(f.index,f.to_numpy(),a.to_numpy())):
        valid=int(np.isfinite(r).sum())
        blue=r < -1
        up=blue & (t>1)
        new=up & (prev<=1)
        prev=t
        state=dict(valid=valid,blue=int(blue.sum()),up=int(up.sum()),
                   fresh=[names[j] for j in np.flatnonzero(new)],waves=[])
        out[date]=state
        if valid<minimum or len(names)!=19:
            active=last=None
            continue
        high=round(19*int(blue.sum())/valid)>=threshold
        if active is not None and i-active>=5:
            active=None
        if active is None and high and last is False:
            active=i
            pool=blue.copy()
            first=None
            waves=[]
        last=high
        if active is None:
            continue
        state['start']=f.index[active]
        state['age']=i-active
        pick=pool & new
        if pick.any() and first is None:
            first=i
        if first is not None and i-first<=2:
            waves.append(dict(date=date,lag=i-first,sectors=[names[j] for j in np.flatnonzero(pick)]))
            pool &= ~pick
        state['waves']=waves.copy()
    return out
