"""R054B reuse of accepted R051 transport. Cache remains on private runner disk."""
import json,time,os,tempfile
from pathlib import Path
from datetime import timedelta
from urllib.error import HTTPError,URLError
from urllib.request import Request,build_opener,HTTPRedirectHandler
from r054b_layer import sha,need as require,dt,canon,parse,API as JOL
OPEN='https://api.openf1.org/v1/'
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
def load(p):return parse(p.read_bytes())
def atomic(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(canon(obj));f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)
class Client:
    supplemental=True
    private_comparison=True
    """Private transport: reuse R051 metadata; never publish raw or grant authority."""
    def __init__(self,root,now,max_requests=12,*,clock=time.monotonic,sleep=time.sleep):
        from r051_metadata import Metadata
        self.root=Path(root);self.now=now;self.left=max_requests
        self.clock=clock;self.sleep=sleep;self.last_request=None
        self.metadata=Metadata(self.root/'http-metadata.json',now)

    def get(self,url,ttl=900):
        require(url.startswith((JOL,'https://api.jolpi.ca/f1/alpha/')),'unapproved URL')
        return self._get(url,ttl,JOL)

    def get_private(self,url,ttl=900):
        from urllib.parse import urlsplit,parse_qs
        u=urlsplit(url);require(u.scheme=='https' and u.netloc=='api.openf1.org' and u.path in ('/v1/sessions','/v1/drivers','/v1/session_result') and not u.fragment,'unapproved private URL')
        q=parse_qs(u.query);require(set(q)==({'year','country_name'} if u.path=='/v1/sessions' else {'session_key'}),'unapproved private query')
        return self._get(url,ttl,OPEN)

    def _get(self,url,ttl,host):
        provider='OpenF1' if host==OPEN else 'Jolpica'
        p=self.root/(sha(url.encode())+'.json');old=load(p) if p.exists() else None
        raw=None;obj=None
        def evidence(raw):return {'provider':provider,'url':url,'sha256':sha(raw)}
        if old:
            require(old['url']==url,'cache URL mismatch')
            if old.get('retryAt') and self.now<dt(old['retryAt']):raise ValueError('RATE_LIMITED')
            if 'raw' in old:
                raw=bytes.fromhex(old['raw']);require(len(raw)<=4*1024*1024 and sha(raw)==old['sha256'],'cache digest mismatch')
                obj=json.loads(raw);checked=dt(old.get('checkedAt',old['at']))
                require(dt(old['at'])<=checked<=self.now,'invalid cache timestamp')
                if self.now<checked+timedelta(seconds=ttl):return obj,evidence(raw)
        if self.metadata.blocked(host) or self.metadata.blocked(url):raise ValueError('CACHED_BACKOFF')
        require(self.left>0,'request budget exhausted')
        # Conservative serial spacing for the free OpenF1 minute limit; also applied to Jolpica.
        if self.last_request is not None:self.sleep(max(0,2.1-(self.clock()-self.last_request)))
        self.last_request=self.clock();self.left-=1
        headers={'User-Agent':'F1Analytics-private-R054B/1','Accept':'application/json'}
        # A validator without a verified response body cannot establish NO_CHANGE.
        if raw is not None:headers.update(self.metadata.headers(url))
        try:
            with build_opener(NoRedirect()).open(Request(url,headers=headers),timeout=25) as f:
                require(f.geturl()==url,'unexpected redirect')
                new_raw=f.read(4*1024*1024+1);response_headers=f.headers
            require(len(new_raw)<=4*1024*1024,'response too large');new_obj=json.loads(new_raw)
        except HTTPError as ex:
            if ex.code==304:
                require(raw is not None and old is not None and len(headers)>2,'NOT_MODIFIED_WITHOUT_VERIFIED_CACHE')
                self.metadata.record(url,'NOT_MODIFIED',ex.headers)
                atomic(p,dict(old,checkedAt=self.now.isoformat()))
                return obj,evidence(raw)
            status={404:'NOT_FOUND',429:'RATE_LIMITED'}.get(ex.code,'SOURCE_ERROR')
            self.metadata.record(url,status,ex.headers)
            if ex.code==429 or 500<=ex.code<600:self.metadata.record(host,status,ex.headers)
            raise
        except (URLError,TimeoutError,OSError,ValueError,TypeError):
            self.metadata.record(url,'SOURCE_ERROR');raise
        self.metadata.record(url,'RECEIVED',response_headers)
        atomic(p,{'url':url,'at':self.now.isoformat(),'checkedAt':self.now.isoformat(),'raw':new_raw.hex(),'sha256':sha(new_raw)})
        return new_obj,evidence(new_raw)
