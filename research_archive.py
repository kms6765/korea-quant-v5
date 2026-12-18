"""Private immutable, content-addressed scan research archive. No trading changes.
One manifest per unique scan/export; publish manifest only after all objects verify.
"""
import argparse, datetime, gzip, hashlib, io, json, math, os, re, sys
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from zipfile import ZipFile, ZIP_DEFLATED
import pandas as pd
import requests

MODULE_RELEASE='V10.0.0'
BUCKET='quant-research-private'
SCHEMA='quant-research-archive-1'
class ArchiveError(RuntimeError): pass

def digest(raw): return hashlib.sha256(raw).hexdigest()
def canonical(obj): return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def jsonable(x):
    if x is None or x is pd.NA or x is pd.NaT: return None
    if isinstance(x,(str,bool,int)): return x
    if isinstance(x,float): return x if math.isfinite(x) else None
    if isinstance(x,(datetime.date,datetime.datetime,pd.Timestamp)): return x.isoformat()
    if isinstance(x,dict):
        result={str(k):jsonable(v) for k,v in x.items()}
        if len(result)!=len(x): raise ArchiveError('JSON key collision')
        return result
    if isinstance(x,(list,tuple)): return [jsonable(v) for v in x]
    if isinstance(x,pd.Series): return [{'index':jsonable(k),'value':jsonable(v)} for k,v in x.items()]
    if isinstance(x,pd.DataFrame): return jsonable(x.to_dict('records'))
    if hasattr(x,'tolist'): return jsonable(x.tolist())
    if hasattr(x,'item'): return jsonable(x.item())
    raise ArchiveError('Unsupported scan value: '+type(x).__name__)

def safe_name(name):
    p=PurePosixPath(name)
    if not name or p.is_absolute() or '..' in p.parts or '\\' in name or any(not re.fullmatch(r'[A-Za-z0-9_.-]+',s) for s in p.parts):
        raise ArchiveError('Invalid archive entry name')
    return name

def review_files(raw):
    with ZipFile(io.BytesIO(raw)) as z:
        if z.testzip() or len(set(z.namelist()))!=len(z.namelist()): raise ArchiveError('Invalid review ZIP')
        return {safe_name(n):z.read(n) for n in z.namelist() if not n.startswith('forward_') and not n.endswith('/')}

def scan_files(data):
    from release_contract import validate_scan
    from export_bundle import build_zip
    validate_scan(data)
    # Preserve the complete scanner payload, with the existing CSV review as a convenience.
    # Exclude account state from research storage; it has its own ledger.
    filtered={k:v for k,v in data.items() if k not in ('forward_state','forward_summary','persistence_status')}
    out=review_files(build_zip(filtered))
    for k,v in filtered.items():
        out[safe_name('scan/'+k+'.json')]=canonical(jsonable(v))
    return out

def make_manifest(files,scan,release,source):
    ts=pd.Timestamp(str(scan).replace(' KST','+09:00'))
    if ts.tzinfo is None: raise ArchiveError('Scan time must have timezone')
    ts=ts.tz_convert('UTC')
    entries={}; blobs={}
    for name,raw in sorted(files.items()):
        safe_name(name)
        h=digest(raw); path=f'objects/{h[:2]}/{h}.gz'
        blob=gzip.compress(raw,compresslevel=6,mtime=0)
        entries[name]={'sha256':h,'bytes':len(raw),'compressed_bytes':len(blob),'object':path}
        blobs[path]=blob
    m={'schema':SCHEMA,'scan_utc':ts.isoformat(),'scan_source':str(scan),'release':str(release),'source':source,'files':entries}
    raw=canonical(m); path=f'manifests/{ts.strftime("%Y/%m/%d/%H%M%S")}-{digest(raw)}.json'
    return path,raw,blobs

class Remote:
    def __init__(self,url,key,session=None):
        u=urlparse(str(url).rstrip('/'))
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/') or not key: raise ArchiveError('Invalid remote configuration')
        self.url=str(url).rstrip('/')+'/storage/v1';self.session=session or requests.Session()
        self.headers={'apikey':str(key)}
        if str(key).count('.')==2:self.headers['Authorization']='Bearer '+str(key)
    def req(self,method,path,**kw):
        headers={**self.headers,**kw.pop('headers',{})}
        try:return self.session.request(method,self.url+path,headers=headers,timeout=(10,60),allow_redirects=False,**kw)
        except requests.RequestException as e:raise ArchiveError('Storage transport: '+type(e).__name__) from None
    def check(self):
        r=self.req('GET','/bucket/'+BUCKET)
        if r.status_code!=200:raise ArchiveError(f'Private bucket check HTTP {r.status_code}')
        try: info=r.json()
        except ValueError:raise ArchiveError('Invalid bucket response') from None
        if info.get('public') is not False or info.get('id',info.get('name'))!=BUCKET:raise ArchiveError('Research bucket must be private')
    def get(self,path):
        r=self.req('GET','/object/authenticated/'+BUCKET+'/'+safe_name(path))
        if r.status_code!=200: raise ArchiveError(f'Storage read HTTP {r.status_code}')
        return r.content
    def put(self,path,raw,content_type):
        # Do not overwrite: duplicate object or a lost response is verified by reading the bytes.
        existing=self.req('GET','/object/authenticated/'+BUCKET+'/'+safe_name(path))
        if existing.status_code==200:return existing.content,False
        if existing.status_code not in (400,404):raise ArchiveError(f'Storage existence check HTTP {existing.status_code}')
        r=self.req('POST','/object/'+BUCKET+'/'+safe_name(path),headers={'Content-Type':content_type,'x-upsert':'false'},data=raw)
        if not (200<=r.status_code<300 or r.status_code in (400,409)):
            raise ArchiveError(f'Storage write HTTP {r.status_code}')
        return self.get(path), 200<=r.status_code<300

def publish(remote, files, scan, release, source):
    remote.check(); path,raw,blobs=make_manifest(files,scan,release,source); added=0; total=0
    for object_path,blob in blobs.items():
        existing,created=remote.put(object_path,blob,'application/gzip')
        # Compare decompressed contents, not gzip encoder metadata.
        if digest(gzip.decompress(existing))!=object_path.rsplit('/',1)[1][:-3]: raise ArchiveError('Stored object checksum mismatch')
        if created:added+=1;total+=len(blob)
    saved,created=remote.put(path,raw,'application/json')
    if saved!=raw: raise ArchiveError('Manifest checksum mismatch')
    return {'manifest':path,'files':len(files),'new_objects':added,'new_bytes':total+(len(raw) if created else 0)}

def restore(remote,path):
    remote.check(); raw=remote.get(path); m=json.loads(raw)
    if m.get('schema')!=SCHEMA or not path.endswith('-'+digest(raw)+'.json'): raise ArchiveError('Invalid manifest')
    result={}
    for name,e in m['files'].items():
        safe_name(name); data=gzip.decompress(remote.get(e['object']))
        if len(data)!=e['bytes'] or digest(data)!=e['sha256']:raise ArchiveError('Restore checksum mismatch')
        result[name]=data
    return result

def local_zip(files,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for n,b in sorted(files.items()):z.writestr(safe_name(n),b)
    return path

def remote_from_env():
    return Remote(os.environ.get('QUANT_SUPABASE_URL'),os.environ.get('QUANT_SUPABASE_KEY'))

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='mode',required=True)
    sub.add_parser('check'); q=sub.add_parser('import-review');q.add_argument('zip',nargs='+'); q=sub.add_parser('restore');q.add_argument('manifest');q.add_argument('output')
    a=p.parse_args();r=remote_from_env()
    if a.mode=='check':r.check();print('Private research bucket OK')
    elif a.mode=='import-review':
        for f in a.zip:
            files=review_files(Path(f).read_bytes()); info=json.loads(files['release_info.json']) if 'release_info.json' in files else dict(line.split('=',1) for line in files['manifest.txt'].decode().splitlines()[:2]); print(publish(r,files,info['scan'],info.get('release',info.get('version')),'historical_review_import'))
    else:local_zip(restore(r,a.manifest),a.output);print('Research restore verified')
if __name__=='__main__':
    try:main()
    except Exception as e:print('Research archive failed: '+type(e).__name__+(' · '+str(e) if isinstance(e,ArchiveError) else ''),file=sys.stderr);sys.exit(1)
