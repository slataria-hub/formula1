"""R05.4B normalized operational layer. No Git writes or publication authority.
Jolpica observations are provisional; F1DB stays authoritative. Never persist raw replies in the layer.
"""
import hashlib,json,math,re,copy
from datetime import datetime,timezone,timedelta,date
from decimal import Decimal
from urllib.error import HTTPError,URLError
from cloud02_verifier import Crosswalk,ReviewError,norm,aliases,millis,intvalue,decimal

SOURCE='jolpica'; LICENSE='CC BY-NC-SA 4.0'; API='https://api.jolpi.ca/ergast/f1/'
RIGHTS={'source':SOURCE,'attribution':'Jolpica-F1 (https://github.com/jolpica/jolpica-f1); normalized by F1 Analytics; provisional','license':LICENSE,'licenseUrl':'https://creativecommons.org/licenses/by-nc-sa/4.0/','termsUrl':'https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md','termsGitBlob':'7fdeaa74df2790f601aad3fa66a93a594b2921af','nonCommercial':True,'shareAlike':True,'upstreamFamily':'unverified-primary-origin'}
POLICY={'version':1,'sources':{SOURCE:RIGHTS},'allowProvisional':True,'allowConfirmedWithoutIndependentProof':False,'maxRequests':12,'correctionDays':7,'championship':'retain_verified_f1db','unknownIdentity':'known_rows_only_explicit_review','additionalSources':'private_openf1_comparison_only','fieldProvenance':'per_observed_value_v1','supplemental':'preliminary_calendar_and_standings_v1','sprintQualifying':'jolpica_alpha_SQ_v1','cloudCache':'disabled_pending_cloud_acceptance'}
ENDPOINTS={'qualifying':('qualifying','QualifyingResults'),'race':('results','Results'),'sprint':('sprint','SprintResults'),'sprint_qualifying':('alpha_sq','SprintQualifyingResults')}
FIELDS=('position','positionText','classified','status','started','laps','points','gridPosition','timeMs','gapMs','Q1','Q2','Q3','fastestLap','fastestTimeMs')
ROW_FIELDS={'driverId','constructorId','entrantId','values','states','provenance'}
ENTRY_FIELDS={'eventId','sessionId','kind','circuitId','externalEventId','source','observedAt','evidenceSha256','rows','sourceRowCount','unmappedCount'}
HEX=re.compile(r'[a-f0-9]{64}')
ID=re.compile(r'[A-Za-z0-9_.:-]{1,160}')
STATES={'preliminary','missing','not_applicable'}

def need(ok,reason):
    if not ok:raise ValueError(reason)
def canon(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def sha(raw):return hashlib.sha256(raw).hexdigest()
def parse(raw):
    def pairs(xs):
        d={}
        for k,v in xs:need(k not in d,'DUPLICATE_JSON_KEY');d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('INVALID_NUMBER')))
def dt(v):
    t=datetime.fromisoformat(v.replace('Z','+00:00'));need(t.tzinfo is not None,'TIMEZONE_REQUIRED');return t.astimezone(timezone.utc)
def integer(v,minimum=0):
    if v in (None,''):return None
    n=intvalue(v);need(n>=minimum,'INVALID_INTEGER');return n
def points(v):
    if v in (None,''):return None
    n=float(decimal(v));need(math.isfinite(n) and n>=0,'INVALID_POINTS');return n

def indices(base):
    es={e['id']:e for e in base['events']};ss={s['id']:(e,s) for e in base['events'] for s in e['sessions']}
    need(len(es)==len(base['events']) and len(ss)==sum(len(e['sessions']) for e in base['events']),'DUPLICATE_CANONICAL_ID')
    return es,ss

def operational_crosswalk(base):
    cw=Crosswalk(base,base)
    for e in base['events']:
        for s in e['sessions']:
            if s['status']=='final' and s['kind'] in ('grid','sprint_grid','sprint_qualifying'):
                for r in s['results']:
                    cw.season_teams[e['season']].add(r['constructorId']);cw.pairs[e['season'],r['driverId']].add(r['constructorId']);cw.prior_pairs[e['season'],r['driverId']].add(r['constructorId'])
    return cw

def event_match(base,e,r):
    need((integer(r['season']),integer(r['round']),r['date'])==(e['season'],e['round'],e['date']),'EVENT_IDENTITY')
    c=next(x for x in base['circuits'] if x['id']==e['circuitId']);j=r['Circuit'];ext=j['circuitId'];loc=j.get('Location',{})
    need(bool(c.get('country')) and __import__('r17_identity').country_key(c['country'])==__import__('r17_identity').country_key(loc.get('country')),'CIRCUIT_COUNTRY')
    need(aliases(c,ext) or norm(ext)==norm(c['id'].split(':',1)[-1]) or {norm(ext),norm(c['id'].split(':',1)[-1])}=={'losail','lusail'} or bool(c.get('name')) and norm(c['name'])==norm(j.get('circuitName')),'CIRCUIT_IDENTITY')

def classification(r,kind,leader_laps):
    n=integer(r.get('position'),1);pt=r.get('positionText');st=r.get('status')
    if kind in ('qualifying','sprint_qualifying'):
        need(n is not None and pt in (None,'',str(n)),'QUALIFYING_POSITION');return n,str(n),True,'finished',None
    special={'R':'retired','D':'dsq','E':'excluded','W':'dns','N':'not_classified','F':'retired'}
    if pt in special:
        status=special[pt]
        if st=='Disqualified':need(status=='dsq','CLASSIFICATION_CONFLICT')
        if st=='Did not start':need(status=='dns','CLASSIFICATION_CONFLICT')
        if st=='Finished':raise ValueError('CLASSIFICATION_CONFLICT')
        return None,pt,False,status,False if status=='dns' else None
    need(n is not None and str(n)==pt,'CLASSIFICATION_UNKNOWN')
    laps=integer(r.get('laps'))
    if st=='Finished' or (isinstance(st,str) and re.fullmatch(r'\+\d+ Laps?',st)) or (st=='Lapped' and n>1 and leader_laps is not None and laps is not None and 0<laps<leader_laps):status='finished'
    elif st in {'Retired','Accident','Collision','Collision damage','Engine','Suspension','Gearbox','Hydraulics','Mechanical','Battery','Electrical','Brakes','Transmission','Power Unit','Power unit','Puncture'}:status='retired'
    else:raise ValueError('CLASSIFICATION_UNKNOWN')
    return n,str(n),True,status,True if laps and laps>0 else None

def normalize(base,e,s,doc,evidence,now):
    kind=s['kind'];field=ENDPOINTS[kind][1];mr=doc['MRData'];rs=mr['RaceTable']['Races']
    if not rs and integer(mr['total'])==0:return None
    need(len(rs)==1,'EVENT_COUNT');event=rs[0];event_match(base,e,event);rows=event[field]
    need(integer(mr['offset'])==0 and integer(mr['total'])==len(rows),'PAGINATION_INCOMPLETE')
    if not rows:return None
    need(len(rows)<=100,'ROW_LIMIT')
    cw=operational_crosswalk(base);winners=[r for r in rows if str(r.get('position'))=='1' and r.get('positionText')=='1' and r.get('status')=='Finished'];leader=integer(winners[0].get('laps')) if len(winners)==1 else None
    out=[];seen=set();positions=set();numbers=set();external=set();unmapped=0
    for r in rows:
        n=integer(r.get('number'),1);need(n is not None and n not in numbers,'DUPLICATE_NUMBER');numbers.add(n)
        ext=r['Driver'].get('driverId');need(isinstance(ext,str) and ext and ext not in external,'DUPLICATE_DRIVER_EXTERNAL');external.add(ext)
        try:did=cw.driver(r)
        except ReviewError as ex:
            # Missing genuinely new identity is not a contradictory alias or invalid known driver.
            bound=any(aliases(x,ext) or norm(x['id'].split(':',1)[-1])==norm(ext) for x in base['drivers'])
            if ex.code!='DRIVER_CROSSWALK_MISSING' or bound:raise
            unmapped+=1;continue
        try:tid=cw.team(r,e['season'],did)
        except ReviewError as ex:
            if ex.code not in ('TEAM_CROSSWALK_MISSING','TEAM_SEASON_UNCONFIRMED','TEAM_MEMBERSHIP_MISMATCH'):raise
            if ex.code=='TEAM_CROSSWALK_MISSING':
                ext_team=r['Constructor'].get('constructorId');bound_team=any(aliases(x,ext_team) or norm(x['id'].split(':',1)[-1])==norm(ext_team) for x in base['constructors'])
                if bound_team:raise
            unmapped+=1;continue
        need(did not in seen,'DUPLICATE_DRIVER');seen.add(did)
        p,pt,cl,st,started=classification(r,kind,leader)
        if p is not None:need(p not in positions and p<=100,'DUPLICATE_OR_INVALID_POSITION');positions.add(p)
        values={k:None for k in FIELDS};values.update(position=p,positionText=pt,classified=cl,status=st,started=started)
        na=set()
        if kind in ('qualifying','sprint_qualifying'):
            na.update(('started','laps','points','gridPosition','timeMs','gapMs','fastestLap','fastestTimeMs'))
            for k in ('Q1','Q2','Q3'):values[k]=millis(r.get(k))
        else:
            na.update(('Q1','Q2','Q3'))
            values.update(laps=integer(r.get('laps')),points=points(r.get('points')),gridPosition=integer(r.get('grid')))
            t=r.get('Time') or {};need(isinstance(t,dict),'INVALID_TIME')
            values['timeMs']=integer(t.get('millis'),1) if p==1 else None
            if p==1:na.add('gapMs')
            elif isinstance(t.get('time'),str) and t['time'].startswith('+'):values['gapMs']=millis(t['time'])
            f=r.get('FastestLap') or {};need(isinstance(f,dict),'INVALID_FASTEST_LAP')
            if f.get('rank')=='1':values['fastestLap']=integer(f.get('lap'),1);values['fastestTimeMs']=millis((f.get('Time') or {}).get('time'))
            elif f.get('rank') is not None:na.update(('fastestLap','fastestTimeMs'))
            if st in ('dns','dsq'):need(values['points'] in (None,0),'SPECIAL_POINTS_CONFLICT')
            if st=='dns':need(values['laps'] in (None,0),'DNS_LAPS_CONFLICT')
        if p is None:na.add('position')
        # A missing qualifying segment is missing, never assumed eliminated or zero.
        states={k:'preliminary' if v is not None else 'not_applicable' if k in na else 'missing' for k,v in values.items()}
        out.append(dict(driverId=did,constructorId=tid,entrantId=None,values=values,states=states,provenance={k:dict(source=SOURCE,evidenceSha256=evidence['sha256'],observedAt=now.isoformat()) for k,v in values.items() if v is not None}))
    need(bool(out),'NO_MAPPED_PARTICIPANTS')
    # Jolpica's source row total is not an independent proof of a complete actual roster.
    ent=dict(eventId=e['id'],sessionId=s['id'],kind=kind,circuitId=e['circuitId'],externalEventId=e.get('externalEventId'),source=SOURCE,observedAt=now.isoformat(),evidenceSha256=evidence['sha256'],rows=sorted(out,key=lambda r:r['driverId']),sourceRowCount=len(rows),unmappedCount=unmapped)
    validate_entry(base,ent);return ent

def validate_entry(base,ent):
    need(set(ent)==ENTRY_FIELDS and ent['source']==SOURCE and ent['kind'] in ENDPOINTS and bool(HEX.fullmatch(ent['evidenceSha256'])),'ENTRY_SHAPE')
    _,ss=indices(base);need(ent['sessionId'] in ss,'UNKNOWN_SESSION');e,s=ss[ent['sessionId']]
    need((e['id'],e['circuitId'],e.get('externalEventId'),s['kind'])==(ent['eventId'],ent['circuitId'],ent['externalEventId'],ent['kind']),'CANONICAL_BINDING')
    need(e['status']!='cancelled' and s['status']!='cancelled','CANCELLED_SESSION')
    observed=dt(ent['observedAt']);need(observed.date()>=date.fromisoformat(e['date'])-timedelta(days=3),'OBSERVATION_BEFORE_EVENT')
    if s.get('scheduledAt'):need(observed>=dt(s['scheduledAt']),'OBSERVATION_BEFORE_SESSION')
    d={x['id'] for x in base['drivers']};t={x['id'] for x in base['constructors']};cw=operational_crosswalk(base);seen=set();ps=set();need(isinstance(ent['rows'],list) and 0<len(ent['rows'])<=100,'ROW_COUNT')
    for r in ent['rows']:
        need(set(r)==ROW_FIELDS and r['driverId'] in d and r['constructorId'] in t and r['entrantId'] is None and r['driverId'] not in seen,'ROW_IDENTITY');seen.add(r['driverId'])
        need(r['constructorId'] in cw.pairs[e['season'],r['driverId']],'UNCONFIRMED_SEASON_MEMBERSHIP')
        v,st=r['values'],r['states'];need(set(v)==set(st)==set(FIELDS),'FIELD_SHAPE')
        need(set(r['provenance'])=={k for k,x in v.items() if x is not None},'PROVENANCE_FIELDS')
        for pr in r['provenance'].values():
            need(set(pr)=={'source','evidenceSha256','observedAt'} and pr['source']==SOURCE and bool(HEX.fullmatch(pr['evidenceSha256'])) and date.fromisoformat(e['date'])-timedelta(days=3)<=dt(pr['observedAt']).date() and dt(pr['observedAt'])<=observed,'PROVENANCE_BINDING')
        for k in FIELDS:
            need(st[k] in STATES and (v[k] is None)==(st[k]!='preliminary'),'FIELD_STATE')
            if v[k] is None:continue
            x=v[k]
            if k in ('classified','started'):need(type(x) is bool,'INVALID_BOOLEAN')
            elif k=='status':need(x in {'finished','retired','dns','dsq','excluded','not_classified'},'INVALID_STATUS')
            elif k=='positionText':need(isinstance(x,str) and bool(re.fullmatch(r'[1-9][0-9]*|[RDEWNF]',x)),'INVALID_POSITION_TEXT')
            elif k=='points':need(type(x) in (int,float) and math.isfinite(x) and x>=0,'INVALID_POINTS')
            else:need(type(x) is int and x>=(0 if k in ('laps','gridPosition','gapMs') else 1),'INVALID_FIELD')
        p=v['position'];need(v['classified']==(p is not None) and (p is None or v['positionText']==str(p)),'CLASSIFICATION_BINDING')
        if p is not None:need(p not in ps and p<=100,'DUPLICATE_OR_INVALID_POSITION');ps.add(p)
    need(type(ent['sourceRowCount']) is int and type(ent['unmappedCount']) is int and 0<=ent['unmappedCount']<=100 and len(ent['rows'])+ent['unmappedCount']==ent['sourceRowCount']<=100,'SOURCE_ROW_ACCOUNTING');need(len([r for r in ent['rows'] if r['values']['fastestTimeMs'] is not None])<=1,'INVALID_CLASSIFICATION')
    return ent

def sporting(ent):return [(r['driverId'],r['constructorId'],r['entrantId'],r['values'],r['states']) for r in ent['rows']]
def historical_fields(row):
    v={k:row.get(k) for k in FIELDS};q=row.get('qualifyingTimesMs') or []
    for i,k in enumerate(('Q1','Q2','Q3')):v[k]=q[i] if len(q)>i else None
    return v

def reconcile(base,ent):
    """Only exact represented values can be superseded. Null never confirms null."""
    validate_entry(base,ent);_,ss=indices(base);e,s=ss[ent['sessionId']]
    if not s['results']:return 'ACTIVE'
    if s['status']!='final':return 'HISTORICAL_PENDING'
    old={x['driverId']:x for x in s['results']};need(len(old)==len(s['results']),'DUPLICATE_HISTORICAL_DRIVER')
    if not {r['driverId'] for r in ent['rows']}<=set(old):return 'CONFLICT'
    missing=False
    fastest={x['driverId']:x for x in base.get('fastestLaps',[]) if x['sessionId']==s['id']}
    for r in ent['rows']:
        h=old[r['driverId']]
        if h['constructorId']!=r['constructorId']:return 'CONFLICT'
        hv=historical_fields(h);fl=fastest.get(r['driverId'],{});hv.update(fastestLap=fl.get('lap'),fastestTimeMs=fl.get('timeMs'))
        for k,v in r['values'].items():
            if v is None or k=='positionText':continue
            if hv[k] is None:missing=True
            elif hv[k]!=v:return 'CONFLICT'
    return 'HISTORICAL_INCOMPLETE' if missing else 'SUPERSEDED'

def view(base,ent):
    """Display-only projection; no standings, historical file or forecast changes."""
    state=reconcile(base,ent)
    if state!='ACTIVE':return None
    rows=[]
    for r in ent['rows']:
        v=r['values'];row={k:v[k] for k in ('position','positionText','classified','status','started','laps','points','gridPosition','timeMs','gapMs')};row.update(driverId=r['driverId'],constructorId=r['constructorId'],entrantId=r['entrantId'],rawStatus=v['status'],qualifyingTimesMs=[v[k] for k in ('Q1','Q2','Q3')] if ent['kind'] in ('qualifying','sprint_qualifying') else None);rows.append(row)
    return {'id':ent['sessionId'],'kind':ent['kind'],'status':'provisional','results':rows,'sourceIds':[]}

def empty():return {'version':1,'entries':[]}
def update(base,previous,observations):
    """Retain conflicting/temporarily absent observations; never silently accept corrections."""
    old={e['sessionId']:copy.deepcopy(e) for e in previous['entries']};statuses={};active={}
    for sid,ent in sorted(old.items()):
        try:state=reconcile(base,ent)
        except (ValueError,KeyError,TypeError):state='IDENTITY_REVIEW_REQUIRED'
        statuses[sid]=state
        if state!='SUPERSEDED':active[sid]=ent
    for sid,ent in sorted(observations.items()):
        if ent is None:statuses[sid]='NO_DATA_RETAINED' if sid in active else 'NO_DATA';continue
        validate_entry(base,ent);state=reconcile(base,ent)
        if state=='SUPERSEDED':statuses[sid]=state;continue
        if state not in ('ACTIVE','HISTORICAL_INCOMPLETE'):statuses[sid]=state;continue
        prior=active.get(sid) or (old.get(sid) if statuses.get(sid)=='SUPERSEDED' else None)
        if prior:
            before={r['driverId']:r for r in prior['rows']};after={r['driverId']:r for r in ent['rows']}
            if ent['sourceRowCount']<prior['sourceRowCount'] or not set(before)<=set(after) or any((before[k]['constructorId'],before[k]['entrantId'])!=(after[k]['constructorId'],after[k]['entrantId']) or any(v is not None and after[k]['values'][f] is not None and v!=after[k]['values'][f] for f,v in before[k]['values'].items()) for k in before):statuses[sid]='CORRECTION_REVIEW_REQUIRED';continue
            # Missing value cannot erase an observed value. Merge only new fields; if none, retain exact bytes.
            if dt(ent['observedAt'])<dt(prior['observedAt']):statuses[sid]='STALE_SOURCE_RETAINED';continue
            merged=copy.deepcopy(prior); additions=set(after)-set(before);changed=bool(additions) or (prior['sourceRowCount'],prior['unmappedCount'])!=(ent['sourceRowCount'],ent['unmappedCount'])
            for row in merged['rows']:
                observed=after[row['driverId']]
                for field in FIELDS:
                    if row['values'][field] is None and observed['values'][field] is not None:
                        if row['states'][field]=='not_applicable':
                            # Non-applicability is a sporting assertion, not a missing value.
                            statuses[sid]='CORRECTION_REVIEW_REQUIRED';break
                        row['values'][field]=observed['values'][field];row['states'][field]=observed['states'][field];row['provenance'][field]=copy.deepcopy(observed['provenance'][field]);changed=True
                if statuses.get(sid)=='CORRECTION_REVIEW_REQUIRED':break
            if statuses.get(sid)=='CORRECTION_REVIEW_REQUIRED':continue
            if not changed:statuses[sid]='PRELIMINARY_IDENTITY_PARTIAL' if ent['unmappedCount'] else 'NO_CHANGE';continue
            merged['sourceRowCount']=ent['sourceRowCount'];merged['unmappedCount']=ent['unmappedCount'];merged['rows'].extend(copy.deepcopy(after[k]) for k in sorted(additions));merged['rows'].sort(key=lambda r:r['driverId'])
            merged['observedAt']=ent['observedAt'];merged['evidenceSha256']=ent['evidenceSha256']
            try:validate_entry(base,merged)
            except ValueError:statuses[sid]='CORRECTION_REVIEW_REQUIRED';continue
            ent=merged
        active[sid]=ent;statuses[sid]='PRELIMINARY_IDENTITY_PARTIAL' if ent['unmappedCount'] else 'PRELIMINARY'
    return {**previous,'version':1,'entries':[active[s] for s in sorted(active)]},statuses

def targets(base,now,days=7,calendars=()):
    # F1DB often has a race date only. A weekend session is not gated by race day.
    # Prior licensed calendar is an optional day-level hint, not evidence of finality.
    schedule={(c['year'],r['round'],r['date']):r for c in calendars for r in c['rounds']}
    candidates=[]
    for e in base['events']:
        if not e.get('date') or e['status']=='cancelled' or e['season'] not in {now.year-1,now.year,now.year+1}:continue
        delta=(now.date()-date.fromisoformat(e['date'])).days
        if not -3<=delta<=days:continue
        for s in e['sessions']:
            if s['kind'] not in ENDPOINTS or s['status']=='cancelled':continue
            if s.get('scheduledAt') and now<dt(s['scheduledAt']):continue
            if not s.get('scheduledAt') and delta<0:
                if s['kind']=='race':continue
                r=schedule.get((e['season'],e['round'],e['date']))
                day=r and r['sessions'].get(s['kind'])
                if day and now.date()<date.fromisoformat(day):continue
                # Probe missing pre-race results within the bounded weekend window.
                # Empty results remain NO_DATA, never a fabricated completion.
            # Primary missing results first; final sessions are still checked within
            # correctionDays, including missing applicable timing/position fields.
            priority=0 if s['status']!='final' or not s['results'] else 1
            candidates.append((priority,-date.fromisoformat(e['date']).toordinal(),s['id'],e,s))
    for _,__,___,e,s in sorted(candidates,key=lambda x:x[:3]):yield e,s

def poll(base,previous,client,now,policy=POLICY):
    need(policy==POLICY,'OPERATIONAL_POLICY_MISMATCH')
    observations={};attempts={};n=0
    for e,s in targets(base,now,policy['correctionDays'],previous.get('calendars',[])):
        sid=s['id']
        if n>=policy['maxRequests']:attempts[sid]='REQUEST_BUDGET';continue
        url=API+f"{e['season']}/{e['round']}/{ENDPOINTS[s['kind']][0]}/?limit=100&offset=0";n+=1
        try:
            if s['kind']=='sprint_qualifying':
                from r054b_supplement import sprint_qualifying
                observations[sid]=sprint_qualifying(base,e,s,client,now)
            else:
                doc,ev=client.get(url,ttl=900);need(ev['provider']=='Jolpica' and ev['url']==url,'SOURCE_EVIDENCE');observations[sid]=normalize(base,e,s,doc,ev,now)
            attempts[sid]='OBSERVED' if observations[sid] else 'NO_DATA'
        except HTTPError as ex:attempts[sid]={404:'NOT_FOUND',429:'RATE_LIMITED'}.get(ex.code,'SOURCE_ERROR')
        except (OSError,URLError,TimeoutError):attempts[sid]='SOURCE_ERROR'
        except (ValueError,KeyError,TypeError,ArithmeticError,StopIteration,AttributeError):attempts[sid]='REVIEW_REQUIRED'
    # Keep optional private checks behind primary Jolpica queries; reserve three requests for supplements.
    if getattr(client,'private_comparison',False):
        from r054b_private_check import check
        _,ss=indices(base)
        for sid,ent in list(observations.items()):
            if ent is None or getattr(client,'left',0)<6:continue
            e,s=ss[sid];verdict=check(base,e,s,ent,client,now)
            if verdict=='CONFLICT':observations.pop(sid);attempts[sid]='REVIEW_REQUIRED'
    result,statuses=update(base,previous,observations);statuses.update({k:v for k,v in attempts.items() if v not in ('OBSERVED','NO_DATA')})
    from r054b_supplement import refresh
    result,extras=refresh(base,result,client,now)
    return result,{'attempts':attempts,'sessions':statuses,'requested':n,'calendarYearsMissing':sorted({now.year,now.year+1}-{e['season'] for e in base['events']}),'unsupported':['new_identity_without_f1db','independent_confirmation_not_authorized'],'supplemental':extras,'publicationAuthorized':False}

def pack(base_raw,payload,policy=POLICY):
    need(policy==POLICY and {'version','entries'}<=set(payload)<={'version','entries','calendars','standings'} and payload['version']==1,'LAYER_POLICY_OR_SHAPE');base=parse(base_raw);seen=set()
    for ent in payload['entries']:
        validate_entry(base,ent);need(ent['sessionId'] not in seen,'DUPLICATE_SESSION');seen.add(ent['sessionId'])
    need(isinstance(payload['entries'],list) and [e['sessionId'] for e in payload['entries']]==sorted(seen),'LAYER_ORDER')
    from r054b_supplement import validate_extras
    validate_extras(base,payload)
    raw=canon(payload);need(len(raw)<4*1024*1024,'LAYER_SIZE')
    manifest={'version':1,'officialSha256':sha(base_raw),'operationalSha256':sha(raw),'rights':RIGHTS,'policySha256':sha(canon(policy)),'sessions':{e['sessionId']:reconcile(base,e) for e in payload['entries']},'confirmation':'PRELIMINARY_ONLY','championship':'F1DB_ONLY','supplemental':'PRELIMINARY_DISPLAY_ONLY'}
    return raw,canon(manifest)

def verify(base_raw,raw,manifest,policy=POLICY):
    payload=parse(raw);a,b=pack(base_raw,payload,policy);need(a==raw and b==manifest,'LAYER_HASH_OR_MANIFEST');return payload
