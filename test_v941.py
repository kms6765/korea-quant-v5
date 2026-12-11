import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from types import SimpleNamespace
import pytest
from release_contract import RELEASE, ReleaseError,verify_disk,verify_modules,validate_scan,verify_review
from export_bundle import build_verified_review

def scan():
    return {'release_id':RELEASE,'version':RELEASE+' Cloud','updated_at':'2026-12-11 16:20:54 KST','persistence_status':[{'상태':'저장소 인증 필요'}]}

def test_verified_export_locked_account():
    raw=build_verified_review(scan());assert verify_review(raw,scan()['updated_at'])
    with ZipFile(BytesIO(raw)) as z:
        assert 'persistence_status_v1000.csv' in z.namelist()
        assert 'forward_ledger_v1000.json' not in z.namelist()
        assert json.loads(z.read('release_info.json'))['scanner_release']==RELEASE

def test_old_scan_and_missing_storage_status():
    with pytest.raises(ReleaseError,match='스캔 버전'):build_verified_review({**scan(),'release_id':'V9.3.0'})
    with pytest.raises(ReleaseError,match='저장소 상태'):build_verified_review({**scan(),'persistence_status':[]})
    with pytest.raises(ReleaseError):validate_scan({'version':RELEASE+' Cloud','updated_at':'now'})

def test_old_export_and_wrong_timestamp():
    b=BytesIO()
    with ZipFile(b,'w') as z:z.writestr('manifest.txt','version=V9.3.0\n');z.writestr('lead_lag_all_v930.csv','')
    with pytest.raises(ReleaseError):verify_review(b.getvalue())
    with pytest.raises(ReleaseError,match='시각'):verify_review(build_verified_review(scan()),'other')

def test_modules_and_file_manifest(tmp_path):
    import export_bundle,ledger_store,v5_cloud_scanner
    verify_modules(export_bundle,ledger_store,v5_cloud_scanner)
    with pytest.raises(ReleaseError,match='export_bundle'):verify_modules(SimpleNamespace(__name__='export_bundle',MODULE_RELEASE='V9.3.0'))
    spec=verify_disk();root=Path(__file__).parent
    (tmp_path/'release_manifest_v1000.json').write_text(json.dumps(spec))
    for name in spec['files']:(tmp_path/name).write_bytes((root/name).read_bytes())
    verify_disk(tmp_path)
    (tmp_path/'export_bundle.py').write_text('old module')
    with pytest.raises(ReleaseError,match='export_bundle.py'):verify_disk(tmp_path)


def test_mixed_extra_old_csv():
    raw=build_verified_review(scan());b=BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(b,'w') as dst:
        for name in src.namelist():dst.writestr(name,src.read(name))
        dst.writestr('korea_quant_v930_issues.csv','old')
    with pytest.raises(ReleaseError,match='구버전'):verify_review(b.getvalue())
