"""Local real Git integration of R054E. Signature transport is a fixture, NOT GitHub crypto."""
import copy,hashlib,json,os,subprocess,tempfile,unittest,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
if (ROOT/'tools').is_dir():sys.path.insert(0,str(ROOT/'tools'))
import r054a_generation as g
import r054e_authority as e
import r054c_continuity as c
AT='2026-12-01T20:00:00+00:00'

def canon(o):return json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
# Preserve only OS process-launch context, not real GitHub/F1 authorization.
# Windows Git is normally outside the default executable search directories.
OS_ENV_KEYS=frozenset({'PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','TMPDIR','HOME','USERPROFILE','HOMEDRIVE','HOMEPATH','APPDATA','LOCALAPPDATA','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMW6432','SYSTEMDRIVE','LANG','LC_ALL','LC_CTYPE'})
def fixture_env(values):
    return {**{k:v for k,v in os.environ.items() if k.upper() in OS_ENV_KEYS},**values}
class GitStore:
    def __init__(self,repo):self.repo=Path(repo)
    def git(self,*args,data=None):return subprocess.check_output(['git','-C',str(self.repo),*args],input=data,stderr=subprocess.DEVNULL,timeout=30)
class Fixture(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=Path(td.name);self.store=GitStore(self.root);self.store.git('init','-q');self.store.git('config','user.name','R054E synthetic');self.store.git('config','user.email','synthetic@example.invalid');self.signed={};self.attested=[]
        self.seed_policy={'version':1,'seed':{'releaseId':'1'*64}};self.rootpin=sha(canon(self.seed_policy))
        self.rootcode=self.commit({'web/preview/app.mjs':b'base app\n','web/preview/style.css':b'base style','web/preview/index.html':b'base html','web/preview/user.mjs':b'user module','tools/core.py':b'root authority',g.OLD_POLICY:canon(self.seed_policy)})
        self.patches=[patch.object(g,'OLD_CODE',self.rootcode),patch.object(g,'OLD_PIN',self.rootpin),patch.object(g,'core',return_value=None)]
        self.patches[0].start();self.patches[1].start();self.corepatch=self.patches[2].start();self.addCleanup(self.patches[0].stop);self.addCleanup(self.patches[1].stop);self.addCleanup(self.patches[2].stop)
        self.p=SimpleNamespace(git=lambda r,*args:self.store.git(*args),reachable=self.reachable,tree_files=self.tree_files,commit_id=lambda x:g.hexid(x,40),validate_time=lambda x:None,descriptor_body=self.descriptor_body,describe=self.describe,resolve_inputs=self.resolve_inputs,materialize=self.materialize)
        self.m=SimpleNamespace(p=self.p,canon=canon,parse_json=json.loads,policy_value=self.policy_value,attest=self.verify,state_value=self.state_value,transition=self.transition,entry_valid=lambda x:x,Store=GitStore,AUTO_FILES={'release.json','auto-approval.json','review.json'},STATE='f1-publication-state',resolve_entry=self.resolve_entry,stamp=lambda:AT,check=lambda f:None,inspect_bytes=lambda n,b:[])
        self.corepatch.return_value=self.m
        self.legacy=self.make_policy(2,self.rootcode,self.rootpin);self.v2=self.commit({g.NEW_POLICY:canon(self.legacy),'tools/core.py':b'v2'},self.rootcode);self.v2pin=sha(canon(self.legacy));self.policy=self.make_policy(3,self.v2,self.v2pin);self.code=self.commit({g.NEW_POLICY:canon(self.policy),'tools/core.py':b'v3','web/preview/app.mjs':b'new refresh UI\n'},self.v2);self.pin=sha(canon(self.policy));self.ref('main',self.code);self.ref(e.APP_BRANCH,self.code)
        self.data=self.commit({'official.json':b'{"sports":"unchanged"}','manifest.json':b'{}'});self.media=self.commit({'visual-media.json':b'circuits','manifest.json':b'media manifest','rights-register.csv':b'rights'});self.ref('f1-approved-data',self.data);self.ref('f1-media',self.media);self.ref('f1-data',self.data)
        old=self.describe(self.root,code_commit=self.v2,data_commit=self.data,source_data_commit=self.data,media_commit=self.media,formed_at=AT);old=self.finalize(old);self.oldrelease=self.commit({'release.json':canon(old),'approval.json':b'legacy fixture'});self.ref('f1-releases',self.oldrelease);self.seed=self.entry(self.oldrelease,old,b'legacy fixture','1','manual');self.seed_desc=old
        rootparent=self.commit({'state.json':b'{}'});oldstate=dict(version=1,policySha256=self.rootpin,trustedCommit=self.rootcode,parent=rootparent,lastAttempt={'at':AT,'runId':'1','status':'NO_CHANGE'},lastSuccessfulCheck=AT,current=self.seed,previous=None,event='checked',runId='1',at=AT)
        self.rootstate=self.state_commit(oldstate,rootparent,self.rootcode);s2=g.migrated_state(oldstate,self.rootstate,self.v2pin,self.v2,'2',AT);self.v2state=self.state_commit(s2,self.rootstate,self.v2);s3=g.migrated_state(s2,self.v2state,self.pin,self.code,'3',AT);self.head=self.state_commit(s3,self.v2state,self.code);self.state=s3
    def ref(self,b,h):self.store.git('update-ref','refs/remotes/origin/'+b,h)
    def commit(self,files,parent=None,replace=False):
        self.store.git('read-tree',parent if parent and not replace else '--empty')
        for n,b in sorted(files.items()):
            h=self.store.git('hash-object','-w','--stdin',data=b).decode().strip();self.store.git('update-index','--add','--cacheinfo','100644',h,n)
        t=self.store.git('write-tree').decode().strip();return self.store.git('commit-tree',t,*(['-p',parent] if parent else []),data=b'fixture\n').decode().strip()
    def reachable(self,root,h,ref):self.store.git('cat-file','-t',h);self.store.git('merge-base','--is-ancestor',h,ref)
    def tree_files(self,root,h,expected):
        found=set(self.store.git('ls-tree','-r','--name-only',h).decode().splitlines());
        if found!=expected:raise ValueError('tree allowlist')
        return {n:self.store.git('show',h+':'+n) for n in found}
    def make_policy(self,v,old,pin):
        p={'version':v,'previous':{'trustedCommit':old,'policySha256':pin},'intervalMinutes':{'afterRace':30,'between':360,'offseason':1440,'weekend':15},'basePolicy':self.seed_policy,'codeOnly':'owner_dispatch_app_only','manualAdmission':'owner_pinned_A_B_only','ownerRollback':'exact_previous_attested','interruptedRecovery':'owner_pinned_exact_current_attested'}
        if v==3:p['application']=e.APP_CONTRACT
        return p
    def policy_v1(self,raw,pin,code):
        if sha(raw)!=pin or code!=self.rootcode or json.loads(raw)!=self.seed_policy:raise ValueError('bad root')
        return self.seed_policy
    def policy_value(self,raw,pin,code):
        v=json.loads(raw)['version'];return (e.validate_policy if v==3 else g.validate_policy if v==2 else lambda r,p,c,_:self.policy_v1(r,p,c))(raw,pin,code,self.policy_v1)
    def sign(self,raw,code):self.signed[(sha(raw),code)]=True
    def verify(self,raw,code):
        self.attested.append((sha(raw),code))
        if (sha(raw),code) not in self.signed:raise ValueError('fixture signature mismatch')
    def state_value(self,s,pin,code):
        if s['trustedCommit']!=code or s['policySha256']!=pin:raise ValueError('state authority mismatch')
        return s
    def state_commit(self,s,parent,code):
        raw=canon(s);self.sign(raw,code);h=self.commit({'state.json':raw},parent);self.ref('f1-publication-state',h);return h
    def transition(self,s,h,event,run,at,**kw):
        x=dict(s,parent=h,event=event,runId=run,at=at)
        if event=='attempt':x['lastAttempt']={'at':at,'runId':run,'status':'STARTED'}
        elif event=='checked':x['lastAttempt']=dict(s['lastAttempt'],status=kw['status'])
        elif event in ('published','reverted'):x['previous']=s['current'];x['current']=kw['entry'];x['lastAttempt']=dict(s['lastAttempt'],status='POST_DEPLOY_HTTP_PASS')
        return x
    def describe(self,root,*,code_commit,data_commit,source_data_commit,media_commit,formed_at):
        files=self.assets(code_commit);d={'codeCommit':code_commit,'dataCommit':data_commit,'sourceDataCommit':source_data_commit,'mediaCommit':media_commit,'officialSha256':sha(files['official.json']),'dataManifestSha256':sha(b'{}'),'mediaSha256':sha(files['visual-media.json']),'mediaManifestSha256':sha(b'media manifest'),'rightsRegistrySha256':sha(b'rights'),'sourceTag':'fixture','schemaVersion':'2','mediaVersion':'fixture','fileManifest':{n:{'sha256':sha(b),'bytes':len(b)} for n,b in files.items()},'formedAt':formed_at,'publicationAuthorized':False,'verificationStatus':'pending','rightsStatus':'verified'};return dict(d,releaseId=sha(canon(d)))
    def descriptor_body(self,d):
        x={k:v for k,v in d.items() if k!='releaseId'}
        if sha(canon(x))!=d['releaseId']:raise ValueError('descriptor hash')
        return x
    def finalize(self,d):
        b=self.descriptor_body(d);b.update(publicationAuthorized=True,verificationStatus='passed');return dict(b,releaseId=sha(canon(b)))
    def assets(self,co):return {**{n:self.store.git('show',co+':web/preview/'+n) for n in ('app.mjs','index.html','style.css','user.mjs')},'official.json':b'{"sports":"unchanged"}','visual-media.json':b'circuits','SOURCE.txt':b'rights'}
    def resolve_inputs(self,root,d):return self.assets(d['codeCommit']),{'official.json':b'{"sports":"unchanged"}','manifest.json':b'{}'},{'visual-media.json':b'circuits','rights-register.csv':b'rights','manifest.json':b'media manifest'}
    def materialize(self,cc,raw,meta,media,reg,d):
        if {n:{'sha256':sha(b),'bytes':len(b)} for n,b in cc.items()}!=d['fileManifest']:raise ValueError('site mismatch')
        return dict(cc)
    def entry(self,h,d,ap,run,kind='automatic'):return dict(releaseCommit=h,releaseId=d['releaseId'],approvalSha256=sha(ap),approvalType=kind,deployedAt=AT,smokeAt=AT,runId=run)
    def resolve_entry(self,root,entry,pol,pin,code):
        if entry==self.seed:return self.assets(self.seed_desc['codeCommit']),self.seed_desc
        pp,ph,pc,ap=e.authority(root,entry['releaseCommit'],pol,pin,code);f,d=e.code_files(root,entry['releaseCommit'],pp,ph,pc,ap)
        if d['releaseId']!=entry['releaseId'] or sha(self.store.git('show',entry['releaseCommit']+':auto-approval.json'))!=entry['approvalSha256']:raise ValueError('pointer mismatch')
        return f,d
    def intent_env(self,target,doc,run):return {'F1_AUTO_ENABLED':'false','F1_R054A_CODE_RELEASE':'true','F1_R054A_PUBLISH_CODE':'true','F1_R054E_APP_COMMIT':target,'F1_R054E_CODE_INTENT_SHA256':sha(canon(doc)),'GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_RUN_ID':run,'GITHUB_RUN_ATTEMPT':'1'}
    def release(self,target,run):
        self.ref(e.APP_BRANCH,target);_,old=self.resolve_entry(self.root,self.state['current'],self.policy,self.pin,self.code);raw=canon(self.state);doc=e.make_intent(self.root,self.head,raw,self.state,old,target,self.pin,self.code,live=True);env=self.intent_env(target,doc,run);out=self.root/('out'+run);out.mkdir()
        with patch.dict(os.environ,fixture_env(env),clear=True):
            e.code_preflight(self.store,self.policy,self.pin,self.code,self.head,self.state)
            attempt=self.transition(self.state,self.head,'attempt',run,AT);ah=self.state_commit(attempt,self.head,self.code);_,d=e.prepare_code(self.store,out,self.policy,self.pin,self.code,ah,attempt)
            r={n:(out/n).read_bytes() for n in self.m.AUTO_FILES};self.sign(r['auto-approval.json'],self.code);h=self.commit(r,self.state['current']['releaseCommit'],replace=True);self.ref('f1-releases',h);ap=json.loads(r['auto-approval.json']);f,got=e.code_files(self.root,h,self.policy,self.pin,self.code,ap,expected_baseline=self.state['current'],expected_run=(run,'1'),expected_state=ah);self.assertEqual(d,got)
            with self.assertRaises(ValueError):e.code_files(self.root,h,self.policy,self.pin,self.code,ap,expected_run=('999','1'))
            s=self.transition(attempt,ah,'checked',run,AT,status='CODE_CANDIDATE');sh=self.state_commit(s,ah,self.code);entry=self.entry(h,d,r['auto-approval.json'],run);self.state=self.transition(s,sh,'published',run,AT,entry=entry);self.head=self.state_commit(self.state,sh,self.code)
        return f,d,entry
    def test_three_sequential_program_releases_same_signer(self):
        revisions=[self.code];revisions.append(self.commit({'web/preview/style.css':b'v2 styling'},revisions[-1]));revisions.append(self.commit({'web/preview/app.mjs':b'v3 interface'},revisions[-1]));entries=[]
        for i,co in enumerate(revisions):
            f,d,en=self.release(co,str(10+i));entries.append(en);self.assertEqual(d['codeCommit'],co);self.assertEqual(d['officialSha256'],self.seed_desc['officialSha256']);self.assertEqual(d['rightsRegistrySha256'],self.seed_desc['rightsRegistrySha256']);self.assertEqual(d['mediaCommit'],self.media);self.assertEqual(self.state['trustedCommit'],self.code);self.assertEqual(f['user.mjs'],b'user module')
        for en,co in zip(entries,revisions):self.assertEqual(self.resolve_entry(self.root,en,self.policy,self.pin,self.code)[1]['codeCommit'],co)
        self.assertEqual(self.resolve_entry(self.root,self.state['previous'],self.policy,self.pin,self.code)[1]['codeCommit'],revisions[-2])
        self.assertEqual(len(set(x['releaseId'] for x in entries)),3)
    def test_future_authority_chain_no_fixed_generation_limit(self):
        co,pin,pol,h,s=self.code,self.pin,self.policy,self.head,self.state
        for i in range(4):
            nextpol=self.make_policy(3,co,pin);nextpin=sha(canon(nextpol));n=self.commit({g.NEW_POLICY:canon(nextpol),'tools/core.py':('new authority '+str(i)).encode()},co);self.ref('main',n);new=g.migrated_state(s,h,nextpin,n,str(30+i),AT);nh=self.state_commit(new,h,n)
            env={'F1_R054A_OLD_STATE':h,'F1_R054A_MIGRATION_SHA256':sha(canon(e.migration_intent(h,canon(s),nextpol,nextpin,n)))}
            with patch.dict(os.environ,fixture_env(env),clear=True):self.assertEqual(e.verify_lineage(self.store,nh,nextpol,nextpin,n),nh)
            self.assertEqual(len(e.chain(self.store,nextpol,nextpin,n)),4+i);co,pin,pol,h,s=n,nextpin,nextpol,nh,new
    def test_reject_out_of_scope_and_downgrade(self):
        bad=self.commit({'tools/core.py':b'changed signer'},self.code);self.ref(e.APP_BRANCH,bad)
        with self.assertRaises(ValueError):e.app_commit(self.root,bad,self.code,tip=True)
        self.ref(e.APP_BRANCH,self.code)
        with self.assertRaises(subprocess.CalledProcessError):e.app_commit(self.root,self.v2,self.code)
    def test_isolated_git_environment_preserves_process_lookup(self):
        # A non-default Git PATH must survive the same clear=True used by the fixtures.
        import shutil
        executable=shutil.which('git');self.assertIsNotNone(executable)
        folder=str(Path(executable).parent)
        lookup=folder+os.pathsep+os.environ.get('PATH','')
        with patch.dict(os.environ,{'PATH':lookup,'GITHUB_TOKEN':'synthetic-do-not-inherit','GH_TOKEN':'synthetic-do-not-inherit','F1_AUTO_ENABLED':'true','F1_R054E_CODE_INTENT_SHA256':'unrelated','GIT_CONFIG_COUNT':'1','GIT_CONFIG_KEY_0':'unrelated.key','GIT_CONFIG_VALUE_0':'unrelated'},clear=False):
            env=fixture_env({'F1_AUTO_ENABLED':'false','GITHUB_EVENT_NAME':'workflow_dispatch'})
            self.assertEqual(env['PATH'],lookup)
            self.assertEqual(env['F1_AUTO_ENABLED'],'false')
            self.assertFalse({'GITHUB_TOKEN','GH_TOKEN','F1_R054E_CODE_INTENT_SHA256','GIT_CONFIG_COUNT','GIT_CONFIG_KEY_0','GIT_CONFIG_VALUE_0'} & env.keys())
            for k,v in os.environ.items():
                if k.upper() in OS_ENV_KEYS:self.assertEqual(env[k],v)
            with patch.dict(os.environ,env,clear=True):
                self.assertTrue(os.path.samefile(shutil.which('git'),executable))
                self.assertEqual(self.store.git('cat-file','-t',self.code).strip(),b'commit')

    def test_exact_owner_pin(self):
        doc=e.make_intent(self.root,self.head,canon(self.state),self.state,self.seed_desc,self.code,self.pin,self.code,live=True);env=self.intent_env(self.code,doc,'8');e.require_code_intent(doc,env)
        for k in ('F1_R054E_CODE_INTENT_SHA256','F1_R054E_APP_COMMIT','GITHUB_RUN_ATTEMPT','F1_AUTO_ENABLED'):
            with self.assertRaises(ValueError):e.require_code_intent(doc,dict(env,**{k:'wrong'}))
    def test_app_tip_change(self):
        later=self.commit({'web/preview/app.mjs':b'later'},self.code);self.ref(e.APP_BRANCH,later)
        with self.assertRaises(ValueError):e.app_commit(self.root,self.code,self.code,tip=True)
        e.app_commit(self.root,self.code,self.code,tip=False)
    def test_missing_signature_stops_migration(self):
        self.signed.pop((sha(canon(self.state)),self.code));
        with self.assertRaises(ValueError):e.verify_lineage(self.store,self.head,self.policy,self.pin,self.code,current_anchor=False)
    def test_reject_wrong_previous_policy(self):
        bad=copy.deepcopy(self.policy);bad['previous']['policySha256']='a'*64
        with self.assertRaises(ValueError):e.chain(self.store,bad,sha(canon(bad)),self.code)
    def test_delta_rejects_sport_media_user_changes(self):
        old=self.seed_desc;new=self.describe(self.root,code_commit=self.code,data_commit=self.data,source_data_commit=self.data,media_commit=self.media,formed_at=AT);e.code_delta(old,new)
        for key in g.SAME:
            with self.assertRaises(ValueError):e.code_delta(old,dict(new,**{key:'changed'}))
        bad=copy.deepcopy(new);bad['fileManifest']['user.mjs']={'sha256':'bad'}
        with self.assertRaises(ValueError):e.code_delta(old,bad)

if __name__=='__main__':unittest.main()
