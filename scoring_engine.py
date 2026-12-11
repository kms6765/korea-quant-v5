# -*- coding: utf-8 -*-
"""
Korea Quant V8.6.4 — Scoring, Market-Cap Accumulation, Risk & Backtest Engine
세부 배점 (100점 체계):
  ① 추세·이평선 구조 (20)
  ② 볼린저·스퀴즈 통합 (10)
  ③ 거래량·돌파·종가품질 (15)
  ④ 거래대금·시총대비 매집 패턴 (15) — 시총 규모별 회전율 임계치 + 초기구간 양봉 흡수 탐지
  ⑤ 개별종목 상대강도 RS (5)
  ⑥ 개별종목 외인·기관 수급 (15)
  ⑦ 미국·국내 섹터 통합 연계 (20: 미국 선행 12[미장 마감 후 반영] + 국내 섹터 8)
  ⑧ 단기 과열 감점 (0 ~ -15)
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


def mcap_turnover_thresholds(mcap_eok: float) -> tuple[str, float, float, float]:
    """시총 규모별 매집 판단 회전율 기준 (구분, 1일기본%, 1일강력%, 3일누적%)."""
    if mcap_eok >= 100_000.0:  # 시총 10조 원 이상 (대형주)
        return "대형(10조↑)", 1.0, 2.0, 2.5
    if mcap_eok >= 10_000.0:   # 시총 1조~10조 원 (중형주)
        return "중형(1~10조)", 2.0, 4.0, 5.0
    return "소형(1조 미만)", 3.0, 6.0, 8.0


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
        "패턴점수": None, "기술점수60": None, "기술점수70": None, "기술점수75": None, "기술환산점수": None,
        "거래대금매집점수15": None, "시총_억": None, "시총규모": "미확인",
        "시총대비대금1일_%": None, "시총대비대금3일최대_%": None, "시총대비대금3일누적_%": None,
        "시총대비기준_%": None, "거래대금3일배수": None, "매집패턴": "미확인", "매집포착": False,
        "개별RS점수5": None, "종목RS20_%p": None, "종목RS5_%p": None, "종목RS등급": "미확인",
        "수급점수15": None, "섹터점수20": None, "섹터점수10": None, "과열감점": 0,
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
        "점수체계버전": "V8.6.4_SINGLE_100", "섹터점수확인배점": 0,
        "점수커버리지_점": 0, "점수커버리지_%": 0.0,
        "점수기준범위": "산정 불가", "점수확인범위": "가격 데이터 미확인",
        "데이터상태": reason, "점수상세": [],
    }, []


def analyze_kr_item(item):
    try:
        _, ticker, suffix, _ = item
        now = datetime.now(KST)
        with _NAVER_SEMAPHORE:
            df = completed_daily_bars(fetch_naver_ohlcv(ticker, count=800), now)
        source = "Naver"
        if df is None or len(df) < 750:
            backup = completed_daily_bars(fetch_yahoo_ohlcv_backup(ticker, suffix), now)
            if backup is not None and (df is None or (len(backup) > len(df) and backup.index[-1] >= df.index[-1])):
                df, source = backup, "Yahoo"
        if df is None or len(df) < 144:
            return unavailable(item, "확정 일봉 144개 미만/조회 실패")
        if (pd.Timestamp(now.date()) - df.index[-1]).days > 7:
            return unavailable(item, "가격 데이터 7일 초과 지연")
        with _NAVER_SEMAPHORE:
            inv = fetch_naver_investor_3d(ticker, df.index)
        df = df.tail(800)
        row, chart = score_kr_history(item, df.tail(180), inv, source, history_len=180)
        row["장기일봉수"] = len(df)
        row["장기일봉시작일"] = str(df.index[0].date())
        row["장기일봉목표충족"] = len(df) >= 750
        if chart and len(df) > 180:
            older = [{"date": str(d.date()), "open": float(r.get("시가",np.nan)), "high": float(r.get("고가",np.nan)), "low": float(r.get("저가",np.nan)), "close": float(r["종가"]), "volume": float(r["거래량"])}
                     for d, r in df.iloc[:-180].iterrows()]
            chart = older + chart
        return row, chart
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
    """확정 종가 기준 위험 시나리오 + KRX 7단계 호가경계 및 1R 대비 비용 비중 점검."""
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
    """V8.6.4 단일 100점 정밀 채점 엔진:
    ① 추세 20 + ② 볼린저·스퀴즈 10 + ③ 거래량 15 + ④ 거래대금·시총대비 매집 15 (= 기본 60점)
    + ⑤ 개별RS 5 + ⑥ 개별수급 15 + ⑦ 미국·국내 섹터 통합연계 20 (미국12[미장마감후]+국내8)
    + ⑧ 단기 과열 감점 (0 ~ -15점).
    """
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
    turnover_eok = (c * v) / 1e8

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
    sym_expand = bool(expanding and lo.iloc[-1] < lo.iloc[-2])
    reject = bool(h.iloc[-1] >= up.iloc[-1] and (pct < 80 or (wick.iloc[-1] >= 0.5 and clv.iloc[-1] < 0.5)))

    # =========================================================================
    # ① 추세·이평선 구조 (20점: 20선위 5 + 3일연속 5 + 20선상승 5 + 60선정배열 5)
    # =========================================================================
    if not above:
        s1 = 0
    else:
        s1 = 5 + 5 * int(above_series.tail(3).all()) + 5 * int(rising) + 5 * int(mid_aligned)

    # =========================================================================
    # ② 볼린저·스퀴즈 통합 (10점: %B위치·워킹 5 + 스퀴즈응축·악어입대칭확장 5)
    # =========================================================================
    base_gap = float((width.tail(5) / 2).min())
    q20 = width.shift(1).rolling(120).quantile(0.2)
    q40 = width.shift(1).rolling(120).quantile(0.4)
    squeezed = bool((width.tail(5) <= q20.tail(5)).any())
    ref = width.iloc[-121:-1]
    percentile = float((ref <= width.iloc[-1]).mean() * 100)
    if not nonflat:
        s2 = 0
    else:
        s2_pb = (3 if 80 <= pct <= 112 else (2 if (65 <= pct < 80 or (pct > 112 and dist <= 6.0)) else (1 if 50 <= pct < 65 else 0)))
        s2_walk = int(near and upper_rising) + int(walk)
        s2_sqz = 3 if (squeezed or base_gap <= 3.5) else (2 if (base_gap <= 5.5 or width.iloc[-1] <= q40.iloc[-1]) else (1 if base_gap <= 8.0 else 0))
        s2_exp = (2 if sym_expand else (1 if expanding else 0)) if (s2_sqz >= 2 and above) else 0
        s2 = min(10, s2_pb + s2_walk + s2_sqz + s2_exp)

    # =========================================================================
    # ③ 거래량·돌파·종가품질 (15점: 돌파3 + 확인봉5 + 3일배수3 + 상승비중2 + 종가2)
    # =========================================================================
    def rv_score(val_r, mx):
        if val_r is None or not np.isfinite(val_r):
            return 0
        return mx if val_r >= 2.0 else round(mx * 0.75) if val_r >= 1.5 else round(mx * 0.4) if val_r >= 1.2 else 0

    ratio = float(v.tail(3).mean() / v.iloc[-23:-3].mean())
    up_share = float(v.tail(3)[ret.tail(3) > 0].sum() / max(1.0, v.tail(3).sum()) * 100)
    v_cross = rv_score(cross_rv, 3) if (age is not None and age <= 20 and ret.iloc[cross_i] > 0) else 0
    v_upper = rv_score(float(relvol.iloc[confirm_i]), 5) if confirm_i is not None else 0
    v_ratio = 3 if ratio >= 1.5 else (2 if ratio >= 1.2 else (1 if ratio >= 1.0 else 0))
    v_up = (2 if up_share >= 65 else (1 if up_share >= 55 else 0)) if ratio >= 1.0 else 0
    v_close = 2 if (ret.iloc[-1] > 0 and clv.iloc[-1] >= 0.7 and wick.iloc[-1] <= 0.3) else (1 if (ret.iloc[-1] > 0 and clv.iloc[-1] >= 0.5) else 0)
    s3 = int(min(15, v_cross + v_upper + v_ratio + v_up + v_close))

    # =========================================================================
    # ④ 거래대금·시총대비 매집 패턴 (15점: 유동성3 + 시총대비회전율6 + 매집품질6)
    # =========================================================================
    turn_1d = float(turnover_eok.iloc[-1])
    turn_3d_sum = float(turnover_eok.tail(3).sum())
    turn_3d_max = float(turnover_eok.tail(3).max())
    turn_3d_avg = float(turnover_eok.tail(3).mean())
    turn_base20 = float(turnover_eok.iloc[-23:-3].mean())
    turn_ratio = float(turn_3d_avg / max(1e-6, turn_base20))
    turn_up_share = float(turnover_eok.tail(3)[ret.tail(3) > 0].sum() / max(1e-6, turn_3d_sum) * 100.0)

    mcap_raw = inv.get("시총_억")
    mcap_eok = float(mcap_raw) if (mcap_raw is not None and pd.notna(mcap_raw) and float(mcap_raw) > 0) else None

    s4_liq = 3 if turn_1d >= 500.0 else (2 if turn_1d >= 200.0 else (1 if turn_1d >= 100.0 else 0))

    mcap_tier = "시총미확인"
    turn_mcap_1d = turn_mcap_3d_max = turn_mcap_3d_sum = base_th = None
    mcap_hit = False
    if mcap_eok is not None:
        mcap_tier, base_th, strong_th, sum_th = mcap_turnover_thresholds(mcap_eok)
        turn_mcap_1d = round(turn_1d / mcap_eok * 100.0, 2)
        turn_mcap_3d_max = round(turn_3d_max / mcap_eok * 100.0, 2)
        turn_mcap_3d_sum = round(turn_3d_sum / mcap_eok * 100.0, 2)
        if turn_mcap_3d_max >= strong_th or turn_mcap_3d_sum >= sum_th * 1.5:
            s4_rot = 6
            mcap_hit = True
        elif turn_mcap_3d_max >= base_th or turn_mcap_3d_sum >= sum_th:
            s4_rot = 4
            mcap_hit = True
        elif turn_mcap_3d_max >= base_th * 0.6 or turn_mcap_3d_sum >= sum_th * 0.6:
            s4_rot = 2
        else:
            s4_rot = 0
    else:
        # 백테스트 등 과거 시총이 없을 때의 대금 증가율 대체 채점
        s4_rot = 6 if turn_ratio >= 2.5 else (4 if turn_ratio >= 1.8 else (2 if turn_ratio >= 1.3 else 0))

    in_accum_zone = bool(-2.0 <= dist <= 8.5 and r5 <= 15.0)
    money_surge = bool(mcap_hit or turn_ratio >= 1.5)
    good_absorb = bool(turn_up_share >= 60.0 and wick.iloc[-1] <= 0.42)
    high_dist_risk = bool(dist > 10.0 and (mcap_hit or turn_ratio >= 2.0))
    inv_pos = (inv.get("수급방향") or 0) > 0

    if high_dist_risk:
        s4_pat = 0
        accum_label = "⚠️ 고점 대량거래(분산 주의)"
        accum_detected = False
    else:
        s4_pat = (
            (2 if (in_accum_zone and money_surge) else 0)
            + (2 if (good_absorb and money_surge) else 0)
            + (2 if (above and turn_ratio >= 1.5 and (clv.iloc[-1] >= 0.55 or turn_up_share >= 70.0)) else 0)
        )
        if mcap_hit and in_accum_zone and good_absorb and inv_pos:
            accum_label = "🔥 시총대비 강매집 포착"
            accum_detected = True
        elif mcap_hit and in_accum_zone and good_absorb:
            accum_label = "🧲 시총대비 매집 패턴"
            accum_detected = True
        elif money_surge and in_accum_zone and turn_up_share >= 60.0:
            accum_label = "👀 자금 유입·매집 관찰"
            accum_detected = True
        else:
            accum_label = "특이 매집 없음"
            accum_detected = False

    s4 = int(min(15, s4_liq + s4_rot + s4_pat))

    # 보조 RSI (과열 필터용)
    rsi = wilder_rsi(c)
    r = float(rsi.iloc[-1])

    tech_60 = int(s1 + s2 + s3 + s4)
    tech_100 = round(tech_60 / 60.0 * 100.0, 1)

    # ⑥ 개별종목 외인·기관 수급 (15점 만점 — attach_supply_to_targets에서 정밀 재산정)
    inv_ok = inv.get("수급점수") is not None and pd.notna(inv.get("수급점수"))
    s6_temp = round(float(inv["수급점수"]) / 10.0 * 15.0, 1) if inv_ok else 0.0

    # ⑧ 단기 과열 브레이크 감점 (0 ~ -15점)
    pen_dist = -10 if dist > 12.0 else (-5 if dist > 8.0 else 0)
    pen_r5 = -5 if r5 > 15.0 else 0
    s8_pen = int(pen_dist + pen_r5)

    avail_base = 60.0 + (15.0 if inv_ok else 0.0)
    raw_avail = tech_60 + (s6_temp if inv_ok else 0.0)
    prelim_score = round(float(np.clip(raw_avail / avail_base * 100.0 + s8_pen, 0.0, 100.0)), 1)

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

    mcap_disp = (
        f"시총 {mcap_eok:,.0f}억({mcap_tier}) · 1일 {turn_mcap_1d:.2f}% / 3일최대 {turn_mcap_3d_max:.2f}% (기준 {base_th:.1f}%↑) · 대금 {turn_1d:,.0f}억({turn_ratio:.2f}배) · {accum_label}"
        if mcap_eok is not None
        else f"시총 미확인 · 당일대금 {turn_1d:,.0f}억(3일 {turn_ratio:.2f}배) · {accum_label}"
    )

    details = [
        {"항목": "① 추세·이평선 구조 (20)", "현재 수치": f"20선위 {above} · 3일연속 {bool(above_series.tail(3).all())} · 20선상승 {rising} · 60선정배열 {mid_aligned}", "배점 기준": "위5 · 3일유지5 · 20선상승5 · 60선정배열5", "배점": 20, "확인배점": 20, "획득": f"+{s1}"},
        {"항목": "② 볼린저·스퀴즈 통합 (10)", "현재 수치": f"%B {pct:.1f}% · 워킹 {walk} · 120일폭 {percentile:.1f}% · 악어입확장 {sym_expand}", "배점 기준": "%B·워킹(5) + 스퀴즈응축·악어입확장(5)", "배점": 10, "확인배점": 10, "획득": f"+{s2}"},
        {"항목": "③ 거래량·돌파·종가 (15)", "현재 수치": f"돌파 {fmt(cross_rv)}배 / 확인봉 {fmt(confirm_rv)}배 / 3일 {ratio:.2f}배 / 상승비중 {up_share:.0f}%", "배점 기준": "돌파3 · 확인봉5 · 3일3 · 상승비중2 · 종가2", "배점": 15, "확인배점": 15, "획득": f"+{s3}"},
        {"항목": "④ 거래대금·시총대비 매집 (15)", "현재 수치": mcap_disp, "배점 기준": "유동성(3) + 시총대비회전율(6) + 초기구간양봉매집(6)", "배점": 15, "확인배점": 15, "획득": f"+{s4}"},
        {"항목": "⑤ 개별종목 상대강도 RS (5)", "현재 수치": "유니버스 집계 후 반영", "배점 기준": "20일 수익률 vs 추적유니버스 초과수익(+5/+2/0%p)", "배점": 5, "확인배점": 0, "획득": "집계 대기"},
        {"항목": "⑥ 외인·기관 수급 (15)", "현재 수치": inv.get("수급상태", "수급 미확인"), "배점 기준": "거래량 대비 외인·기관 순매수 강도+지속일", "배점": 15, "확인배점": 15 if inv_ok else 0, "획득": f"+{s6_temp}" if inv_ok else "미확인 (환산 제외)"},
        {"항목": "⑦ 미국·국내 섹터 통합연계 (20)", "현재 수치": "미국 시차 선행(12, 유효 신호 반영) + 국내 섹터(8)", "배점 기준": "미국 선행 12점(시차검증·유효 기간) + 국내 섹터 8점", "배점": 20, "확인배점": 0, "획득": "수급·미장 집계 후 반영"},
        {"항목": "⑧ 단기 과열 감점 (-15)", "현재 수치": f"20선 이격 {dist:+.2f}% / 5일 등락 {r5:+.2f}% / RSI {r:.1f}", "배점 기준": "이격8%↑(-5)·12%↑(-10) / 5일15%↑(-5)", "배점": -15, "확인배점": "감점 항목", "획득": f"{s8_pen}" if s8_pen < 0 else "0"},
    ]

    chart = pd.DataFrame({
        "date": df.index.strftime("%Y-%m-%d"),
        "open": o, "high": h, "low": l, "close": c, "volume": v,
        "ma20": ma, "bb_up": up, "bb_lo": lo, "avwap": avwap_series,
    }).tail(history_len)

    metrics = {
        "섹터": sector, "종목코드": ticker, "종목명": name, "현재가": int(now),
        "1일등락_%": round(r1, 2), "5일등락_%": round(r5, 2), "20일등락_%": round(r20, 2),
        "거래대금_억": round(turn_1d, 1),
        "시총_억": mcap_eok, "시총규모": mcap_tier,
        "시총대비대금1일_%": turn_mcap_1d,
        "시총대비대금3일최대_%": turn_mcap_3d_max,
        "시총대비대금3일누적_%": turn_mcap_3d_sum,
        "시총대비기준_%": base_th,
        "거래대금3일배수": round(turn_ratio, 2),
        "거래대금상승비중_%": round(turn_up_share, 1),
        "거래대금매집점수15": s4,
        "매집패턴": accum_label,
        "매집포착": bool(accum_detected),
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
        "기술점수60": tech_60, "기술점수70": tech_60, "기술점수75": tech_60, "기술환산점수": tech_100,
        "개별RS점수5": None, "종목RS20_%p": None, "종목RS5_%p": None, "종목RS등급": "미확인",
        "수급점수15": s6_temp if inv_ok else None, "섹터점수20": None, "섹터점수10": None, "과열감점": s8_pen,
        "점수체계버전": "V8.6.4_SINGLE_100", "점수커버리지_점": 60,
        "점수커버리지_%": 60.0, "점수기준범위": "기술·자금 60/60 기준 임시 환산 (RS·수급·섹터 반영 전)",
        "점수확인범위": "기술·자금 60/60 · 개별RS·수급·미국·국내 섹터연계는 집계 후 반영",
        "패턴점수": prelim_score, "상태분류": status, "점수상세": details,
        "데이터상태": "가격 정상 / 수급 원천 확인" if inv_ok else "가격 정상 / 수급 미확인",
        "기준일": df.index[-1].strftime("%Y-%m-%d"), "가격출처": source,
        "기술패턴환산점수": tech_100,
    }
    metrics.update({k: inv.get(k) for k in ("외인1일", "기관1일", "외인5일", "기관5일", "외인10일", "기관10일", "외인순매수일수", "기관순매수일수", "수급기준일", "수급일자목록", "수급지연거래일", "수급출처", "순매수일수", "수급응답최신일", "수급응답행수", "수급완전행수", "수급조회경로", "수급오류요약", "수급가격일자샘플", "수급응답일자샘플")})
    return metrics, chart.to_dict(orient="records")


def backtest_history(item, df, cost_pct=0.33, min_score=65, max_gap=5, horizons=(1, 3, 5, 10)):
    """기술·자금 패턴(60점 환산 + 과열감점 + 리스크필터) 기반 단기 스윙 검증 & 1R 배수 기록."""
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
