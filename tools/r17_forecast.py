"""Public baseline: approved F1DB training only, normalized Jolpica inference.
No OpenF1 imports, saved weights, raw replies or browser data in payloads.
"""
import json,math,hashlib
from datetime import datetime,timezone
from statistics import mean
from pathlib import Path
import r054b_layer as layer

SCHEMA='f1009-forecast/1'
SOURCES={'F1DB','jolpica'}
def canon(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def need(v,why):
    if not v:raise ValueError(why)
def dt(v):
    t=datetime.fromisoformat(v.replace('Z','+00:00'));need(t.tzinfo is not None,'TIMEZONE_REQUIRED');return t
def final(event,kind,source_ids=None):
    sessions=[s for s in event['sessions'] if s['kind']==kind and s['status']=='final' and (source_ids is None or bool(s.get('sourceIds')) and set(s['sourceIds'])<=source_ids)]
    return sessions[0]['results'] if len(sessions)==1 else []
def rank(value,n):return (n-value)/(n-1) if value is not None and n>1 else None
def features(base,event,roster,qual):
    source_ids={s['id'] for s in base['sources'] if s['provider']=='F1DB'}
    past=sorted([e for e in base['events'] if e.get('date') and e['date']<event['date'] and final(e,'race',source_ids)],key=lambda e:(e['date'],e['id']))
    rows=[]
    for r in roster:
        driver=[];team=[]
        for e in past[-12:]:
            rr=final(e,'race',source_ids);n=len(rr)
            driver.extend(rank(x.get('position'),n) for x in rr if x['driverId']==r['driverId'] and x.get('classified') and x.get('position'))
            vv=[rank(x.get('position'),n) for x in rr if x['constructorId']==r['constructorId'] and x.get('classified') and x.get('position')]
            if vv:team.append(mean(vv))
        rows.append({'driverId':r['driverId'],'constructorId':r['constructorId'],'x':[rank(qual.get(r['driverId']),len(roster)) or 0,mean(driver[-5:]) if driver else .5,mean(team[-5:]) if team else .5]})
    return rows
def softmax(values):
    m=max(values);p=[math.exp(x-m) for x in values];s=sum(p);return [x/s for x in p]
def predict(rows,w,temp=1.):return softmax([sum(a*b for a,b in zip(w,r['x']))/temp for r in rows])
def train(groups,penalty):
    w=[0.,0.,0.]
    for step in range(160):
        grad=[0.,0.,0.]
        for rows,winner in groups:
            pp=predict(rows,w)
            for r,p in zip(rows,pp):
                for j,v in enumerate(r['x']):grad[j]+=(p-int(r['driverId']==winner))*v
        rate=.3/math.sqrt(1+step/30)
        w=[v-rate*(g/len(groups)+penalty*v) for v,g in zip(w,grad)]
    return w
def batch(base,history_sha,client,current,historical_raw=None):
    need(sha(historical_raw if historical_raw is not None else canon(base))==history_sha,'HISTORICAL_HASH_MISMATCH')
    need(base.get('datasetStatus')=='verified','UNVERIFIED_HISTORY')
    sources=[s for s in base['sources'] if s['provider']=='F1DB'];need(len(sources)==1,'F1DB_SOURCE_AMBIGUOUS');source_ids={sources[0]['id']}
    outputs=[];blocked=[]
    for event in sorted(base['events'],key=lambda e:(e['date'],e['id'])):
        races=[s for s in event['sessions'] if s['kind']=='race' and s['status']!='cancelled']
        if len(races)!=1 or not 0<=(datetime.fromisoformat(event['date']).date()-current.date()).days<=3:continue
        try:
            calendar,calendar_evidence=client.get(layer.API+f"{event['season']}/races/?limit=100&offset=0",ttl=86400)
            cr=[e for e in calendar['MRData']['RaceTable']['Races'] if int(e['round'])==event['round']];need(len(cr)==1,'RACE_SCHEDULE_UNAVAILABLE');cr=cr[0];layer.event_match(base,event,cr)
            need(cr.get('date') and cr.get('time'),'RACE_START_UNVERIFIED');race=dict(races[0],scheduledAt=cr['date']+'T'+cr['time']);start=dt(race['scheduledAt']);need(current<start,'RACE_CUTOFF_PASSED')
            qs=[s for s in event['sessions'] if s['kind']=='qualifying'];qtime=cr.get('Qualifying',{});need(len(qs)==1 and qtime.get('date') and qtime.get('time'),'QUALIFYING_SCHEDULE_UNVERIFIED');q=dict(qs[0],scheduledAt=qtime['date']+'T'+qtime['time']);need(dt(q['scheduledAt'])<current,'QUALIFYING_NOT_YET_STARTED')
            # Stash the schedule before the training loop rebinds local names.
            qualifying_start=q['scheduledAt']
            url=layer.API+f"{event['season']}/{event['round']}/qualifying/?limit=100&offset=0"
            doc,evidence=client.get(url,ttl=300);entry=layer.normalize(base,event,q,doc,evidence,current)
            need(entry is not None,'QUALIFYING_RESULTS_NOT_PUBLISHED');need(entry['unmappedCount']==0,'CANONICAL_PARTICIPANT_CONFLICT')
            roster=entry['rows'];qual={r['driverId']:r['values']['position'] for r in roster};need(sorted(qual.values())==list(range(1,len(roster)+1)),'QUALIFYING_RANK_INCOMPLETE')
            # Published complete classification is observed provisional evidence;
            # it is not asserted to be FIA stewards finality or starting grid.
            groups=[];ids=[]
            for e in sorted(base['events'],key=lambda e:(e['date'],e['id'])):
                if e['date']>=event['date']:continue
                rr=final(e,'race',source_ids);quali=final(e,'qualifying',source_ids);winner=[r['driverId'] for r in rr if r.get('position')==1 and r.get('classified')]
                if len(winner)!=1 or len(quali)<2 or winner[0] not in {r['driverId'] for r in quali}:continue
                if any(not isinstance(r.get('position'),int) for r in quali):continue
                groups.append((features(base,e,quali,{r['driverId']:r['position'] for r in quali}),winner[0]));ids.append(e['id'])
            groups=groups[-22:];ids=ids[-22:];need(len(groups)>=12,'BLOCKED_INSUFFICIENT_EVENTS')
            training,validation=groups[:-4],groups[-4:];best=None
            for penalty in (.01,.1,1.):
                weights=train(training,penalty)
                for temperature in (.75,1.,1.5,2.):
                    loss=mean(-math.log(max(1e-15,predict(rows,weights,temperature)[next(i for i,r in enumerate(rows) if r['driverId']==winner)])) for rows,winner in validation)
                    if best is None or loss<best[0]:best=(loss,weights,temperature)
            rows=features(base,event,roster,qual);p=predict(rows,best[1],best[2]);now=datetime.now(timezone.utc);need(now<start,'CUTOFF_PASSED_DURING_CALCULATION')
            payload={'schema':SCHEMA,'eventId':event['id'],'sessionId':race['id'],'phase':'post-Q','createdAtUTC':now.isoformat(),'cutoffUTC':start.isoformat(),'modelVersion':'F1DB_JOLPICA_BASELINE_1','historicalSha256':history_sha,'trainingEventIds':ids[:-4],'validationEventIds':ids[-4:],'validationLogLoss':best[0],'sourceEvidence':[{'source':'F1DB','sha256':history_sha,'meaning':'all training labels and features'},{'source':'jolpica','sha256':evidence['sha256'],'observedAtUTC':current.isoformat(),'meaning':'published provisional qualifying classification/roster; not grid'}],'rows':[{'driverId':r['driverId'],'constructorId':r['constructorId'],'winProbability':v} for r,v in zip(rows,p)],'publicationAuthorized':False}
            for source in payload['sourceEvidence']:
                source.update(license='CC BY 4.0' if source['source']=='F1DB' else 'CC BY-NC-SA 4.0',licenseUrl='https://creativecommons.org/licenses/by/4.0/' if source['source']=='F1DB' else 'https://creativecommons.org/licenses/by-nc-sa/4.0/',url=sources[0]['url'] if source['source']=='F1DB' else url,attribution='F1DB / Jolpica-F1; modified statistical derivative by F1 Analytics, non-commercial/share-alike')
            payload['sourceEvidence'].append({'source':'jolpica','sha256':calendar_evidence['sha256'],'observedAtUTC':current.isoformat(),'meaning':'canonical published schedule','raceStartUTC':start.isoformat(),'qualifyingStartUTC':qualifying_start,'url':layer.API+f"{event['season']}/races/?limit=100&offset=0",'license':'CC BY-NC-SA 4.0','licenseUrl':'https://creativecommons.org/licenses/by-nc-sa/4.0/','attribution':'Jolpica-F1; normalized by F1 Analytics'})
            validate(payload);validate_training(base,payload);outputs.append(payload)
        except Exception as ex:blocked.append({'eventId':event['id'],'reason':str(ex)})
    return {'forecasts':outputs,'blocked':blocked,'status':'FORECAST_CANDIDATES' if outputs else 'BLOCKED_NO_ELIGIBLE_AUTHORIZED_INPUTS'}

def validate(payload):
    fields={'schema','eventId','sessionId','phase','createdAtUTC','cutoffUTC','modelVersion','historicalSha256','trainingEventIds','validationEventIds','validationLogLoss','sourceEvidence','rows','publicationAuthorized'}
    need(set(payload)==fields and payload['schema']==SCHEMA,'FORECAST_SCHEMA')
    need(payload['phase']=='post-Q' and payload['modelVersion']=='F1DB_JOLPICA_BASELINE_1' and dt(payload['createdAtUTC'])<dt(payload['cutoffUTC']),'FORECAST_CUTOFF')
    need(type(payload['publicationAuthorized']) is bool and type(payload['validationLogLoss']) in (int,float) and math.isfinite(payload['validationLogLoss']) and payload['validationLogLoss']>=0,'FORECAST_METADATA')
    import re
    need(bool(re.fullmatch('[a-f0-9]{64}',payload['historicalSha256'])) and bool(re.fullmatch(r'[0-9]{4}-R[0-9]+',payload['eventId'])) and payload['sessionId']==payload['eventId']+'-race','FORECAST_IDENTITY')
    need(len(payload['trainingEventIds'])>=8 and len(payload['validationEventIds'])>=4 and not set(payload['trainingEventIds'])&set(payload['validationEventIds']),'FORECAST_SPLIT')
    need(payload['eventId'] not in payload['trainingEventIds']+payload['validationEventIds'],'TARGET_LEAKAGE')
    need({s['source'] for s in payload['sourceEvidence']}==SOURCES and len(payload['sourceEvidence'])==3,'UNKNOWN_SOURCE')
    need(len(set(payload['trainingEventIds']+payload['validationEventIds']))==len(payload['trainingEventIds']+payload['validationEventIds']),'DUPLICATE_TRAINING_EVENT')
    need(sum(s['source']=='F1DB' and s['sha256']==payload['historicalSha256'] for s in payload['sourceEvidence'])==1,'FORECAST_TRAINING_HASH')
    allowed={'source','sha256','observedAtUTC','meaning','license','licenseUrl','url','attribution','raceStartUTC','qualifyingStartUTC'}
    for source in payload['sourceEvidence']:
        need(set(source)<=allowed and re.fullmatch('[a-f0-9]{64}',source.get('sha256','')),'FORECAST_PROVENANCE_SCHEMA')
        if source['source']=='jolpica':
            need(bool(source.get('observedAtUTC')) and str(source.get('url','')).startswith(layer.API),'FORECAST_LIVE_PROVENANCE')
        if source.get('observedAtUTC'):need(dt(source['observedAtUTC'])<=dt(payload['createdAtUTC']),'SOURCE_AFTER_FORECAST')
        license='CC BY 4.0' if source['source']=='F1DB' else 'CC BY-NC-SA 4.0'
        need(source.get('license')==license and bool(source.get('attribution')),'FORECAST_LICENSE')
    schedules=[s for s in payload['sourceEvidence'] if 'raceStartUTC' in s]
    need(len(schedules)==1 and schedules[0]['source']=='jolpica' and dt(schedules[0]['raceStartUTC'])==dt(payload['cutoffUTC']) and dt(schedules[0]['qualifyingStartUTC'])<dt(payload['createdAtUTC']),'FORECAST_PHASE_SCHEDULE')
    qualifying=[s for s in payload['sourceEvidence'] if s['source']=='jolpica' and 'raceStartUTC' not in s]
    need(len(qualifying)==1 and dt(qualifying[0]['observedAtUTC'])>=dt(schedules[0]['qualifyingStartUTC']),'QUALIFYING_PROVENANCE_BEFORE_START')
    need(all(set(r)=={'driverId','constructorId','winProbability'} and type(r['winProbability']) in (int,float) and math.isfinite(r['winProbability']) and 0<=r['winProbability']<=1 for r in payload['rows']),'FORECAST_ROWS')
    need(len({r['driverId'] for r in payload['rows']})==len(payload['rows'])>=2 and abs(sum(r['winProbability'] for r in payload['rows'])-1)<1e-10,'FORECAST_MASS')
    return payload

def validate_training(base,payload):
    events={e['id']:e for e in base['events']};need(payload['eventId'] in events,'UNKNOWN_FORECAST_EVENT');target=events[payload['eventId']]
    need(any(s['id']==payload['sessionId'] and s['kind']=='race' for s in target['sessions']),'FORECAST_SESSION_BINDING')
    drivers={x['id'] for x in base['drivers']};teams={x['id'] for x in base['constructors']}
    cw=layer.operational_crosswalk(base)
    need(all(r['driverId'] in drivers and r['constructorId'] in teams and r['constructorId'] in cw.pairs[target['season'],r['driverId']] for r in payload['rows']),'FORECAST_ROSTER_BINDING')
    source_ids={s['id'] for s in base['sources'] if s['provider']=='F1DB'}
    for eid in payload['trainingEventIds']+payload['validationEventIds']:
        need(eid in events and events[eid]['date']<target['date'] and events[eid]['date']<payload['createdAtUTC'][:10],'TRAINING_FUTURE_LEAKAGE')
        e=events[eid];need(final(e,'race',source_ids) and final(e,'qualifying',source_ids),'TRAINING_RESULT_NOT_FINAL_OR_NON_F1DB')
        need(bool(set(e.get('sourceIds',[]))&source_ids),'TRAINING_SOURCE_NOT_F1DB')
    return True
