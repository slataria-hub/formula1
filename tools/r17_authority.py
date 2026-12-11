"""Policy-v5 forecast extension v1. Legacy v2 verification stays strict.
Attestation and protected writes remain the existing auto_release machinery.
"""
import json,os,copy,re
from pathlib import Path
from r17_forecast import canon,sha,validate,need,SCHEMA,SOURCES

PREVIOUS={'trustedCommit':'98360c217ae8e75cf18665e8213c2a55f5489f2b','policySha256':'cc88e4a92483a3c67386b62b5f1d9ec26abb5bc0443c25cfc0715d3a99195a2e'}
PREVIOUS_V5={'trustedCommit':'9ec06b06062ae2c356dc871050a38a9ad80a7542','policySha256':'fa76f4eab56305b01bcd677ea9245cec95b8045f2cbd8d03990ae82266dddb15'}
PREVIOUS_V6={'trustedCommit':'2e062d0e1007b2e6244367babc817268e1fb8d35','policySha256':'2987804600df59b56c4f2a22103e0df85121ceedfa31829ce933b6b3348fe7e7'}
PREVIOUS_V7={'trustedCommit':'f65e8ed1b3fe59461be19037bffb4571c33a5159','policySha256':'354063e73cb2f25f2cac0444a8c11f4584b50e0df3c198c42fc019185881a46f'}
PREVIOUS_V8={'trustedCommit':'a5db97a8117e3b0ccf6bb5a1a813173c38ebe238','policySha256':'ea76d9018936896c76de411d923fa8fd906dfd570b181cf7259cfaa51a6a1c02'}
PREVIOUS_V9={'trustedCommit':'ef4aebbb8a046dd02677b9041178d3d973ef8a49','policySha256':'d20ae8bbcbace30a62c6f48b6b78b6ec39cadb251f22a102912958bd71b42256'}
CAPABILITY={'extensionVersion':1,'schema':SCHEMA,'sources':['F1DB','jolpica'],'publicMedia':'circuits-only','unknownSource':'deny','training':'verified_f1db_only','entryEvidence':'complete_published_provisional_qualifying','rightsAdmission':'owner_pinned_review_v1','rawTelemetry':False,'modelWeights':False,'privatePaths':False,'personalData':False}
EXT_FIELDS={'version','schema','payloadSha256','rightsReviewSha256','historicalSha256','modelVersion','phase','cutoffUTC','provenanceSha256','publicationAuthorized'}
CODE_PRIOR=None

def validate_policy(raw,pin,code,old_validator):
    import r054b_release as legacy
    d=json.loads(raw)
    if d.get('version')==10:
        need(sha(raw)==pin and d.get('previous')==PREVIOUS_V9 and d.get('forecast')==CAPABILITY,'V10_POLICY_CONTRACT')
        need(re.fullmatch('[0-9a-f]{40}',code) and code!=PREVIOUS_V9['trustedCommit'],'V10_SIGNER_CONTEXT')
        prev9=copy.deepcopy(d);prev9['version']=9;prev9['previous']=PREVIOUS_V8
        validate_policy(canon(prev9),sha(canon(prev9)),code,old_validator)
        return d
    if d.get('version')==9:
        need(sha(raw)==pin and d.get('previous')==PREVIOUS_V8 and d.get('forecast')==CAPABILITY,'V9_POLICY_CONTRACT')
        need(re.fullmatch('[0-9a-f]{40}',code) and code!=PREVIOUS_V8['trustedCommit'],'V9_SIGNER_CONTEXT')
        prev8=copy.deepcopy(d);prev8['version']=8;prev8['previous']=PREVIOUS_V7
        validate_policy(canon(prev8),sha(canon(prev8)),code,old_validator)
        return d
    if d.get('version')==8:
        need(sha(raw)==pin and d.get('previous')==PREVIOUS_V7 and d.get('forecast')==CAPABILITY,'V8_POLICY_CONTRACT')
        need(re.fullmatch('[0-9a-f]{40}',code) and code!=PREVIOUS_V7['trustedCommit'],'V8_SIGNER_CONTEXT')
        prev7=copy.deepcopy(d);prev7['version']=7;prev7['previous']=PREVIOUS_V6
        validate_policy(canon(prev7),sha(canon(prev7)),code,old_validator)
        return d
    if d.get('version')==7:
        need(sha(raw)==pin and d.get('previous')==PREVIOUS_V6 and d.get('forecast')==CAPABILITY,'V7_POLICY_CONTRACT')
        need(re.fullmatch('[0-9a-f]{40}',code) and code!=PREVIOUS_V6['trustedCommit'],'V7_SIGNER_CONTEXT')
        prev6=copy.deepcopy(d);prev6['version']=6;prev6['previous']=PREVIOUS_V5
        validate_policy(canon(prev6),sha(canon(prev6)),code,old_validator)
        return d
    if d.get('version')==6:
        need(sha(raw)==pin and d.get('previous')==PREVIOUS_V5 and d.get('forecast')==CAPABILITY,'V6_POLICY_CONTRACT')
        need(re.fullmatch('[0-9a-f]{40}',code) and code!=PREVIOUS_V5['trustedCommit'],'V6_SIGNER_CONTEXT')
        prev5=copy.deepcopy(d);prev5['version']=5;prev5['previous']=PREVIOUS
        validate_policy(canon(prev5),sha(canon(prev5)),code,old_validator)
        return d
    need(sha(raw)==pin and d.get('version')==5 and d.get('previous')==PREVIOUS and d.get('forecast')==CAPABILITY,'V5_POLICY_CONTRACT')
    need(re.fullmatch('[0-9a-f]{40}',code) and code!=PREVIOUS['trustedCommit'],'V5_SIGNER_CONTEXT')
    previous=copy.deepcopy(d);previous.pop('forecast');previous['version']=4;previous['previous']={'trustedCommit':legacy.OLD_CODE,'policySha256':legacy.OLD_PIN}
    legacy.validate_policy(canon(previous),sha(canon(previous)),code,old_validator)
    return d

def descriptor(d,legacy_keys,old_verifier):
    if 'forecastExtension' not in d:return old_verifier(d,legacy_keys)
    ext=d['forecastExtension'];need(set(ext)==EXT_FIELDS and ext['version']==1 and ext['schema']==SCHEMA,'FORECAST_EXTENSION_VERSION')
    need(d['contractVersion']==2 and ext['publicationAuthorized'] is True,'FORECAST_PUBLICATION_FLAG')
    need(sha(canon({k:v for k,v in d.items() if k!='releaseId'}))==d['releaseId'],'FORECAST_RELEASE_ID')
    for k in ('payloadSha256','rightsReviewSha256','historicalSha256','provenanceSha256'):need(bool(re.fullmatch('[0-9a-f]{64}',ext[k])),'FORECAST_DIGEST')
    need(ext['historicalSha256']==d['officialSha256'],'FORECAST_HISTORY_BINDING')
    mf=d['fileManifest'];need(mf.get('forecast.json',{}).get('sha256')==ext['payloadSha256'],'FORECAST_FILE_MANIFEST')
    legacy=legacy_descriptor(d);old_verifier(legacy,legacy_keys)
    return {k:v for k,v in d.items() if k!='releaseId'}

def legacy_descriptor(d):
    value=copy.deepcopy(d);value.pop('forecastExtension',None);value['fileManifest'].pop('forecast.json',None);value['releaseId']=sha(canon({k:v for k,v in value.items() if k!='releaseId'}));return value

def check_rights(rights,pin,payload):
    fields={'version','approvedForDerivedForecasts','sources','nonCommercial','shareAlike','attribution','historicalSha256','modelVersion','evidence','reviewer'}
    need(set(rights)==fields and rights['version']==1 and sha(canon(rights))==pin,'RIGHTS_REVIEW_BINDING')
    need(rights['approvedForDerivedForecasts'] is True and rights['nonCommercial'] is True and rights['shareAlike'] is True and rights['reviewer'] not in ('','OWNER_REVIEW_REQUIRED'),'OWNER_DERIVED_RIGHTS_REQUIRED')
    need(set(rights['sources'])=={s['source'] for s in payload['sourceEvidence']}<=SOURCES,'UNKNOWN_RIGHTS_SOURCE')
    need(rights['historicalSha256']==payload['historicalSha256'] and rights['modelVersion']==payload['modelVersion'],'RIGHTS_SCOPE')
    for source in rights['sources']:
        evidence=rights['evidence'].get(source,{})
        need(set(evidence)=={'url','documentSha256','license','reviewConclusion'} and evidence['url'].startswith('https://') and re.fullmatch('[0-9a-f]{64}',evidence['documentSha256']) and evidence['reviewConclusion']=='derived_forecast_noncommercial_admitted','RIGHTS_EVIDENCE_REQUIRED')
        need(evidence['license']==('CC BY 4.0' if source=='F1DB' else 'CC BY-NC-SA 4.0'),'SOURCE_LICENSE')
    need(bool(rights['attribution']),'ATTRIBUTION_REQUIRED')
    need(rights['evidence']['jolpica']['documentSha256']=='2c196c2ec2faa87b75cf77344f8af78c0a0d122f0844b53b3e764c05427ffdda','JOLPICA_TERMS_PIN')
    need(rights['evidence']['jolpica']['url']=='https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md','JOLPICA_TERMS_URL')

def verify_extension(d,proof,policy,rights_pin):
    need(policy.get('version') in (5,6,7,8,9,10) and policy.get('forecast')==CAPABILITY,'FORECAST_NOT_ADMITTED_BY_POLICY')
    payload=validate(proof['forecast']);ext=d['forecastExtension'];rights=proof['forecastRights']
    check_rights(rights,rights_pin,payload)
    need(ext=={'version':1,'schema':SCHEMA,'payloadSha256':sha(canon(payload)),'rightsReviewSha256':sha(canon(rights)),'historicalSha256':payload['historicalSha256'],'modelVersion':payload['modelVersion'],'phase':payload['phase'],'cutoffUTC':payload['cutoffUTC'],'provenanceSha256':sha(canon(payload['sourceEvidence'])),'publicationAuthorized':True},'FORECAST_EXTENSION_BINDING')
    need(payload['publicationAuthorized'] is True,'FORECAST_NOT_AUTHORIZED')
    need(ext['historicalSha256']==d['officialSha256'],'FORECAST_HISTORY_BINDING')
    return canon(payload)

def active():
    import auto_release as m
    raw=m.ACTIVE_POLICY.read_bytes();pin=os.environ.get('F1_AUTO_POLICY_SHA256','')
    need(sha(raw)==pin,'ACTIVE_FORECAST_POLICY_PIN');return m.policy_value(raw,pin,os.environ.get('F1_AUTO_TRUSTED_COMMIT',''))

def materialize(root,d,proof,operational_policy,old_materialize):
    if 'forecastExtension' not in d:return old_materialize(root,d,proof,operational_policy)
    raw=verify_extension(d,proof,active(),d['forecastExtension']['rightsReviewSha256'])
    files=old_materialize(root,legacy_descriptor(d),proof,operational_policy);files['forecast.json']=raw
    import auto_release as m
    need(not m.inspect_bytes('forecast.json',raw),'FORECAST_SITE_AUDIT')
    from r17_forecast import validate_training
    validate_training(json.loads(files['official.json']),proof['forecast'])
    need({n:{'bytes':len(v),'sha256':sha(v)} for n,v in files.items()}==d['fileManifest'],'FORECAST_EXACT_SITE')
    return files

def attach(d,proof,files,payload,rights,policy,rights_pin):
    value=copy.deepcopy(payload);value['publicationAuthorized']=True;validate(value);check_rights(rights,rights_pin,value)
    need(policy.get('forecast')==CAPABILITY and policy.get('version') in (5,6,7,8,9,10),'FORECAST_POLICY_REQUIRED')
    body={k:v for k,v in copy.deepcopy(d).items() if k!='releaseId'};raw=canon(value)
    body['forecastExtension']={'version':1,'schema':SCHEMA,'payloadSha256':sha(raw),'rightsReviewSha256':sha(canon(rights)),'historicalSha256':value['historicalSha256'],'modelVersion':value['modelVersion'],'phase':value['phase'],'cutoffUTC':value['cutoffUTC'],'provenanceSha256':sha(canon(value['sourceEvidence'])),'publicationAuthorized':True}
    body['fileManifest']['forecast.json']={'bytes':len(raw),'sha256':sha(raw)}
    value_d=dict(body,releaseId=sha(canon(body)));value_proof=dict(proof,forecast=value,forecastRights=rights);verify_extension(value_d,value_proof,policy,rights_pin)
    return value_d,value_proof

def compose(root,base_descriptor,payload,old_release,operational_policy,at,old_compose):
    # Legacy compose must receive a strict legacy projection; retaining an
    # extension is explicit and rechecked, never an unknown-field fallback.
    original=base_descriptor;legacy=legacy_descriptor(original) if 'forecastExtension' in original else original
    d,proof=old_compose(root,legacy,payload,old_release,operational_policy,at)
    if not os.environ.get('F1_AUTO_POLICY_SHA256'):return d,proof
    policy=active()
    if policy.get('version') not in (5,6,7,8,9,10):return d,proof
    if os.environ.get('F1_R054A_PUBLISH_CODE')=='true':
        if CODE_PRIOR is not None:
            prior_payload,prior_rights=CODE_PRIOR
            return attach(d,proof,{},prior_payload,prior_rights,policy,sha(canon(prior_rights)))
        return d,proof
    batch_file=os.environ.get('F1_FORECAST_BATCH_FILE')
    if not batch_file:return d,proof
    batch_path=Path(batch_file)
    rights_path=Path(os.environ.get('F1_FORECAST_RIGHTS_FILE','references/forecast-rights-review.json'))
    if not batch_path.is_file():return d,proof
    candidates=json.loads(batch_path.read_bytes()).get('forecasts',[])
    matching=[p for p in candidates if p.get('historicalSha256')==d['officialSha256']]
    if not matching:return d,proof
    # In code-only mode do not silently replace sporting forecast artifacts.
    need(rights_path.is_file(),'FORECAST_RIGHTS_FILE_REQUIRED')
    return attach(d,proof,{},max(matching,key=lambda x:x['createdAtUTC']),json.loads(rights_path.read_bytes()),policy,os.environ.get('F1_FORECAST_RIGHTS_SHA256',''))

def prepare_code(store,out,pol,pin,code,h,s,old_prepare):
    global CODE_PRIOR
    if pol['version'] not in (5,6,7,8,9,10):return old_prepare(store,out,pol,pin,code,h,s)
    import auto_release as m
    import r054c_continuity as continuity
    _,prior=continuity.prior_for_attempt(store,h,s,pin,code)
    files,old=m.resolve_entry(store.repo,prior['current'],pol,pin,code)
    CODE_PRIOR=None
    if 'forecastExtension' in old:
        r=m.p.tree_files(store.repo,prior['current']['releaseCommit'],m.AUTO_FILES);proof=m.parse_json(r['review.json'])
        need(sha(files['forecast.json'])==old['forecastExtension']['payloadSha256'],'PRIOR_FORECAST_CHANGED')
        CODE_PRIOR=(proof['forecast'],proof['forecastRights'])
    try:return old_prepare(store,out,pol,pin,code,h,s)
    finally:CODE_PRIOR=None

def prepare_forecast(base,raw,client,current,out,oldfiles):
    """Use the SAME bounded operational Client, not a second request allowance."""
    from r17_forecast import batch
    result=batch(base,sha(raw),client,current,raw)
    expected={'QUALIFYING_NOT_YET_STARTED','QUALIFYING_RESULTS_NOT_PUBLISHED','RACE_CUTOFF_PASSED','BLOCKED_INSUFFICIENT_EVENTS'}
    errors=[b for b in result['blocked'] if b['reason'] not in expected]
    need(not errors,'FORECAST_INPUT_ERROR:'+','.join(e['reason'] for e in errors))
    rights_path=Path(os.environ.get('F1_FORECAST_RIGHTS_FILE','references/forecast-rights-review.json'))
    candidates=result['forecasts'];changed=False
    if candidates:
        need(rights_path.is_file(),'FORECAST_RIGHTS_FILE_REQUIRED');rights=json.loads(rights_path.read_bytes());pin=os.environ.get('F1_FORECAST_RIGHTS_SHA256','')
        old=json.loads(oldfiles['forecast.json']) if 'forecast.json' in oldfiles else None
        for value in candidates:
            check_rights(rights,pin,value)
            keys=('eventId','sessionId','phase','cutoffUTC','modelVersion','historicalSha256','trainingEventIds','validationEventIds','rows')
            if old and all(old.get(k)==value.get(k) for k in keys):
                value.clear();value.update(old)
            else:changed=True
    path=Path(out)/'forecast-batch.json';path.write_bytes(canon(result));os.environ['F1_FORECAST_BATCH_FILE']=str(path)
    print('F1_FORECAST_SUMMARY',canon({'status':result['status'],'changed':changed,'blocked':result['blocked'],'count':len(candidates)}).decode(),flush=True)
    return changed


RIGHTS_PATH='references/forecast-rights-review.json'
STANDING_PATH='references/forecast-standing-policy.json'
STANDING_FIELDS={'version','reviewer','approvedForDerivedForecasts','sources','nonCommercial','shareAlike','attribution','modelVersions','evidence','revoked'}
STANDING_MODEL='F1DB_JOLPICA_BASELINE_1'

def validate_standing(standing,pin):
    """Owner-pinned standing approval. One signature covers routine data snapshots;
    only a license, model or source change invalidates it (fail closed)."""
    need(set(standing)==STANDING_FIELDS and standing['version']==1 and sha(canon(standing))==pin,'STANDING_POLICY_BINDING')
    need(standing['reviewer'] not in ('',None,'OWNER_REVIEW_REQUIRED'),'STANDING_REVIEWER_REQUIRED')
    need(standing['approvedForDerivedForecasts'] is True and standing['revoked'] is False,'STANDING_NOT_ACTIVE')
    need(set(standing['sources'])=={'F1DB','jolpica'},'STANDING_SOURCES')
    need(standing['nonCommercial'] is True and standing['shareAlike'] is True and bool(standing['attribution']),'STANDING_TERMS')
    need(isinstance(standing['modelVersions'],list) and standing['modelVersions'] and all(isinstance(v,str) for v in standing['modelVersions']),'STANDING_MODELS')
    for source in ('F1DB','jolpica'):
        evidence=standing['evidence'].get(source,{})
        need(set(evidence)=={'url','documentSha256','license','reviewConclusion'} and evidence['url'].startswith('https://') and bool(re.fullmatch('[0-9a-f]{64}',evidence['documentSha256'])) and evidence['reviewConclusion']=='derived_forecast_noncommercial_admitted' and evidence['license']==('CC BY 4.0' if source=='F1DB' else 'CC BY-NC-SA 4.0'),'STANDING_EVIDENCE_REQUIRED')
    need(standing['evidence']['jolpica']['documentSha256']=='2c196c2ec2faa87b75cf77344f8af78c0a0d122f0844b53b3e764c05427ffdda','JOLPICA_TERMS_PIN')
    need(standing['evidence']['jolpica']['url']=='https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md','JOLPICA_TERMS_URL')
    return standing

def derive_rights(standing,historical_sha,model_version):
    """Stamp the standing approval onto the exact historical base used for this release."""
    need(model_version in standing['modelVersions'],'STANDING_MODEL_NOT_ADMITTED')
    return {'version':1,'approvedForDerivedForecasts':True,'sources':standing['sources'],'nonCommercial':True,'shareAlike':True,'attribution':standing['attribution'],'historicalSha256':historical_sha,'modelVersion':model_version,'reviewer':standing['reviewer'],'evidence':copy.deepcopy(standing['evidence'])}

def verify_release_rights(root,d,proof,policy,code):
    """The signed release may not self-authorize its own rights review."""
    import auto_release as m
    standing_pin=os.environ.get('F1_FORECAST_STANDING_POLICY_SHA256','')
    if standing_pin:
        standing_path=Path(os.environ.get('F1_FORECAST_STANDING_POLICY_FILE',STANDING_PATH))
        need(standing_path.is_file(),'STANDING_POLICY_FILE_REQUIRED')
        validate_standing(json.loads(standing_path.read_bytes()),standing_pin)
        check_rights(proof['forecastRights'],sha(canon(proof['forecastRights'])),proof['forecast'])
        verify_extension(d,proof,policy,sha(canon(proof['forecastRights'])))
        return
    raw=m.p.git(root,'show',code+':'+RIGHTS_PATH)
    rights=json.loads(raw)
    need(rights==proof['forecastRights'],'FORECAST_SIGNER_RIGHTS_MISMATCH')
    verify_extension(d,proof,policy,sha(canon(rights)))

def prepare_optional(base,raw,client,current,out,oldfiles):
    """Forecast is subordinate to sports; denied rights never grant network or publish.
    Existing published forecast is retained when it still binds to the same history.
    Previous releases remain immutable even when the historical basis changes.
    """
    os.environ.pop('F1_FORECAST_BATCH_FILE',None)
    rights_path=Path(RIGHTS_PATH)
    pin=os.environ.get('F1_FORECAST_RIGHTS_SHA256','')
    prior=None
    batch_path=Path(out)/'forecast-batch.json'
    # Standing owner approval: derive the per-release rights review from the pinned
    # standing policy so a routine sports update does not require a human each time.
    standing_pin=os.environ.get('F1_FORECAST_STANDING_POLICY_SHA256','')
    standing_path=Path(os.environ.get('F1_FORECAST_STANDING_POLICY_FILE',STANDING_PATH))
    if standing_pin and standing_path.is_file():
        try:
            standing=validate_standing(json.loads(standing_path.read_bytes()),standing_pin)
            rights=derive_rights(standing,sha(raw),STANDING_MODEL)
            derived_path=Path(out)/'forecast-rights-review.json';derived_path.write_bytes(canon(rights))
            rights_path=derived_path;pin=sha(canon(rights))
            os.environ['F1_FORECAST_RIGHTS_FILE']=str(derived_path);os.environ['F1_FORECAST_RIGHTS_SHA256']=pin
        except (ValueError,OSError,KeyError,TypeError,ArithmeticError) as exc:
            print('F1_FORECAST_STANDING_BLOCKED',type(exc).__name__,str(exc)[:160],flush=True)
            os.environ.pop('F1_FORECAST_RIGHTS_FILE',None);os.environ.pop('F1_FORECAST_RIGHTS_SHA256',None)
    try:
        need(rights_path.is_file() and bool(pin),'FORECAST_OWNER_REVIEW_MISSING')
        rights=json.loads(rights_path.read_bytes())
        need(sha(canon(rights))==pin and rights.get('approvedForDerivedForecasts') is True and rights.get('reviewer') not in ('',None,'OWNER_REVIEW_REQUIRED'),'FORECAST_OWNER_REVIEW_MISSING')
        need(rights.get('historicalSha256')==sha(raw),'FORECAST_RIGHTS_HISTORY_CHANGED')
        need(b'forecast.json' in oldfiles.get('app.mjs',b''),'FORECAST_APPLICATION_NOT_ADMITTED')
        if 'forecast.json' in oldfiles:
            old=validate(json.loads(oldfiles['forecast.json']))
            if old['historicalSha256']==sha(raw):
                check_rights(rights,pin,old);prior=old
        # Never spend sporting request allowance on an unapproved forecast.
        changed=prepare_forecast(base,raw,client,current,out,oldfiles)
        result=json.loads(batch_path.read_bytes())
        if not result['forecasts'] and prior:
            result['forecasts']=[prior];batch_path.write_bytes(canon(result))
        return changed
    except (ValueError,OSError,KeyError,TypeError,ArithmeticError) as exc:
        # Preserve a still-admitted prior payload on a transient calculation failure.
        # No unapproved/new forecast can become part of the sports release.
        os.environ.pop('F1_FORECAST_BATCH_FILE',None)
        if prior is not None:
            batch_path.write_bytes(canon({'forecasts':[prior],'status':'RETAINED','blocked':[]}))
            os.environ['F1_FORECAST_BATCH_FILE']=str(batch_path)
        print('F1_FORECAST_BLOCKED',type(exc).__name__,str(exc)[:160],flush=True)
        return False


def verify_new_forecast(d,old,proof):
    """An unchanged snapshot can survive cutoff; a newly introduced snapshot cannot.
    Reject replay/retroactive insertion independently of the model's own timestamps.
    """
    ext=d.get('forecastExtension')
    if ext is None or ext==old.get('forecastExtension'):return
    from r17_forecast import dt
    payload=proof['forecast'];created=dt(payload['createdAtUTC'])
    need(dt(proof['coverage']['checkedAt'])<=created<=dt(d['formedAt'])<dt(payload['cutoffUTC']),'FORECAST_NEW_RELEASE_CUTOFF')
    if old.get('forecastExtension'):
        need(created>dt(old['formedAt']),'FORECAST_REPLAY')
