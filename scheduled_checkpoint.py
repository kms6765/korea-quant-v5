"""External scheduled scanner. Research archive and paper ledger remain separate."""
import sys
import pandas as pd
from ledger_store import config,open_store,checkpoint,StoreError
MODULE_RELEASE='V10.0.0'

def main():
    from release_contract import verify_disk,verify_modules,validate_scan
    import ledger_store,v5_cloud_scanner,export_bundle,research_archive
    verify_disk();verify_modules(ledger_store,v5_cloud_scanner,export_bundle,research_archive)
    cfg=config()
    if not cfg.get('QUANT_SUPABASE_URL') or not cfg.get('QUANT_SUPABASE_KEY'):
        raise StoreError('예약 실행에는 외부 저장 설정 필요')
    store=open_store(cfg)
    _,state=store.read()
    if state is None:raise StoreError('앱에서 먼저 전진검증 계좌 초기화')
    remote=research_archive.Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])
    # Archive check is independent: a storage outage must not suppress a paper checkpoint.
    from v5_cloud_scanner import run_cloud_scan, KR_UNIVERSE
    data=run_cloud_scan(tuple(KR_UNIVERSE),archive_cfg=cfg);validate_scan(data)
    paper_error=None; committed_at=None
    try:
        rev,state,status=checkpoint(store,data,pd.Timestamp.now(tz='UTC'))
        committed_at=pd.Timestamp.now(tz="UTC")
        print(f'checkpoint revision={rev}; queued={status.get("queued",0)}; settled={state.get("last_session")}')
        if status.get('blocked'):
            print('::error::Paper settlement blocked: required OHLCV unavailable', flush=True)
            raise StoreError('가격 미확보로 정산 보류 · 다음 스캔 필요')
    except Exception as exc:
        print(f'::error::Paper checkpoint stage failed: {type(exc).__name__}', flush=True)
        paper_error=exc
    # Retain a recoverable local copy until remote manifest is confirmed.
    files=research_archive.scan_files(data)
    local=research_archive.local_zip(files,'research_archive_pending/scan.zip')
    try:
        result=research_archive.publish(remote,files,data['updated_at'],data['release_id'],'scheduled_scan')
        print('RESEARCH_ARCHIVE_OK '+str(result));local.unlink()
    except Exception as exc:
        print('RESEARCH_ARCHIVE_FAILED '+type(exc).__name__,file=sys.stderr);raise
    if paper_error is not None:raise paper_error
    return committed_at
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('예약 기록 실패: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
