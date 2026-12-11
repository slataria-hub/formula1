"""Synthetic regression fixtures; never interpreted as sports or cloud evidence."""
import copy,json,os,sys,tempfile,unittest
from datetime import datetime,timezone,timedelta,date
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import r054b_layer as l,r054b_release as release,r17_forecast as f,r17_authority as a,r17_status as status,auto_release as auto
from test_r054b_layer import fixture,Fake,NOW
from test_r054b_release import Harness

class TestR17(unittest.TestCase):
    def batch_fixture(self):
        drivers=[dict(id='f1db:a',givenName='Al',familyName='Alpha',birthDate='2000-01-01'),dict(id='f1db:b',givenName='Be',familyName='Beta',birthDate='2001-02-02')]
        team=dict(id='f1db:t',name='Team T');circuit=dict(id='f1db:c',name='Circuit C',country='Testland')
        source=dict(id='f1db-src',provider='F1DB',url='https://github.com/f1db/f1db',revision='fixture')
        events=[];n=0
        for i in range(18):
            d=str(date(2030,1,5)+timedelta(days=14*i));events.append(self.past_event(n:=n+1,2030,d,drivers,team,circuit,source['id']))
        for i in range(4):
            d=str(date(2031,3,1)+timedelta(days=14*i));events.append(self.past_event(n:=n+1,2031,d,drivers,team,circuit,source['id']))
        target=dict(id='2031-R23',season=2031,round=23,date='2031-05-05',status='scheduled',circuitId=circuit['id'],externalEventId='f1db:race-23',sourceIds=[source['id']],sessions=[dict(id='2031-R23-race',kind='race',status='scheduled',scheduledAt=None,results=[]),dict(id='2031-R23-qualifying',kind='qualifying',status='scheduled',scheduledAt=None,results=[])])
        base=dict(schemaVersion='2.0.0',datasetStatus='verified',sources=[source],drivers=drivers,constructors=[team],circuits=[circuit],events=events+[target],standings=[],fastestLaps=[])
        circ=dict(circuitId='c',circuitName='Circuit C',Location={'country':'Testland'})
        races_doc={'MRData':{'total':'1','offset':'0','RaceTable':{'Races':[dict(season='2031',round='23',date='2031-05-05',time='13:00:00Z',Qualifying=dict(date='2031-05-04',time='12:00:00Z'),Circuit=circ)]}}}
        qrows=[]
        for i,d in enumerate(drivers,1):
            qrows.append(dict(number=str(i),position=str(i),Driver=dict(driverId=d['id'].split(':')[1],givenName=d['givenName'],familyName=d['familyName'],dateOfBirth=d['birthDate']),Constructor=dict(constructorId='t',name='Team T'),Q1='1:23.000' if i==1 else '1:24.000',Q2='',Q3=''))
        quali_doc={'MRData':{'total':str(len(qrows)),'offset':'0','RaceTable':{'Races':[dict(season='2031',round='23',date='2031-05-05',Circuit=circ,QualifyingResults=qrows)]}}}
        return base,races_doc,quali_doc
    def past_event(self,round_,season,d,drivers,team,circuit,source_id):
        def res(pos,kind):
            return [dict(driverId=drivers[0]['id'],constructorId=team['id'],position=1 if pos else 2,classified=True,status='finished'),dict(driverId=drivers[1]['id'],constructorId=team['id'],position=2 if pos else 1,classified=True,status='finished')]
        sessions=[dict(id=f'{season}-R{round_:02d}-race',kind='race',status='final',sourceIds=[source_id],results=res(round_%2==0,'race')),dict(id=f'{season}-R{round_:02d}-qualifying',kind='qualifying',status='final',sourceIds=[source_id],results=res(round_%2==0,'qualifying'))]
        return dict(id=f'{season}-R{round_:02d}',season=season,round=round_,date=d,status='completed',circuitId=circuit['id'],externalEventId=f'f1db:race-{season}-{round_}',sourceIds=[source_id],sessions=sessions)
    def test_batch_success_path_qualifying_schedule_not_shadowed(self):
        base,races_doc,quali_doc=self.batch_fixture();history_sha=f.sha(f.canon(base))
        class DualFake:
            def get(self,url,ttl):
                doc=races_doc if '/races/' in url else quali_doc
                return doc,dict(provider='Jolpica',url=url,sha256=f.sha(f.canon(doc)))
        class FakeNow(datetime):
            @classmethod
            def now(cls,tz=None):return datetime(2031,5,5,12,0,tzinfo=timezone.utc)
        with patch.object(f,'datetime',FakeNow):
            result=f.batch(base,history_sha,DualFake(),NOW)
        self.assertEqual(result['blocked'],[]);self.assertEqual(result['status'],'FORECAST_CANDIDATES');self.assertEqual(len(result['forecasts']),1)
        p=result['forecasts'][0];self.assertEqual(p['eventId'],'2031-R23');self.assertEqual(p['sessionId'],'2031-R23-race');self.assertEqual(p['phase'],'post-Q')
        self.assertEqual(p['sourceEvidence'][-1]['qualifyingStartUTC'],'2031-05-04T12:00:00Z');self.assertAlmostEqual(sum(r['winProbability'] for r in p['rows']),1.)
        f.validate(p);f.validate_training(base,p)
    def test_abu_dhabi_repro_missing_schedule(self):
        # Observed production geometry: race date tomorrow, null scheduledAt on both sessions.
        b,e,s,j=fixture();e['date']='2031-05-05';s['scheduledAt']=None
        e['sessions'].append(dict(id='2031-R02-race',kind='race',status='scheduled',scheduledAt=None,results=[]))
        b['circuits'][0]['country']='United Arab Emirates';race=j['MRData']['RaceTable']['Races'][0];race['date']=e['date'];race['Circuit']['Location']['country']='UAE'
        self.assertEqual([x['id'] for _,x in l.targets(b,NOW)],[s['id']])
        before=l.canon(b);payload,coverage=l.poll(b,l.empty(),Fake(j),NOW)
        self.assertEqual(coverage['attempts'][s['id']],'OBSERVED');self.assertEqual(len(payload['entries'][0]['rows']),2)
        self.assertEqual(l.canon(b),before);self.assertEqual(l.verify(before,*l.pack(before,payload)),payload)
        release.validate_transition(b,l.empty(),payload)
    def test_no_future_result_fabricated(self):
        b,e,s,j=fixture();e['date']='2031-05-06';s['scheduledAt']=None
        empty={'MRData':{'total':'0','offset':'0','RaceTable':{'Races':[]}}};v,c=l.poll(b,l.empty(),Fake(empty),NOW)
        self.assertEqual(v,l.empty());self.assertEqual(c['attempts'][s['id']],'NO_DATA')
        self.assertFalse(status.classify({'status':'NO_CHANGE'},c,NOW.year)[1])
    def test_future_calendar_does_not_hide_real_failure(self):
        cov={'sessions':{'q':'NO_CHANGE'},'attempts':{'q':'OBSERVED'},'supplemental':{'calendar_2032':'NO_DATA'}}
        self.assertEqual(status.classify({'status':'NO_CHANGE'},cov,2031),('F1DB_AND_OPERATIONAL_NO_CHANGE',True,['calendar_2032']))
        cov['attempts']['q']='RATE_LIMITED';self.assertFalse(status.classify({'status':'NO_CHANGE'},cov,2031)[1])
        cov['attempts']['q']='OBSERVED';cov['supplemental']['calendar_2031']='NO_DATA';self.assertFalse(status.classify({'status':'NO_CHANGE'},cov,2031)[1])
    def test_retained_entry_with_empty_source_is_waiting_not_success(self):
        cov={'sessions':{'q':'NO_DATA_RETAINED'},'attempts':{'q':'NO_DATA'},'supplemental':{}}
        self.assertEqual(status.classify({'status':'NO_CHANGE'},cov,2031),('OPERATIONAL_EXPECTED_DATA_WAITING',False,[]))
        cov['attempts']['q']='SOURCE_ERROR'
        self.assertEqual(status.classify({'status':'NO_CHANGE'},cov,2031),('OPERATIONAL_PARTIAL_OR_BLOCKED',False,[]))
    def test_forecast_missing_rights_no_requests(self):
        h=Harness();client=Fake(Exception('must not fetch'))
        with tempfile.TemporaryDirectory() as d,patch.object(a,'RIGHTS_PATH',str(Path(d)/'missing.json')),patch.dict(os.environ,{},clear=True):
            self.assertFalse(a.prepare_optional(h.base,h.raw,client,NOW,d,h.base_files()));self.assertEqual(client.calls,[])
            self.assertNotIn('F1_FORECAST_BATCH_FILE',os.environ)
    def test_v5_sports_continue_without_rights(self):
        h=Harness();_,_,_,j=fixture();client=Fake(j);h.core.resolve_entry=lambda *args:(h.base_files(),h.d);h.core.prepare_f1db_candidate=lambda *args:({'status':'NO_CHANGE'},None);h.core.stamp=lambda:NOW.isoformat()
        import types
        with tempfile.TemporaryDirectory() as d,patch.object(release,'a',return_value=h.core),patch('r054b_transport.Client',return_value=client),patch.object(release,'datetime',types.SimpleNamespace(now=lambda tz:NOW)),patch.object(a,'RIGHTS_PATH',str(Path(d)/'missing')),patch.dict(os.environ,{'GITHUB_RUN_ID':'1','GITHUB_RUN_ATTEMPT':'1'},clear=True):
            report,desc=release.prepare(types.SimpleNamespace(repo=None),Path(d),{'version':5,'operational':l.POLICY},'a'*64,'b'*40,'c'*40,{'current':{'releaseId':h.d['releaseId']}})
            self.assertEqual(report['status'],'OPERATIONAL_CANDIDATE');self.assertEqual(len(client.calls),1);self.assertNotIn('forecastExtension',desc)
            self.assertEqual(desc['officialSha256'],h.d['officialSha256'])
    def public_fixture(self):
        h=Harness();history=h.d['officialSha256'];cutoff='2031-05-05T13:00:00+00:00';created='2031-05-04T20:01:00+00:00';observed=NOW.isoformat();license1='CC BY 4.0';license2='CC BY-NC-SA 4.0'
        evidence=[dict(source='F1DB',sha256=history,meaning='historical',license=license1,attribution='F1DB'),dict(source='jolpica',sha256='a'*64,meaning='qualifying',observedAtUTC=observed,url=l.API+'2031/2/qualifying/',license=license2,attribution='Jolpica'),dict(source='jolpica',sha256='b'*64,meaning='schedule',observedAtUTC=observed,url=l.API+'2031/races/',license=license2,attribution='Jolpica',raceStartUTC=cutoff,qualifyingStartUTC='2031-05-04T12:00:00+00:00')]
        v=dict(schema=f.SCHEMA,eventId='2031-R02',sessionId='2031-R02-race',phase='post-Q',createdAtUTC=created,cutoffUTC=cutoff,modelVersion='F1DB_JOLPICA_BASELINE_1',historicalSha256=history,trainingEventIds=['2030-R'+str(i) for i in range(1,9)],validationEventIds=['2030-R'+str(i) for i in range(9,13)],validationLogLoss=.5,sourceEvidence=evidence,rows=[dict(driverId='f1db:a',constructorId='f1db:t',winProbability=.7),dict(driverId='f1db:b',constructorId='f1db:t',winProbability=.3)],publicationAuthorized=False)
        rights=dict(version=1,approvedForDerivedForecasts=True,sources=['F1DB','jolpica'],nonCommercial=True,shareAlike=True,attribution='Synthetic fixture only',historicalSha256=history,modelVersion=v['modelVersion'],reviewer='FIXTURE ONLY',evidence={'F1DB':dict(url='https://example.invalid/license',documentSha256='b'*64,license=license1,reviewConclusion='derived_forecast_noncommercial_admitted'),'jolpica':dict(url=l.RIGHTS['termsUrl'],documentSha256='2c196c2ec2faa87b75cf77344f8af78c0a0d122f0844b53b3e764c05427ffdda',license=license2,reviewConclusion='derived_forecast_noncommercial_admitted')})
        return h,v,rights
    def test_v5_binding_and_tamper(self):
        h,v,rights=self.public_fixture();pol={'version':5,'forecast':a.CAPABILITY};pin=f.sha(f.canon(rights))
        with patch.object(release,'a',return_value=h.core):d,p=h.compose()
        d,p=a.attach(d,p,{},v,rights,pol,pin);self.assertEqual(a.verify_extension(d,p,pol,pin),f.canon(p['forecast']))
        legacy=a.legacy_descriptor(d);self.assertNotIn('forecastExtension',legacy);self.assertNotIn('forecast.json',legacy['fileManifest'])
        for mutate in [lambda x:x['forecast']['rows'][0].update(winProbability=.6),lambda x:x['forecast'].update(phase='pre-Q'),lambda x:x['forecast']['sourceEvidence'][0].update(source='OpenF1'),lambda x:x['forecastRights'].update(approvedForDerivedForecasts=False)]:
            q=copy.deepcopy(p);mutate(q)
            with self.assertRaises((ValueError,KeyError)):a.verify_extension(d,q,pol,pin)
        with self.assertRaises(ValueError):a.verify_extension(d,p,pol,'f'*64)
    def test_replay_and_new_cutoff(self):
        h,v,rights=self.public_fixture();p={'forecast':v,'coverage':{'checkedAt':NOW.isoformat()}};d={'forecastExtension':{'hash':'new'},'formedAt':'2031-05-04T20:02:00+00:00'};a.verify_new_forecast(d,{},p)
        d['formedAt']='2031-05-05T13:00:00+00:00'
        with self.assertRaises(ValueError):a.verify_new_forecast(d,{},p)
        a.verify_new_forecast(d,{'forecastExtension':d['forecastExtension']},p)
    def test_site_staging_exact_forecast(self):
        files={k:b'{}' for k in auto.p.SITE|release.EXTRA_SITE|{'forecast.json'}}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'site';auto.stage_site(out,files);self.assertEqual((out/'forecast.json').read_bytes(),b'{}')
            files.pop('operational.json')
            with self.assertRaises(ValueError):auto.stage_site(Path(d)/'bad',files)
    def test_training_excludes_unapproved_sessions(self):
        h,v,_=self.public_fixture();e=h.base['events'][0];e['sessions'][0]['sourceIds']=['OpenF1'];self.assertEqual(f.final(e,'race',{'F1DB'}),[])
    def test_standing_policy_validate_and_derive(self):
        sp=Path(__file__).resolve().parents[1]/'references/forecast-standing-policy.json'
        standing=json.loads(sp.read_text(encoding='utf-8'));pin=f.sha(f.canon(standing))
        self.assertEqual(a.validate_standing(standing,pin)['reviewer'],'Gigabite')
        rights=a.derive_rights(standing,'c'*64,'F1DB_JOLPICA_BASELINE_1')
        self.assertEqual(rights['historicalSha256'],'c'*64);self.assertEqual(rights['modelVersion'],'F1DB_JOLPICA_BASELINE_1')
        a.check_rights(rights,f.sha(f.canon(rights)),{'sourceEvidence':[{'source':'F1DB'},{'source':'jolpica'}],'historicalSha256':'c'*64,'modelVersion':'F1DB_JOLPICA_BASELINE_1'})
        revoked=copy.deepcopy(standing);revoked['revoked']=True
        self.assertRaises(ValueError,a.validate_standing,revoked,f.sha(f.canon(revoked)))
        self.assertRaises(ValueError,a.derive_rights,standing,'c'*64,'UNKNOWN_MODEL')
    def test_v6_policy_contract(self):
        import auto_release as ar
        sp=Path(__file__).resolve().parents[1]/'references/r054a-public-policy.json'
        raw=sp.read_bytes();p=a.validate_policy(raw,f.sha(raw),'6f2c46e327cba185f86bc425fac30539b41cb27a',ar.policy_v1)
        self.assertEqual(p['version'],10);self.assertEqual(p['previous'],a.PREVIOUS_V9)
        self.assertEqual(p['forecast'],a.CAPABILITY)
    def test_prepare_optional_uses_standing_policy(self):
        h=Harness();sp=Path(__file__).resolve().parents[1]/'references/forecast-standing-policy.json'
        standing=json.loads(sp.read_text(encoding='utf-8'));pin=f.sha(f.canon(standing))
        oldfiles=dict(h.base_files());oldfiles['app.mjs']=b'function r054bLoadOperational(\n// forecast.json\n'
        client=Fake(Exception('must not fetch'))
        def fake_prepare_forecast(base,raw,client,current,out,oldfiles):
            (Path(out)/'forecast-batch.json').write_bytes(f.canon({'forecasts':[],'status':'BLOCKED_NO_ELIGIBLE_AUTHORIZED_INPUTS','blocked':[]}));return False
        with tempfile.TemporaryDirectory() as d,patch.object(a,'prepare_forecast',fake_prepare_forecast),patch.dict(os.environ,{'F1_FORECAST_STANDING_POLICY_SHA256':pin,'F1_FORECAST_STANDING_POLICY_FILE':str(sp)},clear=True):
            self.assertFalse(a.prepare_optional(h.base,h.raw,client,NOW,d,oldfiles));self.assertEqual(client.calls,[])
            derived=json.loads((Path(d)/'forecast-rights-review.json').read_text(encoding='utf-8'))
            self.assertEqual(derived['reviewer'],'Gigabite');self.assertEqual(derived['historicalSha256'],f.sha(h.raw));self.assertEqual(derived['modelVersion'],'F1DB_JOLPICA_BASELINE_1')
            a.check_rights(derived,f.sha(f.canon(derived)),{'sourceEvidence':[{'source':'F1DB'},{'source':'jolpica'}],'historicalSha256':derived['historicalSha256'],'modelVersion':derived['modelVersion']})

if __name__=='__main__':unittest.main()
