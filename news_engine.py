# -*- coding: utf-8 -*-
"""
Korea Quant V8.6.0 — News & Event Engine Module
네이버증권 주요뉴스, 국내 정책·미국 증시 RSS, 한글 번역, 뉴스·정책 이벤트 방향 판정.
독립 캐시(fetch_all_news_bundle)를 지원해 시세 재스캔 속도를 높입니다.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import unescape as html_unescape
import re
import threading
import time
from email.utils import parsedate_to_datetime
import urllib.parse
import xml.etree.ElementTree as ET

import pandas as pd

from data_fetcher import http_get
from universe import (
    EXTRA_POLICY,
    EXTRA_US_NEWS,
    KR_MAIN_HOT_KW,
    KR_MAIN_QUERIES,
    KR_NOISE_KW,
    KR_POLICY_HOT_KW,
    KR_POLICY_QUERIES,
    KR_TIER1_PRESS,
    KST,
    NEG,
    POS,
    SECTOR_TERMS,
    UNCERTAIN,
    US_HOT_KW,
    US_NEWS_QUERIES,
    US_NOISE_PRESS,
    US_TIER1_PRESS,
)


def translate_en_to_ko(text: str) -> str:
    if not text:
        return ""
    try:
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl=en&tl=ko&dt=t&q={urllib.parse.quote(text)}"
        )
        r = http_get(url, timeout=(2, 3.5))
        if r.ok:
            data = r.json()
            translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
            if translated:
                return translated.strip()
    except Exception:
        pass
    return text


def _split_title_press(raw_title: str, default_press: str = "-") -> tuple[str, str]:
    t = re.sub(r"\s+", " ", (raw_title or "")).strip()
    if " - " in t:
        head, tail = t.rsplit(" - ", 1)
        if 1 <= len(tail.strip()) <= 30:
            return head.strip(), tail.strip()
    return t, default_press


def _norm_news_key(title: str) -> str:
    clean = re.sub(r"\[[^\]]*\]", "", title or "")
    clean = re.sub(r"[^0-9A-Za-z가-힣]+", "", clean).lower()
    return clean[:16]


def _detect_kr_sector(title: str) -> str:
    low = (title or "").lower()
    for sec, terms in SECTOR_TERMS.items():
        if any(k in low for k in terms):
            return sec
    return "증시전체"


class NewsRows(list):
    """List-compatible news result carrying source-level diagnostics."""
    def __init__(self, values=(), diagnostics=None):
        super().__init__(values)
        self.diagnostics = list(diagnostics or [])


def _news_diag(source, query, status, raw_count=0, candidate_count=0, kept_count=0, detail=""):
    return {
        "출처": str(source), "검색어": str(query), "상태": str(status),
        "원시항목": int(raw_count or 0), "필터후후보": int(candidate_count or 0),
        "최종수집": int(kept_count or 0), "상세": str(detail)[:240],
    }


def fetch_naver_finance_main_news(limit: int = 15) -> list[dict]:
    """네이버증권 주요뉴스 직접 수집 (모바일 API -> 웹 메인뉴스 백업), 출처별 진단 포함."""
    rows = NewsRows()
    diagnostics = []
    seen = set()
    api_urls = [
        "https://m.stock.naver.com/api/news/list?category=mainnews&pageSize=20",
        "https://m.stock.naver.com/front-api/news/list?category=mainnews&pageSize=20",
    ]
    for url in api_urls:
        try:
            r = http_get(url, timeout=(3, 5))
            if not r.ok:
                diagnostics.append(_news_diag("Naver Finance API", url.split("/")[3], "HTTP_ERROR", detail=f"HTTP {r.status_code}"))
                continue
            payload = r.json()
            items = payload if isinstance(payload, list) else (
                payload.get("items") or payload.get("datas") or payload.get("result") or []
            )
            before = len(rows)
            for it in items:
                if not isinstance(it, dict):
                    continue
                title = re.sub(r"<[^>]+>", "", str(it.get("tit") or it.get("title") or "")).strip()
                if not title or any(nk in title for nk in KR_NOISE_KW):
                    continue
                key = _norm_news_key(title)
                if not key or key in seen:
                    continue
                seen.add(key)
                press = str(it.get("ohnm") or it.get("officeName") or "네이버증권").strip()
                oid = str(it.get("oid") or it.get("officeId") or "").strip()
                aid = str(it.get("aid") or it.get("articleId") or "").strip()
                link = str(it.get("link") or it.get("url") or "").strip()
                if not link and oid and aid:
                    link = f"https://n.news.naver.com/mnews/article/{oid}/{aid}"
                dt_raw = str(it.get("dt") or it.get("datetime") or "").strip()
                if len(dt_raw) >= 12 and dt_raw[:12].isdigit():
                    pub = f"{dt_raw[:4]}-{dt_raw[4:6]}-{dt_raw[6:8]} {dt_raw[8:10]}:{dt_raw[10:12]}"
                else:
                    pub = dt_raw or datetime.now(KST).strftime("%Y-%m-%d %H:%M")
                sec = _detect_kr_sector(title)
                hits = [k for k in KR_MAIN_HOT_KW if k.lower() in title.lower()]
                rows.append({
                    "구분": "네이버증권 메인", "섹터": sec,
                    "중요도": "📌 메인시황" if sec == "증시전체" else "🔥 주도섹터",
                    "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                    "제목": title, "발행시각": pub,
                    "링크": link or "https://finance.naver.com/news/mainnews.naver",
                })
                if len(rows) >= limit:
                    break
            diagnostics.append(_news_diag(
                "Naver Finance API", url.split("/")[3],
                "OK" if len(rows) > before else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
                raw_count=len(items), candidate_count=len(items), kept_count=len(rows)-before,
                detail=f"HTTP {r.status_code}"
            ))
            if rows:
                rows.diagnostics = diagnostics
                return rows
        except Exception as exc:
            diagnostics.append(_news_diag("Naver Finance API", url.split("/")[3], rss_error_state(exc), detail=f"{type(exc).__name__}: {exc}"))

    try:
        r = http_get("https://finance.naver.com/news/mainnews.naver", timeout=(3, 5))
        if not r.ok:
            diagnostics.append(_news_diag("Naver Finance HTML", "mainnews.naver", "HTTP_ERROR", detail=f"HTTP {r.status_code}"))
        else:
            html = r.content.decode("euc-kr", errors="ignore")
            # Naver markup varies in attribute order, quote style and nested spans.
            # Parse the articleSubject container first, then its first anchor.
            subject_blocks = re.findall(
                r'<dd\b[^>]*class\s*=\s*["\'][^"\']*articleSubject[^"\']*["\'][^>]*>(.*?)</dd>',
                html, flags=re.IGNORECASE | re.DOTALL,
            )
            matches = []
            for block in subject_blocks:
                anchor = re.search(
                    r'<a\b[^>]*href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                    block, flags=re.IGNORECASE | re.DOTALL,
                )
                if anchor:
                    raw_title = re.sub(r"<[^>]+>", " ", anchor.group(2))
                    matches.append((anchor.group(1), html_unescape(raw_title)))
            before = len(rows)
            for href, raw_t in matches:
                title = re.sub(r"\s+", " ", raw_t).strip()
                if not title or any(nk in title for nk in KR_NOISE_KW):
                    continue
                key = _norm_news_key(title)
                if not key or key in seen:
                    continue
                seen.add(key)
                link = href if href.startswith("http") else f"https://finance.naver.com{href}"
                sec = _detect_kr_sector(title)
                hits = [k for k in KR_MAIN_HOT_KW if k.lower() in title.lower()]
                rows.append({
                    "구분": "네이버증권 메인", "섹터": sec,
                    "중요도": "📌 메인시황" if sec == "증시전체" else "🔥 주도섹터",
                    "언론사": "네이버증권", "키워드": ", ".join(hits[:4]) if hits else "-",
                    "제목": title, "발행시각": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
                    "링크": link,
                })
                if len(rows) >= limit:
                    break
            diagnostics.append(_news_diag(
                "Naver Finance HTML", "mainnews.naver",
                "OK" if len(rows) > before else ("EMPTY_AFTER_FILTER" if matches else ("SELECTOR_MISS" if html.strip() else "EMPTY_RESPONSE")),
                raw_count=len(matches), candidate_count=len(matches), kept_count=len(rows)-before,
                detail=f"HTTP {r.status_code}"
            ))
    except Exception as exc:
        diagnostics.append(_news_diag("Naver Finance HTML", "mainnews.naver", rss_error_state(exc), detail=f"{type(exc).__name__}: {exc}"))
    rows.diagnostics = diagnostics
    return rows

def fetch_kr_main_news() -> list[dict]:
    """네이버증권 주요뉴스 + 메이저 경제언론 증시 메인 헤드라인 통합 수집."""
    base_rows = fetch_naver_finance_main_news(limit=12)
    rows = NewsRows(base_rows, diagnostics=getattr(base_rows, "diagnostics", []))
    seen = {_norm_news_key(r["제목"]) for r in rows}

    for cat, query in KR_MAIN_QUERIES:
        url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=ko&gl=KR&ceid=KR:ko"
        try:
            response = rss_get(url, timeout=(3, 6))
            response.raise_for_status()
            root = ET.fromstring(response.content)
            items = root.findall(".//item")[:10]
            candidates = []
            for node in items:
                raw_title = (node.findtext("title") or "").strip()
                pub = (node.findtext("pubDate") or "").strip()
                link = (node.findtext("link") or "").strip()
                title, press = _split_title_press(raw_title, "경제뉴스")
                if not title or any(nk in title for nk in KR_NOISE_KW):
                    continue
                is_tier1 = any(p in press for p in KR_TIER1_PRESS)
                candidates.append((0 if is_tier1 else 1, title, press, pub, link))
            candidates.sort(key=lambda x: x[0])

            added = 0
            for _, title, press, pub, link in candidates:
                key = _norm_news_key(title)
                if not key or key in seen:
                    continue
                seen.add(key)
                sec = _detect_kr_sector(title)
                hits = [k for k in KR_MAIN_HOT_KW if k.lower() in title.lower()]
                rows.append({
                    "구분": cat, "섹터": sec,
                    "중요도": "📌 메인시황" if cat == "증시시황" else ("🔥 주도섹터" if hits else "주요뉴스"),
                    "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                    "제목": title, "발행시각": pub, "링크": link,
                })
                added += 1
                if added >= 4:
                    break
            rows.diagnostics.append(_news_diag(
                "Google News KR RSS", query,
                "OK" if added else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
                raw_count=len(items), candidate_count=len(candidates), kept_count=added,
                detail=f"HTTP {response.status_code}"
            ))
        except Exception as exc:
            rows.diagnostics.append(_news_diag("Google News KR RSS", query, rss_error_state(exc), detail=f"{type(exc).__name__}: {exc}"))
    return rows

_RSS_LOCK=threading.Lock()
_RSS_NEXT=0.0


def rss_get(url, timeout=(3,6)):
    global _RSS_NEXT
    for attempt in range(2):
        with _RSS_LOCK:
            time.sleep(max(0,_RSS_NEXT-time.monotonic()))
            _RSS_NEXT=time.monotonic()+0.75
        response=http_get(url,timeout=timeout)
        if response.status_code!=429 or attempt: return response
        raw=response.headers.get('Retry-After','1')
        try: delay=max(1.,float(raw))
        except (TypeError,ValueError):
            try: delay=max(1.,parsedate_to_datetime(raw).timestamp()-time.time())
            except Exception: delay=1.
        # Do not hold a scan for a long upstream rate-limit window.
        if delay>5: return response
        with _RSS_LOCK: _RSS_NEXT=max(_RSS_NEXT,time.monotonic()+delay)
    return response


def rss_error_state(exc):
    response=getattr(exc,'response',None)
    return 'RATE_LIMITED' if response is not None and response.status_code==429 else 'REQUEST_OR_PARSE_ERROR'


def fetch_us_news(item: tuple) -> list[dict]:
    sector, query = item
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
    rows = NewsRows()
    try:
        response = rss_get(url, timeout=(3, 6))
        response.raise_for_status()
        root = ET.fromstring(response.content)
        items = root.findall(".//item")[:10]
        candidates = []
        for node in items:
            raw_title = (node.findtext("title") or "").strip()
            pub = (node.findtext("pubDate") or "").strip()
            link = (node.findtext("link") or "").strip()
            title, press = _split_title_press(raw_title, "US Market")
            if not title or any(np_name.lower() in press.lower() for np_name in US_NOISE_PRESS):
                continue
            is_tier1 = any(tp.lower() in press.lower() for tp in US_TIER1_PRESS)
            candidates.append((0 if is_tier1 else 1, title, press, pub, link))
        candidates.sort(key=lambda x: x[0])

        limit = 5 if sector == "🇺🇸 미장 메인" else 3
        seen = set()
        for _, title, press, pub, link in candidates:
            key = _norm_news_key(title)
            if not key or key in seen:
                continue
            seen.add(key)
            hits = [k for k in US_HOT_KW if k in title.lower()]
            ko_title = translate_en_to_ko(title)
            rows.append({
                "섹터": sector,
                "긴급도": "📌 메인" if sector == "🇺🇸 미장 메인" else ("🔥 HOT" if hits else "일반"),
                "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                "한글제목": ko_title, "헤드라인": title,
                "발행시각": pub, "링크": link,
            })
            if len(rows) >= limit:
                break
        rows.diagnostics = [_news_diag(
            "Google News US RSS", query,
            "OK" if rows else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
            raw_count=len(items), candidate_count=len(candidates), kept_count=len(rows),
            detail=f"HTTP {response.status_code}"
        )]
    except Exception as exc:
        rows.diagnostics = [_news_diag("Google News US RSS", query, rss_error_state(exc), detail=f"{type(exc).__name__}: {exc}")]
    return rows


def fetch_kr_policy_news(item: tuple) -> list[dict]:
    theme, query = item
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=ko&gl=KR&ceid=KR:ko"
    rows = NewsRows()
    try:
        response = rss_get(url, timeout=(3, 6))
        response.raise_for_status()
        root = ET.fromstring(response.content)
        items = root.findall(".//item")[:10]
        candidates = []
        for node in items:
            raw_title = (node.findtext("title") or "").strip()
            pub = (node.findtext("pubDate") or "").strip()
            link = (node.findtext("link") or "").strip()
            title, press = _split_title_press(raw_title, "경제정책")
            if not title or any(nk in title for nk in KR_NOISE_KW):
                continue
            is_tier1 = any(p in press for p in KR_TIER1_PRESS)
            hits = [k for k in KR_POLICY_HOT_KW if k in title]
            candidates.append((0 if is_tier1 else 1, 0 if hits else 1, title, press, hits, pub, link))
        candidates.sort(key=lambda x: (x[0], x[1]))

        seen = set()
        for _, _, title, press, hits, pub, link in candidates:
            key = _norm_news_key(title)
            if not key or key in seen:
                continue
            seen.add(key)
            rows.append({
                "테마": theme, "중요도": "🏛️ 핵심정책" if hits else "정책동향",
                "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                "제목": title, "발행시각": pub, "링크": link,
            })
            if len(rows) >= 4:
                break
        rows.diagnostics = [_news_diag(
            "Google News KR Policy RSS", query,
            "OK" if rows else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
            raw_count=len(items), candidate_count=len(candidates), kept_count=len(rows),
            detail=f"HTTP {response.status_code}"
        )]
    except Exception as exc:
        rows.diagnostics = [_news_diag("Google News KR Policy RSS", query, rss_error_state(exc), detail=f"{type(exc).__name__}: {exc}")]
    return rows


def classify_event(title):
    t=title.lower()
    p=[x for x in POS if x in t]; n=[x for x in NEG if x in t]
    u=[x for x in UNCERTAIN if x in t]
    if (p and n) or u: return '방향 보류',0, p+n+u
    if n: return '부정 후보',-1,n
    if p: return '긍정 후보',1,p
    return '방향 미확인',0,[]


def _parse_news_pub_utc(raw_value):
    from email.utils import parsedate_to_datetime
    raw = str(raw_value or '').strip()
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            ts = pd.Timestamp(dt)
            if ts.tzinfo is None:
                ts = ts.tz_localize(KST)
            return ts.tz_convert('UTC')
    except Exception:
        pass
    try:
        ts = pd.to_datetime(raw, errors='coerce')
        if pd.isna(ts):
            return None
        if ts.tzinfo is None:
            ts = ts.tz_localize(KST)
        return ts.tz_convert('UTC')
    except Exception:
        return None


def build_event_signals(us_rows, policy_rows, asof=None):
    from collections import defaultdict
    now_ts = pd.Timestamp(asof or datetime.now(KST))
    if now_ts.tzinfo is None:
        now_ts = now_ts.tz_localize(KST)
    now = now_ts.tz_convert('UTC')
    events=[]; seen=set()
    for kind,rows in [('미국',us_rows),('정책',policy_rows)]:
        for r in rows:
            title=str(r.get('헤드라인') or r.get('제목') or '')
            pub = _parse_news_pub_utc(r.get('발행시각', ''))
            if pub is None:
                continue
            age = (now - pub).total_seconds() / 3600
            if not -0.25 <= age <= (48 if kind == '미국' else 72):
                continue
            age = max(0.0, age)
            normalized=re.sub(r'[^\w]+',' ',title.lower().rsplit(' - ',1)[0]).strip()
            if not normalized or normalized in seen: continue
            seen.add(normalized)
            clean=title.rsplit(' - ',1)[0].lower()
            sectors=[s for s,terms in SECTOR_TERMS.items() if any(k in clean for k in terms)]
            direction,sign,hits=classify_event(clean)
            # Multiple possible sectors or uncertain statements never receive an automatic directional score.
            value=sign*(2 if age<=24 else 1) if len(sectors)==1 else 0
            events.append({'구분':kind,'제목':r.get('한글제목') or title,'원문':title,'관련섹터':', '.join(sectors) or '미분류','방향':direction,'가감점':value,'경과시간':round(age,1),'근거키워드':', '.join(hits),'발행시각':str(pub.tz_convert(KST)),'링크':r.get('링크',''),'검증':'헤드라인 추정 / 원문·공식 발표 미확인'})
    # Max one strongest item per direction per sector; do not count syndicated stories repeatedly.
    grouped=defaultdict(list)
    for e in events:
        if e['가감점']: grouped[e['관련섹터']].append(e['가감점'])
    scores={s:max([0]+v)+min([0]+v) for s,v in grouped.items()}
    return sorted(events,key=lambda e:e['경과시간']),scores


def fetch_all_news_bundle() -> dict:
    """국내 메인뉴스·정책뉴스·미국 뉴스 일괄 병렬 수집 (독립 캐시용)."""
    with ThreadPoolExecutor(max_workers=8) as ex:
        fut_kr_main = ex.submit(fetch_kr_main_news)
        fut_us_news = [ex.submit(fetch_us_news, item) for item in (US_NEWS_QUERIES + EXTRA_US_NEWS)]
        fut_kr_policy = [ex.submit(fetch_kr_policy_news, item) for item in (KR_POLICY_QUERIES + EXTRA_POLICY)]

        kr_main_rows = fut_kr_main.result()
        us_news_lists = [f.result() for f in fut_us_news]
        kr_policy_lists = [f.result() for f in fut_kr_policy]

    news_diagnostics = []
    for result_rows in [kr_main_rows] + us_news_lists + kr_policy_lists:
        news_diagnostics.extend(getattr(result_rows, "diagnostics", []))

    us_news_flat = [row for sub in us_news_lists for row in sub]
    kr_policy_flat = [row for sub in kr_policy_lists for row in sub]
    return {
        "kr_main_news": list(kr_main_rows),
        "us_news": us_news_flat,
        "kr_policy_news": kr_policy_flat,
        "news_diagnostics": news_diagnostics,
        "fetched_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST"),
    }
