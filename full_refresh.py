"""Manual full refresh, separate from scheduled account processing."""
import pandas as pd
import exchange_calendars as xc
from freshness import fmt, expected_us_close, latest_valid
from release_contract import validate_scan
from research_archive import Remote, scan_files, publish
from rq100 import CLOSED

def request(state):
    for k in ('quant_view_snapshot','quant_archive_view','quant_news_display_101','candidate_snapshot'):
        state.pop(k,None)
    state.update(quant_group_101='홈',quant_view_mode='live',manual_full_once=True)

def kr_open_day(stamp):
    d=stamp.tz_convert('Asia/Seoul').strftime('%Y-%m-%d')
    return d not in CLOSED and xc.get_calendar('XKRX').is_session(d)

def check_result(data,now,extra):
    validate_scan(data)
    end=expected_us_close(now)
    if data.get('us_expected_close')!=fmt(end):
        return '미국 마감 기준일 변경 · 전체 재스캔 필요'
    if latest_valid(data.get('research_us_return_history',{}).get('SPY'),now)!=end:
        return 'SPY 최신 확정 종가 미확보'
    if not any(r.get('기준일') for r in data.get('kr_all',[])):
        return '국내 가격 기준일 미확인'
    # Use the same basket coverage rules as the independent US workflow.
    from us_holiday import calculate
    try:
        extra.update(calculate(data['research_us_return_history'],now))
    except ValueError as exc:
        if str(exc).startswith('Incomplete US sectors '):
            return '미국 자료 부족 · '+str(exc).split('sectors ',1)[1]
        raise
    return ''

def save_full(data,cfg,now):
    extra={}
    issue=check_result(data,now,extra)
    if issue:
        return False,'자동 보관 보류 · '+issue+' · 이전 보관본 유지'
    note=''
    remote=Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])
    try:
        result=publish(remote,scan_files(data),data['updated_at'],data['release_id'],'manual_scan')
        # Reuse the collected bars when 12-point coverage is incomplete.
        scored={r['섹터'] for r in data.get('us_links',[]) if r.get('미국흐름배점12') is not None}
        if any(r['섹터'] not in scored for r in extra['rows']):
            from us_holiday import publish as save_reference
            try:
                extra['scan_clock']=data.get('scan_clock') or {'start':data.get('updated_at')}
                save_reference(remote,now,cfg,fetch=lambda *_:extra)
                note=' · 미국 8점 참고 자료 별도 보관'
            except Exception:
                note=' · 별도 미국 참고표 보관 실패'
    finally:
        remote.session.close()
    return True,f"전체 검색 결과 보관 완료 · 미국 종가 {data['us_expected_close']} · {result['files']}개 파일 검증{note}"

def store_result(st,snapshot,cfg,now):
    if 'save_status' not in snapshot:
        try:
            with st.spinner('국내외 가격 확인 및 비공개 연구자료 보관 중…'):
                snapshot['save_status']=save_full(snapshot['data'],cfg,now)
        except Exception as exc:
            snapshot['save_status']=(False,'전체 검색 자동 보관 실패 · '+type(exc).__name__+' · 화면 결과는 유지됩니다. 저장소 설정과 연결을 확인하세요.')
    ok,msg=snapshot['save_status']
    (st.success if ok else st.warning)(msg)
