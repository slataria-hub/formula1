"""Opt-in encrypted metadata-only cloud cache. No API responses, credentials or user files.
GitHub cache can be read publicly; only ciphertext may leave the runner.
No cached metadata authorizes sporting publication. If key/cache unavailable, continue without it.
"""
import argparse,os,subprocess,tempfile
from pathlib import Path
from datetime import datetime,timezone
from r051_metadata import Metadata

def transform(mode,root,blob,key):
    if not key:return 'DISABLED_NO_KEY'
    if len(key)<40 or '\n' in key or '\r' in key:return 'INVALID_KEY'
    root=Path(root);blob=Path(blob);meta=root/'http-metadata.json';root.mkdir(parents=True,exist_ok=True)
    if root.is_symlink() or meta.is_symlink() or blob.is_symlink():return 'UNSAFE_PATH'
    args=['gpg','--batch','--yes','--no-tty','--pinentry-mode','loopback','--passphrase-fd','0','--no-symkey-cache']
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td)/'data';home=Path(td)/'gnupg';home.mkdir(mode=0o700)
            env=dict(os.environ,GNUPGHOME=str(home));env.pop('F1_R054B_CACHE_KEY',None)
            if mode=='restore':
                if not blob.is_file() or blob.stat().st_size>512000:return 'CACHE_MISS'
                proc=subprocess.run(args+['--output',str(tmp),'--decrypt',str(blob)],input=(key+'\n').encode(),capture_output=True,env=env,timeout=30)
                if proc.returncode or not tmp.is_file() or tmp.stat().st_size>256000:return 'CACHE_REJECTED'
                m=Metadata(tmp,datetime.now(timezone.utc));m.path=meta;m.save();return 'RESTORED'
            if not meta.is_file() or meta.stat().st_size>256000:return 'NO_METADATA'
            m=Metadata(meta,datetime.now(timezone.utc));m.path=tmp;m.save();blob.parent.mkdir(parents=True,exist_ok=True)
            encrypted=Path(td)/'sealed';proc=subprocess.run(args+['--cipher-algo','AES256','--force-mdc','--compress-algo','none','--output',str(encrypted),'--symmetric',str(tmp)],input=(key+'\n').encode(),capture_output=True,env=env,timeout=30)
            if proc.returncode or not encrypted.is_file():return 'CACHE_REJECTED'
            blob.write_bytes(encrypted.read_bytes());return 'SEALED_METADATA_ONLY'
    except (OSError,ValueError,subprocess.TimeoutExpired):return 'CACHE_UNAVAILABLE'

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['restore','seal']);p.add_argument('root');p.add_argument('blob');a=p.parse_args();status=transform(a.mode,a.root,a.blob,os.environ.get('F1_R054B_CACHE_KEY',''));print('F1_CACHE',status)
    if a.mode=='seal' and os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf-8') as f:f.write('sealed='+('true' if status=='SEALED_METADATA_ONLY' else 'false')+'\n')
