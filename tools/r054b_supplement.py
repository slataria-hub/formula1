"""Bounded Jolpica supplements and private OpenF1 comparison. No source promotion.
Alpha contract may change; unknown identities or incomplete evidence fail closed.
Calendars and standings are display-only, never mutate historical/prediction model.
"""
import copy,re
from datetime import date,timedelta
import r054b_layer as l
ALPHA='https://api.jolpi.ca/f1/alpha/'
LIMIT=100

def need(ok,msg):l.need(ok,msg)
def get(client,url,ttl=900):
    obj,ev=client.get(url,ttl=ttl)
    need(ev['provider']=='Jolpica' and ev['url']==url and bool(l.HEX.fullmatch(ev['sha256'])),'SUPPLEMENT_SOURCE')
    return obj,ev

def label(v):
    need(isinstance(v,str) and 0<len(v)<=160 and not any(ord(c)<32 for c in v),'INVALID_LABEL');return v

def provenance(ev,now):return {'source':'jolpica','evidenceSha256':ev['sha256'],'observedAt':now.isoformat()}

def check_provenance(p):
    need(set(p)=={'source','evidenceSha256','observedAt'} and p['source']=='jolpica' and bool(l.HEX.fullmatch(p['evidenceSha256'])),'SUPPLEMENT_PROVENANCE');l.dt(p['observedAt'])

def calendar(doc,year,ev,now):
    mr=doc['MRData'];rs=mr['RaceTable'];need(l.integer(rs['season'])==year and l.integer(mr['offset'])==0 and l.integer(mr['total'])==len(rs['Races'])<=60,'CALENDAR_PAGE')
    out=[]
    for r in rs['Races']:
        need(l.integer(r['season'])==year,'CALENDAR_YEAR');c=r['Circuit'];d=date.fromisoformat(r['date']);need(d.year==year,'CALENDAR_DATE')
        sessions={}
        for k,kind in [('FirstPractice','practice1'),('SecondPractice','practice2'),('ThirdPractice','practice3'),('Qualifying','qualifying'),('Sprint','sprint'),('SprintQualifying','sprint_qualifying'),('SprintShootout','sprint_qualifying')]:
            v=r.get(k)
            if v and v.get('date'):
                day=date.fromisoformat(v['date']);need(abs((d-day).days)<=7,'CALENDAR_SESSION_DATE');sessions[kind]=day.isoformat()
        out.append({'round':l.integer(r['round'],1),'name':label(r['raceName']),'date':d.isoformat(),'circuit':label(c['circuitName']),'circuitRef':label(c['circuitId']),'sessions':sessions})
    if not out:return None
    result={'year':year,'rounds':sorted(out,key=lambda r:r['round']),'provenance':provenance(ev,now)};validate_calendar(result);return result

def validate_calendar(c):
    need(set(c)=={'year','rounds','provenance'} and type(c['year']) is int and 2000<=c['year']<=9999 and isinstance(c['rounds'],list) and 0<len(c['rounds'])<=60,'CALENDAR_SHAPE');check_provenance(c['provenance'])
    nums=[]
    for r in c['rounds']:
        need(set(r)=={'round','name','date','circuit','circuitRef','sessions'} and type(r['round']) is int and r['round']>0 and date.fromisoformat(r['date']).year==c['year'],'CALENDAR_ROW');nums.append(r['round'])
        for k in ('name','circuit','circuitRef'):label(r[k])
        need(set(r['sessions'])<={'practice1','practice2','practice3','qualifying','sprint','sprint_qualifying'},'CALENDAR_KIND')
        for d in r['sessions'].values():need(abs((date.fromisoformat(r['date'])-date.fromisoformat(d)).days)<=7,'CALENDAR_SESSION_DATE')
    need(nums==list(range(1,len(nums)+1)),'CALENDAR_ROUNDS')

def standings_table(base,doc,year,round_,kind,ev,now):
    mr=doc['MRData'];t=mr['StandingsTable'];need(l.integer(t['season'])==year and len(t['StandingsLists'])==1,'STANDING_YEAR');sl=t['StandingsLists'][0];need(l.integer(sl['round'])==round_,'STANDING_ROUND');raw=sl['DriverStandings' if kind=='drivers' else 'ConstructorStandings'];need(l.integer(mr['offset'])==0 and l.integer(mr['total'])==len(raw)>0,'STANDING_PAGE');cw=l.operational_crosswalk(base);out=[]
    for r in raw:
        if kind=='drivers':
            id_=cw.driver(r);need(id_ in {d for y,d in cw.pairs if y==year},'STANDING_UNKNOWN_DRIVER')
        else:id_=cw.team(r,year)
        pos=l.integer(r['position'],1);need(r.get('positionText')==str(pos),'STANDING_CLASSIFICATION');pts=l.points(r['points']);need(pts is not None,'STANDING_POINTS');out.append({'entityId':id_,'position':pos,'points':pts,'wins':l.integer(r.get('wins'))})
    return {'season':year,'afterRound':round_,'kind':kind,'rows':sorted(out,key=lambda x:x['position']),'provenance':provenance(ev,now)}

def validate_standing(base,t):
    need(set(t)=={'season','afterRound','kind','rows','provenance'} and type(t['season']) is int and type(t['afterRound']) is int and t['afterRound']>0 and t['kind'] in ('drivers','constructors'),'STANDING_SHAPE');check_provenance(t['provenance']);cw=l.operational_crosswalk(base)
    ids={d for y,d in cw.pairs if y==t['season']} if t['kind']=='drivers' else cw.season_teams[t['season']]
    need(t['rows'] and len(t['rows'])<=100,'STANDING_ROWS');seen=set();prev=float('inf')
    for i,r in enumerate(t['rows'],1):
        need(set(r)=={'entityId','position','points','wins'} and r['entityId'] in ids and r['entityId'] not in seen and type(r['position']) is int and r['position']==i and type(r['points']) in (int,float) and 0<=r['points']<=prev,'STANDING_ROW');seen.add(r['entityId']);prev=r['points'];need(r['wins'] is None or type(r['wins']) is int and r['wins']>=0,'STANDING_WINS')
    # Full registered seasonal roster only; no guessed points for missing entrants.
    # The season registry may include drivers who have not competed; ledger validates the actual standings.
    need(any(e['season']==t['season'] and e['round']==t['afterRound'] for e in base['events']),'STANDING_UNKNOWN_ROUND')

def validate_pair(base,pair):
    need(len(pair)==2 and {t['kind'] for t in pair}=={'drivers','constructors'} and len({(t['season'],t['afterRound']) for t in pair})==1,'STANDING_PAIR')
    for t in pair:validate_standing(base,t)
    # Never present incomplete paired snapshots as a new verified championship.

def validate_extras(base,payload):
    cs=payload.get('calendars',[]);ss=payload.get('standings',[]);need(isinstance(cs,list) and len(cs)<=2 and isinstance(ss,list) and len(ss)<=4,'SUPPLEMENT_LIMIT')
    for c in cs:validate_calendar(c)
    need([c['year'] for c in cs]==sorted(set(c['year'] for c in cs)),'CALENDAR_DUPLICATE')
    for t in ss:validate_standing(base,t)
    for y in {x['season'] for x in ss}:validate_pair(base,[x for x in ss if x['season']==y])
    need(ss==sorted(ss,key=lambda x:(x['season'],x['kind'])),'STANDING_ORDER')

def old_round(base,year):
    ks={k:max((s['afterRound'] for s in base.get('standings',[]) if s['season']==year and s['kind']==k),default=0) for k in ('drivers','constructors')};return min(ks.values())

def verified_points_delta(base,payload,year,round_,pair):
    """Only a complete contiguous points ledger justifies a provisional advancement.
    Penalties/constructor exclusions that cannot reconcile require review.
    """
    prior=old_round(base,year);need(round_>prior,'STANDING_NOT_NEW');bykind={t['kind']:{r['entityId']:r['points'] for r in t['rows']} for t in pair}
    led={k:{} for k in bykind}
    for k in led:
        prev=[s for s in base.get('standings',[]) if s['season']==year and s['kind']==k and s['afterRound']==prior];need(len(prev)==1,'STANDING_BASELINE')
        for r in prev[0]['rows']:
            need(r['entityId'] in bykind[k] and r['points'] is not None,'STANDING_BASELINE_ROW');led[k][r['entityId']]=r['points']
    # A missing baseline value is not zero. Only a verified absence from every previous
    # scoring session establishes a new entrant's zero opening balance.
    history={k:set() for k in led};history_complete=True
    for rd in range(1,prior+1):
        es=[e for e in base['events'] if (e['season'],e['round'])==(year,rd)]
        if len(es)!=1:history_complete=False;continue
        sessions=[s for s in es[0]['sessions'] if s['kind'] in ('race','sprint') and s['status']!='cancelled']
        if not any(s['kind']=='race' for s in sessions) or any(s['status']!='final' or not s['results'] for s in sessions):history_complete=False;continue
        for s in sessions:
            for r in s['results']:
                history['drivers'].add(r['driverId']);history['constructors'].add(r['constructorId'])
    entries={x['sessionId']:x for x in payload['entries']}
    for rd in range(prior+1,round_+1):
        es=[e for e in base['events'] if (e['season'],e['round'])==(year,rd)];need(len(es)==1,'STANDING_EVENT_GAP');e=es[0]
        sessions=[s for s in e['sessions'] if s['kind'] in ('race','sprint') and s['status']!='cancelled'];need(any(s['kind']=='race' for s in sessions),'STANDING_RACE_MISSING')
        for s in sessions:
            ent=entries.get(s['id']);rs=s['results'] if s['status']=='final' else [dict(driverId=r['driverId'],constructorId=r['constructorId'],points=r['values']['points']) for r in ent['rows']] if ent else []
            need(rs and all(r['points'] is not None for r in rs) and len({r['driverId'] for r in rs})==len(rs),'STANDING_POINTS_MISSING')
            if s['status']!='final':
                # A source total is not an independent roster. A final F1DB starting grid
                # is a conservative corroboration for the race; for sprint require a
                # final sprint grid (if the schema provides one). Otherwise retain standings.
                kinds=('grid',) if s['kind']=='race' else ('sprint_grid',)
                grids=[g for g in e['sessions'] if g['kind'] in kinds and g['status']=='final' and g['results']]
                need(ent and not ent['unmappedCount'] and len(grids)==1,'STANDING_SESSION_ROSTER_UNVERIFIED')
                need({(r['driverId'],r['constructorId']) for r in rs}=={(r['driverId'],r['constructorId']) for r in grids[0]['results']},'STANDING_SESSION_ROSTER_INCOMPLETE')
            for r in rs:
                for k,field in [('drivers','driverId'),('constructors','constructorId')]:
                    i=r[field];need(i in bykind[k],'STANDING_PARTICIPANT_MISSING')
                    if i not in led[k]:
                        need(history_complete and i not in history[k],'STANDING_OPENING_BALANCE_UNKNOWN');led[k][i]=0
                    led[k][i]+=r['points']
    need(all(set(led[k])==set(bykind[k]) and all(abs(v-bykind[k][i])<1e-8 for i,v in led[k].items()) for k in led),'STANDING_POINTS_CONFLICT')

def calendar_replaced(base,c):
    es=[e for e in base['events'] if e['season']==c['year'] and e.get('date') and e['status']!='cancelled']
    if len(es)!=len(c['rounds']):return False
    by={e['round']:e for e in es};circuits={x['id']:x for x in base['circuits']}
    for r in c['rounds']:
        e=by.get(r['round']);ci=circuits.get(e.get('circuitId')) if e else None
        if not ci or e['date']!=r['date'] or not (l.aliases(ci,r['circuitRef']) or l.norm(ci['id'].split(':',1)[-1])==l.norm(r['circuitRef']) or l.norm(ci.get('name'))==l.norm(r['circuit'])):return False
        for k,d in r['sessions'].items():
            if k.startswith('practice'):continue
            matches=[x for x in e['sessions'] if x['kind']==k]
            if len(matches)!=1 or not matches[0].get('scheduledAt') or l.dt(matches[0]['scheduledAt']).date().isoformat()!=d:return False
    return True

def standings_replaced(base,pair):
    for t in pair:
        ss=[s for s in base.get('standings',[]) if s['season']==t['season'] and s['kind']==t['kind'] and s['afterRound']==t['afterRound']]
        if len(ss)!=1:return False
        expected={r['entityId']:(r['position'],r['points']) for r in t['rows']};actual={r['entityId']:(r.get('position'),r.get('points')) for r in ss[0]['rows']}
        if actual!=expected:return False
    return True

def refresh(base,payload,client,now):
    if not getattr(client,'supplemental',False):return payload,{}
    result=copy.deepcopy(payload);status={};years={now.year,now.year+1};cs={c['year']:c for c in result.get('calendars',[]) if not calendar_replaced(base,c)}
    for year in sorted(years):
        if len(cs)>=2 and year not in cs:continue
        try:
            doc,ev=get(client,l.API+f'{year}/races/?limit=100&offset=0',86400);c=calendar(doc,year,ev,now)
            if c and calendar_replaced(base,c):
                cs.pop(year,None);status['calendar_'+str(year)]='HISTORICAL_MATCH'
            elif c:
                if year not in cs or c['rounds']!=cs[year]['rounds']:cs[year]=c
                status['calendar_'+str(year)]='PRELIMINARY'
            else:status['calendar_'+str(year)]='NO_DATA'
        except Exception:status['calendar_'+str(year)]='UNAVAILABLE_OR_REVIEW'
    if cs or 'calendars' in result:result['calendars']=[cs[y] for y in sorted(cs)]
    ss={t['season']:[x for x in result.get('standings',[]) if x['season']==t['season']] for t in result.get('standings',[])}
    for year in list(ss):
        if standings_replaced(base,ss[year]):del ss[year]
    candidates=[e for e in base['events'] if e['season']==now.year and e.get('date') and 0<=(now.date()-date.fromisoformat(e['date'])).days<=7 and e['round']>old_round(base,e['season']) and any(s['kind']=='race' and (s['status']=='final' or any(a['sessionId']==s['id'] for a in result['entries'])) for s in e['sessions'])]
    if candidates:
        e=max(candidates,key=lambda x:x['round']);y,rd=e['season'],e['round']
        try:
            pair=[]
            for k,route in [('drivers','driverstandings'),('constructors','constructorstandings')]:
                doc,ev=get(client,l.API+f'{y}/{rd}/{route}/?limit=100&offset=0');pair.append(standings_table(base,doc,y,rd,k,ev,now))
            validate_pair(base,pair);verified_points_delta(base,result,y,rd,pair)
            old=ss.get(y,[])
            if old and old[0]['afterRound']==rd and any(x['rows']!=next(t for t in old if t['kind']==x['kind'])['rows'] for x in pair):status['standings']='CORRECTION_REVIEW_REQUIRED'
            elif not old or old[0]['afterRound']<rd:ss[y]=pair;status['standings']='PRELIMINARY'
            else:status['standings']='NO_CHANGE'
        except Exception as exc:
            reason=str(exc);status['standings']=reason if re.fullmatch(r'STANDING_[A-Z_]{1,60}',reason) else 'UNAVAILABLE_OR_INCOMPLETE_RETAINED'
    if ss or 'standings' in result:result['standings']=sorted([t for pair in ss.values() for t in pair],key=lambda t:(t['season'],t['kind']))
    validate_extras(base,result);return result,status

def sprint_qualifying(base,e,s,client,now):
    # Resolve opaque alpha round identifiers from provider's detailed schedule or bounded round listing.
    schedule,ev=get(client,ALPHA+f"schedules/{e['season']}/",3600);d=schedule['data'];need(d['year']==e['season'],'SQ_YEAR')
    matches=[r for r in d['rounds'] if r['number']==e['round'] and r['date']==e['date']];need(len(matches)==1,'SQ_ROUND');round_=matches[0];rid=round_.get('id') or round_.get('round_id')
    if not rid:
        # Alpha schedule historically omitted IDs. Use only a bounded recent-page search;
        # do not walk the whole history or invent IDs. Schema changes block the route.
        first,_=get(client,ALPHA+'core/rounds/?limit=100&offset=0',86400)
        meta=first.get('metadata',{});total=meta.get('count',meta.get('total',first.get('count')));items=first.get('data',first.get('results',[]));need(isinstance(items,list),'SQ_ROUND_LIST')
        pages=[items]
        if type(total) is int and total>100:
            for offset in sorted({max(0,((total-1)//100)*100),max(0,((total-1)//100-1)*100)},reverse=True):
                if offset:
                    obj,_=get(client,ALPHA+f'core/rounds/?limit=100&offset={offset}',86400);page=obj.get('data',obj.get('results',[]));need(isinstance(page,list),'SQ_ROUND_LIST');pages.append(page)
        matches=[r for page in pages for r in page if r.get('number')==e['round'] and isinstance(r.get('season'),dict) and r['season'].get('year')==e['season'] and l.norm(r.get('name'))==l.norm(round_['name'])];need(len(matches)==1,'SQ_ROUND_ID_UNRESOLVED');rid=matches[0]['id']
    need(isinstance(rid,str) and re.fullmatch(r'round_[A-Za-z0-9]+',rid),'SQ_ROUND_ID')
    doc,ev=get(client,ALPHA+f'results/{rid}/SQ/');return normalize_sq(base,e,s,doc,ev,now,rid)

def normalize_sq(base,e,s,doc,ev,now,rid):
    d=doc['data'];need(d['season']['year']==e['season'] and d['round']['number']==e['round'] and d['round']['id']==rid and not d['round']['is_cancelled'] and d['code']=='SQ' and d['component_keys']==['SQ1','SQ2','SQ3'],'SQ_IDENTITY')
    c=next(x for x in base['circuits'] if x['id']==e['circuitId']);need(l.norm(c['name'])==l.norm(d['circuit']['name']),'SQ_CIRCUIT')
    cw=l.operational_crosswalk(base);out=[];unmapped=0;seen_names=set()
    for r in d['results']:
        driver=r['driver'];team=r['team'];name=(l.norm(driver['given_name']),l.norm(driver['family_name']));need(all(name) and name not in seen_names,'SQ_DRIVER_DUPLICATE');seen_names.add(name)
        ids=[x for x in base['drivers'] if (l.norm(x['givenName']),l.norm(x['familyName']))==name];need(len(ids)<=1,'SQ_DRIVER_AMBIGUOUS')
        if not ids:unmapped+=1;continue
        did=ids[0]['id'];teams=[x for x in base['constructors'] if l.norm(x['name'])==l.norm(team['name']) and x['id'] in cw.pairs[e['season'],did]];need(len(teams)<=1,'SQ_TEAM_AMBIGUOUS')
        if not teams:
            need(not cw.pairs.get((e['season'],did)),'SQ_TEAM_CONFLICT');unmapped+=1;continue
        tid=teams[0]['id'];need(r['is_classified'] is True and type(r['position']) is int and r['position_text']==str(r['position']),'SQ_CLASSIFICATION_REVIEW')
        vals={k:None for k in l.FIELDS};vals.update(position=r['position'],positionText=r['position_text'],classified=True,status='finished')
        for i in range(1,4):
            component=r['components'].get('SQ'+str(i));vals['Q'+str(i)]=l.millis(component.get('time')) if component else None
        st={k:'preliminary' if v is not None else 'missing' if k in ('Q1','Q2','Q3') else 'not_applicable' for k,v in vals.items()};out.append({'driverId':did,'constructorId':tid,'entrantId':None,'values':vals,'states':st,'provenance':{k:provenance(ev,now) for k,v in vals.items() if v is not None}})
    if not out:
        need(not d['results'],'SQ_NO_MAPPED_PARTICIPANTS');return None
    ent=dict(eventId=e['id'],sessionId=s['id'],kind=s['kind'],circuitId=e['circuitId'],externalEventId=e.get('externalEventId'),source='jolpica',observedAt=now.isoformat(),evidenceSha256=ev['sha256'],rows=sorted(out,key=lambda r:r['driverId']),sourceRowCount=len(d['results']),unmappedCount=unmapped);return l.validate_entry(base,ent)
