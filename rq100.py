"""Read-only pullback diagnostics. Percentages are in percentage points."""
import pandas as pd
import numpy as np

CLOSED = ('2026-06-03','2026-07-17')

def annotate(signals, bars, sectors):
    if signals.empty:
        return signals.copy()
    close = pd.DataFrame({k:v.close for k,v in bars.items()}).sort_index()
    daily = close.pct_change(fill_method=None)
    five = close.pct_change(5,fill_method=None)*100
    prior = close.pct_change(20,fill_method=None).shift(5)
    members = pd.Series(sectors)
    items = []
    for k,dt in zip(signals['종목코드'],signals['신호일']):
        j = close.index.get_loc(dt)
        value = five.at[dt,k]
        span = 0
        for z in five[k].iloc[:j+1].values[::-1]:
            if pd.isna(z) or z>0:
                break
            span += 1
        peers = members.index[(members==members[k]) & (members.index!=k)]
        block = daily.iloc[max(0,j-4):j+1][peers].dropna(axis=1)
        usable = block.shape[1]>=2 and len(block)==5
        basket = ((1+block.mean(axis=1)).prod()-1)*100 if usable else np.nan
        breadth = 100*five.loc[dt,block.columns].gt(0).mean() if usable else np.nan
        prev = prior.loc[dt,peers].dropna()
        rank = 1+int((prev>prior.at[dt,k]).sum()) if len(prev)>=2 and pd.notna(prior.at[dt,k]) else None
        items.append({'종목 5일(%)':value,'연속 조정일':span if pd.notna(value) else None,
                      '초기 눌림':'미확인' if pd.isna(value) else ('해당' if 1<=span<=2 else '해당 없음'),
                      '동료 5일(%)':basket,'동료 상승률(%)':breadth,'동료 수':len(block.columns),
                      '조정 전 순위':f'{rank}/{len(prev)+1}' if rank else '미확인'})
    return signals.reset_index(drop=True).assign(**pd.DataFrame(items).to_dict('list'))

def heat(hist):
    panel = hist.pivot(index='date',columns='sector',values='return5').sort_index()
    count = panel.count(axis=1)
    red = panel.gt(0).sum(axis=1).div(count).where(count>=17)*100
    return pd.DataFrame({'당일':red,'60일 평균':red.rolling(60).mean()})

def overview(st,hist):
    h=heat(hist)
    st.subheader('시장 흐름 · 5일 수익률 기준')
    a,b,c=st.columns(3)
    def label(x):
        return f'{x:.1f}%' if pd.notna(x) else '자료 부족'
    a.metric('상승 섹터 비중',label(h.iloc[-1,0]))
    b.metric('최근 60일 평균',label(h.iloc[-1,1]))
    diff=h.iloc[-1,0]-h.iloc[-1,1]
    c.metric('평균 대비',f'{diff:+.1f}%p' if pd.notna(diff) else '—')
    if h.iloc[-60:].notna().any().any():
        st.line_chart(h.tail(60),y_label='상승 섹터 비중 (%)',height=200)
    st.caption('5일 수익률이 양수인 섹터의 비중입니다. 유효 섹터 17개 이상인 날만 계산하고, 연속 60일이 확보되면 평균을 표시합니다.')

def show_candidates(st,q):
    if q.empty:
        st.info('이 날짜에 기록된 눌림목 후보가 없습니다.')
        return
    fields=['종목명','섹터','초기 눌림','연속 조정일','종목 5일(%)','동료 5일(%)','동료 상승률(%)','동료 수','조정 전 순위','전략위험상태']
    if '초기 눌림' not in q:
        st.info('이 스냅샷에는 상세 지표가 없습니다.')
        st.dataframe(q,hide_index=True)
        return
    only=st.checkbox('초기 눌림만 보기',key='rq100_early')
    view=q[q['초기 눌림']=='해당'] if only else q
    st.dataframe(view.reindex(columns=fields).round(2),hide_index=True,use_container_width=True)
    st.caption('초기 눌림은 종목의 5일 수익률이 0% 이하인 첫 1~2일입니다. 동료는 본인을 뺀 동일 섹터 종목이며 2개 이상 필요합니다. 동료 상승률은 5일간 오른 종목 비율입니다. 순위는 5거래일 전 기준 직전 20일 수익률 순위입니다.')
    with st.expander('후보별 원본 수치'):
        st.dataframe(view,hide_index=True)

def show_holds(st,root):
    with st.expander('초기 눌림 · 최대 5·7·10일 보유 비교'):
        t=pd.read_csv(root/'rq100_hold.csv')
        st.caption('고정된 과거 모의실험 · 선택한 기준일과 무관합니다. 1억원, 종목당 최대 10%, 다음 시가 재검사, 비용 0.23% + 1틱. 손절·목표 도달 시 조기 청산합니다.')
        st.dataframe(t.round(2),hide_index=True,use_container_width=True)
        st.caption('최대 낙폭은 계좌 기준입니다. 검증 구간은 반복 사용했고, 현재 구성 종목 기준으로 생존편향이 있습니다. 표본 30건 미만은 탐색 결과입니다.')
