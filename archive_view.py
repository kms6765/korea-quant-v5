"""Read-only, per-field views of previously verified private research archives.
No write, no paper checkpoint, and no historical strategy recalculation.
"""
import gzip
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from zipfile import ZipFile, ZIP_DEFLATED
import pandas as pd
from research_archive import ArchiveError, BUCKET, SCHEMA, digest, safe_name, Remote
from release_contract import RELEASE

MODULE_RELEASE = RELEASE
MANIFEST_NAME = re.compile(r'\d{6}-[0-9a-f]{64}\.json')

# Group only the presentation; engine/research menu implementations stay intact.
NAVIGATION = {
    '홈': {'요약': 'home'},
    '종목 분석': {'종목 순위·상세': 'target', '차트': 'chart', '통합 판단': 'decision', '진입 패턴': 'pattern'},
    '시장·섹터': {'산업 강도': 'flow', '섹터 순환매·눌림목': 'rotation', '수급·미국 시장': 'supply', '뉴스·정책': 'news'},
    '모의투자': {'계좌': 'forward'},
    '연구실': {'후보 전략·연구 결과': 'candidate', 'ETF 연구': 'etf', '시장 국면': 'regime', '통합 연구': 'integration', '백테스트·최적화': 'backtest', '배점·단계별 선정': 'rank', '시차·기존 연구': 'legacy'},
    '관리': {'데이터 진단·백업': 'lab'},
}

# Minimal common input plus page-specific dependencies. The archive still has all files.
COMMON = ('release_id','version','updated_at','news_updated_at','market_risk','market_known','data_quality','kr_all')
PAGE_FIELDS = {
    'candidate': (),
    'home': ('index_signal','correlation','market_regime','regime_current','us_freshness','us_expected_close','us_market_status','market_risk_reason','home_sector_links'),
    'target': (),
    'chart': ('charts_30d','us_links'),
    'decision': ('home_sector_links','decision_rows','stage_summary'),
    'flow': ('us_links',),
    'news': ('kr_main_news','kr_policy_news','us_news'),
    'supply': ('us_links','us_quotes','supply_stocks','supply_sectors','us_sector_leaders'),
    'pattern': ('pattern_rows','pattern_summary','pattern_status'),
    'etf': ('etf_research','etf_comparison','etf_collection','etf_holdings','etf_identity_checks','etf_archive_status','etf_archive'),
    'regime': ('regime_current','regime_stats','regime_calendar'),
    'integration': ('integration_status','integration_current','integration_stats','supply_observations'),
    'backtest': ('backtest_status','backtest_summary','backtest_equity','backtest_diagnostics','backtest_trades','optimization_status','optimization_selection','optimization_comparison','optimization_walkforward','optimization_folds','optimization_trades'),
    'rank': ('rank_research_status','rank_current_audit','rank_research_summary','rank_research_meta','rank_research_daily','stage_status','stage_summary','stage_daily'),
    'forward': (),
    'lab': ('decision_rows','us_freshness','macro_checks'),
    'legacy': ('us_links','events','news_diagnostics'),
}


def manifest_read(remote, path):
    raw = remote.get(path)
    if not path.endswith('-'+digest(raw)+'.json'):
        raise ArchiveError('Manifest checksum mismatch')
    m = json.loads(raw)
    if m.get('schema') != SCHEMA or m.get('release') != RELEASE or not isinstance(m.get('files'),dict):
        raise ArchiveError('Unsupported archive version')
    ts = pd.Timestamp(m['scan_utc'])
    if ts.tzinfo is None or path.split('/')[1:4] != ts.tz_convert('UTC').strftime('%Y/%m/%d').split('/') or path.split('/')[-1][:6] != ts.tz_convert('UTC').strftime('%H%M%S'):
        raise ArchiveError('Manifest timestamp mismatch')
    return m


def read_entry(remote, entry):
    h = entry['sha256']
    if not re.fullmatch(r'[0-9a-f]{64}', h) or entry['object'] != f'objects/{h[:2]}/{h}.gz':
        raise ArchiveError('Invalid archive object reference')
    raw = gzip.decompress(remote.get(entry['object']))
    if len(raw) != entry['bytes'] or digest(raw) != h:
        raise ArchiveError('Archive object checksum mismatch')
    return raw


def list_day(remote, prefix):
    """Supabase Storage list endpoint, names sorted descending, paginated."""
    offset = 0
    while True:
        resp = remote.req('POST','/object/list/'+BUCKET,json={'prefix':prefix,'limit':100,'offset':offset,'sortBy':{'column':'name','order':'desc'}})
        if resp.status_code != 200:
            raise ArchiveError(f'Archive list HTTP {resp.status_code}')
        rows = resp.json()
        if not isinstance(rows,list): raise ArchiveError('Invalid list response')
        for row in rows:
            name = row.get('name','')
            if isinstance(name,str) and MANIFEST_NAME.fullmatch(name): yield prefix+'/'+name
        if len(rows)<100: break
        offset+=len(rows)
        if offset>=1000: raise ArchiveError('Archive day listing limit')


def latest(remote, universe, now=None, days=14):
    """Find newest compatible complete snapshot by UTC path, not local date."""
    remote.check()
    now=pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now).tz_convert('UTC')
    wanted=[list(row) for row in universe]
    for i in range(days):
        prefix='manifests/'+(now-timedelta(days=i)).strftime('%Y/%m/%d')
        for path in list_day(remote,prefix):
            m=manifest_read(remote,path)
            if m.get('source') not in ('manual_scan','scheduled_scan'): continue
            if pd.Timestamp(m['scan_utc'])>now: continue
            ent=m['files'].get('scan/universe.json')
            if not ent: continue
            if json.loads(read_entry(remote,ent))!=wanted: continue
            if not all('scan/'+k+'.json' in m['files'] for k in COMMON):
                raise ArchiveError('Incomplete common archive fields')
            return path,m
    raise ArchiveError('No matching recent archived scan')


HOME_LINK_COLUMNS=('섹터','미국흐름배점12','미국배점품질','흐름추세상태','흐름누적검증통과','흐름누적선택기간','시차신호상태')

def fields_for(page, target_chart=False):
    extra=('charts_30d','us_links') if page=='target' and target_chart else ()
    return tuple(dict.fromkeys(COMMON+PAGE_FIELDS[page]+extra))


def entry_for(manifest,key):
    if key=='home_sector_links':
        return manifest['files'].get('lead_lag_all_v1000.csv') or manifest['files'].get('scan/us_links.json')
    return manifest['files'].get('scan/'+key+'.json')


def compact_links(raw):
    """Use the original exported summary, not recomputed scores or full 39MB linkage JSON."""
    cols=['유형',*HOME_LINK_COLUMNS]
    frame=pd.read_csv(io.BytesIO(raw),encoding='utf-8-sig',usecols=cols,dtype=str,keep_default_na=False)
    frame=frame.loc[frame['유형']=='요약',list(HOME_LINK_COLUMNS)]
    if frame.empty or frame['섹터'].eq('').any() or frame['섹터'].duplicated().any():
        raise ArchiveError('Invalid archived sector summary')
    return frame.replace('',None).to_dict('records')


def load_page(remote_factory, manifest, page, cached=None, target_chart=False):
    """Fetch only selected page data. Missing optional fields remain absent.
    Validate every downloaded object; a failed read aborts the view, never gives fake zeros.
    Each worker uses its own HTTP session.
    """
    cached={} if cached is None else cached
    keys=fields_for(page,target_chart)
    if entry_for(manifest,'scan_clock') is not None:
        keys=(*keys,'scan_clock')
    needed=[k for k in keys if k not in cached and entry_for(manifest,k) is not None]
    def fetch(k):
        remote=remote_factory()
        try:
            raw=read_entry(remote,entry_for(manifest,k))
            if k=='home_sector_links' and 'lead_lag_all_v1000.csv' in manifest['files']:
                return k,compact_links(raw)
            val=json.loads(raw)
            if k=='home_sector_links':
                val=[{c:r.get(c) for c in HOME_LINK_COLUMNS} for r in val]
            return k,val
        finally:
            if hasattr(remote,'session'): remote.session.close()
    if needed:
        with ThreadPoolExecutor(max_workers=4) as pool:
            result=dict(pool.map(fetch,needed))
        # Commit only after all requested objects pass validation.
        cached.update(result)
    result={k:cached[k] for k in keys if k in cached}
    if 'home_sector_links' in result: result['us_links']=result.pop('home_sector_links')
    return result


def archive_zip(remote, path):
    """Restore exact original archived files, not a newly computed review."""
    from research_archive import restore
    entries=restore(remote,path)
    out=io.BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        for name,raw in sorted(entries.items()): z.writestr(safe_name(name),raw)
    return out.getvalue()
