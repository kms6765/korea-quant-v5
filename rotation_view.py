from pathlib import Path
import pandas as pd

def render(st):
    root=Path(__file__).parent/'rotation_data'
    st.header('섹터 순환매 × 눌림목')
    try:
        r=pd.read_csv(root/'rotation.csv'); s=pd.read_csv(root/'signals.csv',dtype={'종목코드':str}); a=pd.read_csv(root/'summary.csv')
        if r.empty or r.duplicated(['date','sector']).any():raise ValueError('섹터 데이터 비어 있음 또는 중복')
        required={'date','sector','daily','rs20','momentum','phase','coverage','breadth','return5','rank'}
        if not required<=set(r):raise ValueError('섹터 열 누락')
    except (OSError,ValueError) as e:
        st.error('연구 데이터 확인 필요: '+str(e)); return
    import json
    live={}
    for path in sorted((root/'live').glob('*.json')):
        try:
            obj=json.loads(path.read_text(encoding='utf-8')); d=obj['date']; rr=pd.DataFrame(obj['rotation']); ww=pd.DataFrame(obj['watch'])
            if path.stem!=d or len(ww)!=obj['count'] or not required<=set(rr) or rr.date.max()!=d or rr.duplicated(['date','sector']).any():raise ValueError('snapshot mismatch')
            live[d]=(rr,ww)
        except (OSError,ValueError,KeyError,TypeError) as e:st.warning('자동 갱신 파일 제외: '+path.name+' '+str(e))
    if live:
        # Preserve original research dates and each published daily observation.
        # Fill missing dates from latest collected history, then prefer frozen daily snapshots.
        newest=live[max(live)][0]; frozen=set(live)
        extra=[newest[(newest.date>r.date.max()) & ~newest.date.isin(frozen)]]
        extra += [rr[rr.date==d] for d,(rr,ww) in live.items() if d>r.date.max()]
        if extra:r=pd.concat([r,*extra],ignore_index=True)
    dates=sorted(r.date.unique(),reverse=True); latest=dates[0]
    st.caption(f'독립 연구 · 저장 데이터 {latest} · 실시간 아님 · 기존 계좌 미연결')
    day=st.selectbox('기준 거래일',dates); n=st.slider('조회 거래일',5,60,20)
    hist=r[r.date<=day].copy(); today=hist[hist.date==day].sort_values('rs20',ascending=False).copy()
    prev=hist[hist.date<day].date.max(); old=hist[hist.date==prev].set_index('sector')['rank']
    today['순위개선']=today.sector.map(old)-today['rank']
    cols=st.columns(3)
    for col,phase in zip(cols,['주도','회복','둔화']):col.metric(phase+' 섹터',int(today.phase.eq(phase).sum()))
    from rotation_dashboard import render as render_dashboard
    render_dashboard(st,root,day,today)
    st.subheader('섹터 상대강도 및 순위')
    labels={'sector':'섹터','daily':'일간(%)','rs20':'20일 초과수익 합(%p)','momentum':'RS 5일 변화','phase':'단계','coverage':'유효비율','breadth':'상승비율','return5':'5일 수익률(%)','rank':'일간 순위'}
    st.dataframe(today.drop(columns='date').rename(columns=labels).round(2),hide_index=True,use_container_width=True)
    import plotly.express as px
    period=st.selectbox('히트맵 수익률 기간',[1,3,5,20]); hist=hist.sort_values(['sector','date'])
    hist['display']=hist.groupby('sector')['daily'].transform(lambda x:((1+x/100).rolling(period).apply(lambda y:y.prod(),raw=True)-1)*100)
    hist['rank5']=hist.groupby('sector')['rank'].transform(lambda x:x.rolling(5,min_periods=5).mean())
    days=sorted(hist.date.unique())[-n:]; h=hist[hist.date.isin(days)]
    p=h.pivot(index='sector',columns='date',values='display').reindex(today.sector)
    cap=5 if period==1 else 5*period**.5
    fig=px.imshow(p,aspect='auto',color_continuous_scale=['#2863ad','#eeeeee','#c63d3d'],range_color=[-cap,cap]); fig.update_xaxes(type='category',tickangle=-45,nticks=10); st.plotly_chart(fig,use_container_width=True)
    st.caption(f'색상만 ±{cap:.1f}% 제한, 실제 수치는 마우스로 확인. 결측은 공란.')
    chosen=st.multiselect('순위 추적 섹터',sorted(r.sector.unique()),default=today.sector.head(5).tolist())
    rank_col=st.selectbox('순위 기준',['rank5','rank'],format_func=lambda x:'5일 평균 순위' if x=='rank5' else '일간 순위'); fig=px.line(h[h.sector.isin(chosen)].sort_values('date'),x='date',y=rank_col,color='sector'); fig.update_yaxes(autorange='reversed'); st.plotly_chart(fig,use_container_width=True)
    st.subheader('눌림목 관찰 신호')
    if day in live:
        q=live[day][1]
        if q.empty:st.info("자동 산정 완료: 눌림목 후보 0개")
    elif day==latest:
        try:
            w=pd.read_csv(root/'watch.csv',dtype={'종목코드':str}); meta=pd.read_json(root/'watch_meta.json',typ='series')
            if meta['date']!=day or len(w)!=int(meta['count']):raise ValueError('관찰 데이터 날짜/건수 불일치')
            q=w
            if q.empty:st.info('기존 눌림목 조건 충족 종목 0개 (마지막 거래일 별도 산정 완료)')
        except (OSError,ValueError,KeyError) as e:st.warning('최신 관찰 신호 미산정: '+str(e)); q=s.iloc[:0]
    else:
        q=s[s['신호일']==day]
        if day>s['신호일'].max():st.info('과거 가격 재구성 날짜: 당시 관찰 신호 저장 없음')
    if not q.empty:
        q=q.merge(today[['sector','phase','rs20']],left_on='섹터',right_on='sector',how='left'); st.dataframe(q,hide_index=True,use_container_width=True)
    st.caption('관찰 신호는 체결이 아님. 다음 거래일 미국 신호 및 시가 미확정. 기존 계좌 미연결.')
    st.subheader('기존 엔진 동일 조건 비교'); st.dataframe(a[['variant','구간','청산수','승률_%','평균순수익률_%','포트폴리오수익률_%','MDD_%','표본상태']].round(2),hide_index=True,use_container_width=True)
    st.caption('현재 구성 종목 기준 생존편향 가능. 수급 미포함. 시장 기준은 코스피·코스닥 일간 수익률 평균.')
    from rotation_plus import render as render_plus
    render_plus(st,root,day)
    from rotation_plus import render_paper
    try:render_paper(st,root,day)
    except (ValueError,KeyError,OSError,TypeError) as e:st.warning('독립 모의투자 자료 오류: '+str(e))
