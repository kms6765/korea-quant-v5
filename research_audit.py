"""Read-only inventory and integrity audit for immutable Korea Quant research archives.

This module does not recalculate strategies, write to Supabase, or touch paper-trading ledgers.
"""
from __future__ import annotations

import csv
import io
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import PurePosixPath
from typing import Callable

import pandas as pd

from archive_view import read_entry
from release_contract import RELEASE

MODULE_RELEASE = RELEASE

RESEARCH_FIELDS = {
    "기초 시세·시장": (
        "universe", "kr_all", "charts_30d", "index_signal", "correlation",
        "market_regime", "market_risk", "market_known", "us_quotes", "us_freshness",
        "us_expected_close", "us_market_status", "macro_checks",
    ),
    "ETF 연구": (
        "etf_research", "etf_comparison", "etf_pairs", "etf_holdings",
        "etf_collection", "etf_archive", "etf_identity_checks", "etf_archive_status",
    ),
    "시장 국면": (
        "regime_current", "regime_stats", "regime_pairs", "regime_calendar",
    ),
    "국내 수급·산업 흐름": (
        "supply_stocks", "supply_sectors", "us_sector_leaders", "supply_observations",
    ),
    "통합 연구": (
        "integration_status", "integration_current", "integration_stats", "integration_pairs",
    ),
    "백테스트·최적화": (
        "backtest_status", "backtest_summary", "backtest_trades", "backtest_equity",
        "backtest_decisions", "backtest_signals", "backtest_diagnostics",
        "optimization_status", "optimization_selection", "optimization_comparison",
        "optimization_walkforward", "optimization_folds", "optimization_trades",
        "optimization_replay", "optimization_equity", "optimization_decisions",
        "pattern_rows", "pattern_summary", "pattern_status", "pattern_ohlcv",
    ),
    "배점·단계별 선정": (
        "rank_research_status", "rank_current_audit", "rank_research_summary",
        "rank_research_meta", "rank_research_daily", "rank_research_observations",
        "stage_status", "stage_summary", "stage_daily",
    ),
    "미국·국내 선행성": ("us_links",),
    "뉴스·정책·이벤트": (
        "kr_main_news", "kr_policy_news", "us_news", "events", "news_diagnostics",
    ),
    "데이터 품질·판단": (
        "data_quality", "decision_rows", "decision_summary", "decision_status",
    ),
}

SPECIAL_PATHS = {
    "us_links": ("scan/us_links.json", "lead_lag_all_v1000.csv"),
    "quant_snapshot": ("quant_snapshot.csv",),
    "operations_audit": ("operations_audit_v1000.csv",),
}



def _category(path: str) -> str:
    name = PurePosixPath(str(path)).name.lower()
    stem = name[:-5] if name.endswith(".json") else name.rsplit(".", 1)[0]
    if "etf" in stem:
        return "ETF 연구"
    if "regime" in stem:
        return "시장 국면"
    if "integration" in stem or "supply_observations" in stem:
        return "통합 연구"
    if any(token in stem for token in ("backtest", "optimization", "pattern")):
        return "백테스트·최적화"
    if any(token in stem for token in ("rank", "stage")):
        return "배점·단계별 선정"
    if any(token in stem for token in ("lead_lag", "us_links", "flow", "supply", "events")):
        return "미국·국내 선행성"
    if any(token in stem for token in ("news", "policy")):
        return "뉴스·정책"
    if any(token in stem for token in ("quality", "checks", "operations", "macro")):
        return "진단·운영"
    if any(token in stem for token in ("kr_all", "universe", "charts", "us_quotes", "us_freshness", "decision", "quant_snapshot")):
        return "시세·종목 기본"
    return "기타 보관자료"


def _int(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return default


def manifest_inventory(manifest: dict):
    """Return file inventory, category summary, and totals from a verified manifest.

    This is metadata-only: it does not download or independently verify each object.
    """
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict):
        raise ValueError("저장 manifest의 files 항목이 올바르지 않습니다.")

    rows = []
    for path, entry in sorted(files.items()):
        if not isinstance(entry, dict):
            continue
        raw_bytes = _int(entry.get("bytes"))
        compressed_bytes = _int(entry.get("compressed_bytes"))
        object_path = str(entry.get("object") or "")
        sha = str(entry.get("sha256") or "")
        suffix = PurePosixPath(str(path)).suffix.lower().lstrip(".") or "기타"
        rows.append({
            "영역": _category(path),
            "파일": str(path),
            "형식": suffix.upper(),
            "원본_KB": round(raw_bytes / 1024, 2),
            "압축_KB": round(compressed_bytes / 1024, 2),
            "SHA256": sha[:12] if sha else "미기록",
            "객체": object_path,
            "원본_바이트": raw_bytes,
            "압축_바이트": compressed_bytes,
        })
    inventory = pd.DataFrame(rows)
    if inventory.empty:
        summary = pd.DataFrame(columns=["영역", "파일수", "원본_MB", "압축_MB"])
        totals = {"파일수": 0, "고유객체수": 0, "원본바이트": 0, "압축바이트": 0}
        return inventory, summary, totals

    summary = (
        inventory.groupby("영역", as_index=False)
        .agg(파일수=("파일", "count"), 원본_바이트=("원본_바이트", "sum"), 압축_바이트=("압축_바이트", "sum"))
        .sort_values(["압축_바이트", "파일수"], ascending=[False, False])
    )
    summary["원본_MB"] = (summary["원본_바이트"] / 1024 / 1024).round(3)
    summary["압축_MB"] = (summary["압축_바이트"] / 1024 / 1024).round(3)
    summary = summary[["영역", "파일수", "원본_MB", "압축_MB"]]
    totals = {
        "파일수": int(len(inventory)),
        "고유객체수": int(inventory["객체"].replace("", pd.NA).nunique()),
        "원본바이트": int(inventory["원본_바이트"].sum()),
        "압축바이트": int(inventory["압축_바이트"].sum()),
    }
    return inventory, summary, totals


def field_coverage(manifest: dict) -> pd.DataFrame:
    """Show which research payloads are present in one archived scan."""
    files = manifest.get("files", {}) if isinstance(manifest, dict) else {}
    rows = []
    for group, keys in RESEARCH_FIELDS.items():
        for key in keys:
            candidates = SPECIAL_PATHS.get(key, (f"scan/{key}.json",))
            path = next((candidate for candidate in candidates if candidate in files), candidates[0])
            entry = files.get(path)
            rows.append({
                "연구 영역": group,
                "데이터 항목": key,
                "보관 여부": "있음" if isinstance(entry, dict) else "없음",
                "파일 경로": path if isinstance(entry, dict) else "-",
                "원본_KB": round(_int(entry.get("bytes")) / 1024, 2) if isinstance(entry, dict) else None,
                "압축_KB": round(_int(entry.get("compressed_bytes")) / 1024, 2) if isinstance(entry, dict) else None,
            })
    return pd.DataFrame(rows)


def snapshot_metrics(data: dict, manifest: dict) -> dict:
    """Summarize the current archived scan's visible stock and diagnostic coverage."""
    rows = data.get("kr_all", []) if isinstance(data, dict) else []
    frame = pd.DataFrame(rows)
    code_col = "종목코드" if "종목코드" in frame else None
    date_col = "기준일" if "기준일" in frame else None
    codes = frame[code_col].astype(str).str.zfill(6) if code_col else pd.Series(dtype=str)
    dates = pd.to_datetime(frame[date_col], errors="coerce") if date_col else pd.Series(dtype="datetime64[ns]")

    coverage = []
    for field, label in (
        ("현재가", "현재가"), ("통합점수", "통합점수"),
        ("미국섹터배점12", "미국 산업 배점"), ("국내섹터배점8", "국내 섹터 배점"),
        ("수급점수15", "종목 수급 점수"),
    ):
        if field in frame:
            present = int(frame[field].notna().sum())
            coverage.append({"항목": label, "확인": present, "전체": len(frame), "확인율_%": round(present / len(frame) * 100, 1) if len(frame) else None})
        else:
            coverage.append({"항목": label, "확인": 0, "전체": len(frame), "확인율_%": 0.0 if len(frame) else None})

    dq = data.get("data_quality", {}) if isinstance(data, dict) else {}
    dq_summary = dq.get("요약", {}) if isinstance(dq, dict) else {}
    return {
        "릴리스": manifest.get("release", "미확인"),
        "스캔시각": manifest.get("scan_source", manifest.get("scan_utc", "미확인")),
        "종목행수": int(len(frame)),
        "고유종목수": int(codes.nunique()) if len(codes) else 0,
        "중복종목행수": int(codes.duplicated().sum()) if len(codes) else 0,
        "기준일최초": str(dates.min().date()) if len(dates) and dates.notna().any() else "미확인",
        "기준일최종": str(dates.max().date()) if len(dates) and dates.notna().any() else "미확인",
        "진단판정": dq.get("전체판정", "미확인") if isinstance(dq, dict) else "미확인",
        "진단_PASS": _int(dq_summary.get("PASS")),
        "진단_WARN": _int(dq_summary.get("WARN")),
        "진단_FAIL": _int(dq_summary.get("FAIL")),
        "커버리지": pd.DataFrame(coverage),
    }


def _content_rows(path: str, raw: bytes):
    suffix = PurePosixPath(path).suffix.lower()
    if suffix == ".json":
        value = json.loads(raw.decode("utf-8"))
        if isinstance(value, list):
            return "JSON 배열", len(value)
        if isinstance(value, dict):
            return "JSON 객체", len(value)
        return "JSON 값", 1
    if suffix == ".csv":
        text = raw.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(text))
        count = sum(1 for _ in reader)
        return "CSV 행(헤더 포함)", count
    return "바이너리/기타", None


def verify_archive_objects(
    remote_factory: Callable,
    manifest: dict,
    on_progress: Callable[[int, int], None] | None = None,
    max_workers: int = 4,
) -> pd.DataFrame:
    """Download each unique content-addressed object once and verify its checksum.

    This is an explicit, read-only operation. It does not publish, overwrite, or delete data.
    """
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict) or not files:
        raise ValueError("검증할 저장 파일이 없습니다.")

    object_entries = {}
    object_names = {}
    for name, entry in files.items():
        if not isinstance(entry, dict) or not entry.get("object"):
            continue
        obj = str(entry["object"])
        if obj in object_entries:
            first = object_entries[obj]
            if first.get("sha256") != entry.get("sha256") or first.get("bytes") != entry.get("bytes"):
                raise ValueError("동일 객체 경로에 서로 다른 체크섬 메타데이터가 있습니다.")
        else:
            object_entries[obj] = entry
        object_names.setdefault(obj, []).append(str(name))

    tasks = list(object_entries.items())
    if not tasks:
        raise ValueError("검증 가능한 객체 참조가 없습니다.")

    def verify_one(item):
        obj, entry = item
        remote = remote_factory()
        try:
            raw = read_entry(remote, entry)
            names = object_names[obj]
            content_kind, content_count = _content_rows(names[0], raw)
            return {
                "객체": obj,
                "연결 파일": ", ".join(names),
                "파일 수": len(names),
                "검증": "PASS",
                "원본 바이트": len(raw),
                "내용 형식": content_kind,
                "내용 행수": content_count,
                "오류": "",
            }
        except Exception as exc:
            return {
                "객체": obj,
                "연결 파일": ", ".join(object_names[obj]),
                "파일 수": len(object_names[obj]),
                "검증": "FAIL",
                "원본 바이트": None,
                "내용 형식": "확인 실패",
                "내용 행수": None,
                "오류": type(exc).__name__ + (": " + str(exc)[:180] if str(exc) else ""),
            }
        finally:
            session = getattr(remote, "session", None)
            if session is not None:
                session.close()

    results = []
    with ThreadPoolExecutor(max_workers=max(1, min(int(max_workers), 8))) as pool:
        futures = [pool.submit(verify_one, task) for task in tasks]
        done = 0
        for future in as_completed(futures):
            results.append(future.result())
            done += 1
            if on_progress:
                on_progress(done, len(tasks))
    return pd.DataFrame(results).sort_values(["검증", "객체"], ascending=[True, True]).reset_index(drop=True)
