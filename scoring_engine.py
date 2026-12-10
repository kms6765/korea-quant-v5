# -*- coding: utf-8 -*-
"""
Korea Quant V8.6.0 — Scoring, Risk & Backtest Engine Module
세부 점수, 과열 감점, KRX 7단계 호가경계·1R 비용 비중, ATR 포지션 사이징,
돌파봉 기준 Anchored VWAP, 백테스트 R-배수 순기댓값(E_R) 및 손익분기 승률(p_BE).
점수나 진입·손절 기준을 튜닝할 때는 이 파일만 수정하시면 됩니다.
"""
from datetime import datetime
import math

import numpy as np
import pandas as pd

from data_fetcher import (
    _NAVER_SEMAPHORE,
    completed_daily_bars,
    fetch_naver_investor_3d,
    fetch_naver_ohlcv,
    fetch_yahoo_ohlcv_backup,
    missing_investor,
)
from universe import KST


def wilder_rsi(close, n=14):
    """첫 n개 변화량의 단순평균으로 시작하는 Wilder RSI."""
    delta = close.diff().to_numpy(dtype=float)
    out = np.full(len(close), np.nan)
    if len(close) <= n:
        return pd.Series(out, index=close.index)
    up, down = np.maximum(delta[1:], 0), np.maximum(-delta[1:], 0)
    gain, loss = float(up[:n].mean()), float(down[:n].mean())
    for i in range(n, len(close)):
        if i > n:
            gain = (gain * (n - 1) + up[i - 1]) / n
            loss = (loss * (n - 1) + down[i - 1]) / n
        out[i] = 50 if gain == loss == 0 else (100 if loss == 0 else 100 - 100 / (1 + gain / loss))
    return pd.Series(out, index=close.index)


def _wilder_atr(high, low, close, n=14):
    prev = close.shift(1)
    tr = pd.concat([(high - low), (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    out = pd.Series(np.nan, index=close.index, dtype=float)
    if len(tr) <= n:
        return out
    seed = float(tr.iloc[1 : n + 1].mean())
    out.iloc[n] = seed
    value = seed
    for i in range(n + 1, len(tr)):
        value = (value * (n - 1) + float(tr.iloc[i])) / n
        out.iloc[i] = value
    return out


def krx_tick_size(price: float) -> int:
    """2023년 통일 KRX 7단계 호가가격단위 (코스피·코스닥 공통)."""
    p = float(price)
    if p < 2000:
        return 1
    if p < 5000:
        return 5
    if p < 20000:
        return 10
    if p < 50000:
        return 50
    if p < 200000:
        return 100
    if p < 500000:
        return 500
    return 1000


def calculate_position_size(
    entry_price,
    stop_price,
    capital_krw: float = 50_000_000,
    risk_pct: float = 1.0,
    max_weight_pct: float = 25.0,
) -> dict:
    """ATR 기반 변동성 포지션 사이징 (1회 계좌 손실 상한 + 단일종목 비중 상한)."""
    try:
        entry = float(entry_price)
        stop = float(stop_price)
        capital = float(capital_krw)
        risk_r = float(risk_pct) / 100.0
        max_w = float(max_weight_pct) / 100.0
    except (TypeError, ValueError):
        return {"가능": False, "권장주수": 0, "투입금액_원": 0, "계좌비중_%": 0.0, "예상손실_원": 0, "비중제한적용": False}

    if not (np.isfinite(entry) and np.isfinite(stop) and entry > stop > 0 and capital > 0 and risk_r > 0):
        return {"가능": False, "권장주수": 0, "투입금액_원": 0, "계좌비중_%": 0.0, "예상손실_원": 0, "비중제한적용": False}

    risk_per_share = entry - stop
    max_loss_krw = capital * risk_r
    raw_shares = int(math.floor(max_loss_krw / risk_per_share))
    cap_shares = int(math.floor((capital * max_w) / entry)) if max_w > 0 else raw_shares
    capped = raw_shares > cap_shares
    shares = max(0, min(raw_shares, cap_shares))
    invest_krw = int(round(shares * entry))
    actual_loss_krw = int(round(shares * risk_per_share))
    weight_pct = round(invest_krw / capital * 100.0, 1) if capital > 0 else 0.0
    return {
        "가능": shares > 0,
        "권장주수": shares,
        "순수ATR주수": raw_shares,
        "투입금액_원": invest_krw,
        "계좌비중_%": weight_pct,
        "예상손실_원": actual_loss_krw,
        "허용손실_원": int(round(max_loss_krw)),
        "비중제한적용": capped,
    }


def unavailable(item, reason):
    sector, ticker, _, name = item
    return {
        "섹터": sector, "종목코드": ticker, "종목명": name,
        "패턴점수": None, "기술점수70": None, "기술점수75": None, "기술환산점수": None,
        "개별RS점수5": None, "종목RS20_%p": None, "종목RS5_%p": None, "종목RS등급": "미확인",
        "수급점수15": None, "섹터점수10": None, "과열감점": 0,
        "수급점수": None, "수급방향": None, "기술패턴환산점수": None,
        "5일등락_%": None, "20일등락_%": None, "거래량배수": None, "상태분류": "데이터부족",
        "기준진입가": None, "ATR14": None, "ATR14_%": None,
        "손절가": None, "손절_%": None, "손절기준": "산정 불가",
        "기준지지선": None, "목표가": None, "목표_%": None, "목표2가": None,
        "목표2_%": None, "목표기준": "산정 불가", "손익비": None, "손익비2": None,
        "호가단위_원": None, "1틱비중_%": None, "호가경계주의": False,
        "예상왕복비용_%": None, "비용대비1R비중_%": None, "비용비중경고": False,
        "AVWAP기준일": None, "AVWAP현재가": None, "AVWAP이격_%": None,
        "손절폭경고": True, "리스크상태": "산정 불가", "리스크설명": reason,
        "점수체계버전": "V8.6_SINGLE_100", "섹터점수확인배점": 0,
        "점수커버리지_점": 0, "점수커버리지_%": 0.0,
        "점수기준범위": "산정 불가", "점수확인범위": "가격 데이터 미확인",
        "데이터상태": reason, "점수상세": [],
    }, []


def analyze_kr_item(item):
    try:
        _, ticker, suffix, _ = item
        now = datetime.now(KST)
        with _NAVER_SEMAPHORE:
            df = completed_daily_bars(fetch_naver_ohlcv(ticker, count=180), now)
        source = "Naver"
        if df is None or len(df) < 144:
            df = completed_daily_bars(fetch_yahoo_ohlcv_backup(ticker, suffix), now)
            source = "Yahoo"
        if df is None or len(df) < 144:
            return unavailable(item, "확정 일봉 144개 미만/조회 실패")
        if (pd.Timestamp(now.date()) - df.index[-1]).days > 7:
            return unavailable(item, "가격 데이터 7일 초과 지연")
        with _NAVER_SEMAPHORE:
            inv = fetch_naver_investor_3d(ticker, df.index)
        return score_kr_history(item, df, inv, source, history_len=180)
    except Exception as exc:
        return unavailable(item, f"분석 실패: {type(exc).__name__}")


def _volume_wait_reason(index, relvol, returns, clv, wick, events, near):
    """Human-readable explanation for an upper-band volume-confirmation wait."""
    if not near:
        return "아직 볼린저 상단 접근 구간이 아닙니다."
    recent_events = [i for i in events if index - i <= 20]
    if not recent_events:
        return "상단권에 있지만 최근 20거래일 내 신규 상단 진입 이벤트가 확인되지 않았습니다."
    i = recent_events[-1]
    failures = []
    rv = relvol.iloc[i]
    ret = returns.iloc[i]
    close_loc = clv.iloc[i]
    upper_wick = wick.iloc[i]
    if pd.isna(rv) or float(rv) < 1.5:
        failures.append(f"상대거래량 {float(rv):.2f}배(<1.5배)" if pd.notna(rv) else "상대거래량 미확인")
    if pd.isna(ret) or float(ret) <= 0:
        failures.append("당일 양봉 조건 미충족")
    if pd.isna(close_loc) or float(close_loc) < 0.65:
        failures.append(f"종가 위치 {float(close_loc):.2f}(<0.65)" if pd.notna(close_loc) else "종가 위치 미확인")
    if pd.isna(upper_wick) or float(upper_wick) > 0.35:
        failures.append(f"윗꼬리 비율 {float(upper_wick):.2f}(>0.35)" if pd.notna(upper_wick) else "윗꼬리 비율 미확인")
    if not failures:
        failures.append("최근 유효 확인 이벤트가 20거래일 내에 없습니다.")
    try:
        event_date = str(pd.Timestamp(relvol.index[i]).date())
    except Exception:
        event_date = f"인덱스 {i}"
    return f"최근 상단 진입일({event_date}): " + " · ".join(failures)


def calculate_trade_plan(
    now, atr, low, high, confirm_idx=None, confirm_age=None, band_walk=False,
    explicit_cost_pct: float = 0.23,
):
    """확정 종가 기준 위험 시나리오 + KRX 7단계 호가경계 및 1R 대비 비용 비중 점검.

    - 2026년 국내 증권거래세 0.20% + 온라인 왕복수수료 0.03% = 0.23% 명시비용
    - 여기에 현재가 기준 1틱 슬리피지(1틱/현재가)를 더해 예상 왕복비용 산출
    - 1틱 비중 >= 0.20% (2천/5천/2만/5만/20만/50만 직상단) 또는 1R 대비 비용 비중 > 25% 경고
    """
    now = float(now) if now is not None and np.isfinite(now) else 0.0
    atr = float(atr) if atr is not None and np.isfinite(atr) else 0.0
    empty = {
        "기준진입가": None, "ATR14": None, "ATR14_%": None,
        "손절가": None, "손절_%": None, "손절기준": "계산 불가",
        "기준지지선": None, "손절버퍼_ATR": None,
        "목표가": None, "목표_%": None, "목표기준": "계산 불가",
        "목표2가": None, "목표2_%": None, "손익비": None, "손익비2": None,
        "저항20일": None, "저항60일": None, "근접저항": None,
        "저항까지손익비": None, "손절폭경고": True,
        "호가단위_원": None, "1틱비중_%": None, "호가경계주의": False,
        "예상왕복비용_%": None, "비용대비1R비중_%": None, "비용비중경고": False,
        "리스크상태": "산정 불가", "리스크설명": "가격/ATR 데이터 부족",
        "진입위험": "위험가격 미산정", "확인봉거래량배수": None,
    }
    if now <= 0 or atr <= 0 or len(low) < 10 or len(high) < 10:
        return empty

    if confirm_idx is not None and confirm_age is not None and confirm_age <= 5:
        support = float(low.iloc[int(confirm_idx)])
        support_label = "최근 거래량 확인봉 저가"
    elif band_walk:
        support = float(low.tail(5).min())
        support_label = "최근 5거래일 저점"
    else:
        support = float(low.tail(10).min())
        support_label = "최근 10거래일 저점"

    buffer = max(0.5 * atr, now * 0.005)
    stop_raw = support - buffer
    if not np.isfinite(stop_raw) or stop_raw <= 0 or stop_raw >= now:
        stop_raw = now - max(atr, now * 0.02)
        support_label = "ATR 대체 기준 (구조 지지선 확인 필요)"
    stop = max(1, int(math.floor(stop_raw)))
    risk_amount = now - stop
    if risk_amount <= 0:
        return empty

    h20 = float(high.iloc[-21:-1].max()) if len(high) >= 21 else None
    h60 = float(high.iloc[-61:-1].max()) if len(high) >= 61 else None
    resistance_candidates = [x for x in (h20, h60) if x is not None and np.isfinite(x) and x > now]
    nearest = min(resistance_candidates) if resistance_candidates else None

    target_1_5r = now + 1.5 * risk_amount
    target_2r = now + 2.0 * risk_amount
    if nearest is not None and nearest < target_1_5r:
        target1_raw = nearest
        target_basis = "가까운 20/60거래일 저항 우선 (1.5R 미달 가능)"
    else:
        target1_raw = target_1_5r
        target_basis = "손절 위험폭 기준 1.5R 참고 목표"
    target1 = max(int(math.ceil(now)) + 1, int(math.ceil(target1_raw)))
    target2 = max(target1 + 1, int(math.ceil(target_2r)))

    risk_pct_abs = risk_amount / now * 100.0
    risk_atr = risk_amount / atr
    rr1 = (target1 - now) / risk_amount
    rr2 = (target2 - now) / risk_amount
    resistance_rr = (nearest - now) / risk_amount if nearest is not None else None

    # KRX 7단계 호가경계 & 1R 대비 비용 비중
    tick = krx_tick_size(now)
    tick_pct = tick / now * 100.0
    tick_warning = bool(tick_pct >= 0.20)
    est_cost_pct = explicit_cost_pct + tick_pct
    cost_to_1r_pct = (est_cost_pct / risk_pct_abs * 100.0) if risk_pct_abs > 0 else 999.0
    cost_warning = bool(cost_to_1r_pct > 25.0)

    too_wide = bool(risk_pct_abs > 8.0 or risk_atr > 3.0)
    cost_note = ""
    if tick_warning or cost_warning:
        tags = []
        if tick_warning:
            tags.append(f"호가경계 직상단(1틱 {tick:,}원={tick_pct:.2f}%)")
        if cost_warning:
            tags.append(f"1R 대비 예상비용 {cost_to_1r_pct:.1f}%(>25%)")
        cost_note = " ⚠️ " + " · ".join(tags) + "."

    if too_wide:
        risk_state = "손절폭 과다"
        risk_text = f"손절 위험 {risk_pct_abs:.2f}% / {risk_atr:.2f} ATR. 단기 스윙 기준으로 손절폭이 큽니다.{cost_note}"
    elif rr1 < 1.5:
        risk_state = "보상 여력 부족"
        risk_text = f"가까운 저항 때문에 1차 손익비가 1:{rr1:.2f}입니다. 내부 참고 기준 1:1.5 미만입니다.{cost_note}"
    else:
        risk_state = "참고 시나리오"
        risk_text = f"1차 손익비 1:{rr1:.2f}, 2차 손익비 1:{rr2:.2f}. 최근 확정 종가 기준 참고값입니다.{cost_note}"

    return {
        "기준진입가": int(round(now)), "ATR14": round(atr, 2),
        "ATR14_%": round(atr / now * 100, 2),
        "손절가": stop, "손절_%": round((stop / now - 1) * 100, 2),
        "손절기준": f"{support_label} - {buffer / atr:.2f} ATR 버퍼",
        "기준지지선": int(math.floor(support)), "손절버퍼_ATR": round(buffer / atr, 2),
        "목표가": target1, "목표_%": round((target1 / now - 1) * 100, 2),
        "목표기준": target_basis,
        "목표2가": target2, "목표2_%": round((target2 / now - 1) * 100, 2),
        "손익비": round(rr1, 2), "손익비2": round(rr2, 2),
        "저항20일": int(math.ceil(h20)) if h20 is not None else None,
        "저항60일": int(math.ceil(h60)) if h60 is not None else None,
        "근접저항": int(math.ceil(nearest)) if nearest is not None else None,
        "저항까지손익비": round(resistance_rr, 2) if resistance_rr is not None else None,
        "호가단위_원": tick, "1틱비중_%": round(tick_pct, 3), "호가경계주의": tick_warning,
        "예상왕복비용_%": round(est_cost_pct, 3), "비용대비1R비중_%": round(cost_to_1r_pct, 1),
        "비용비중경고": cost_warning,
        "손절폭경고": too_wide, "리스크상태": risk_state, "리스크설명": risk_text,
        "진입위험": "손절폭 과다" if too_wide else ("보상 여력 부족" if rr1 < 1.5 else "기준 위험 범위"),
        "확인봉거래량배수": None,
    }


def _compute_anchored_vwap(high, low, close, volume, anchor_idx: int) -> pd.Series:
    """특정 기준봉(거래량 돌파 확인봉 또는 60일 저점)부터 누적 Anchored VWAP 산출."""
    tp = (high + low + close) / 3.0
    out = pd.Series(np.nan, index=close.index, dtype=float)
    if anchor_idx is None or anchor_idx < 0 or anchor_idx >= len(close):
        return out
    sub_tp = tp.iloc[anchor_idx:]
    sub_vol = volume.iloc[anchor_idx:].clip(lower=0.0)
    cum_vol = sub_vol.cumsum().replace(0, np.nan)
    cum_pv = (sub_tp * sub_vol).cumsum()
    out.iloc[anchor_idx:] = (cum_pv / cum_vol).to_numpy()
    return out


def score_kr_history(item, df, inv=None, source="test", history_len=30):
    """V8.6 단일 100점 정밀 채점 엔진 (기술 70점 + 개별RS 5점 + 수급 15점 + 섹터·미국 10점 + 과열감점 0~-15점)."""
    sector, ticker, _, name = item
    if len(df) < 144:
        return unavailable(item, "확정 일봉 144개 미만")
    df = df.sort_index()
    x = df[["시가", "고가", "저가", "종가", "거래량"]].astype(float)
    if (not np.isfinite(x.to_numpy()).all() or (x.iloc[:, :4] <= 0).any().any()
            or (x["거래량"] < 0).any() or (x["고가"] < x[["시가", "종가", "저가"]].max(axis=1)).any()
            or (x["저가"] > x[["시가", "종가"]].min(axis=1)).any()):
        return unavailable(item, "OHLCV 값 이상")
    o, h, l, c, v = (x[k] for k in ("시가", "고가", "저가", "종가", "거래량"))
    if v.iloc[-1] <= 0 or v.iloc[-23:-3].mean() <= 0:
        return unavailable(item, "거래량 0/거래 여부 확인 필요")
    inv = inv or missing_investor()

    ma = c.rolling(20).mean()
    ma60 = c.rolling(60).mean()
    sd = c.rolling(20).std(ddof=0)
    up, lo = ma + 2 * sd, ma - 2 * sd
    width = (up - lo) / ma * 100
    pb = (c - lo) / (up - lo).replace(0, np.nan) * 100
    relvol = v / v.shift(1).rolling(20).mean().replace(0, np.nan)
    clv = ((c - l) / (h - l).replace(0, np.nan)).fillna(0.5)
    wick = ((h - pd.concat([o, c], axis=1).max(axis=1)) / (h - l).replace(0, np.nan)).fillna(0)
    ret = c.pct_change()

    now, m, m60, u = float(c.iloc[-1]), float(ma.iloc[-1]), float(ma60.iloc[-1]), float(up.iloc[-1])
    pct = float(pb.iloc[-1]) if pd.notna(pb.iloc[-1]) else 50.0
    nonflat = bool(pd.notna(pb.iloc[-1]))
    gap = (u / m - 1) * 100
    dist = (now / m - 1) * 100
    r1 = float(ret.iloc[-1] * 100)
    r5 = float((now / c.iloc[-6] - 1) * 100)
    r20 = float((now / c.iloc[-21] - 1) * 100)

    above = bool(now > m)
    rising = bool(ma.iloc[-1] > ma.iloc[-6])
    mid_aligned = bool((now > m60) or (m > m60))
    above_series = c > ma
    crosses = np.flatnonzero((above_series & (c.shift(1) <= ma.shift(1))).to_numpy())
    cross_i = int(crosses[-1]) if len(crosses) and above else None
    age = len(c) - 1 - cross_i if cross_i is not None else None
    cross_rv = float(relvol.iloc[cross_i]) if cross_i is not None and pd.notna(relvol.iloc[cross_i]) else None

    episode = cross_i if cross_i is not None else len(c)
    events = [i for i in range(episode, len(c)) if pd.notna(pb.iloc[i]) and pb.iloc[i] >= 80
              and (i == episode or pd.isna(pb.iloc[i - 1]) or pb.iloc[i - 1] < 80)]

    def confirms(i):
        return bool(pd.notna(relvol.iloc[i]) and relvol.iloc[i] >= 1.5 and ret.iloc[i] > 0
                    and clv.iloc[i] >= 0.65 and wick.iloc[i] <= 0.35)

    first_i = events[0] if events else None
    confirmed_events = [i for i in events if confirms(i) and len(c) - 1 - i <= 20]
    breakouts = [i for i in range(max(episode, len(c) - 21, 1), len(c))
                 if pb.iloc[i] >= 100 and pb.iloc[i - 1] < 100 and confirms(i)]
    confirmed = sorted(set(confirmed_events + breakouts))
    confirm_i = confirmed[-1] if confirmed else None
    confirm_age = len(c) - 1 - confirm_i if confirm_i is not None else None

    rv = float(relvol.iloc[-1]) if pd.notna(relvol.iloc[-1]) else 0.0
    first_rv = float(relvol.iloc[first_i]) if first_i is not None and pd.notna(relvol.iloc[first_i]) else None
    near = nonflat and pct >= 80
    upper_rising = bool(up.iloc[-1] > up.iloc[-4])
    walk = bool(near and (pb.tail(5) >= 80).sum() >= 3 and upper_rising and above_series.tail(3).all())
    expanding = bool(width.iloc[-1] > width.iloc[-2] and up.iloc[-1] > up.iloc[-2])
    # 스퀴즈 헤드 페이크 억제: 상단선 상승 + 하단선 하락의 대칭적 확장(악어 입 패턴) 확인
    sym_expand = bool(expanding and lo.iloc[-1] < lo.iloc[-2])
    reject = bool(h.iloc[-1] >= up.iloc[-1] and (pct < 80 or (wick.iloc[-1] >= 0.5 and clv.iloc[-1] < 0.5)))

    # =========================================================================
    # 기술 패턴 70점 만점 (①18 + ②14 + ③13 + ④20 + ⑤5 = 70점)
    # =========================================================================
    # ① 추세·이평선 구조 (18점: 20선위 4 + 3일연속 4 + 20선상승 5 + 60선정배열 5)
    if not above:
        s1 = 0
    else:
        s1 = 4 + 4 * int(above_series.tail(3).all()) + 5 * int(rising) + 5 * int(mid_aligned)

    # ② 볼린저 위치·워킹 %B (14점: 위치 8 + 상단우상향 3 + 워킹유지 3)
    if not nonflat:
        s2 = 0
    else:
        s2_pos = (8 if 80 <= pct <= 105 else 6 if (105 < pct <= 112 or (pct > 112 and dist <= 6.0)) else 4 if 65 <= pct < 80 else 2 if (50 <= pct < 65 or 112 < pct <= 125) else 0)
        s2_walk = 3 * int(near and upper_rising) + 3 * int(walk)
        s2 = s2_pos + s2_walk

    # ③ 변동성 압축·대칭확장 스퀴즈 (13점: 압축응축 8 + 상향확장 3 + 대칭확장/악어입 2)
    base_gap = float((width.tail(5) / 2).min())
    q20 = width.shift(1).rolling(120).quantile(0.2)
    q40 = width.shift(1).rolling(120).quantile(0.4)
    squeezed = bool((width.tail(5) <= q20.tail(5)).any())
    ref = width.iloc[-121:-1]
    percentile = float((ref <= width.iloc[-1]).mean() * 100)
    if not nonflat:
        s3 = 0
    else:
        s3_comp = 8 if (squeezed or base_gap <= 3.5) else (6 if (base_gap <= 5.5 or width.iloc[-1] <= q40.iloc[-1]) else (3 if base_gap <= 8.0 else 0))
        s3_exp = 3 if (s3_comp >= 6 and expanding and above) else (1 if (up.iloc[-1] > up.iloc[-2] and above) else 0)
        s3_sym = 2 if (s3_comp >= 6 and sym_expand and above) else 0
        s3 = s3_comp + s3_exp + s3_sym

    # ④ 거래량·돌파·종가품질 (20점: 돌파4 + 상단확인6 + 3일비율4 + 상승비중3 + 종가품질3)
    def rv_score(val_r, mx):
        if val_r is None or not np.isfinite(val_r):
            return 0
        return mx if val_r >= 2.0 else round(mx * 0.75) if val_r >= 1.5 else round(mx * 0.4) if val_r >= 1.2 else 0

    ratio = float(v.tail(3).mean() / v.iloc[-23:-3].mean())
    up_share = float(v.tail(3)[ret.tail(3) > 0].sum() / max(1.0, v.tail(3).sum()) * 100)
    v_cross = rv_score(cross_rv, 4) if (age is not None and age <= 20 and ret.iloc[cross_i] > 0) else 0
    v_upper = rv_score(float(relvol.iloc[confirm_i]), 6) if confirm_i is not None else 0
    v_ratio = 4 if ratio >= 1.5 else (3 if ratio >= 1.2 else (1 if ratio >= 1.0 else 0))
    v_up = (3 if up_share >= 70 else (2 if up_share >= 60 else 0)) if ratio >= 1.0 else 0
    v_close = 3 if (ret.iloc[-1] > 0 and clv.iloc[-1] >= 0.7 and wick.iloc[-1] <= 0.3) else (1 if (ret.iloc[-1] > 0 and clv.iloc[-1] >= 0.5) else 0)
    s4 = int(v_cross + v_upper + v_ratio + v_up + v_close)

    # ⑤ 모멘텀 건전성 MACD·RSI (5점: MACD 3 + RSI 2)
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    sig = macd.ewm(span=9, adjust=False).mean()
    hist = macd - sig
    gc = bool(((hist > 0) & (hist.shift(1) <= 0)).tail(3).any())
    s5_macd = int(hist.iloc[-1] > 0) + int(gc and hist.iloc[-1] > 0) + int(hist.iloc[-1] > hist.iloc[-2] > hist.iloc[-3])
    rsi = wilder_rsi(c)
    r = float(rsi.iloc[-1])
    s5_rsi = 2 if (50 <= r < 68 and r >= rsi.iloc[-4]) else (1 if 45 <= r < 72 else 0)
    s5 = int(s5_macd + s5_rsi)

    tech_70 = int(s1 + s2 + s3 + s4 + s5)
    tech_100 = round(tech_70 / 70.0 * 100.0, 1)

    # ⑦ 개별종목 외인·기관 수급 (15점 만점 — attach_supply_to_targets에서 정밀 재산정)
    inv_ok = inv.get("수급점수") is not None and pd.notna(inv.get("수급점수"))
    s7_temp = round(float(inv["수급점수"]) / 10.0 * 15.0, 1) if inv_ok else 0.0

    # ⑨ 단기 과열 브레이크 감점 (0 ~ -15점)
    pen_dist = -10 if dist > 12.0 else (-5 if dist > 8.0 else 0)
    pen_r5 = -5 if r5 > 15.0 else 0
    s9_pen = int(pen_dist + pen_r5)

    avail_base = 70.0 + (15.0 if inv_ok else 0.0)
    raw_avail = tech_70 + (s7_temp if inv_ok else 0.0)
    prelim_score = round(float(np.clip(raw_avail / avail_base * 100.0 + s9_pen, 0.0, 100.0)), 1)

    over = bool(dist > 12 or r5 > 20 or r >= 80 or (pct > 125 and dist > 6.0))
    eligible = bool(above and rising and near and confirm_age is not None and not reject and not over and inv_ok)

    if not above:
        status, stage = "⏸️ 관망(추세 미완성)", "20일선 아래/추세 미완성"
    elif over or reject:
        status, stage = "📌 눌림목 감시(단기과열)", "상단 밀림/돌파 실패 후보" if reject else "단기과열(이격·급등)"
    elif not inv_ok:
        status, stage = "⚠️ 데이터 확인 대기", "수급 미확인"
    elif near and confirm_age is None:
        status, stage = "⚠️ 거래량 확인 대기", "상단 접근·거래량 확인 부족"
    elif eligible and walk and prelim_score >= 68:
        status, stage = "📈 밴드 워킹(추세 지속)", "확인 거래량 이후 상단 추종"
    elif eligible and confirm_age <= 3 and prelim_score >= 68:
        status, stage = "🔥 발사 대기(선취매 명당)", "상단 거래량 점화 초기"
    elif age is not None and age <= 3:
        status, stage = "👀 관심 관찰(에너지 축적)", "20일선 돌파 초기"
    else:
        status, stage = "👀 관심 관찰(에너지 축적)", "추세 확인/수렴 관찰"

    atr_series = _wilder_atr(h, l, c, 14)
    atr = float(atr_series.iloc[-1]) if len(atr_series) and pd.notna(atr_series.iloc[-1]) else 0.0
    if not np.isfinite(atr) or atr <= 0:
        atr = float((h - l).tail(14).mean())
    trade_plan = calculate_trade_plan(now, atr, l, h, confirm_i, confirm_age, walk)
    volume_wait_reason = _volume_wait_reason(len(c) - 1, relvol, ret, clv, wick, events, near)
    confirm_rv = float(relvol.iloc[confirm_i]) if confirm_i is not None and pd.notna(relvol.iloc[confirm_i]) else None

    # Anchored VWAP (돌파 확인봉 우선 -> 20일선 돌파봉 -> 최근 60일 저점봉)
    if confirm_i is not None:
        anchor_i = confirm_i
        anchor_label = f"확인봉({df.index[anchor_i].strftime('%Y-%m-%d')})"
    elif cross_i is not None:
        anchor_i = cross_i
        anchor_label = f"20선돌파({df.index[anchor_i].strftime('%Y-%m-%d')})"
    else:
        anchor_i = int(len(c) - 60 + int(np.argmin(l.iloc[-60:].to_numpy())))
        anchor_label = f"60일저점({df.index[anchor_i].strftime('%Y-%m-%d')})"
    avwap_series = _compute_anchored_vwap(h, l, c, v, anchor_i)
    avwap_now = float(avwap_series.iloc[-1]) if pd.notna(avwap_series.iloc[-1]) else None
    avwap_gap = round((now / avwap_now - 1.0) * 100.0, 2) if (avwap_now is not None and avwap_now > 0) else None

    def fmt(z):
        return "-" if z is None or not np.isfinite(z) else f"{z:.2f}"

    details = [
        {"항목": "① 추세·이평선 구조 (18)", "현재 수치": f"20선위 {above} · 3일연속 {bool(above_series.tail(3).all())} · 20선상승 {rising} · 60선정배열 {mid_aligned}", "배점 기준": "위4 · 3일유지4 · 20선상승5 · 60선정배열5", "배점": 18, "확인배점": 18, "획득": f"+{s1}"},
        {"항목": "② 볼린저 위치·워킹 %B (14)", "현재 수치": f"%B {pct:.1f}% · 상단상승 {upper_rising} · 워킹 {walk}", "배점 기준": "%B 위치(8) + 상단상승(3) + 워킹유지(3)", "배점": 14, "확인배점": 14, "획득": f"+{s2}"},
        {"항목": "③ 변동성 압축·대칭확장 (13)", "현재 수치": f"최소상단폭 {base_gap:.2f}% · 120일백분위 {percentile:.1f}% · 대칭확장(악어입) {sym_expand}", "배점 기준": "압축응축(8) + 상향확장(3) + 하단동시확장(2)", "배점": 13, "확인배점": 13, "획득": f"+{s3}"},
        {"항목": "④ 거래량·돌파·종가 (20)", "현재 수치": f"돌파 {fmt(cross_rv)}배 / 확인봉 {fmt(confirm_rv)}배 / 오늘 {rv:.2f}배 / 3일 {ratio:.2f}배 / 상승비중 {up_share:.0f}%", "배점 기준": "돌파4 · 확인봉6 · 3일4 · 상승비중3 · 종가3", "배점": 20, "확인배점": 20, "획득": f"+{s4}"},
        {"항목": "⑤ 모멘텀 MACD·RSI (5)", "현재 수치": f"MACD히스토 {hist.iloc[-1]:.2f} (GC {gc}) · RSI {r:.1f}", "배점 기준": "MACD(3) + RSI건전구간(2)", "배점": 5, "확인배점": 5, "획득": f"+{s5}"},
        {"항목": "⑥ 개별종목 상대강도 RS (5)", "현재 수치": "유니버스 집계 후 반영", "배점 기준": "20일 수익률 vs 추적유니버스 초과수익(+5/+2/0%p)", "배점": 5, "확인배점": 0, "획득": "집계 대기"},
        {"항목": "⑦ 외인·기관 수급 (15)", "현재 수치": inv.get("수급상태", "수급 미확인"), "배점 기준": "거래량 대비 외인·기관 순매수 강도+지속일", "배점": 15, "확인배점": 15 if inv_ok else 0, "획득": f"+{s7_temp}" if inv_ok else "미확인 (환산 제외)"},
        {"항목": "⑧ 섹터·미국 동력 (10)", "현재 수치": "국내 섹터 순환(6) + 검증된 신규 미국 세션(4)", "배점 기준": "국내 섹터(6) + 미국 시차 검증·미반영 세션(4)", "배점": 10, "확인배점": 0, "획득": "수급 집계 후 반영"},
        {"항목": "⑨ 단기 과열 감점 (-15)", "현재 수치": f"20선 이격 {dist:+.2f}% / 5일 등락 {r5:+.2f}%", "배점 기준": "이격8%↑(-5)·12%↑(-10) / 5일15%↑(-5)", "배점": -15, "확인배점": "감점 항목", "획득": f"{s9_pen}" if s9_pen < 0 else "0"},
    ]

    chart = pd.DataFrame({
        "date": df.index.strftime("%Y-%m-%d"),
        "open": o, "high": h, "low": l, "close": c, "volume": v,
        "ma20": ma, "bb_up": up, "bb_lo": lo, "avwap": avwap_series,
    }).tail(history_len)

    metrics = {
        "섹터": sector, "종목코드": ticker, "종목명": name, "현재가": int(now),
        "1일등락_%": round(r1, 2), "5일등락_%": round(r5, 2), "20일등락_%": round(r20, 2),
        "거래대금_억": round(now * v.iloc[-1] / 1e8, 1),
        "20일선위": "O" if above else "X", "60일선정배열": "O" if mid_aligned else "X",
        "20일선이격_%": round(dist, 2), "상단이격_%": round(gap, 2),
        "돌파경과일": age, "볼린저_%B": round(pct, 1) if nonflat else None,
        "스퀴즈백분위_%": round(percentile, 1), "대칭확장": sym_expand, "RSI_14": round(r, 1),
        "거래량배수": round(ratio, 2), "당일거래량배수": round(rv, 2),
        "최초상단거래량배수": first_rv,
        "확인거래량배수": float(relvol.iloc[confirm_i]) if confirm_i is not None else None,
        "거래량확인경과일": confirm_age, "상승거래량비중_%": round(up_share, 1),
        "밴드워킹": walk, "거래량확인": confirm_i is not None, "상승단계": stage,
        "수급상태": inv.get("수급상태", "수급 미확인"), "수급점수": inv.get("수급점수"), "수급방향": inv.get("수급방향"),
        "외인3일": inv.get("외인3일"), "기관3일": inv.get("기관3일"),
        **trade_plan,
        "AVWAP기준일": anchor_label,
        "AVWAP현재가": int(round(avwap_now)) if avwap_now is not None else None,
        "AVWAP이격_%": avwap_gap,
        "거래량확인기준": "상대거래량 1.5배 이상 + 양봉 + 종가 위치 65% 이상 + 윗꼬리 35% 이하",
        "거래량대기이유": volume_wait_reason,
        "확인봉거래량배수": confirm_rv,
        "가격패턴충족": bool(above and rising and near and confirm_age is not None and not reject and not over and (walk or confirm_age <= 3)),
        "기술점수70": tech_70, "기술점수75": tech_70, "기술환산점수": tech_100,
        "개별RS점수5": None, "종목RS20_%p": None, "종목RS5_%p": None, "종목RS등급": "미확인",
        "수급점수15": s7_temp if inv_ok else None, "섹터점수10": None, "과열감점": s9_pen,
        "점수체계버전": "V8.6_SINGLE_100", "점수커버리지_점": 70,
        "점수커버리지_%": 70.0, "점수기준범위": "기술 70/70 기준 임시 환산 (RS·수급·섹터 반영 전)",
        "점수확인범위": "기술 70/70 · 개별RS·수급·섹터·미국은 집계 후 반영",
        "패턴점수": prelim_score, "상태분류": status, "점수상세": details,
        "데이터상태": "가격 정상 / 수급 원천 확인" if inv_ok else "가격 정상 / 수급 미확인",
        "기준일": df.index[-1].strftime("%Y-%m-%d"), "가격출처": source,
        "기술패턴환산점수": tech_100,
    }
    metrics.update({k: inv.get(k) for k in ("외인1일", "기관1일", "외인5일", "기관5일", "외인순매수일수", "기관순매수일수", "수급기준일", "수급일자목록", "수급지연거래일", "수급출처", "순매수일수", "수급응답최신일", "수급응답행수", "수급완전행수", "수급조회경로", "수급오류요약", "수급가격일자샘플", "수급응답일자샘플")})
    return metrics, chart.to_dict(orient="records")


def backtest_history(item, df, cost_pct=0.33, min_score=65, max_gap=5, horizons=(1, 3, 5, 10)):
    """기술 패턴(70점 환산 + 과열감점 + 리스크필터) 기반 단기 스윙 검증 & 1R 배수 기록."""
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")]
    out = []
    skipped = 0
    opportunities = 0
    last_signal = -100
    for i in range(143, len(df) - max(horizons)):
        r, _ = score_kr_history(item, df.iloc[max(0, i - 179) : i + 1], missing_investor(), "historical")
        if r.get("패턴점수") is None:
            continue
        eff_tech = max(0.0, float(r.get("기술환산점수", 0)) + float(r.get("과열감점") or 0))
        if not (r.get("가격패턴충족") and eff_tech >= min_score):
            continue
        if r.get("손절폭경고") or r.get("리스크상태") == "보상 여력 부족":
            continue
        if i - last_signal < max(horizons):
            continue
        opportunities += 1
        last_signal = i
        prev = float(df["종가"].iloc[i])
        entry = float(df["시가"].iloc[i + 1])
        gap = (entry / prev - 1) * 100
        entry_row = df.iloc[i + 1]
        if not np.isfinite(entry) or entry <= 0 or gap > max_gap or entry_row["거래량"] <= 0 or (gap >= 29 and entry_row["고가"] == entry):
            skipped += 1
            continue

        # 초기 설정 손절폭(1R, %) — 최소 1.0% 하한
        raw_stop_pct = abs(float(r.get("손절_%") or 3.0))
        risk_1r_pct = max(1.0, raw_stop_pct)
        row = {
            "종목코드": item[1], "종목명": item[3],
            "신호일": str(df.index[i].date()), "진입일": str(df.index[i + 1].date()),
            "기술점수_100": round(eff_tech, 1), "진입가": entry, "갭_%": round(gap, 2),
            "초기리스크_1R_%": round(risk_1r_pct, 2), "비용_R": round(cost_pct / risk_1r_pct, 3),
            "상단이격_%": r.get("상단이격_%"), "거래량배수": r.get("확인거래량배수"),
        }
        for h in horizons:
            end = df.iloc[i + h]
            end_price = float(end["종가"])
            if not np.isfinite(end_price) or end_price <= 0 or end["거래량"] <= 0:
                row[f"{h}일순수익_%"] = None
                row[f"{h}일_R"] = None
                continue
            net_ret = (end_price / entry - 1) * 100 - cost_pct
            row[f"{h}일순수익_%"] = round(net_ret, 4)
            row[f"{h}일_R"] = round(net_ret / risk_1r_pct, 4)
        out.append(row)
    return out, {"신호": opportunities, "진입제외": skipped, "거래": len(out), "일봉수": len(df)}


def summarize_backtest(rows, horizons=(1, 3, 5, 10)):
    """단순 승률 외 R-배수 순기댓값(E_R), 누적 Net R, 손익분기 승률(p_BE) 산출."""
    df = pd.DataFrame(rows)
    out = []
    for h in horizons:
        s = pd.to_numeric(df.get(f"{h}일순수익_%", pd.Series(dtype=float)), errors="coerce").dropna()
        r_vals = pd.to_numeric(df.get(f"{h}일_R", pd.Series(dtype=float)), errors="coerce").dropna()
        n = len(s)
        if not n:
            out.append({
                "보유일": h, "표본": 0, "평균순수익_%": None, "중앙값_%": None,
                "승률_%": None, "손익분기승률_%": None, "평균승리_R": None,
                "순기댓값_E(R)": None, "누적_NetR": None, "최악거래_%": None,
            })
            continue
        win_rate = float((s > 0).mean())
        wins_r = r_vals[r_vals > 0]
        losses_r = r_vals[r_vals <= 0]
        avg_win_r = float(wins_r.mean()) if len(wins_r) else 0.0
        avg_loss_r = float(abs(losses_r.mean())) if len(losses_r) else 1.0
        # p_BE = AvgLoss / (AvgWin + AvgLoss)
        be_win_pct = (avg_loss_r / (avg_win_r + avg_loss_r) * 100.0) if (avg_win_r + avg_loss_r) > 0 else None
        expectancy_r = float(r_vals.mean()) if len(r_vals) else None
        net_r = float(r_vals.sum()) if len(r_vals) else None
        out.append({
            "보유일": h, "표본": n,
            "평균순수익_%": round(float(s.mean()), 3),
            "중앙값_%": round(float(s.median()), 3),
            "승률_%": round(win_rate * 100.0, 2),
            "손익분기승률_%": round(be_win_pct, 1) if be_win_pct is not None else None,
            "평균승리_R": round(avg_win_r, 2),
            "순기댓값_E(R)": round(expectancy_r, 3) if expectancy_r is not None else None,
            "누적_NetR": round(net_r, 2) if net_r is not None else None,
            "최악거래_%": round(float(s.min()), 3),
        })
    return out


def run_backtest(items, cost_pct=0.33, min_score=65, max_gap=5):
    rows = []
    report = []
    for item in items[:10]:
        df = completed_daily_bars(fetch_naver_ohlcv(item[1], count=520))
        if df is None or len(df) < 155:
            report.append({"종목코드": item[1], "상태": "데이터 부족"})
            continue
        trades, stats = backtest_history(item, df, cost_pct, min_score, max_gap)
        rows.extend(trades)
        report.append({"종목코드": item[1], "상태": "완료", **stats})
    return {"trades": rows, "summary": summarize_backtest(rows), "coverage": report}
