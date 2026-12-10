"""Focused contract fixtures, not a real GitHub attestation or cloud deployment."""
import sys,unittest,copy,json,types,tempfile,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import r054b_layer as l,r054b_release as r,r054e_authority as app,r054a_generation as g,r054d_recovery as recovery
from test_r054b_layer import fixture,entry,NOW,Fake

# Minimal deterministic stand-in for existing exact historical resolver. The real resolver
# is tested separately by the unchanged R054E and Pages integration suites on the owner checkout.
class Harness:
    def __init__(self):
        self.base,e,s,j=fixture();self.raw=l.canon(self.base);self.payload={'version':1,'entries':[entry(self.base,e,s,j)]};self.code={'app.mjs':b'function r054bLoadOperational('};self.meta=b'original historical manifest';self.media=b'original media';self.registry=b'original registry';self.mf=b'original media manifest'
        self.d={k:'a'*64 for k in g.SAME};self.d.update(codeCommit='b'*40,dataCommit='c'*40,sourceDataCommit='d'*40,mediaCommit='e'*40,contractVersion=1,sourceTag='fixture',schemaVersion='2.0.0',mediaVersion='fixture',formedAt=NOW.isoformat(),verificationStatus='passed',rightsStatus='verified',publicationAuthorized=True,mediaManifestSha256=l.sha(self.mf));self.d.update(self.derived())
        self.d['releaseId']=l.sha(l.canon(self.d));self.p=types.SimpleNamespace(resolve_inputs=self.resolve_inputs,materialize=self.materialize,descriptor_body=self.descriptor_body,validate_time=l.dt);self.core=types.SimpleNamespace(p=self.p,canon=l.canon,parse_json=l.parse,record=lambda b:{'bytes':len(b),'sha256':l.sha(b)},inspect_bytes=lambda n,b:[])
    def derived(self):
        files=self.base_files();return dict(officialSha256=l.sha(self.raw),dataManifestSha256=l.sha(self.meta),mediaSha256=l.sha(self.media),rightsRegistrySha256=l.sha(self.registry),sourceTag='fixture',schemaVersion='2.0.0',mediaVersion='fixture',fileManifest={n:{'bytes':len(b),'sha256':l.sha(b)} for n,b in files.items()})
    def base_files(self):return {**self.code,'official.json':self.raw,'SOURCE.txt':b'F1DB CC BY 4.0\n','visual-media.json':self.media}
    def resolve_inputs(self,root,d):return self.code,{'official.json':self.raw,'manifest.json':self.meta},{'visual-media.json':self.media,'rights-register.csv':self.registry,'manifest.json':self.mf}
    def materialize(self,*args):return self.base_files(),self.derived()
    def descriptor_body(self,d):return r.descriptor_body(d,set(self.d)-{'releaseId'})
    def compose(self,payload=None):return r.compose(None,self.d,self.payload if payload is None else payload,self.d['releaseId'],l.POLICY,NOW.isoformat())
class ReleaseTests(unittest.TestCase):
    def setUp(self):self.h=Harness();self.p=patch.object(r,'a',return_value=self.h.core);self.p.start();self.addCleanup(self.p.stop)
    def test_prepare_no_f1db_change_uses_jolpica(self):
        _,_,_,j=fixture();client=Fake(j);h=self.h
        h.core.resolve_entry=lambda *args:(h.base_files(),h.d)
        h.core.prepare_f1db_candidate=lambda *args:({'status':'NO_CHANGE'},None)
        h.core.stamp=lambda:NOW.isoformat()
        with tempfile.TemporaryDirectory() as tmp,patch('r054b_transport.Client',return_value=client),patch.object(r,'datetime',types.SimpleNamespace(now=lambda tz:NOW)),patch.dict(os.environ,{'GITHUB_RUN_ID':'1','GITHUB_RUN_ATTEMPT':'1'}):
            out=Path(tmp);report,d=r.prepare(types.SimpleNamespace(repo=None),out,{'version':4,'operational':l.POLICY},'a'*64,'b'*40,'c'*40,{'current':{'releaseId':h.d['releaseId']}})
            self.assertEqual(report['status'],'OPERATIONAL_CANDIDATE');self.assertEqual(len(client.calls),1);self.assertEqual(d['officialSha256'],h.d['officialSha256']);self.assertEqual(d['previousReleaseId'],h.d['releaseId']);self.assertEqual(l.parse((out/'review.json').read_bytes())['historicalReview'],None)
    def test_dual_site_keeps_exact_official_and_rights(self):
        d,proof=self.h.compose();f=r.materialize(None,d,proof,l.POLICY);self.assertEqual(f['official.json'],self.h.raw);self.assertIn(b'CC BY-NC-SA 4.0',f['SOURCE.txt']);self.assertEqual(l.sha(f['operational.json']),d['operationalSha256']);self.assertEqual(d['previousReleaseId'],self.h.d['releaseId'])
    def test_tampered_layer_and_manifest_fail(self):
        d,proof=self.h.compose();p=copy.deepcopy(proof);p['operational']['entries'][0]['rows'][0]['values']['Q1']+=1;self.assertRaises(ValueError,r.materialize,None,d,p,l.POLICY);p=copy.deepcopy(proof);p['operationalManifest']['rights']['license']='fake';self.assertRaises(ValueError,r.materialize,None,d,p,l.POLICY)
    def test_historical_tamper_fails(self):
        d,proof=self.h.compose();self.h.raw+=b' ';self.assertRaises(ValueError,r.materialize,None,d,proof,l.POLICY)
    def test_code_only_cannot_drop_layer(self):
        d,proof=self.h.compose();n=copy.deepcopy(d);n['codeCommit']='f'*40;n['fileManifest']['app.mjs']={'bytes':1,'sha256':'f'*64};self.assertEqual(app.code_delta(d,n),['app.mjs']);n['operationalSha256']='a'*64;self.assertRaisesRegex(ValueError,'operational layer changed',app.code_delta,d,n)
    def test_interrupted_dual_pending(self):
        self.assertTrue(recovery.unresolved({'event':'checked','lastAttempt':{'status':'OPERATIONAL_CANDIDATE'}}));self.assertRaises(ValueError,recovery.require_quiescent,{'event':'checked','lastAttempt':{'status':'OPERATIONAL_CANDIDATE'}})
    def test_no_relabeling_unverified_as_historical(self):
        d,p=self.h.compose();n=copy.deepcopy(d);n['dataCommit']='f'*40;self.assertRaisesRegex(ValueError,'ALTERED_HISTORY',r.check_historical,None,d,n,{'historicalReview':None})
    def test_exact_prior_layers_for_rollback_fixture(self):
        d,p=self.h.compose();f=r.materialize(None,d,p,l.POLICY);self.assertEqual(r.prior_payload(f,d,l.POLICY),self.h.payload);old=self.h.base_files();self.assertEqual(r.prior_payload(old,self.h.d,l.POLICY),l.empty());self.assertNotIn('operational.json',old);self.assertEqual(f['official.json'],old['official.json'])
    def test_descriptor_digest_covers_previous(self):
        d,p=self.h.compose();d['previousReleaseId']='a'*64;self.assertRaisesRegex(ValueError,'RELEASE_ID',r.materialize,None,d,p,l.POLICY)
    def test_coverage_cannot_contain_raw_payload(self):
        c={'status':'NO_CHANGE','checkedAt':NOW.isoformat(),'operationalAttempts':{'2031-R02-qualifying':'OBSERVED'},'operationalSessions':{'2031-R02-qualifying':'PRELIMINARY'},'calendarYearsMissing':[2032],'unsupported':['new_identity_without_f1db','independent_confirmation_not_authorized'],'supplemental':{}};r.validate_coverage(self.h.base,c);c['raw']={};self.assertRaises(ValueError,r.validate_coverage,self.h.base,c)
    def test_first_empty_dual_and_subsequent_code_only_prepare_and_resolve(self):
        h=self.h;prior={'current':{'releaseId':h.d['releaseId'],'releaseCommit':'a'*40}};attempt={'current':prior['current'],'parent':'c'*40,'runId':'1'};h.core.resolve_entry=lambda *args:(h.base_files(),h.d);h.core.prepare_f1db_candidate=lambda *args:({'status':'NO_CHANGE'},None);h.core.stamp=lambda:NOW.isoformat()
        empty={'MRData':{'total':'0','offset':'0','RaceTable':{'Races':[]}}};pin='a'*64;code='b'*40;state='c'*40;pol={'version':4,'operational':l.POLICY}
        with tempfile.TemporaryDirectory() as tmp,patch('r054b_transport.Client',return_value=Fake(empty)),patch.object(r,'datetime',types.SimpleNamespace(now=lambda tz:NOW)),patch.dict(os.environ,{'GITHUB_RUN_ID':'1','GITHUB_RUN_ATTEMPT':'1','F1_R054E_APP_COMMIT':'f'*40}):
            out=Path(tmp);report,dual=r.prepare(types.SimpleNamespace(repo=None),out,pol,pin,code,state,attempt);self.assertEqual(report['status'],'OPERATIONAL_CANDIDATE');self.assertEqual(dual['contractVersion'],2);self.assertEqual(dual['officialSha256'],h.d['officialSha256']);self.assertEqual(dual['previousReleaseId'],h.d['releaseId']);proof=l.parse((out/'review.json').read_bytes());self.assertEqual(proof['operational'],l.empty());dual_files=r.materialize(None,dual,proof,l.POLICY)
            h.core.resolve_entry=lambda *args:(dual_files,dual);prior={'current':{'releaseId':dual['releaseId'],'releaseCommit':'a'*40}};attempt={'current':prior['current'],'parent':'c'*40,'runId':'1'}
            report,repeat=r.prepare(types.SimpleNamespace(repo=None),out,pol,pin,code,state,attempt);self.assertIsNone(repeat)
            # Exact app bytes change, neither sporting file changes. Use actual code-only
            # preparer and resolver, mock only I/O, authority receipt and Git/attestation.
            h.code['app.mjs']+=b'// UI revision';h.p.describe=lambda root,**kw:dict(h.d,codeCommit=kw['code_commit'],fileManifest=h.derived()['fileManifest']);h.core.check=lambda f:None;h.core.Store=lambda root:types.SimpleNamespace(repo=root);h.core.entry_valid=lambda b:b;h.p.commit_id=lambda x:x;h.core.AUTO_FILES={'release.json','review.json','auto-approval.json'};h.p.tree_files=lambda *a:{n:(out/n).read_bytes() for n in h.core.AUTO_FILES};intent={'exact_fixture_intent':True}
            import r054c_continuity as c
            with patch.object(c,'prior_for_attempt',return_value=(b'prior',prior)),patch.object(c,'read_state',return_value=(b'attempt',attempt)),patch.object(app,'make_intent',return_value=intent),patch.object(app,'require_code_intent'),patch.object(g,'verify_ancestor'):
                status,new=r.prepare_code(types.SimpleNamespace(repo=None),out,pol,pin,code,state,attempt);self.assertEqual(status['status'],'CODE_CANDIDATE');self.assertEqual(new['contractVersion'],2);self.assertEqual(new['operationalSha256'],dual['operationalSha256']);self.assertEqual(new['officialSha256'],dual['officialSha256']);ap=l.parse((out/'auto-approval.json').read_bytes());files,desc=r.resolve(None,'d'*40,pol,pin,code,ap,expected_baseline=prior['current'],expected_run=('1','1'),expected_state=state,proof_verifier=lambda *args:None);self.assertEqual(desc,new);self.assertEqual(files['operational.json'],dual_files['operational.json']);self.assertEqual(files['official.json'],dual_files['official.json'])
if __name__=='__main__':unittest.main()
