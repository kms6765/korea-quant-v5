"""Optional external runner. Requires remote configured ledger, no implicit init.
Run with an external scheduler. The same scan/settlement guards apply as the UI.
"""
import sys
import pandas as pd
from ledger_store import config,open_store,checkpoint,StoreError

def main():
    from release_contract import verify_disk,verify_modules,validate_scan
    import ledger_store,v5_cloud_scanner,export_bundle
    verify_disk();verify_modules(ledger_store,v5_cloud_scanner,export_bundle)
    cfg=config()
    if not cfg.get('QUANT_SUPABASE_URL') or not cfg.get('QUANT_SUPABASE_KEY'):
        raise StoreError('예약 실행에는 외부 저장 설정 필요')
    store=open_store(cfg)
    _,state=store.read()
    if state is None:raise StoreError('앱에서 먼저 전진검증 계좌 초기화')
    from v5_cloud_scanner import run_cloud_scan, KR_UNIVERSE
    data=run_cloud_scan(tuple(KR_UNIVERSE))
    validate_scan(data)
    rev,state,status=checkpoint(store,data,pd.Timestamp.now(tz='UTC'))
    print(f'checkpoint revision={rev}; queued={status.get("queued",0)}; settled={state.get("last_session")}')
    if status.get('blocked'):raise StoreError('가격 미확보로 정산 보류 · 다음 스캔 필요')
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('예약 기록 실패: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
