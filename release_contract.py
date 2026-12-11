"""Deployment identity checks; no strategy changes."""
import hashlib,json,re,csv
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile,BadZipFile
RELEASE='V10.0.0'
SUFFIX='v1000'
REVIEW_NAME='Korea_Quant_V1000_Review.zip'
ROOT=Path(__file__).resolve().parent
class ReleaseError(RuntimeError):pass

def fingerprint(path):
    return hashlib.sha256(Path(path).read_text(encoding='utf-8').encode('utf-8')).hexdigest()

def verify_disk(root=ROOT):
    root=Path(root)
    try: spec=json.loads((root/'release_manifest_v1000.json').read_text(encoding='utf-8'))
    except (OSError,ValueError) as exc:raise ReleaseError('release_manifest_v1000.json 누락/오류 · 전체 소스 재업로드') from exc
    if spec.get('release')!=RELEASE or not isinstance(spec.get('files'),dict):raise ReleaseError('릴리스 명세 불일치')
    required={'app.py','v5_cloud_scanner.py','export_bundle.py','ledger_store.py','release_contract.py','scheduled_checkpoint.py','requirements.txt','rank_research.py','staged_research.py','decision_overview.py','operations_audit.py'}
    if not required.issubset(spec['files']):raise ReleaseError('릴리스 명세 필수 파일 누락')
    bad=[]
    for name,expected in spec['files'].items():
        if Path(name).name!=name:raise ReleaseError('릴리스 명세 파일명 오류')
        try: actual=fingerprint(root/name)
        except (OSError,UnicodeError):actual=None
        if actual!=expected:bad.append(name)
    if bad:raise ReleaseError('배포 파일 누락/불일치: '+', '.join(bad))
    return spec

def verify_modules(*modules):
    bad=[f'{m.__name__}: {getattr(m,"MODULE_RELEASE","버전 없음")}' for m in modules if getattr(m,'MODULE_RELEASE',None)!=RELEASE]
    if bad:raise ReleaseError('로드된 모듈 버전 불일치: '+', '.join(bad)+' · 앱 재부팅 필요')

def validate_scan(data):
    if data.get('release_id')!=RELEASE or not str(data.get('version','')).startswith(RELEASE+' '):
        raise ReleaseError('스캔 버전 불일치: '+str(data.get('release_id') or data.get('version') or '미확인')+' · 앱 재부팅 및 새 스캔 필요')
    if not data.get('updated_at'):raise ReleaseError('스캔 시각 누락')

def verify_review(raw,scan=None):
    try:
        with ZipFile(BytesIO(raw)) as z:
            names=z.namelist()
            if len(set(names))!=len(names) or z.testzip() is not None:raise ReleaseError('검증 ZIP 무결성 오류')
            required={'manifest.txt','quant_snapshot.csv',f'persistence_status_{SUFFIX}.csv',f'korea_quant_{SUFFIX}_all_checks.csv',f'lead_lag_all_{SUFFIX}.csv','release_info.json',f'operations_audit_{SUFFIX}.csv'}
            missing=required-set(names)
            if missing:raise ReleaseError('검증 ZIP 필수 파일 누락: '+', '.join(sorted(missing)))
            bad=[n for n in names if (m:=re.search(r'_(v\d+)(?:_|\.)',n)) and m.group(1)!=SUFFIX]
            if bad:raise ReleaseError('검증 ZIP 구버전 파일: '+', '.join(bad))
            manifest=dict(l.split('=',1) for l in z.read('manifest.txt').decode('utf-8').splitlines()[:2])
            info=json.loads(z.read('release_info.json'))
            if manifest.get('version')!=RELEASE or any(info.get(k)!=RELEASE for k in ('release','scanner_release','exporter_release')):raise ReleaseError('검증 ZIP 내부 릴리스 불일치')
            if info.get('scan')!=manifest.get('scan') or (scan is not None and manifest.get('scan')!=str(scan)):raise ReleaseError('검증 ZIP 스캔 시각 불일치')
            records=list(csv.DictReader(z.read(f'persistence_status_{SUFFIX}.csv').decode('utf-8-sig').splitlines()))
            if len(records)!=1:raise ReleaseError('저장 상태 행 개수 오류')
            p=records[0];ledger=f'forward_ledger_{SUFFIX}.json'
            if '인증완료' in p:
                if ledger in names:
                    if p.get('인증완료')!='True' or p.get('계좌초기화')!='True' or p.get('원장SHA256')!=hashlib.sha256(z.read(ledger)).hexdigest():raise ReleaseError('검증 ZIP 원장 인증/해시 불일치')
                elif p.get('계좌초기화')=='True':raise ReleaseError('검증 ZIP 원장 누락')
    except (BadZipFile,KeyError,ValueError,UnicodeError) as exc:raise ReleaseError('검증 ZIP 읽기 오류') from exc
    return True
