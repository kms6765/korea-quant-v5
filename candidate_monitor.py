"""Read-only candidate preview. Never writes to the production ledger."""
import numpy as np
import pandas as pd
from pathlib import Path
from zipfile import ZipFile
import json
from io import BytesIO
ROOT=Path(__file__).resolve().parent/'research_closeout'
NAMES={'A':'기준 추세','Sector':'국내 섹터','US_10':'미국 ETF · 10일','US_10_ATR':'미국 ETF · 10일 · ATR'}

def index_frame(raw=None):
    if raw is None: d=pd.read_csv(ROOT/'indices.csv')
    else:
        with ZipFile(BytesIO(raw)) as z: d=pd.read_csv(z.open('indices.csv'))
    d['Date']=pd.to_datetime(d.Date,errors='raise').dt.normalize()
    d['Close']=pd.to_numeric(d.Close,errors='raise')
    if d.duplicated(['Date','market']).any() or set(d.market)!={'KOSPI','KOSDAQ'} or not np.isfinite(d.Close).all() or (d.Close<=0).any(): raise ValueError('지수 데이터 오류')
    p=d.pivot(index='Date',columns='market',values='Close').sort_index()
    if p.isna().any().any(): raise ValueError('시장별 거래일 불일치')
    return p

def read_restore(raw):
    with ZipFile(BytesIO(raw)) as z:
        keys=['updated_at','universe','research_kr_chart_history','regime_pairs','research_us_return_history']
        return {k:json.loads(z.read('scan/'+k+'.json')) for k in keys}

def preview(data,indices):
    import exchange_calendars as xc
    stamp=pd.Timestamp(str(data['updated_at']).replace(' KST','+09:00'))
    if stamp.tzinfo is None: raise ValueError('스캔 시간대 없음')
    cal=xc.get_calendar('XKRX'); local=stamp.tz_convert('Asia/Seoul'); day=local.tz_localize(None).normalize()
    # Last completed session, never use a partial daily bar.
    signal=cal.date_to_session(day,direction='previous')
    if stamp<cal.session_close(signal): signal=cal.previous_session(signal)
    entry=cal.next_session(signal); opening=cal.session_open(entry)
    if stamp>=opening: raise ValueError('진입 전 스냅샷 아님')
    # Match replay's observed common stock calendar; exchange calendar may omit ad-hoc holidays.
    observed=pd.DatetimeIndex(sorted({pd.Timestamp(r['date']).normalize() for bars in data['research_kr_chart_history'].values() for r in bars if pd.Timestamp(r['date']).normalize()<=pd.Timestamp(signal).tz_localize(None)}))
    sessions=observed[-144:]
    if len(sessions)!=144 or sessions[-1]!=pd.Timestamp(signal).tz_localize(None): raise ValueError('최근 확정 거래일 또는 144일 이력 부족')
    signal=pd.Timestamp(signal).tz_localize(None); entry=pd.Timestamp(entry).tz_localize(None)
    ix=indices.reindex(sessions[-21:]); market_ret=(ix.iloc[-1]/ix.iloc[0]-1)*100 if not ix.isna().any().any() else pd.Series(dtype=float)
    us={}
    for r in data['regime_pairs']:
        if pd.Timestamp(r['KR일']).normalize()!=entry: continue
        t=pd.Timestamp(r['US종가']); e=r.get('ETF수익률_%'); s=r.get('SPY수익률_%')
        if t.tzinfo is not None and t<=stamp and t<opening and e is not None and s is not None and np.isfinite([e,s]).all():
            if r['섹터'] in us: raise ValueError('미국 신호 중복')
            us[r['섹터']]=bool(e>0 and e>s)
    # The historical pair table ends at the last observed KR outcome. For the next
    # session use the actual archived ETF/SPY return timestamps instead.
    from universe import US_SECTOR_CONFIG
    ny=xc.get_calendar('XNYS')
    nyday=opening.tz_convert('America/New_York').tz_localize(None).normalize()
    usday=ny.date_to_session(nyday,direction='previous')
    if ny.session_close(usday)>=opening: usday=ny.previous_session(usday)
    expected=ny.session_close(usday)
    def confirmed(symbol):
        values=[r['value'] for r in data.get('research_us_return_history',{}).get(symbol,[]) if pd.Timestamp(r['index'])==expected and expected<=stamp]
        return float(values[0]) if len(values)==1 and values[0] is not None and np.isfinite(values[0]) else None
    spy=confirmed('SPY')
    for sector,cfg in US_SECTOR_CONFIG.items():
        etf=confirmed(cfg['etf'][0])
        if sector not in us and etf is not None and spy is not None: us[sector]=etf>0 and etf>spy
    rows=[]; rejected=[]
    for sector,code,suffix,name in data['universe']:
        try:
            f=pd.DataFrame(data['research_kr_chart_history'][code]); f['date']=pd.to_datetime(f.date).dt.normalize(); f=f.set_index('date').reindex(sessions)
            f=f[['open','high','low','close','volume']].astype(float)
            if not np.isfinite(f).all().all() or not (f>0).all().all() or (f.high<f[['open','close','low']].max(axis=1)).any() or (f.low>f[['open','close','high']].min(axis=1)).any(): raise ValueError('144일 연속 유효 OHLCV 부족')
            c=f.close; ma=c.rolling(20).mean(); ma60=c.rolling(60).mean(); above=c>ma; mom=(c.iloc[-1]/c.iloc[-21]-1)*100; dist=(c.iloc[-1]/ma.iloc[-1]-1)*100; r5=(c.iloc[-1]/c.iloc[-6]-1)*100
            trend=int(above.iloc[-1])*(5+5*int(above.iloc[-3:].all())+5*int(ma.iloc[-1]>ma.iloc[-6])+5*int(c.iloc[-1]>ma60.iloc[-1] or ma.iloc[-1]>ma60.iloc[-1]))
            penalty=-(10 if dist>12 else 5 if dist>8 else 0)-5*int(r5>15)
            tr=pd.concat([f.high-f.low,(f.high-c.shift()).abs(),(f.low-c.shift()).abs()],axis=1).max(axis=1); atr=tr.iloc[-14:].mean()
            market={'.KS':'KOSPI','.KQ':'KOSDAQ'}[suffix]; mr=market_ret.get(market,np.nan)
            rows.append(dict(code=code,name=name,sector=sector,market=market,trend=trend,penalty=penalty,mom=mom,market_ret=mr,relative=mom-mr,atr=atr,close=c.iloc[-1],us=us.get(sector)))
        except (KeyError,ValueError,TypeError) as exc: rejected.append({'code':code,'name':name,'reason':str(exc)})
    f=pd.DataFrame(rows)
    if f.empty: return signal,entry,f,pd.DataFrame(rejected)
    if f.code.duplicated().any(): raise ValueError('종목 중복')
    f['base']=(f.trend+f.penalty).clip(lower=0); f['A']=f.base+.49*f.mom.rank(pct=True)
    f['relative_score']=f.base+.49*f.relative.rank(pct=True)
    s=f.groupby('sector').mom.agg(['mean','count']); strong=(s['mean']>0)&(s['count']>=3)&(s['mean'].rank(pct=True)>=2/3)
    f['sector_strong']=f.sector.map(strong); f['Sector']=f.relative_score+5*f.sector_strong
    f['US_10']=f.relative_score+5*f.us.eq(True); f['US_10_ATR']=f.US_10
    # Missing ETF observations were neutral in historical replay, but are blocked here for prospective preview.
    f.loc[f.us.isna(),['US_10','US_10_ATR']]=np.nan
    f['allocation_pct']=np.where(f.market_ret.isna(),np.nan,np.where(f.market_ret<=-2,5,10))
    f['regime']=np.select([f.market_ret.isna(),f.market_ret>=2,f.market_ret<=-2],['미확인','상승','하락'],default='횡보')
    return signal,entry,f,pd.DataFrame(rejected)

def render(st, remote_factory=None, universe=None):
    st.header('연구센터 · 후보 전략 관찰')
    st.caption('2026-12-17 연구 종료본 · 과거 탐색 결과, 실제 수익 아님 · 기존 점수/계좌/예약 스캔 변경 없음')
    a=pd.read_csv(ROOT/'accounts.csv',dtype={'period':str}); a=a[a.strategy.isin(NAMES)].copy(); a['전략']=a.strategy.map(NAMES); a['왕복비용_%']=a.fee*200
    st.dataframe(a[['period','전략','왕복비용_%','return_pct','mdd','win','sharpe','exposure','closed']].round(2),hide_index=True,use_container_width=True)
    st.caption('기간별 성과는 이미 사용한 과거 자료입니다. 신규 종목·기업행사·실제 체결·미래 검증 미완료.')
    with st.expander('유사 자금 노출 · 시장 국면 · 섹터 분석'):
        for name in ['matched','regime','sector']:
            st.write(name); st.dataframe(pd.read_csv(ROOT/(name+'.csv')),hide_index=True,use_container_width=True)
    st.subheader('스냅샷 후보 순위 미리보기')
    st.caption('저장 연구 복원 ZIP과 외부 수집 V2 ZIP을 선택하세요. 과거 스냅샷은 검토용이며 신규 모의거래로 기록하지 않습니다. 5일 진입 일정/보유계좌는 아직 연결하지 않았습니다.')
    restore=st.file_uploader('연구 복원 ZIP',type=['zip'],key='candidate_restore')
    ext=st.file_uploader('외부 수집 V2 ZIP (최신 지수)',type=['zip'],key='candidate_indices')
    if remote_factory is not None and st.button('최신 저장 스냅샷 읽기 (조회 전용)',key='candidate_remote'):
        st.session_state.pop('candidate_snapshot',None)
        remote=remote_factory()
        try:
            from archive_view import latest,read_entry,entry_for
            _,manifest=latest(remote,universe)
            keys=['updated_at','universe','research_kr_chart_history','regime_pairs','research_us_return_history']
            st.session_state['candidate_snapshot']={k:json.loads(read_entry(remote,entry_for(manifest,k))) for k in keys}
        except Exception as exc: st.error('저장본 조회 실패: '+type(exc).__name__)
        finally: remote.session.close()
    if restore is None and 'candidate_snapshot' not in st.session_state: return
    try:
        idx=index_frame(ext.getvalue() if ext else None); data=read_restore(restore.getvalue()) if restore else st.session_state['candidate_snapshot']; signal,entry,f,bad=preview(data,idx)
        st.write(f'가격 기준 {signal.date()} · 다음 개장 {entry.date()} · 지수 마지막 {idx.index[-1].date()} · 유효 {len(f)}/{len(data["universe"])}')
        if f.empty: st.warning('유효 종목 없음'); return
        strategy=st.selectbox('후보 전략',list(NAMES),format_func=NAMES.get)
        ranked=f.dropna(subset=[strategy]).sort_values([strategy,'code'],ascending=[False,True]).copy()
        if strategy=='A': ranked['allocation_pct']=10
        ranked['hold_sessions']=20 if strategy in ('A','Sector') else 10
        if strategy=='US_10_ATR': ranked['stop_distance']=2*ranked.atr
        if ranked.empty: st.warning('해당 전략에 필요한 지수 또는 미국 확정 신호가 없습니다.')
        st.caption('ATR 손절가는 실제 다음 시가에서 2ATR을 차감해야 하므로 현재는 거리만 표시. 순위는 매수 주문이 아닙니다.')
        cols=['code','name','sector','market','regime','mom','relative',strategy,'allocation_pct','hold_sessions','atr']+(['stop_distance'] if strategy=='US_10_ATR' else [])
        st.dataframe(ranked[cols].round(3),hide_index=True,use_container_width=True)
        st.download_button('후보 순위 CSV',ranked[cols].to_csv(index=False).encode('utf-8-sig'),file_name=f'candidate_{strategy}_{signal.date()}.csv',mime='text/csv')
        if len(bad):
            with st.expander('제외 종목'): st.dataframe(bad,hide_index=True)
    except Exception as exc: st.error('후보 계산 보류: '+str(exc))
