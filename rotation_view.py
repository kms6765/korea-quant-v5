from pathlib import Path
import pandas as pd

def render(st):
    root=Path(__file__).parent/'rotation_data'
    st.header('섹터 순환매 × 눌림목')
    st.caption('독립 연구 · 저장 데이터 기준 2026-12-14 · 실시간 아님 · 기존 계좌 미연결')
    try:
        r=pd.read_csv(root/'rotation.csv'); s=pd.read_csv(root/'signals.csv',dtype={'종목코드':str}); a=pd.read_csv(root/'summary.csv')
    except (OSError,ValueError) as e:
        st.error('연구 데이터 확인 필요: '+str(e)); return
    dates=sorted(r.date.unique(),reverse=True); day=st.selectbox('기준 거래일',dates); n=st.slider('조회 거래일',5,60,20)
    hist=r[r.date<=day]; days=sorted(hist.date.unique())[-n:]; h=hist[hist.date.isin(days)]
    st.subheader('일별 섹터 수익률 (%)')
    import plotly.express as px
    p=h.pivot(index='sector',columns='date',values='daily'); st.plotly_chart(px.imshow(p,aspect='auto',color_continuous_scale=['#2863ad','#eeeeee','#c63d3d'],color_continuous_midpoint=0),use_container_width=True)
    st.subheader('섹터 상대강도 및 순위')
    today=hist[hist.date==day].sort_values('rs20',ascending=False); st.dataframe(today,hide_index=True,use_container_width=True)
    chosen=st.multiselect('순위 추적 섹터',sorted(r.sector.unique()),default=today.sector.head(5).tolist()); fig=px.line(h[h.sector.isin(chosen)],x='date',y='rank',color='sector'); fig.update_yaxes(autorange='reversed'); st.plotly_chart(fig,use_container_width=True)
    st.subheader('눌림목 신호 (기존 구조 위험 조건 포함)')
    q=s[s['신호일']==day].merge(today[['sector','phase','rs20']],left_on='섹터',right_on='sector',how='left'); st.dataframe(q,hide_index=True,use_container_width=True)
    st.caption('마지막 거래일은 기존 백테스트 엔진이 다음 거래일 미확보로 신호를 생성하지 않음. 빈 표는 신호 없음 또는 미산정.')
    st.subheader('기존 엔진 동일 조건 비교'); st.dataframe(a[['variant','구간','청산수','승률_%','평균순수익률_%','포트폴리오수익률_%','MDD_%','표본상태']],hide_index=True,use_container_width=True)
    st.caption('현재 구성 종목 기준 생존편향 가능. 수급 미포함. 시장 기준은 코스피·코스닥 일간 수익률 평균. 20일 초과수익률 합과 5일 변화로 단계 분류. 거래일별 유효 종목 70% 및 최소 2개 필요.')
