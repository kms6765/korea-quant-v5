"""Explicit one-time migration; no trades, no deletion, private verified backup."""
import gzip, hashlib, json
from ledger_store import config, open_store, SupabaseStore, StoreError, encode_compact, decode_remote
from forward_research import dump_state
from research_archive import Remote

def migrate(store=None, remote=None):
    if store is None:
        cfg=config();store=open_store(cfg)
        if not isinstance(store,SupabaseStore):raise StoreError('Remote only')
        remote=Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])
    rev,state=store.read()
    if state is None:raise StoreError('Missing ledger')
    raw=dump_state(state)
    for key,value in sorted(state.items()):
        print(f'FIELD {key}: bytes={len(json.dumps(value,ensure_ascii=False).encode())}; rows={len(value) if isinstance(value,(list,dict)) else 1}')
    if store.compact:
        print(f'COMPACT_ALREADY revision={rev}');return rev
    encoded=encode_compact(state)
    if dump_state(decode_remote(encoded))!=raw:raise StoreError('Roundtrip mismatch')
    size=len(json.dumps(encoded).encode())
    if size>=len(raw):raise StoreError('Compression not beneficial')
    remote.check()
    blob=gzip.compress(raw,compresslevel=6,mtime=0)
    path=f'ledger-backups/revision-{rev}-{hashlib.sha256(raw).hexdigest()}.json.gz'
    saved,_=remote.put(path,blob,'application/gzip')
    if saved!=blob or remote.get(path)!=blob or gzip.decompress(saved)!=raw:raise StoreError('Backup verification failed')
    print(f'BACKUP_OK revision={rev}; raw_bytes={len(raw)}; compact_bytes={size}')
    store.compact=True
    newrev=store.write(state,rev)
    actual,restored=store.read()
    if actual!=newrev or not store.compact or dump_state(restored)!=raw:raise StoreError('Post-write verification failed; inspect read-only before retry')
    print(f'COMPACT_OK revision={actual}; accounts={len(restored["accounts"])}; observations={len(restored["observations"])}; last_settled={restored.get("last_session")}')
    return actual
