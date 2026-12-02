"""Full R054D materializer + R054E release resolver on synthetic local Git.
Attestation transport is a recorded fixture; no real cloud claims or sporting HTTP.
"""
import json,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import auto_release as a
import r054a_generation as g
import r054e_authority as e
import test_automatic_release as fixture
from test_r054e import fixture_env
from release_store import canon
from static_build import sha

class RealMaterializer(unittest.TestCase):
    def setUp(self):
        self.f=fixture.AutoTests('test_auto_release_and_two_builds');self.f.setUp();self.addCleanup(self.f.doCleanups);self.s=self.f.s;self.repo=self.f.repo;self.sig=set();self.at=self.f.seed['smokeAt'];self.rootpol=self.f.pol;self.rootpin=self.f.pin
        self.rootcode=self.child(self.f.code,{g.OLD_POLICY:canon(self.rootpol)})
        for k,v in [('OLD_CODE',self.rootcode),('OLD_PIN',self.rootpin)]:q=patch.object(g,k,v);q.start();self.addCleanup(q.stop)
        q=patch.object(a,'attest',side_effect=self.verify);q.start();self.addCleanup(q.stop);q=patch.object(a,'check');q.start();self.addCleanup(q.stop)
        self.v2pol=self.policy(2,self.rootcode,self.rootpin);self.v2pin=sha(canon(self.v2pol));self.v2=self.child(self.rootcode,{g.NEW_POLICY:canon(self.v2pol)})
        self.pol=self.policy(3,self.v2,self.v2pin);self.pin=sha(canon(self.pol));original=self.s.git('show',self.v2+':web/preview/app.mjs');self.code=self.child(self.v2,{g.NEW_POLICY:canon(self.pol),'web/preview/app.mjs':original+b'\n// R054E fixture one\n'})
        self.ref('main',self.code);self.ref(e.APP_BRANCH,self.code)
        first=a.make_commit(self.s,a.STATE,{'state.json':b'{}'},None);s=dict(self.f.state,parent=first,trustedCommit=self.rootcode,policySha256=self.rootpin,event='checked',lastAttempt={'at':self.at,'runId':'1','status':'NO_CHANGE'},lastSuccessfulCheck=self.at);h=self.record(s,first,self.rootcode)
        s2=g.migrated_state(s,h,self.v2pin,self.v2,'2',self.at);h2=self.record(s2,h,self.v2);self.state=g.migrated_state(s2,h2,self.pin,self.code,'3',self.at);self.head=self.record(self.state,h2,self.code)
    def policy(self,v,prev,pin):
        p={'version':v,'previous':{'trustedCommit':prev,'policySha256':pin},'intervalMinutes':g.config({'afterRace':30,'between':360,'offseason':1440,'weekend':15}),'basePolicy':self.rootpol,'codeOnly':'owner_dispatch_app_only','manualAdmission':'owner_pinned_A_B_only','ownerRollback':'exact_previous_attested','interruptedRecovery':'owner_pinned_exact_current_attested'}
        # config() returns validated mapping; use the explicit policy mapping.
        p['intervalMinutes']={'afterRace':30,'between':360,'offseason':1440,'weekend':15}
        if v==3:p['application']=e.APP_CONTRACT
        return p
    def ref(self,b,h):self.s.git('update-ref','refs/remotes/origin/'+b,h)
    def child(self,parent,files):
        self.s.git('read-tree',parent)
        for n,b in files.items():
            h=self.s.git('hash-object','-w','--stdin',data=b).decode().strip();self.s.git('update-index','--add','--cacheinfo','100644',h,n)
        t=self.s.git('write-tree').decode().strip();return self.s.git('commit-tree',t,'-p',parent,data=b'synthetic code revision\n').decode().strip()
    def verify(self,raw,signer):
        if (sha(raw),signer) not in self.sig:raise ValueError('fixture signer mismatch')
    def record(self,s,parent,signer):
        b=canon(s);self.sig.add((sha(b),signer));h=a.make_commit(self.s,a.STATE,{'state.json':b},parent);self.ref(a.STATE,h);return h
    def test_three_sequential_releases_real_materializer(self):
        original,base=a.resolve_entry(self.repo,self.state['current'],self.pol,self.pin,self.code);prior=self.code;entries=[]
        for i in range(3):
            target=prior if i==0 else self.child(prior,{'web/preview/app.mjs':self.s.git('show',prior+':web/preview/app.mjs')+f'\n// fixture {i+1}\n'.encode()});self.ref(e.APP_BRANCH,target);run=str(20+i);_,old=a.resolve_entry(self.repo,self.state['current'],self.pol,self.pin,self.code);doc=e.make_intent(self.repo,self.head,canon(self.state),self.state,old,target,self.pin,self.code,live=True)
            env={'GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_RUN_ID':run,'GITHUB_RUN_ATTEMPT':'1','F1_AUTO_ENABLED':'false','F1_R054A_CODE_RELEASE':'true','F1_R054A_PUBLISH_CODE':'true','F1_R054E_APP_COMMIT':target,'F1_R054E_CODE_INTENT_SHA256':sha(canon(doc))};out=self.f.root/('r054e-'+run);out.mkdir()
            with patch.dict(os.environ,fixture_env(env),clear=True):
                e.code_preflight(self.s,self.pol,self.pin,self.code,self.head,self.state);attempt=a.transition(self.state,self.head,'attempt',run,self.at);ah=self.record(attempt,self.head,self.code);r,d=e.prepare_code(self.s,out,self.pol,self.pin,self.code,ah,attempt);self.assertEqual(r['status'],'CODE_CANDIDATE')
                files={n:(out/n).read_bytes() for n in a.AUTO_FILES};self.sig.add((sha(files['auto-approval.json']),self.code));h=a.make_commit(self.s,'f1-releases',files,self.state['current']['releaseCommit']);self.ref('f1-releases',h)
                site,desc=a.automatic_files(self.repo,h,self.pol,self.pin,self.code,expected_baseline=self.state['current'],expected_run=(run,'1'),expected_state=ah);self.assertEqual(desc,d);self.assertEqual({k:v for k,v in site.items() if k not in ('app.mjs','release-manifest.json')},{k:v for k,v in original.items() if k not in ('app.mjs','release-manifest.json')});self.assertEqual(d['officialSha256'],base['officialSha256']);self.assertEqual(d['rightsRegistrySha256'],base['rightsRegistrySha256'])
                s=a.transition(attempt,ah,'checked',run,self.at,status='CODE_CANDIDATE');sh=self.record(s,ah,self.code);entry=dict(releaseCommit=h,releaseId=d['releaseId'],approvalSha256=sha(files['auto-approval.json']),approvalType='automatic',deployedAt=self.at,smokeAt=self.at,runId=run);self.state=a.transition(s,sh,'published',run,self.at,entry=entry);self.head=self.record(self.state,sh,self.code);entries.append(entry);prior=target
        self.assertEqual(len({x['releaseId'] for x in entries}),3);self.assertEqual(self.state['trustedCommit'],self.code)
        for entry in entries:a.resolve_entry(self.repo,entry,self.pol,self.pin,self.code)
        # An authorized rollback resolves exactly the prior historic release, not rebuilt current HEAD.
        target,details=a.continuity.rollback_details(self.repo,self.state,self.pol,self.pin,self.code);self.assertEqual(target['releaseId'],entries[-2]['releaseId']);self.assertEqual(details['target'],entries[-2]);restored,_=a.resolve_entry(self.repo,entries[-2],self.pol,self.pin,self.code);self.assertEqual(restored['official.json'],original['official.json'])
if __name__=='__main__':unittest.main()
