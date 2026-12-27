from pathlib import Path
import pandas as pd

def render(st,manual=None,cfg=None):
    root=Path(__file__).parent/'rotation_data'
    st.header('섹터 순환매 × 눌림목')
    try:
        r=pd.read_csv(root/'rq100_rotation.csv'); s=pd.read_csv(root/'rq100_signals.csv',dtype={'종목코드':str}); a=pd.read_csv(root/'summary.csv')
        if r.empty or r.duplicated(['date','sector']).any():raise ValueError('섹터 데이터 비어 있음 또는 중복')
        required={'date','sector','daily','rs20','momentum','phase','coverage','breadth','return5','rank'}
        if not required<=set(r):raise ValueError('섹터 열 누락')
    except (OSError,ValueError) as e:
        st.error('연구 데이터 확인 필요: '+str(e)); return
    import json
    live={}
    observations={}
    records={}
    for path in sorted((root/'live').glob('*.json')):
        try:
            obj=json.loads(path.read_text(encoding='utf-8')); d=obj['date']; rr=pd.DataFrame(obj['rotation']); ww=pd.DataFrame(obj['watch'])
            if path.stem!=d or len(ww)!=obj['count'] or not required<=set(rr) or rr.date.max()!=d or rr.duplicated(['date','sector']).any():raise ValueError('snapshot mismatch')
            live[d]=(rr,ww)
            if 'forward' in obj:
                records[d]=obj['forward']
            if d>r.date.max() and isinstance(obj.get('observations'),list):
                observations[d]=[row for row in obj['observations'] if isinstance(row,dict) and row.get('date')==d and 'code' in row]
        except (OSError,ValueError,KeyError,TypeError) as e:st.warning('자동 갱신 파일 제외: '+path.name+' '+str(e))
    for d,obj in (manual or {}).items():
        if d in records or d<=r.date.max():continue
        rr=pd.DataFrame(obj['rotation'])
        if not required<=set(rr) or rr.date.max()!=d or rr.duplicated(['date','sector']).any():
            st.warning('수동 순환매 저장본 제외 · '+d)
            continue
        if d not in live:
            live[d]=(rr,pd.DataFrame(obj['watch']))
        if not observations.get(d) or not any('peerRank' in v for v in observations[d]):
            observations[d]=obj['observations']
        if 'forward' in obj:records[d]=obj['forward']
    from rq100 import overview,show_candidates,show_holds,CLOSED
    archive_end=r.date.max()
    if live:
        # Preserve original research dates and each published daily observation.
        # Fill missing dates from latest collected history, then prefer frozen daily snapshots.
        newest=live[max(live)][0]; frozen=set(live)
        extra=[newest[(newest.date>r.date.max()) & ~newest.date.isin(frozen)]]
        extra += [rr[rr.date==d] for d,(rr,ww) in live.items() if d>r.date.max()]
        if extra:r=pd.concat([r,*extra],ignore_index=True)
    r=r[~r.date.isin(CLOSED)]
    from heatmap_repair import repair
    repair(st,root,r,observations,cfg)
    dates=sorted(r.date.unique(),reverse=True); latest=dates[0]
    st.caption(f'독립 연구 · 저장 데이터 {latest} · 실시간 아님 · 기존 계좌 미연결')
    day=st.selectbox('기준 거래일',dates); n=st.slider('조회 거래일',5,60,60)
    hist=r[r.date<=day].copy(); today=hist[hist.date==day].sort_values('rs20',ascending=False).copy()
    prev=hist[hist.date<day].date.max(); old=hist[hist.date==prev].set_index('sector')['rank']
    today['순위개선']=today.sector.map(old)-today['rank']
    cols=st.columns(3)
    for col,phase in zip(cols,['주도','회복','둔화']):col.metric(phase+' 섹터',int(today.phase.eq(phase).sum()))
    if '2026-12-14'<day<=archive_end:
        st.caption('12월 14일 이후 복원 구간의 상대강도와 단계는 12월 22일 저장 스냅샷으로 보완했습니다.')
    from rq228 import render as render_observations
    try:
        render_observations(st,root,hist,n,observations)
        from rq328 import show
        show(st,records,day)
    except (OSError,ValueError,KeyError,TypeError) as exc:
        st.warning('주도 이력 표시 오류 · '+str(exc))
    overview(st,hist)
    st.subheader('종목별 눌림 관찰')
    if day<=archive_end:
        q=s[s['신호일']==day]
        st.caption('복원 일봉으로 재계산한 신호입니다. 당시 저장된 관찰 기록과 다를 수 있습니다.')
        show_candidates(st,q)
    elif day in live:
        show_candidates(st,live[day][1])
    else:
        st.info('이 날짜에는 섹터 자료만 있습니다.')
    show_holds(st,root)
    from rotation_dashboard import render as render_dashboard
    render_dashboard(st,root,day,today)
    st.subheader('섹터 상대강도 및 순위')
    labels={'sector':'섹터','daily':'일간(%)','rs20':'20일 초과수익 합(%p)','momentum':'RS 5일 변화','phase':'단계','coverage':'유효비율','breadth':'상승비율','return5':'5일 수익률(%)','rank':'일간 순위'}
    st.dataframe(today.drop(columns='date').rename(columns=labels).round(2),hide_index=True,use_container_width=True)
    import plotly.express as px
    period=st.selectbox('히트맵 수익률 기간',[1,3,5,20],index=2); hist=hist.sort_values(['sector','date'])
    hist['display']=hist.groupby('sector')['daily'].transform(lambda x:((1+x/100).rolling(period).apply(lambda y:y.prod(),raw=True)-1)*100)
    hist['rank5']=hist.groupby('sector')['rank'].transform(lambda x:x.rolling(5,min_periods=5).mean())
    days=sorted(hist.date.unique())[-n:]; h=hist[hist.date.isin(days)]
    p=h.pivot(index='sector',columns='date',values='display').reindex(today.sector)
    cap=5 if period==1 else 5*period**.5
    fig=px.imshow(p,aspect='auto',color_continuous_scale=['#2863ad','#eeeeee','#c63d3d'],range_color=[-cap,cap]); fig.update_xaxes(type='category',tickangle=-45,nticks=10); st.plotly_chart(fig,use_container_width=True)
    st.caption(f'색상만 ±{cap:.1f}% 제한, 실제 수치는 마우스로 확인. 결측은 공란.')
    chosen=st.multiselect('순위 추적 섹터',sorted(r.sector.unique()),default=today.sector.head(5).tolist())
    rank_col=st.selectbox('순위 기준',['rank5','rank'],format_func=lambda x:'5일 평균 순위' if x=='rank5' else '일간 순위'); fig=px.line(h[h.sector.isin(chosen)].sort_values('date'),x='date',y=rank_col,color='sector'); fig.update_yaxes(autorange='reversed'); st.plotly_chart(fig,use_container_width=True)
    st.caption('관찰 신호는 체결이 아님. 다음 거래일 미국 신호 및 시가 미확정. 기존 계좌 미연결.')
    st.subheader('이전 백테스트 기록')
    st.caption('휴장일 보정 이전의 원본 결과입니다. 위 보유기간 비교와 기간 및 달력이 다릅니다.'); st.dataframe(a[['variant','구간','청산수','승률_%','평균순수익률_%','포트폴리오수익률_%','MDD_%','표본상태']].round(2),hide_index=True,use_container_width=True)
    st.caption('현재 구성 종목 기준 생존편향 가능. 수급 미포함. 시장 기준은 코스피·코스닥 일간 수익률 평균.')
    from rotation_plus import render as render_plus
    render_plus(st,root,day)
    from rotation_plus import render_paper
    try:render_paper(st,root,day)
    except (ValueError,KeyError,OSError,TypeError) as e:st.warning('독립 모의투자 자료 오류: '+str(e))
