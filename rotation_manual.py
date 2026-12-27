"""Read and publish manual RQ328 snapshots without writing to the checkout."""
import json
import re
from tempfile import TemporaryDirectory
from pathlib import Path
import pandas as pd
from research_archive import BUCKET, Remote, ArchiveError
import rotation_refresh as rr

PREFIX='rotation-manual/v1'
def connect(cfg):
    return Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])

def checked(raw,day):
    obj=json.loads(raw)
    if obj['date']!=day or obj['count']!=len(obj['watch']):
        raise ValueError('snapshot mismatch')
    if len({r['sector'] for r in obj['rotation'] if r['date']==day})!=19:
        raise ValueError('sector coverage')
    if len({r['code'] for r in obj['observations'] if r['date']==day})!=91:
        raise ValueError('stock coverage')
    return obj

def compute(data,day,cal):
    universe=json.loads((rr.ROOT/'universe.json').read_text(encoding='utf8'))
    charts=data['research_kr_chart_history']
    bars={}
    for _,code,*_ in universe:
        f=pd.DataFrame(charts[code]).set_index('date').sort_index()
        f=f.loc[:day,['open','high','low','close','volume']]
        if f.empty or f.index[-1]!=day or f.index.has_duplicates:
            raise ValueError('missing quote '+code)
        bars[code]=f
    parts=[]
    for symbol,name in [('%5EKS11','KOSPI'),('%5EKQ11','KOSDAQ')]:
        try:
            part=rr.index(symbol)
        except Exception:
            from data_fetcher import fetch_naver_ohlcv
            part=fetch_naver_ohlcv(name,800)['종가'].copy()
            part.index=part.index.strftime('%Y-%m-%d')
        parts.append(part.rename(name))
    rot,watch=rr.build(universe,bars,pd.concat(parts,axis=1),day,cal)
    with TemporaryDirectory() as tmp:
        rr.publish(Path(tmp),day,rot,watch)
        raw=(Path(tmp)/'live'/(day+'.json')).read_bytes()
    checked(raw,day)
    return raw

def refresh(st,snapshot,cfg):
    if 'rotation_status' not in snapshot:
        remote=None
        day='미확인'
        try:
            now=pd.Timestamp.now(tz='UTC')
            day,cal=rr.session(now)
            from rq100 import CLOSED
            while day in CLOSED:
                day=str(cal.previous_session(pd.Timestamp(day)).date())
            local=rr.ROOT/'live'/(day+'.json')
            if local.exists() and 'forward' in checked(local.read_bytes(),day):
                msg='기존 확정본 유지'
            else:
                with st.spinner('국내 순환매 및 RQ328 갱신 중…'):
                    remote=connect(cfg)
                    remote.check()
                    key=PREFIX+'/'+day+'.json'
                    resp=remote.req('GET','/object/authenticated/'+BUCKET+'/'+key)
                    if resp.status_code==200:
                        raw=resp.content
                        msg='기존 확정본 확인'
                    elif resp.status_code in (400,404):
                        raw=compute(snapshot['data'],day,cal)
                        raw,created=remote.put(key,raw,'application/json')
                        msg='연구 저장소 보관 완료' if created else '기존 확정본 확인'
                    else:
                        raise ArchiveError('snapshot check failed')
                    obj=checked(raw,day)
                    st.session_state.setdefault('manual_rotations',{})[day]=obj
            snapshot['rotation_status']=(True,'국내 순환매 · RQ328 '+day+' · '+msg)
        except Exception as exc:
            snapshot['rotation_status']=(False,'국내 순환매 '+day+' 갱신 보류 · '+type(exc).__name__+' · 기존 자료 유지')
        finally:
            if remote is not None:remote.session.close()
    ok,msg=snapshot['rotation_status']
    (st.caption if ok else st.warning)(msg)

def history(st,cfg):
    cache=st.session_state.setdefault('manual_rotations',{})
    remote=None
    try:
        remote=connect(cfg)
        remote.check()
        offset=0
        while True:
            res=remote.req('POST','/object/list/'+BUCKET,json={'prefix':PREFIX,'limit':100,'offset':offset,'sortBy':{'column':'name','order':'desc'}})
            if res.status_code!=200:raise ArchiveError('list failed')
            batch=res.json()
            for item in batch:
                name=item.get('name','')
                if not re.fullmatch(r'\d{4}-\d\d-\d\d\.json',name):continue
                day=name[:-5]
                if day in cache:continue
                local=rr.ROOT/'live'/name
                if local.exists() and 'forward' in json.loads(local.read_bytes()):continue
                try:
                    cache[day]=checked(remote.get(PREFIX+'/'+name),day)
                except Exception:
                    st.warning('순환매 저장본 제외 · '+day)
            if len(batch)<100:break
            offset+=len(batch)
    except Exception as exc:
        st.warning('순환매 저장소 조회 보류 · '+type(exc).__name__+' · 사용 가능한 자료만 표시합니다.')
    finally:
        if remote is not None:remote.session.close()
    return cache
