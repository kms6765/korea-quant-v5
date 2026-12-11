"""US -> KR exact trading-session delay. No network calls; all decisions use prior closes.
Fixed exploratory thresholds, not a calibrated probability or a profit backtest.
"""
from score_policy import FIELDS as POLICY_FIELDS, components, policy_state
import numpy as np
import pandas as pd
import exchange_calendars as xc
from flow_research import FIELDS as FLOW_FIELDS, trend_series, gap_history, validate_windows

LAGS = range(1, 6)
FIELDS = ('시차선행점수','시차검증통과','시차점수반영','시차유효일','시차경과일','시차신호상태','시차신호시각','시차관찰기준일','시차검증개선_pp','시차미국강도','시차국내누적초과_%p','시차직전국내기준일','시차잠정점수','시차관찰점수','시차추세지속일','시차갱신유형','시차워크포워드통과','시차워크포워드유효구간','시차워크포워드통과구간','시차장기표본수','시차미국20일상대_%p','시차기본검증통과','시차선행점수사유','시차잠정점수사유','시차관찰점수사유','시차유효일사유','흐름미반영점수사유') + FLOW_FIELDS + POLICY_FIELDS


def _utc(t):
    t = pd.Timestamp(t)
    return t.tz_localize('UTC') if t.tzinfo is None else t.tz_convert('UTC')


def _daily(s):
    s = pd.Series(s, dtype=float).copy()
    idx = pd.DatetimeIndex(s.index)
    if idx.tz is not None:
        idx = idx.tz_convert('Asia/Seoul').tz_localize(None)
    s.index = idx.normalize()
    return s[~s.index.duplicated(keep='last')].sort_index()


def _comp(s, n):
    return ((1 + s / 100).rolling(n, min_periods=n).apply(np.prod, raw=True)-1)*100


def _metrics(mask, neutral, hit, ret, excess):
    n, b = int(mask.sum()), int(neutral.sum())
    out = {'신호표본': n, '비신호표본': b, '후속강세율_%': None, '기본강세율_%': None,
           '개선_pp': None, '평균수익률_%': None, '평균초과수익률_%p': None, '초과수익개선_pp': None}
    if n and b:
        a, z = hit[mask].mean()*100, hit[neutral].mean()*100
        out.update({'후속강세율_%': float(a), '기본강세율_%': float(z), '개선_pp': float(a-z),
                    '평균수익률_%': float(ret[mask].mean()), '평균초과수익률_%p': float(excess[mask].mean()),
                    '초과수익개선_pp': float(excess[mask].mean()-excess[neutral].mean())})
    return out


def _pass(m, n, lift):
    return (m['신호표본'] >= n and m['비신호표본'] >= 10 and m['개선_pp'] is not None
            and m['개선_pp'] >= lift and m['평균수익률_%'] > 0
            and m['평균초과수익률_%p'] > 0 and m['초과수익개선_pp'] > 0)


def _fit(age, eligible, neutral, hit, ret, excess, end):
    """At decision row end, only rows strictly before end may be outcomes.
    Select a single lag on the earlier 70%; verify only that lag on the later 30%.
    Purge five KRX sessions before holdout to prevent a signal spanning both sets.
    """
    ix = np.arange(len(age))
    valid = np.isfinite(ret) & np.isfinite(excess) & (ix < end)
    split = int(end * .7)
    train = valid & (ix < split-5)
    hold = valid & (ix >= split)
    details = []
    for lag in LAGS:
        m = _metrics(train & eligible & (age == lag), train & neutral, hit, ret, excess)
        v = _metrics(hold & eligible & (age == lag), hold & neutral, hit, ret, excess)
        details.append({'시차': lag, '학습': m, '검증': v})
    candidates = [d for d in details if _pass(d['학습'], 10, 0.000001)] if valid.sum() >= 60 else []
    selected = max(candidates, key=lambda d: (d['학습']['개선_pp'], d['학습']['초과수익개선_pp'], -d['시차']), default=None)
    passed = bool(selected and _pass(selected['검증'], 5, 5))
    return selected, passed, details


def _walk_forward(age, eligible, neutral, hit, ret, excess, end):
    """Expanding training blocks and disjoint chronological holdouts."""
    ix = np.arange(len(age)); valid = np.isfinite(ret) & np.isfinite(excess) & (ix < end)
    folds = []
    for a, b in zip((.50,.65,.80),(.65,.80,1.0)):
        start, stop = int(end*a), int(end*b)
        train = valid & (ix < start-5); hold = valid & (ix >= start) & (ix < stop)
        candidates = [(lag,_metrics(train & eligible & (age==lag),train & neutral,hit,ret,excess)) for lag in LAGS]
        candidates = [(lag,m) for lag,m in candidates if _pass(m,10,.000001)]
        if not candidates or start < 60:
            folds.append({'시작행':start,'종료행':stop,'시차':None,'표본충분':False,'통과':False}); continue
        lag,_ = max(candidates,key=lambda x:(x[1]['개선_pp'],x[1]['초과수익개선_pp'],-x[0]))
        v = _metrics(hold & eligible & (age==lag),hold & neutral,hit,ret,excess)
        folds.append({'시작행':start,'종료행':stop,'시차':lag,'표본충분':v['신호표본']>=5 and v['비신호표본']>=10,'통과':bool(_pass(v,5,5)),**v})
    return folds


def _cumulative_diagnostics(age, eligible, neutral, ret, bm, end):
    """Cumulative outcomes from signal day 1; never used for lag selection."""
    rows=[]; ix=np.arange(len(age)); split=int(end*.7)
    for h in LAGS:
        rr=np.full(len(age),np.nan); xx=rr.copy()
        for i in range(max(0,end-h+1)):
            a=ret[i:i+h]; b=bm[i:i+h]
            if np.isfinite(a).all() and np.isfinite(b).all():
                rr[i]=(np.prod(1+a/100)-1)*100; xx[i]=rr[i]-(np.prod(1+b/100)-1)*100
        valid=np.isfinite(rr)&np.isfinite(xx)
        for name, mask in [('학습',ix+h<=split-5),('검증',(ix>=split)&(ix+h<=end))]:
            rows.append({'기간':h,'구간':name,**_metrics(valid&mask&eligible&(age==1),valid&mask&neutral,(rr>0)&(xx>=.2),rr,xx)})
    return rows


def _lag_reason(status, selected, base_pass, wf_pass, coverage_ok, evaluable, successful, active):
    if status == '미국 데이터 미확인':
        return '미국 확정 종가 또는 SPY·대표기업의 필수 일봉이 없어 신호를 계산하지 못함'
    if status == '초기 이력 경계':
        return '수집 이력 시작 전 발생 가능성이 있는 신호라 실제 관찰 경과일을 확정할 수 없음'
    if status == '미국 추세 약화':
        return '미국 추세 약화: 3일 절대수익률과 시장 대비 상대강도가 함께 약화되어 신호를 중단함'
    if status == '관찰 만료':
        return '미국 신호 이후 최대 5개 국내 거래일의 관찰창이 종료됨'
    if status == '국내 반영 확인':
        return '국내 섹터가 이미 후속 강세 기준을 충족해 미반영 선행 신호에서 제외됨'
    if status == '미국 중간 데이터 누락':
        return '미국 신호 발생 후 중간 거래일 가격이 누락되어 연속 추세를 확인할 수 없음'
    if status == '국내 중간 데이터 누락':
        return '국내 신호 관찰 구간의 확정 종가 또는 시장 기준선이 누락됨'
    if status == '국내 확정 일봉 지연':
        return '직전 국내 확정 일봉 또는 시장 기준선이 없어 현재 신호를 평가할 수 없음'
    if selected is None:
        return '학습 구간에서 1~5일 후보 중 최소 표본·개선폭·초과수익 기준을 만족한 시차를 선정하지 못함'
    if not base_pass:
        return f'선택 시차 {selected}일이 독립 검증의 표본·강세율 개선·평균수익·초과수익 기준을 통과하지 못함'
    if not coverage_ok:
        return '국내 섹터 구성종목 커버리지가 시차 검증 기준에 미달함'
    if not wf_pass:
        return f'워크포워드 검증 부족: 통과 {successful}/{evaluable}개 유효 구간(최소 2개 통과 필요)'
    if status == '유효 시차 경과':
        return f'검증된 유효 시차 {selected}일이 지나 현재 신호를 종료함'
    if status == '후속 시차 대기':
        return f'검증된 유효 시차 {selected}일에 도달하기 전이므로 대기 중'
    if status == '신호 없음':
        return '현재 미국 섹터가 사전 정의한 강세 신호 조건을 충족하지 않음'
    if active:
        return '검증 및 현재 활성 조건을 충족해 시차 점수를 반영함'
    return status or '현재 시차 신호가 활성화되지 않음'


def build_delayed_linkage(us, kr, breadth, market, asof, coverage_ok=True):
    """US event starts at first strong close, ages on actual XKRX sessions.
    Day 1 = first KRX open strictly after the US close. At each day use only
    known US closes and earlier KR responses; a missing bar never shortens lag.
    """
    empty = dict.fromkeys(FIELDS)
    empty.update({'시차검증통과': False, '시차점수반영': False, '시차신호상태': '데이터 부족', '시차선행점수사유':'미국 또는 국내 일봉·시장 기준선이 부족해 시차 분석을 시작하지 못함', '시차잠정점수사유':'시차 분석 입력 부족으로 잠정점수를 산출하지 않음', '시차관찰점수사유':'유효한 미국 강세 관찰 신호를 계산하지 못함', '시차유효일사유':'학습 구간이 없어 최적 시차를 선택하지 못함', '흐름미반영점수상태':'미산정 · 미국·한국 입력 부족', '흐름미반영점수사유':'미국·한국 기준일이 정렬된 상대강도 이력이 부족함', '시차이력': [], '시차일별검증': [], '시차누적검증': [], '시차워크포워드': [], '흐름검증상세': [], '흐름배점반영':False})
    if us.empty:
        empty['시차신호상태']='미국 데이터 미확인'
        empty['시차선행점수사유']='미국 섹터 바스켓의 확정 종가 이력이 비어 있음'
        empty['시차관찰점수사유']='미국 확정 종가가 없어 강세 이벤트를 확인할 수 없음'
        empty['흐름미반영점수상태']='미산정 · 미국 데이터 미확인'
        empty['흐름미반영점수사유']='미국 섹터 바스켓의 확정 종가 이력이 없어 미국·한국 격차를 계산하지 못함'
        return empty
    if len(kr) < 2:
        empty['시차신호상태']='국내 데이터 부족'
        empty['시차선행점수사유']='국내 섹터 바스켓의 유효 일봉이 2개 미만이라 국내 후속 반응을 계산할 수 없음'
        empty['흐름미반영점수상태']='미산정 · 국내 데이터 부족'
        empty['흐름미반영점수사유']='국내 섹터의 확정 일봉이 2개 미만이라 직전 5일 초과수익을 계산하지 못함'
        return empty
    if len(market) < 2:
        empty['시차신호상태']='국내 시장 기준선 부족'
        empty['시차선행점수사유']='국내 시장 벤치마크 일봉이 2개 미만이라 초과수익을 계산할 수 없음'
        empty['흐름미반영점수상태']='미산정 · 국내 시장 기준선 부족'
        empty['흐름미반영점수사유']='국내 시장 벤치마크 일봉이 2개 미만이라 국내 섹터 초과수익을 계산하지 못함'
        return empty
    now = _utc(asof)
    kr, breadth, market = map(_daily, (kr, breadth, market))
    u = us.copy().sort_index()
    u.index = pd.to_datetime(u.index, utc=True)
    u = u[~u.index.duplicated(keep='last')]
    u = u.loc[u.index <= now]
    if u.empty:
        empty['시차신호상태']='미국 데이터 미확인'
        empty['시차선행점수사유']='분석 기준시각 이전에 확정된 미국 일봉이 없음'
        return empty
    # Use exchange schedules, including holidays / DST / scheduled special sessions.
    kst_day = now.tz_convert('Asia/Seoul').tz_localize(None).normalize()
    start = max(kr.index.min(), market.index.min())
    try:
        kc = xc.get_calendar('XKRX')
        uc = xc.get_calendar('XNYS')
        ks = kc.schedule.loc[start:kst_day+pd.Timedelta(days=15)]
        usched = uc.schedule.loc[(u.index[0]-pd.Timedelta(days=14)).date(): (kst_day+pd.Timedelta(days=16)).date()]
        closes_us = pd.DatetimeIndex(usched['close'])
        if ks.empty or closes_us.empty:
            raise ValueError('calendar empty')
    except Exception as exc:
        empty['시차신호상태'] = f'거래소 달력 확인 실패: {type(exc).__name__}'
        empty['시차선행점수사유'] = '미국 NYSE 또는 한국 KRX 거래일 달력을 불러오지 못해 거래일 기준 시차를 계산하지 못함'
        empty['시차관찰점수사유'] = empty['시차선행점수사유']
        return empty
    days = pd.DatetimeIndex(ks.index).tz_localize(None)
    opens = pd.DatetimeIndex(ks['open'])
    closes = pd.DatetimeIndex(ks['close'])
    pending = np.flatnonzero(closes + pd.Timedelta(minutes=30) > now)
    if not len(pending):
        return empty
    live = int(pending[0])
    days, opens, closes = days[:live+1], opens[:live+1], closes[:live+1]
    # Reindex to expected US sessions. Missing source data stays NaN and breaks rolling windows.
    u = u.reindex(closes_us[closes_us <= now])
    ret_us, spy = u['US'], u['SPY']
    rel = {}
    absolute = {}
    for h in (1,3,5,10,20):
        absolute[h] = _comp(ret_us,h)
        rel[h] = absolute[h] - _comp(spy,h)
    b1 = u['US상승비율']
    b3 = u.get('US상승비율_3일', b1.rolling(3).mean())
    b5 = u.get('US상승비율_5일', b1.rolling(5).mean())
    known = u[['US','SPY','US상승비율']].notna().all(axis=1) & rel[10].notna() & b3.notna() & b5.notna()
    strong = known & (((absolute[1]>=.5)&(rel[1]>=.3)&(b1>=60)) |
                      ((absolute[3]>=1.5)&(rel[3]>=1)&(b3>=60)) |
                      ((absolute[5]>=2)&(rel[5]>=1.5)&(b5>=60)&(rel[10]>0)))
    start_event = strong & ~strong.shift(1, fill_value=False)
    impulse = strong & (absolute[1]>=.5) & (rel[1]>=.3) & (b1>=60)
    acceleration = strong & (rel[3]>=1) & (rel[3]>rel[3].shift(1)+.5) & (b3>=60)
    candidates = start_event | impulse | acceleration
    streak = strong.groupby((~strong).cumsum()).cumsum()
    broken = (absolute[3] <= -1) & (rel[3] < 0)
    # 45 points momentum incl 10 sessions, breadth; no domestic supply double count.
    strength = sum((rel[h]/t).clip(0,1)*w for h,t,w in ((1,1.5,8),(3,2.5,12),(5,3,12),(10,5,8))) + (b1.clip(0,100)+b3.clip(0,100))/200*5
    # Keep the first event of a five-KRX-session observation window. A
    # repeated US flare-up inside that window must not reset the age.
    evs = []
    last_first = -100
    for event in np.flatnonzero(candidates.to_numpy()):
        first = int(opens.searchsorted(u.index[event], side='right'))
        if first == 0 and u.index[event] < opens[0]-pd.Timedelta(days=1):
            continue
        if first >= last_first + 5:
            evs.append(int(event)); last_first = first
    evs = np.asarray(evs, dtype=int)
    ret = kr.reindex(days).to_numpy(); bm = market.reindex(days).to_numpy(); br = breadth.reindex(days).to_numpy()
    ret[live:] = np.nan; bm[live:] = np.nan; br[live:] = np.nan
    ex = ret-bm
    valid_kr = np.isfinite(ret)&np.isfinite(bm)&np.isfinite(br)
    hit = valid_kr & (ret>0)&(ex>=.2)&(br>=50)
    # Missing breadth is also an unknown outcome.
    ret[~valid_kr] = np.nan; ex[~valid_kr] = np.nan
    age = np.zeros(len(days), dtype=int); eligible = np.zeros(len(days), dtype=bool); neutral = eligible.copy()
    states = []
    trend, trend_state = trend_series(rel,absolute,b1,b3,b5)
    us5 = np.full(len(days),np.nan)
    for i, op in enumerate(opens):
        cutoff = min(op, now)
        j = u.index.searchsorted(cutoff, side='left')-1
        expected_j = closes_us.searchsorted(cutoff, side='left')-1
        state = {'시차경과일': None, '시차신호상태': '미국 데이터 미확인', '시차신호시각': None,
                 '시차미국강도': None, '시차국내누적초과_%p': None, '시차관찰기준일': str(days[i].date()),
                 '시차직전국내기준일': str(days[i-1].date()) if i else None}
        states.append(state)
        if j < 0 or expected_j < 0 or u.index[j] != closes_us[expected_j] or not known.iloc[j]:
            continue
        us5[i] = rel[5].iloc[j]
        a_pts,b_pts=components({h:rel[h].iloc[j] for h in (1,3,5,10,20)}, (b1.iloc[j],b3.iloc[j],b5.iloc[j]))
        state.update({f'미국흐름{h}일상대_%p':round(float(rel[h].iloc[j]),4) if pd.notna(rel[h].iloc[j]) else None for h in (1,3,5,10,20)})
        state.update({f'미국흐름{h}일확산_%':round(float(v),4) if pd.notna(v) else None for h,v in zip((1,3,5),(b1.iloc[j],b3.iloc[j],b5.iloc[j]))})
        state.update({'미국확정종가시각':str(u.index[j].tz_convert('Asia/Seoul')), '미국추세배점5':a_pts,'미국확산배점3':b_pts,'미국흐름기준일':state['시차직전국내기준일']})
        state['흐름미국추세점수'] = round(float(trend.iloc[j]),1) if pd.notna(trend.iloc[j]) else None
        state['흐름추세상태'] = trend_state.iloc[j] if pd.notna(trend_state.iloc[j]) else None
        state['시차미국강도'] = round(float(strength.iloc[j]/45*100),1)
        state['시차추세지속일'] = int(streak.iloc[j])
        state['시차미국20일상대_%p'] = round(float(rel[20].iloc[j]),3) if pd.notna(rel[20].iloc[j]) else None
        p = np.searchsorted(evs,j,side='right')-1
        if p < 0:
            neutral[i] = not strong.iloc[j]
            state['시차신호상태'] = '신호 없음'
            continue
        event = int(evs[p]); stamp = u.index[event]
        first = int(opens.searchsorted(stamp, side='right'))
        # The left edge may omit earlier KRX sessions; do not fabricate age.
        if first == 0 and stamp < opens[0]-pd.Timedelta(days=1):
            state['시차신호상태'] = '초기 이력 경계'; continue
        a = i-first+1
        if a < 1: continue
        age[i] = a
        state.update({'시차경과일': int(a), '시차신호시각': str(stamp.tz_convert('Asia/Seoul')), '시차갱신유형': '신규 강세' if start_event.iloc[event] else '강세 재가속'})
        if a > 5:
            neutral[i] = not strong.iloc[j]
            state['시차신호상태'] = '관찰 만료'; continue
        if not known.iloc[event:j+1].all():
            state['시차신호상태'] = '미국 중간 데이터 누락'; continue
        if broken.iloc[event:j+1].any():
            state['시차신호상태'] = '미국 추세 약화'; continue
        if first < i and not valid_kr[first:i].all():
            state['시차신호상태'] = '국내 중간 데이터 누락'; continue
        cumul = (np.prod(1+ret[first:i]/100)-np.prod(1+bm[first:i]/100))*100
        cumret = (np.prod(1+ret[first:i]/100)-1)*100
        state['시차국내누적초과_%p'] = round(float(cumul),3)
        if hit[first:i].any() or (cumul>=.8 and cumret>0):
            state['시차신호상태'] = '국내 반영 확인'; continue
        eligible[i] = True
        state['시차신호상태'] = '미반영 관찰'
        state['_momentum'] = float(strength.iloc[event])
    gaps = gap_history(us5,ret,bm)
    history = []
    for i, state in enumerate(states):
        # A historical decision is computed as it was before that day's KRX open.
        selected, passed, details = _fit(age, eligible, neutral, hit, ret, ex, i)
        lag = selected['시차'] if selected else None
        base_pass = bool(passed)
        folds = _walk_forward(age,eligible,neutral,hit,ret,ex,i) if i>=300 and selected and passed else []
        evaluable = sum(f['표본충분'] for f in folds)
        successful = sum(f['통과'] and f['시차']==lag for f in folds)
        wf_pass = evaluable>=2 and successful>=2
        passed = bool(passed and coverage_ok and wf_pass)
        active = bool(passed and eligible[i] and age[i] <= lag)
        score = None
        if active:
            # Fixed weights 45 / 35 / 20. Holdout lift and excess are evidence, not a probability.
            v = selected['검증']
            confidence = 25*min(1,v['개선_pp']/25)+10*min(1,v['초과수익개선_pp']/1.5)
            unreflected = 20*(1-min(1,max(0,state['시차국내누적초과_%p'])/.8))
            score = round(float(np.clip(state['_momentum']+confidence+unreflected,0,100)),1)
        status = state['시차신호상태']
        if eligible[i]:
            status = ('유효 시차 도달' if age[i]==lag else '후속 시차 대기') if active else ('유효 시차 경과' if passed else '미검증 관찰')
        row = {k:v for k,v in state.items() if not k.startswith('_')}
        row.update(gaps[i]); row['흐름배점반영']=False
        # Missing latest US or KR session must not produce a gap signal.
        if not np.isfinite(us5[i]) or i == 0 or not valid_kr[i-1]:
            row['흐름미반영점수'] = None
            if not np.isfinite(us5[i]):
                row['흐름미반영점수상태'] = '미산정 · 미국 입력 부족'
                gap_reason = '미국 5일 SPY 대비 상대강도 입력이 없어 미반영 점수를 계산하지 못함'
            elif i == 0:
                row['흐름미반영점수상태'] = '미산정 · 국내 비교일 부족'
                gap_reason = '직전 국내 거래일이 없어 국내 5일 후행 초과수익을 계산할 수 없음'
            else:
                row['흐름미반영점수상태'] = '미산정 · 국내 기준일 불일치'
                gap_reason = '직전 국내 확정 종가·시장 기준선이 유효하지 않아 미국과 국내 기준일을 정렬할 수 없음'
        else:
            gap_reason = gaps[i].get('흐름미반영점수사유') or '미반영 점수 계산 사유를 특정할 수 없음'
        lag_reason = _lag_reason(status, lag, base_pass, wf_pass, coverage_ok, evaluable, successful, active)
        row.update({'시차잠정점수':None,'시차관찰점수':round(float(state['_momentum']/45*100),1) if eligible[i] else None,
                    '시차기본검증통과':base_pass,'시차워크포워드통과':wf_pass,'시차워크포워드유효구간':evaluable,'시차워크포워드통과구간':successful,
                    '시차장기표본수':int(np.isfinite(ret[:i]).sum()),'시차선행점수':score,'시차검증통과':passed,'시차점수반영':active,'시차유효일':lag,
                    '시차신호상태':status,'시차검증개선_pp':round(selected['검증']['개선_pp'],3) if selected and selected['검증']['개선_pp'] is not None else None,
                    '시차선행점수사유':lag_reason,'시차잠정점수사유':('다음 미국 종가 갱신 전 잠정 신호가 활성화되지 않음: '+lag_reason),'시차관찰점수사유':('현재 유효한 미반영 관찰 이벤트가 없음: '+lag_reason) if not eligible[i] else '미국 강세 이벤트가 국내에 아직 반영되지 않아 관찰점수 산출',
                    '시차유효일사유':('학습 구간에서 유효 시차를 선정하지 못함' if lag is None else '학습 구간에서 선택된 시차'),
                    '흐름미반영점수사유':gap_reason})
        provisional=bool(i==live and opens[i]>now and ((closes_us>now)&(closes_us<opens[i])).any())
        row.update(policy_state(state, score if i>0 and valid_kr[i-1] else None, provisional))
        if i == live:
            # Require the latest completed KRX session, even for age 1.
            if i==0 or not valid_kr[i-1]:
                row.update({'시차점수반영':False,'시차선행점수':None,'시차신호상태':'국내 확정 일봉 지연'})
            if opens[i] > now and ((closes_us > now) & (closes_us < opens[i])).any():
                # A still-future US close may change the signal before the next KRX open.
                if row['시차점수반영']:
                    row['시차신호상태'] = '다음 미국 종가 대기 (신호 유지)'
                    row['시차잠정점수'] = row['시차선행점수']
                    row['시차잠정점수사유'] = '다음 미국 확정 종가 전까지 현재 신호를 잠정 관찰 중'
                row['시차점수반영'] = False
                row['시차선행점수'] = None
            row['시차이력'] = history
            row['시차일별검증'] = details
            row['시차워크포워드'] = _walk_forward(age,eligible,neutral,hit,ret,ex,i)
            for fold in row['시차워크포워드']:
                a,b=fold['시작행'],fold['종료행']
                fold['검증시작일']=str(days[a].date()) if a<b else None
                fold['검증종료일']=str(days[b-1].date()) if a<b else None
            row['시차누적검증'] = _cumulative_diagnostics(age,eligible,neutral,ret,bm,i)
            research, detail = validate_windows(age,eligible,neutral,hit,ret,bm,i,coverage_ok,_metrics,_pass)
            row.update(research); row['흐름검증상세']=detail
            return row
        # For charts, show historical scores only if the preceding completed bar existed.
        if i==0 or not valid_kr[i-1]:
            row.update({'시차점수반영':False,'시차선행점수':None,'시차신호상태':'국내 확정 일봉 지연'})
        history.append(row)
    return empty


def compare_technical_trades(trades, universe, delay_map):
    """Same executed technical trades, restricted to dates with known lead-lag status.
    This is a conditional comparison, not a new portfolio simulation.
    """
    sectors = {str(item[1]): item[0] for item in universe}
    dates = {sector: {row['시차관찰기준일']: row for row in info.get('시차이력', [])}
             for sector, info in delay_map.items()}
    known = {'신호 없음','관찰 만료','국내 반영 확인','미국 추세 약화','유효 시차 경과','후속 시차 대기','유효 시차 도달'}
    base, active = [], []
    for trade in trades:
        state = dates.get(sectors.get(str(trade.get('종목코드'))), {}).get(str(trade.get('진입일')), {})
        if not state.get('시차검증통과') or state.get('시차신호상태') not in known:
            continue
        base.append(trade)
        if state.get('시차점수반영'):
            active.append(trade)
    return base, active
