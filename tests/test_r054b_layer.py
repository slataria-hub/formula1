import sys,unittest,copy,json,tempfile
from pathlib import Path
from datetime import datetime,timezone
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import r054b_layer as l
import r054b_release as rel
NOW=datetime(2031,5,4,20,tzinfo=timezone.utc)
K='2031-R02-qualifying'

def fixture(kind='qualifying'):
    drivers=[dict(id='f1db:a',givenName='Al',familyName='Alpha',birthDate='2000-01-01'),dict(id='f1db:b',givenName='Be',familyName='Beta',birthDate='2001-02-02')]
    team=dict(id='f1db:t',name='Team T');circuit=dict(id='f1db:c',name='Circuit C',country='Testland');prior=[dict(driverId=x['id'],constructorId=team['id']) for x in drivers]
    old=dict(id='2031-R01',season=2031,round=1,date='2031-04-04',status='completed',circuitId=circuit['id'],externalEventId='f1db:e1',sessions=[dict(id='2031-R01-race',kind='race',status='final',results=prior)])
    s=dict(id='2031-R02-'+kind,kind=kind,status='scheduled',scheduledAt='2031-05-04T12:00:00+00:00',results=[])
    e=dict(id='2031-R02',season=2031,round=2,date='2031-05-04',status='scheduled',circuitId=circuit['id'],externalEventId='f1db:e2',sessions=[s])
    b=dict(schemaVersion='2.0.0',datasetStatus='verified',drivers=drivers,constructors=[team],circuits=[circuit],events=[old,e],standings=[dict(season=2031,kind='drivers',afterRound=1,rows=[dict(entityId='f1db:a',points=25)])],fastestLaps=[])
    endpoint,field=l.ENDPOINTS[kind];rows=[]
    for i,d in enumerate(drivers,1):
        r=dict(number=str(i),position=str(i),Driver=dict(driverId=d['id'].split(':')[1],givenName=d['givenName'],familyName=d['familyName'],dateOfBirth=d['birthDate']),Constructor=dict(constructorId='t',name='Team T'))
        if kind=='qualifying':r.update(Q1='1:23.000' if i==1 else '1:24.000',Q2='',Q3='')
        else:r.update(positionText=str(i),status='Finished',laps='50',points='25' if i==1 else '18',grid=str(i),Time={'millis':'5000000','time':'1:23:20.000'} if i==1 else {'time':'+2.000'},FastestLap={'rank':'1','lap':'40','Time':{'time':'1:23.000'}} if i==1 else {})
        rows.append(r)
    r=dict(season='2031',round='2',date=e['date'],Circuit=dict(circuitId='c',circuitName='Circuit C',Location={'country':'Testland'}));r[field]=rows;doc={'MRData':{'total':str(len(rows)),'offset':'0','RaceTable':{'Races':[r]}}}
    return b,e,s,doc

def entry(b,e,s,doc):return l.normalize(b,e,s,doc,{'sha256':l.sha(l.canon(doc))},NOW)
def rows(doc,kind):return doc['MRData']['RaceTable']['Races'][0][l.ENDPOINTS[kind][1]]
class Fake:
    def __init__(self,result):self.result=result;self.calls=[]
    def get(self,url,ttl):
        self.calls.append(url)
        if isinstance(self.result,Exception):raise self.result
        return self.result,dict(provider='Jolpica',url=url,sha256=l.sha(l.canon(self.result)))

class LayerTests(unittest.TestCase):
    def test_jolpica_without_openf1_on_same_f1db(self):
        b,e,s,j=fixture();raw=l.canon(b);client=Fake(j);payload,report=l.poll(b,l.empty(),client,NOW);self.assertEqual(len(client.calls),1);self.assertTrue(client.calls[0].startswith(l.API));self.assertEqual(report['sessions'][K],'PRELIMINARY');self.assertEqual(l.canon(b),raw);self.assertEqual(l.view(b,payload['entries'][0])['status'],'provisional');self.assertFalse(report['publicationAuthorized'])
    def test_optional_null_never_zero(self):
        b,e,s,j=fixture();v=entry(b,e,s,j)['rows'][0];self.assertEqual(v['values']['Q1'],83000);self.assertIsNone(v['values']['Q2']);self.assertEqual(v['states']['Q2'],'missing');self.assertEqual(v['states']['points'],'not_applicable')
    def test_fill_missing_and_repeat(self):
        b,e,s,j=fixture();a=entry(b,e,s,j);p={'version':1,'entries':[a]};rows(j,'qualifying')[0]['Q2']='1:22.000';n=entry(b,e,s,j);new,report=l.update(b,p,{K:n});self.assertEqual(new['entries'][0]['rows'][0]['values']['Q2'],82000);same,status=l.update(b,new,{K:n});self.assertEqual(same,new);self.assertEqual(status[K],'NO_CHANGE');rel.validate_transition(b,p,new)
    def test_conflict_retains_previous(self):
        b,e,s,j=fixture();a=entry(b,e,s,j);p={'version':1,'entries':[a]};rows(j,'qualifying')[0]['Q1']='1:23.001';n=entry(b,e,s,j);new,report=l.update(b,p,{K:n});self.assertEqual(new,p);self.assertEqual(report[K],'CORRECTION_REVIEW_REQUIRED');self.assertRaisesRegex(ValueError,'FIELD_REGRESSION',rel.validate_transition,b,p,{'version':1,'entries':[n]})
    def test_no_data_and_http_error_retain(self):
        b,e,s,j=fixture();p={'version':1,'entries':[entry(b,e,s,j)]};empty={'MRData':{'total':'0','offset':'0','RaceTable':{'Races':[]}}};new,rep=l.poll(b,p,Fake(empty),NOW);self.assertEqual(new,p);self.assertEqual(rep['sessions'][K],'NO_DATA_RETAINED');new,rep=l.poll(b,p,Fake(HTTPError(l.API,429,'rate',{},None)),NOW);self.assertEqual(new,p);self.assertEqual(rep['sessions'][K],'RATE_LIMITED')
    def test_rights_block_before_fetch(self):
        b,e,s,j=fixture();p=copy.deepcopy(l.POLICY);p['sources']={};client=Fake(j);self.assertRaisesRegex(ValueError,'POLICY',l.poll,b,l.empty(),client,NOW,p);self.assertEqual(client.calls,[])
    def test_future_and_wrong_identity(self):
        b,e,s,j=fixture();j['MRData']['RaceTable']['Races'][0]['round']='3';self.assertRaisesRegex(ValueError,'EVENT_IDENTITY',entry,b,e,s,j)
        b,e,s,j=fixture();s['scheduledAt']='2031-05-05T00:00:00Z';self.assertRaisesRegex(ValueError,'BEFORE_SESSION',entry,b,e,s,j)
    def test_duplicate_driver_and_unmapped(self):
        b,e,s,j=fixture();rows(j,'qualifying')[1]['Driver']=rows(j,'qualifying')[0]['Driver'];self.assertRaisesRegex(ValueError,'DUPLICATE_DRIVER',entry,b,e,s,j)
        b,e,s,j=fixture();rows(j,'qualifying')[0]['Driver']['dateOfBirth']='2002-01-01';self.assertRaises(ValueError,entry,b,e,s,j)
    def test_later_f1db_supersedes_only_observed(self):
        b,e,s,j=fixture();a=entry(b,e,s,j);p={'version':1,'entries':[a]};view=l.view(b,a);s.update(status='final',results=view['results']);self.assertEqual(l.reconcile(b,a),'SUPERSEDED');new,status=l.update(b,p,{});self.assertEqual(new,l.empty());rel.validate_transition(b,p,new);self.assertEqual(status[K],'SUPERSEDED');self.assertEqual(len(s['results']),2);self.assertEqual(b['standings'][0]['afterRound'],1)
    def test_historical_missing_and_conflict(self):
        b,e,s,j=fixture();a=entry(b,e,s,j);p={'version':1,'entries':[a]};s.update(status='final',results=l.view(b,a)['results']);s['results'][0]['qualifyingTimesMs'][0]=None;self.assertEqual(l.reconcile(b,a),'HISTORICAL_INCOMPLETE');self.assertEqual(l.update(b,p,{})[0],p);s['results'][0]['qualifyingTimesMs'][0]=83001;self.assertEqual(l.reconcile(b,a),'CONFLICT');self.assertEqual(l.update(b,p,{})[0],p)
    def test_race_fastest_gap_grid(self):
        b,e,s,j=fixture('race');a=entry(b,e,s,j);v=a['rows'][0]['values'];self.assertEqual((v['fastestTimeMs'],v['timeMs'],v['gridPosition'],v['points']),(83000,5000000,1,25));self.assertEqual(a['rows'][1]['values']['gapMs'],2000);self.assertIsNone(v['gapMs'])
    def test_special_statuses(self):
        b,e,s,j=fixture('race');r=rows(j,'race')[1];r.update(positionText='D',status='Disqualified',points='0',laps='30');a=entry(b,e,s,j);v=a['rows'][1]['values'];self.assertIsNone(v['position']);self.assertEqual(v['status'],'dsq');self.assertEqual(v['points'],0)
        r.update(positionText='W',status='Did not start',laps='0');self.assertFalse(entry(b,e,s,j)['rows'][1]['values']['started']);r.update(positionText='2',status='Retired',laps='30');v=entry(b,e,s,j)['rows'][1]['values'];self.assertTrue(v['classified']);self.assertEqual(v['status'],'retired')
    def test_layer_hashes_license_and_tamper(self):
        b,e,s,j=fixture();p={'version':1,'entries':[entry(b,e,s,j)]};raw=l.canon(b);op,meta=l.pack(raw,p);self.assertEqual(l.verify(raw,op,meta),p);self.assertEqual(l.parse(meta)['rights']['license'],l.LICENSE);self.assertRaises(ValueError,l.verify,raw,op+b' ',meta);self.assertRaises(ValueError,l.verify,raw+b' ',op,meta)
    def test_reject_drop_before_confirmed_historical(self):
        b,e,s,j=fixture();p={'version':1,'entries':[entry(b,e,s,j)]};self.assertRaisesRegex(ValueError,'ROW_LOST',rel.validate_transition,b,p,l.empty())
    def test_sprint(self):
        b,e,s,j=fixture('sprint');a=entry(b,e,s,j);self.assertEqual(a['kind'],'sprint');self.assertEqual(a['rows'][0]['values']['points'],25)
    def test_invalid_page_and_source(self):
        b,e,s,j=fixture();j['MRData']['total']='3';self.assertRaisesRegex(ValueError,'PAGINATION',entry,b,e,s,j)
        b,e,s,j=fixture();a=entry(b,e,s,j);a['source']='openf1';self.assertRaises(ValueError,l.pack,l.canon(b),{'version':1,'entries':[a]})
    def test_partial_roster_sequence_and_provenance(self):
        from datetime import timedelta
        b,e,s,j=fixture();full=copy.deepcopy(j);rows(j,'qualifying').pop();j['MRData']['total']='1';first=entry(b,e,s,j);old,status=l.update(b,l.empty(),{K:first});self.assertEqual(status[K],'PRELIMINARY');self.assertEqual(len(old['entries'][0]['rows']),1)
        nxt=l.normalize(b,e,s,full,{'sha256':l.sha(l.canon(full))},NOW+timedelta(minutes=1));new,status=l.update(b,old,{K:nxt});self.assertEqual(status[K],'PRELIMINARY');self.assertEqual(len(new['entries'][0]['rows']),2);self.assertEqual(new['entries'][0]['rows'][0],first['rows'][0]);rel.validate_transition(b,old,new)
        again,status=l.update(b,new,{K:nxt});self.assertEqual(again,new);self.assertEqual(status[K],'NO_CHANGE')
        conflict=copy.deepcopy(full);rows(conflict,'qualifying')[0]['Q1']='1:23.002';changed=l.normalize(b,e,s,conflict,{'sha256':l.sha(l.canon(conflict))},NOW+timedelta(minutes=2));self.assertEqual(l.update(b,new,{K:changed}),(new,{K:'CORRECTION_REVIEW_REQUIRED'}))
        self.assertEqual(l.update(b,new,{K:first}),(new,{K:'CORRECTION_REVIEW_REQUIRED'}));self.assertRaisesRegex(ValueError,'ROSTER_REMOVED',rel.validate_transition,b,new,{'version':1,'entries':[dict(first,observedAt=nxt['observedAt'])]})
    def test_genuine_unknown_driver_keeps_known_rows(self):
        b,e,s,j=fixture();r=rows(j,'qualifying')[0];r['Driver']={'driverId':'future-entrant','givenName':'Unknown','familyName':'New','dateOfBirth':'2009-01-01'}
        ent=entry(b,e,s,j);self.assertEqual(ent['sourceRowCount'],2);self.assertEqual(ent['unmappedCount'],1);self.assertEqual(ent['rows'][0]['driverId'],'f1db:b');self.assertEqual(ent['rows'][0]['values']['position'],2)
        p,st=l.update(b,l.empty(),{K:ent});self.assertEqual(st[K],'PRELIMINARY_IDENTITY_PARTIAL');rel.validate_transition(b,l.empty(),p);self.assertNotIn(b'future-entrant',l.canon(p))
        self.assertEqual(l.verify(l.canon(b),*l.pack(l.canon(b),p)),p)
    def test_final_recent_missing_and_conflict(self):
        from datetime import timedelta
        b,e,s,j=fixture();ent=entry(b,e,s,j);s.update(status='final',results=l.view(b,ent)['results']);s['results'][0]['qualifyingTimesMs'][0]=None;original=l.canon(b)
        self.assertIn(K,[t['id'] for _,t in l.targets(b,NOW)]);p,status=l.update(b,l.empty(),{K:ent});self.assertEqual(status[K],'PRELIMINARY');self.assertEqual(l.reconcile(b,p['entries'][0]),'HISTORICAL_INCOMPLETE');rel.validate_transition(b,l.empty(),p);self.assertEqual(l.canon(b),original)
        s['results'][0]['qualifyingTimesMs'][0]=83001;new,status=l.update(b,p,{K:ent});self.assertEqual(new,p);self.assertEqual(status[K],'CONFLICT');self.assertNotIn(K,[t['id'] for _,t in l.targets(b,NOW+timedelta(days=8))])
    def test_manual_historical_correction_retires_only_confirmed_identity(self):
        b,e,s,j=fixture();ent=entry(b,e,s,j);p={'version':1,'entries':[ent]};s.update(status='final',results=l.view(b,ent)['results']);s['results'][0]['qualifyingTimesMs'][0]=83001
        self.assertEqual(l.update(b,p,{})[0],p);self.assertEqual(rel.manual_reconcile(b,p),l.empty());s['results'].pop();self.assertEqual(rel.manual_reconcile(b,p),p)
if __name__=='__main__':unittest.main()
