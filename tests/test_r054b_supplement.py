import sys,unittest,copy,tempfile,shutil
from pathlib import Path
from datetime import timedelta,datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import r054b_layer as l,r054b_supplement as s,r054b_release as rel,r054b_private_check as private,r054b_cache as cache
from test_r054b_layer import fixture,entry,rows,NOW,K

def evidence(doc):return {'provider':'Jolpica','sha256':l.sha(l.canon(doc))}
def cal_doc(year):
    return {'MRData':{'total':'1','offset':'0','RaceTable':{'season':str(year),'Races':[{'season':str(year),'round':'1','raceName':'Test Grand Prix','date':f'{year}-04-06','Circuit':{'circuitId':'c','circuitName':'Circuit C'},'SprintQualifying':{'date':f'{year}-04-04'}}]}}}
def st_doc(kind):
    _,_,_,race=fixture('race');rr=rows(race,'race');ar=[]
    if kind=='drivers':
        for i,r in enumerate(rr,1):ar.append({'position':str(i),'positionText':str(i),'points':str(50 if i==1 else 18),'wins':str(2 if i==1 else 0),'Driver':r['Driver']})
    else:ar=[{'position':'1','positionText':'1','points':'68','wins':'2','Constructor':rr[0]['Constructor']}]
    return {'MRData':{'offset':'0','total':str(len(ar)),'StandingsTable':{'season':'2031','StandingsLists':[{'round':'2','DriverStandings' if kind=='drivers' else 'ConstructorStandings':ar}]}}}
class Routed:
    supplemental=True
    private_comparison=False
    def __init__(self,routes):self.routes=routes;self.calls=[];self.left=12
    def get(self,url,ttl):
        self.calls.append(url);self.left-=1;d=self.routes[url];return d,{**evidence(d),'url':url}
class Tests(unittest.TestCase):
    def test_complementary_fields_and_provenance(self):
        b,e,ss,j=fixture();first=entry(b,e,ss,j);old={'version':1,'entries':[first]};rows(j,'qualifying')[0].update(Q1='',Q2='1:22.000');n=l.normalize(b,e,ss,j,evidence(j),NOW+timedelta(minutes=1));out,status=l.update(b,old,{K:n});r=out['entries'][0]['rows'][0];self.assertEqual((r['values']['Q1'],r['values']['Q2']),(83000,82000));self.assertEqual(r['provenance']['Q1'],first['rows'][0]['provenance']['Q1']);self.assertEqual(r['provenance']['Q2'],n['rows'][0]['provenance']['Q2']);rel.validate_transition(b,old,out);self.assertEqual(l.update(b,out,{K:n})[0],out)
    def test_provenance_tamper(self):
        b,e,ss,j=fixture();a=entry(b,e,ss,j);n=copy.deepcopy(a);n['rows'][0]['provenance']['Q1']['evidenceSha256']='a'*64;rows(j,'qualifying')[0]['Q2']='1:22.000';new=entry(b,e,ss,j);new['rows'][0]['provenance']['Q1']=n['rows'][0]['provenance']['Q1'];self.assertRaisesRegex(ValueError,'PROVENANCE_REGRESSION',rel.validate_transition,b,{'version':1,'entries':[a]},{'version':1,'entries':[new]})
    def test_calendar_discovery_and_license(self):
        b,e,ss,j=fixture();d=cal_doc(2032);c=Routed({l.API+'2032/races/?limit=100&offset=0':d});p,status=s.refresh(b,l.empty(),c,NOW);self.assertEqual(p['calendars'][0]['year'],2032);self.assertEqual(p['calendars'][0]['rounds'][0]['sessions']['sprint_qualifying'],'2032-04-04');raw,meta=l.pack(l.canon(b),p);self.assertEqual(l.verify(l.canon(b),raw,meta),p);self.assertRaisesRegex(ValueError,'CALENDAR_LOST',rel.validate_transition,b,p,l.empty())
    def test_calendar_incomplete(self):
        d=cal_doc(2032);d['MRData']['total']='2';self.assertRaises(ValueError,s.calendar,d,2032,evidence(d),NOW)
    def test_sq_alpha_contract(self):
        b,e,ss,j=fixture('sprint_qualifying');rid='round_test1';schedule={'data':{'year':2031,'rounds':[{'number':2,'date':e['date'],'id':rid}]}};raw=[]
        for i,d in enumerate(b['drivers'],1):raw.append({'driver':{'given_name':d['givenName'],'family_name':d['familyName']},'team':{'name':'Team T'},'position':i,'position_text':str(i),'is_classified':True,'components':{'SQ1':{'time':'1:23.000'},'SQ2':{'time':'1:22.000'}} if i==1 else {'SQ1':{'time':'1:24.000'}}})
        sq={'data':{'season':{'year':2031},'round':{'id':rid,'number':2,'is_cancelled':False},'circuit':{'name':'Circuit C'},'code':'SQ','component_keys':['SQ1','SQ2','SQ3'],'results':raw}};client=Routed({s.ALPHA+'schedules/2031/':schedule,s.ALPHA+f'results/{rid}/SQ/':sq});a=s.sprint_qualifying(b,e,ss,client,NOW);self.assertEqual(a['kind'],'sprint_qualifying');self.assertEqual(a['rows'][0]['values']['Q2'],82000);self.assertIsNone(a['rows'][1]['values']['Q2']);self.assertEqual(l.view(b,a)['results'][0]['qualifyingTimesMs'],[83000,82000,None])
    def test_standings_complete_and_partial(self):
        b,e,ss,j=fixture('race');b['standings']=[{'season':2031,'kind':'drivers','afterRound':1,'rows':[{'entityId':'f1db:a','points':25},{'entityId':'f1db:b','points':0}]},{'season':2031,'kind':'constructors','afterRound':1,'rows':[{'entityId':'f1db:t','points':25}]}];p={'version':1,'entries':[entry(b,e,ss,j)]};e['sessions'].append({'id':'2031-R02-grid','kind':'grid','status':'final','results':[{'driverId':r['driverId'],'constructorId':r['constructorId']} for r in p['entries'][0]['rows']]});ds,ts=st_doc('drivers'),st_doc('constructors');routes={l.API+'2031/2/driverstandings/?limit=100&offset=0':ds,l.API+'2031/2/constructorstandings/?limit=100&offset=0':ts};c=Routed(routes);n,status=s.refresh(b,p,c,NOW);self.assertEqual(status['standings'],'PRELIMINARY');self.assertEqual(len(n['standings']),2);rel.validate_transition(b,p,n);self.assertEqual(b['standings'][0]['afterRound'],1);ts['MRData']['StandingsTable']['StandingsLists'][0]['ConstructorStandings'][0]['points']='67';n2,st=s.refresh(b,p,Routed(routes),NOW);self.assertNotIn('standings',n2);self.assertEqual(st['standings'],'STANDING_POINTS_CONFLICT')
    def test_private_comparison(self):
        b,e,ss,j=fixture();a=entry(b,e,ss,j);r=[{'driver_number':i,'first_name':d['givenName'],'last_name':d['familyName']} for i,d in enumerate(b['drivers'],1)];v=[{'driver_number':1,'position':1},{'driver_number':2,'position':2}];self.assertEqual(private.compare(b,a,r,v),'MATCH_REPRESENTED_FIELDS');v[1]['position']=1;self.assertEqual(private.compare(b,a,r,v),'CONFLICT');v.pop();self.assertEqual(private.compare(b,a,r,v),'PARTIAL_COMPARISON')
    @unittest.skipUnless(shutil.which('gpg'),'gpg not present; cloud runner test required')
    def test_encrypted_metadata_no_raw_and_tamper(self):
        from r051_metadata import Metadata
        with tempfile.TemporaryDirectory() as td:
            r=Path(td)/'private';b=Path(td)/'sealed.gpg';m=Metadata(r/'http-metadata.json',datetime.now(timezone.utc));url='https://api.jolpi.ca/ergast/f1/test';m.record(url,'RATE_LIMITED',{'Retry-After':'600'});(r/'raw.json').write_text('PRIVATE_RAW_SENTINEL');key='test-key-'+'x'*50
            self.assertEqual(cache.transform('seal',r,b,key),'SEALED_METADATA_ONLY');self.assertNotIn(b'PRIVATE_RAW_SENTINEL',b.read_bytes());target=Path(td)/'other';self.assertEqual(cache.transform('restore',target,b,key),'RESTORED');self.assertTrue(Metadata(target/'http-metadata.json',datetime.now(timezone.utc)).blocked(url));self.assertFalse((target/'raw.json').exists());bad=bytearray(b.read_bytes());bad[-12]^=1;b.write_bytes(bad);self.assertEqual(cache.transform('restore',Path(td)/'bad',b,key),'CACHE_REJECTED')
    def test_session_roster_substitution_and_absent_season_driver(self):
        b,e,ss,j=fixture('race');b['drivers'].append(dict(id='f1db:c3',givenName='Ce',familyName='Gamma',birthDate='2002-03-03'))
        b['standings']=[{'season':2031,'kind':'drivers','afterRound':1,'rows':[{'entityId':'f1db:a','points':25},{'entityId':'f1db:b','points':10}]},{'season':2031,'kind':'constructors','afterRound':1,'rows':[{'entityId':'f1db:t','points':35}]}]
        rr=rows(j,'race');rr[1]['Driver']=dict(driverId='c3',givenName='Ce',familyName='Gamma',dateOfBirth='2002-03-03');rr[1]['points']='0';rr[1].update(positionText='W',status='Did not start',laps='0');rr[1].pop('Time',None)
        grid={'id':'2031-R02-grid','kind':'grid','status':'final','results':[{'driverId':'f1db:a','constructorId':'f1db:t'},{'driverId':'f1db:c3','constructorId':'f1db:t'}]};e['sessions'].append(grid)
        p={'version':1,'entries':[entry(b,e,ss,j)]};pair=[{'kind':'drivers','rows':[{'entityId':'f1db:a','points':50},{'entityId':'f1db:b','points':10},{'entityId':'f1db:c3','points':0}]},{'kind':'constructors','rows':[{'entityId':'f1db:t','points':60}]}]
        s.verified_points_delta(b,p,2031,2,pair)
        # Missing DNS row is incomplete even if the overall points totals match.
        bad=copy.deepcopy(p);bad['entries'][0]['rows'].pop();self.assertRaisesRegex(ValueError,'SESSION_ROSTER_INCOMPLETE',s.verified_points_delta,b,bad,2031,2,pair)
        # An actually missing opening balance is not treated as zero.
        b['standings'][0]['rows'].pop();self.assertRaisesRegex(ValueError,'STANDING_POINTS_CONFLICT',s.verified_points_delta,b,p,2031,2,pair)
    def test_missing_grid_retain_official(self):
        b,e,ss,j=fixture('race');b['standings']=[{'season':2031,'kind':'drivers','afterRound':1,'rows':[{'entityId':'f1db:a','points':25},{'entityId':'f1db:b','points':0}]},{'season':2031,'kind':'constructors','afterRound':1,'rows':[{'entityId':'f1db:t','points':25}]}];p={'version':1,'entries':[entry(b,e,ss,j)]};ds,ts=st_doc('drivers'),st_doc('constructors');routes={l.API+'2031/2/driverstandings/?limit=100&offset=0':ds,l.API+'2031/2/constructorstandings/?limit=100&offset=0':ts};out,st=s.refresh(b,p,Routed(routes),NOW);self.assertEqual(st['standings'],'STANDING_SESSION_ROSTER_UNVERIFIED');self.assertNotIn('standings',out);self.assertEqual(b['standings'][0]['afterRound'],1)
if __name__=='__main__':unittest.main()
