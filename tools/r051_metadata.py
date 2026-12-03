"""Bounded, untrusted HTTP hints only. Never cache response bodies or grant rights."""
import json, re, os, tempfile, hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime, format_datetime

HEX=re.compile(r'[0-9a-f]{64}')
ETAG=re.compile(r'(?:W/)?"[a-fA-F0-9-]{8,128}"')
STATUSES={'RECEIVED','NOT_MODIFIED','NOT_FOUND','RATE_LIMITED','SOURCE_ERROR'}
def dt(v):
    t=datetime.fromisoformat(v);return t.astimezone(timezone.utc) if t.tzinfo else (_ for _ in ()).throw(ValueError('timezone required'))
def key(url):return hashlib.sha256(url.encode()).hexdigest()
def clean(entry,now):
    out={}
    if not isinstance(entry,dict) or entry.get('status') not in STATUSES:return None
    try:
        checked=dt(entry['checkedAt'])
        if not now-timedelta(days=7)<=checked<=now:return None
        out={'checkedAt':checked.isoformat(),'status':entry['status']}
        if 'retryAt' in entry:
            retry=dt(entry['retryAt'])
            if now<retry<=now+timedelta(hours=24):out['retryAt']=retry.isoformat()
        if isinstance(entry.get('etag'),str) and ETAG.fullmatch(entry['etag']):out['etag']=entry['etag']
        if 'lastModified' in entry:
            t=parsedate_to_datetime(entry['lastModified']);out['lastModified']=format_datetime(t.astimezone(timezone.utc),usegmt=True)
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError):return None
    return out
class Metadata:
    def __init__(self,path,now):
        self.path=Path(path);self.now=now;self.items={}
        try:
            if self.path.stat().st_size>256000:return
            d=json.loads(self.path.read_bytes())
            if d.get('version')!=1 or not isinstance(d.get('items'),dict):return
            for k,v in list(d['items'].items())[:500]:
                if HEX.fullmatch(k) and (c:=clean(v,now)):self.items[k]=c
        except (OSError,ValueError,TypeError,AttributeError):pass
    def get(self,url):return self.items.get(key(url),{})
    def blocked(self,url):
        v=self.get(url);return bool(v.get('retryAt') and dt(v['retryAt'])>self.now)
    def headers(self,url):
        v=self.get(url);return {k:v[x] for k,x in [('If-None-Match','etag'),('If-Modified-Since','lastModified')] if x in v}
    def record(self,url,status,headers=None):
        h=headers or {};e={'checkedAt':self.now.isoformat(),'status':status}
        if status=='NOT_MODIFIED':e.update({k:v for k,v in self.get(url).items() if k in ('etag','lastModified')})
        for k,x in [('ETag','etag'),('Last-Modified','lastModified')]:
            if h.get(k):e[x]=h[k]
        if status in ('NOT_FOUND','RATE_LIMITED','SOURCE_ERROR'):
            raw=h.get('Retry-After','');seconds=900 if status=='NOT_FOUND' else 1800
            try:seconds=int(raw) if raw.isdigit() else (parsedate_to_datetime(raw)-self.now).total_seconds()
            except (ValueError,TypeError,OverflowError,AttributeError):pass
            e['retryAt']=(self.now+timedelta(seconds=min(86400,max(300,seconds)))).isoformat()
        c=clean(e,self.now)
        if c:self.items[key(url)]=c
        self.items=dict(sorted(self.items.items(),key=lambda x:x[1]['checkedAt'],reverse=True)[:500]);self.save()
    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=self.path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump({'version':1,'items':self.items},f,sort_keys=True);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:Path(tmp).unlink(missing_ok=True)

if __name__=='__main__':
    p=Path(os.environ['F1_R051_METADATA_PATH']);m=Metadata(p,datetime.now(timezone.utc));m.save()
