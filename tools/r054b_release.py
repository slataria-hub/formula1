"""Generation 4 dual-layer candidate. Uses original guarded writer and attested state.
No raw API responses or private reports in release objects; only licensed normalized layer.
"""
import os,re
from datetime import datetime,timezone
import r054a_generation as g
import r054b_layer as l
import r054e_authority as app
KIND='F1_DUAL_LAYER_APPROVAL_V4'
CODE_KIND='F1_DUAL_LAYER_CODE_V4'
MANUAL_KIND='F1_DUAL_LAYER_MANUAL_V4'
EXTRA={'operationalSha256','operationalManifestSha256','operationalPolicySha256','previousReleaseId'}
EXTRA_SITE={'operational.json','operational-manifest.json'}
OLD_CODE='b284814485bc9767458c9d7d0ecc9fd6785474f9'
OLD_PIN='a4ea469a85acae22637ab5e15fc776f68cbdb0766361091b9c5378b3d9021b1b'

def a():return g.core()
def need(ok,reason):l.need(ok,reason)
def validate_policy(raw,pin,code,old_validator):
    m=a();d=m.parse_json(raw);g.hexid(pin,64);g.hexid(code,40)
    need(l.sha(raw)==pin and d.get('version')==4 and d.get('operational')==l.POLICY and d.get('previous')=={'trustedCommit':OLD_CODE,'policySha256':OLD_PIN},'V4_POLICY_CONTRACT')
    oldshape={k:v for k,v in d.items() if k!='operational'};oldshape['version']=3
    b=m.canon(oldshape);app.validate_policy(b,l.sha(b),code,old_validator)
    return d

def _descriptor_body_legacy(d,legacy_keys):
    m=a();need(set(d)==legacy_keys|EXTRA|{'releaseId'} and d['contractVersion']==2,'DUAL_DESCRIPTOR_FIELDS')
    body={k:v for k,v in d.items() if k!='releaseId'}
    need(l.sha(m.canon(body))==d['releaseId'],'DUAL_RELEASE_ID')
    for k in EXTRA:g.hexid(d[k],64)
    for k in ('codeCommit','dataCommit','sourceDataCommit','mediaCommit'):g.hexid(d[k],40)
    m.p.validate_time(d['formedAt']);return body

def _materialize_legacy(root,d,proof,policy):
    """Existing F1DB projection, media and rights checks remain mandatory."""
    m=a();p=m.p;p.descriptor_body(d);cc,df,mf=p.resolve_inputs(root,d)
    need(l.sha(mf['manifest.json'])==d['mediaManifestSha256'],'MEDIA_MANIFEST_BINDING')
    files,derived=p.materialize(cc,df['official.json'],df['manifest.json'],mf['visual-media.json'],mf['rights-register.csv'])
    for k,v in derived.items():
        if k!='fileManifest':need(d[k]==v,'HISTORICAL_INPUT_BINDING')
    raw=m.canon(proof['operational']);meta=m.canon(proof['operationalManifest']);l.verify(df['official.json'],raw,meta,policy)
    need((d['operationalSha256'],d['operationalManifestSha256'],d['operationalPolicySha256'])==(l.sha(raw),l.sha(meta),l.sha(l.canon(policy))),'OPERATIONAL_BINDING')
    need(b'function r054bLoadOperational(' in cc['app.mjs'],'APPLICATION_LAYER_UNSUPPORTED')
    files.update({'operational.json':raw,'operational-manifest.json':meta})
    files['SOURCE.txt']+=('\nOperational layer only: '+l.RIGHTS['attribution']+' | '+l.LICENSE+' '+l.RIGHTS['licenseUrl']+'\nHistorical F1DB licensing is unchanged.\n').encode()
    need({n:m.record(b) for n,b in sorted(files.items())}==d['fileManifest'],'DUAL_FILE_MANIFEST')
    need(not any(m.inspect_bytes(n,b) for n,b in files.items()),'DUAL_SITE_AUDIT');return files

def _compose_legacy(root,base_descriptor,payload,old_release,policy,at):
    m=a();p=m.p;cc,df,mf=p.resolve_inputs(root,base_descriptor)
    need(b'function r054bLoadOperational(' in cc['app.mjs'],'APPLICATION_LAYER_UNSUPPORTED')
    raw,meta=l.pack(df['official.json'],payload,policy)
    f,derived=p.materialize(cc,df['official.json'],df['manifest.json'],mf['visual-media.json'],mf['rights-register.csv']);f.update({'operational.json':raw,'operational-manifest.json':meta});f['SOURCE.txt']+=('\nOperational layer only: '+l.RIGHTS['attribution']+' | '+l.LICENSE+' '+l.RIGHTS['licenseUrl']+'\nHistorical F1DB licensing is unchanged.\n').encode()
    body={k:v for k,v in base_descriptor.items() if k not in EXTRA|{'releaseId'}};body.update(derived,contractVersion=2,formedAt=at,verificationStatus='passed',rightsStatus='verified',publicationAuthorized=True,mediaManifestSha256=l.sha(mf['manifest.json']),operationalSha256=l.sha(raw),operationalManifestSha256=l.sha(meta),operationalPolicySha256=l.sha(l.canon(policy)),previousReleaseId=old_release,fileManifest={n:m.record(b) for n,b in sorted(f.items())})
    d=dict(body,releaseId=l.sha(m.canon(body)));proof={'operational':m.parse_json(raw),'operationalManifest':m.parse_json(meta)}
    materialize(root,d,proof,policy);return d,proof

def first_dual(old):return old['contractVersion']==1

def prior_payload(files,old,policy):
    if old['contractVersion']==1:
        need(not EXTRA_SITE.intersection(files),'UNEXPECTED_OLD_LAYER');return l.empty()
    return l.verify(files['official.json'],files['operational.json'],files['operational-manifest.json'],policy)

def approval(d,proof,kind,pin,code,h,s):
    m=a();return dict(kind=kind,decision='publish_dual_layer' if kind==KIND else 'publish_manual_reviewed' if kind==MANUAL_KIND else 'publish_code_only',policySha256=pin,trustedCommit=code,releaseId=d['releaseId'],reviewSha256=l.sha(m.canon(proof)),baseline=s['current'],runId=os.environ['GITHUB_RUN_ID'],runAttempt=os.environ['GITHUB_RUN_ATTEMPT'],at=m.stamp(),stateCommit=h,**{k:d[k] for k in g.CODE_FIELDS})

def write(out,d,proof,ap,plan):
    m=a()
    for n,x in [('release.json',d),('review.json',proof),('auto-approval.json',ap),('plan.json',plan)]:(out/n).write_bytes(m.canon(x))

def prepare(store,out,pol,pin,code,h,s):
    m=a();policy=pol['operational'];oldfiles,old=m.resolve_entry(store.repo,s['current'],pol,pin,code)
    oldpayload=prior_payload(oldfiles,old,policy)
    # Original F1DB preparation performs all original scope and media checks. NO_CHANGE only means F1DB no change.
    from urllib.error import URLError,HTTPError
    try:report,historical=m.prepare_f1db_candidate(store,out,pol,pin,code,h,s)
    except (URLError,TimeoutError,ConnectionError) as ex:report={'status':'F1DB_UNAVAILABLE','errorType':type(ex).__name__};historical=None
    history_proof=None;plan={};base_descriptor=old
    if historical is not None:
        history_proof=m.parse_json((out/'review.json').read_bytes());plan=m.parse_json((out/'plan.json').read_bytes());base_descriptor=historical
    _,df,_=m.p.resolve_inputs(store.repo,base_descriptor);base=m.parse_json(df['official.json'])
    from r054b_transport import Client
    now=datetime.now(timezone.utc);client=Client(out/'private-operational-cache',now,max_requests=policy['maxRequests'])
    payload,coverage=l.poll(base,oldpayload,client,now,policy)
    forecast_changed=False
    if pol['version'] in (5,6,7,8,9,10):
        import r17_authority as forecast
        forecast_changed=forecast.prepare_optional(base,df['official.json'],client,now,out,oldfiles)
    # Print counts/codes only, not rows or source response bodies.
    safe={'status':report['status'],'checkedAt':now.isoformat(),'operationalAttempts':coverage['attempts'],'operationalSessions':coverage['sessions'],'calendarYearsMissing':coverage['calendarYearsMissing'],'unsupported':coverage['unsupported'],'supplemental':coverage['supplemental']}
    print('F1_OPERATIONAL_SUMMARY',m.canon(safe).decode(),flush=True)
    changed=payload!=oldpayload
    if historical is None and not changed and not forecast_changed and not first_dual(old):
        from r17_status import classify
        status,successful,expected=classify(report,coverage,now.year)
        return {'status':status},None
    if b'function r054bLoadOperational(' not in oldfiles['app.mjs']:
        # Never publish an operational layer that the currently accepted app cannot display.
        return {'status':'OPERATIONAL_APPLICATION_REQUIRED'},None
    d,proof=compose(store.repo,base_descriptor,payload,old['releaseId'],policy,m.stamp());proof['historicalReview']=history_proof
    # The receipt is licensed normalized data + existing approved scope proof, not raw API cache.
    proof['coverage']=safe
    ap=approval(d,proof,KIND,pin,code,h,s);write(out,d,proof,ap,plan)
    return {'status':'OPERATIONAL_CANDIDATE'},d

def check_historical(root,old,d,proof):
    m=a();p=m.p;hist=proof['historicalReview']
    if hist is None:
        need(all(old[k]==d[k] for k in g.SAME),'OPERATIONAL_ONLY_ALTERED_HISTORY')
        return
    need(old['dataCommit']!=d['dataCommit'] and old['sourceDataCommit']!=d['sourceDataCommit'],'HISTORICAL_CHANGE_REQUIRED')
    _,df,mf=p.resolve_inputs(root,d);original=p.tree_files(root,d['sourceDataCommit'],{'official.json','manifest.json'});prior=p.tree_files(root,old['sourceDataCommit'],{'official.json','manifest.json'})
    need(m.parse_json(df['manifest.json']).get('independentReviewSha256')==l.sha(m.canon(hist)),'HISTORICAL_REVIEW_DIGEST')
    need(hist.get('approvedCommit')==old['dataCommit'] and hist.get('approvedSourceCommit')==old['sourceDataCommit'],'HISTORICAL_REVIEW_BASELINE')
    m.review_contract(hist,m.verify_draft(prior['official.json'],m.parse_json(prior['manifest.json'])),m.verify_draft(original['official.json'],m.parse_json(original['manifest.json'])),original['official.json'],original['manifest.json'])
    _,od,om=p.resolve_inputs(root,old);m.media_reuse(om['visual-media.json'],mf['visual-media.json'],p.git(root,'show',old['codeCommit']+':web/preview/media.mjs'),p.git(root,'show',d['codeCommit']+':web/preview/media.mjs'),om['rights-register.csv'],mf['rights-register.csv'],m.parse_json(od['official.json']),m.parse_json(df['official.json']))

def validate_coverage(base,coverage):
    need(set(coverage)=={'status','checkedAt','operationalAttempts','operationalSessions','calendarYearsMissing','unsupported','supplemental'},'COVERAGE_SHAPE')
    l.dt(coverage['checkedAt']);_,ss=l.indices(base)
    need(isinstance(coverage['status'],str) and bool(re.fullmatch(r'[A-Z_]{1,80}',coverage['status'])),'COVERAGE_STATUS')
    for key in ('operationalAttempts','operationalSessions'):
        need(isinstance(coverage[key],dict) and set(coverage[key])<=set(ss),'COVERAGE_SESSIONS')
        need(all(isinstance(v,str) and bool(re.fullmatch(r'[A-Z_]{1,80}',v)) for v in coverage[key].values()),'COVERAGE_CODES')
    need(isinstance(coverage['calendarYearsMissing'],list) and len(coverage['calendarYearsMissing'])<=2 and all(type(y) is int and 1<=y<=9999 for y in coverage['calendarYearsMissing']),'COVERAGE_YEARS')
    need(coverage['unsupported']==['new_identity_without_f1db','independent_confirmation_not_authorized'],'COVERAGE_LIMITATIONS')
    need(isinstance(coverage['supplemental'],dict) and len(coverage['supplemental'])<=6 and all(re.fullmatch(r'(?:calendar_[0-9]{4}|standings|openf1)',k) and re.fullmatch(r'[A-Z_]{1,80}',v) for k,v in coverage['supplemental'].items()),'SUPPLEMENT_COVERAGE')


def validate_transition(base,oldpayload,newpayload):
    """No observed value may disappear or change unless verified F1DB supersedes it.
    Corrections require a separate reviewed decision; no self-issued correction authority.
    """
    old={e['sessionId']:e for e in oldpayload['entries']};new={e['sessionId']:e for e in newpayload['entries']}
    for sid,ent in old.items():
        state=l.reconcile(base,ent)
        if sid not in new:need(state=='SUPERSEDED','OPERATIONAL_ROW_LOST');continue
        replacement=new[sid]
        if replacement==ent:continue
        need(state in ('ACTIVE','HISTORICAL_INCOMPLETE','SUPERSEDED') and l.dt(replacement['observedAt'])>=l.dt(ent['observedAt']),'OPERATIONAL_CORRECTION_OR_TIME_REGRESSION')
        left={r['driverId']:r for r in ent['rows']};right={r['driverId']:r for r in replacement['rows']}
        need(set(left)<=set(right) and replacement['sourceRowCount']>=ent['sourceRowCount'],'OPERATIONAL_ROSTER_REMOVED')
        for did,r in left.items():
            v=right[did];need((r['constructorId'],r['entrantId'])==(v['constructorId'],v['entrantId']),'OPERATIONAL_ID_CHANGED')
            need(all(x is None or v['values'][k]==x for k,x in r['values'].items()),'OPERATIONAL_FIELD_REGRESSION')
            need(all(v['provenance'].get(k)==pr for k,pr in r['provenance'].items()),'OPERATIONAL_PROVENANCE_REGRESSION')
            need(all(state!='not_applicable' or v['states'][k]=='not_applicable' for k,state in r['states'].items()),'OPERATIONAL_APPLICABILITY_REGRESSION')
    for sid,ent in new.items():
        if sid not in old:need(l.reconcile(base,ent) in ('ACTIVE','HISTORICAL_INCOMPLETE'),'NEW_OPERATIONAL_CONFLICT')
    from r054b_supplement import validate_extras,verified_points_delta,calendar_replaced,standings_replaced
    validate_extras(base,newpayload)
    old_cal={x['year']:x for x in oldpayload.get('calendars',[])};new_cal={x['year']:x for x in newpayload.get('calendars',[])}
    for y,c in new_cal.items():
        if y in old_cal and c!=old_cal[y]:need(l.dt(c['provenance']['observedAt'])>=l.dt(old_cal[y]['provenance']['observedAt']),'CALENDAR_STALE')
    # Calendar retirement requires actual historical replacement; the year rollover alone is not enough.
    for y,c in old_cal.items():
        if y not in new_cal:need(calendar_replaced(base,c),'CALENDAR_LOST')
    old_s={x['season']:[t for t in oldpayload.get('standings',[]) if t['season']==x['season']] for x in oldpayload.get('standings',[])}
    new_s={x['season']:[t for t in newpayload.get('standings',[]) if t['season']==x['season']] for x in newpayload.get('standings',[])}
    for y,ts in old_s.items():
        if y not in new_s:need(standings_replaced(base,ts),'STANDINGS_LOST')
        elif ts!=new_s[y]:need(new_s[y][0]['afterRound']>ts[0]['afterRound'],'STANDINGS_CORRECTION_REQUIRED')
    for y,ts in new_s.items():
        if old_s.get(y)!=ts:verified_points_delta(base,newpayload,y,ts[0]['afterRound'],ts)


def _prepare_code_legacy(store,out,pol,pin,code,h,s):
    m=a();import r054c_continuity as c
    raw,prior=c.prior_for_attempt(store,h,s,pin,code);f,old=m.resolve_entry(store.repo,prior['current'],pol,pin,code);m.check(f)
    if old['contractVersion']==1:return app.prepare_code(store,out,pol,pin,code,h,s)
    target=os.environ.get('F1_R054E_APP_COMMIT');doc=app.make_intent(store.repo,s['parent'],raw,prior,old,target,pin,code,live=True);app.require_code_intent(doc)
    base=m.p.describe(store.repo,code_commit=target,data_commit=old['dataCommit'],source_data_commit=old['sourceDataCommit'],media_commit=old['mediaCommit'],formed_at=m.stamp())
    payload=prior_payload(f,old,pol['operational']);d,proof=compose(store.repo,base,payload,old['releaseId'],pol['operational'],m.stamp());proof['intent']=doc;proof['ownerIntentSha256']=l.sha(m.canon(doc));proof['changedSiteFiles']=app.code_delta(old,d)
    need(all(old[k]==d[k] for k in EXTRA-{'previousReleaseId'}),'CODE_LAYER_CHANGED');ap=approval(d,proof,CODE_KIND,pin,code,h,s);write(out,d,proof,ap,{});return {'status':'CODE_CANDIDATE'},d

def manual_reconcile(base,oldpayload):
    # Called only by the separately owner-pinned A/B historical manual route; no
    # arbitrary live Jolpica correction authority. Old receipts remain immutable.
    payload,_=l.update(base,oldpayload,{})
    _,ss=l.indices(base)
    def replaced(e):
        s=ss.get(e['sessionId'],(None,{}))[1]
        if s.get('status')!='final' or not s.get('results'):return False
        before={(r['driverId'],r['constructorId']) for r in e['rows']}
        after={(r['driverId'],r['constructorId']) for r in s['results']}
        if not before<=after or l.reconcile(base,e)!='CONFLICT':return False
        rows={r['driverId']:r for r in s['results']};fastest={r['driverId']:r for r in base.get('fastestLaps',[]) if r['sessionId']==s['id']}
        for r in e['rows']:
            h=l.historical_fields(rows[r['driverId']]);f=fastest.get(r['driverId'],{});h.update(fastestLap=f.get('lap'),fastestTimeMs=f.get('timeMs'))
            if any(v is not None and h[k] is None for k,v in r['values'].items() if k!='positionText'):return False
        return True
    return {**payload,'entries':[e for e in payload['entries'] if not replaced(e)]}

def prepare_manual(store,out,pol,pin,code,h,s,oldfiles,old,manual,doc):
    m=a();policy=pol['operational'];_,df,_=m.p.resolve_inputs(store.repo,manual);oldpayload=prior_payload(oldfiles,old,policy)
    payload=manual_reconcile(m.parse_json(df['official.json']),oldpayload)
    d,proof=compose(store.repo,manual,payload,old['releaseId'],policy,m.stamp());proof.update(intent=doc,ownerIntentSha256=l.sha(m.canon(doc)))
    ap=approval(d,proof,MANUAL_KIND,pin,code,h,s);write(out,d,proof,ap,{});return {'status':'MANUAL_CANDIDATE'},d


def resolve(root,commit,pol,pin,code,ap,*,expected_baseline=None,expected_run=None,expected_state=None,proof_verifier=None):
    m=a();import r054c_continuity as c
    need(pol['version'] in (4,5,6,7,8,9,10) and ap['kind'] in (KIND,CODE_KIND,MANUAL_KIND),'DUAL_AUTHORITY')
    r=m.p.tree_files(root,commit,m.AUTO_FILES);d=m.parse_json(r['release.json']);m.p.descriptor_body(d);proof=m.parse_json(r['review.json'])
    if 'forecastExtension' in d:need(pol['version'] in (5,6,7,8,9,10),'FORECAST_SIGNER_GENERATION')
    need(d['contractVersion']==2 and (d['publicationAuthorized'],d['verificationStatus'],d['rightsStatus'])==(True,'passed','verified'),'DUAL_PUBLICATION_CONTRACT')
    expected=dict(kind=ap['kind'],decision='publish_dual_layer' if ap['kind']==KIND else 'publish_manual_reviewed' if ap['kind']==MANUAL_KIND else 'publish_code_only',policySha256=pin,trustedCommit=code,releaseId=d['releaseId'],reviewSha256=l.sha(r['review.json']),**{k:d[k] for k in g.CODE_FIELDS})
    need(set(ap)==set(expected)|{'baseline','runId','runAttempt','at','stateCommit'} and all(ap.get(k)==v for k,v in expected.items()) and m.canon(ap)==r['auto-approval.json'] and m.canon(proof)==r['review.json'],'DUAL_APPROVAL_BINDING')
    m.p.validate_time(ap['at']);m.p.commit_id(ap['stateCommit']);be=m.entry_valid(ap['baseline']);need(all(isinstance(ap[k],str) and re.fullmatch(r'[0-9]+',ap[k]) for k in ('runId','runAttempt')),'DUAL_RUN_ID')
    need((expected_baseline is None or be==expected_baseline) and (expected_run is None or (ap['runId'],ap['runAttempt'])==expected_run) and (expected_state is None or ap['stateCommit']==expected_state),'DUAL_REPLAY')
    (proof_verifier or m.attest)(r['auto-approval.json'],code)
    store=m.Store(root);_,attempt=c.read_state(store,ap['stateCommit'],pin,code);raw,prior=c.prior_for_attempt(store,ap['stateCommit'],attempt,pin,code);need(attempt['runId']==ap['runId'] and attempt['current']==be,'DUAL_ATTEMPT_MISMATCH')
    g.verify_ancestor(root,be['releaseCommit'],commit);oldfiles,old=m.resolve_entry(root,be,pol,pin,code);need(d['previousReleaseId']==old['releaseId'],'DUAL_PREVIOUS_RELEASE')
    policy=pol['operational'];payload=proof['operational'];oldpayload=prior_payload(oldfiles,old,policy)
    extra=set()
    if 'forecastExtension' in d:
        from r17_authority import verify_release_rights
        verify_release_rights(root,d,proof,pol,code)
        extra={'forecast','forecastRights'}
    files=materialize(root,d,proof,policy)
    if ap['kind']==KIND:
        need(set(proof)=={'operational','operationalManifest','historicalReview','coverage'}|extra and d['codeCommit']==old['codeCommit'],'DUAL_SPORT_SCOPE')
        if extra:
            from r17_authority import verify_new_forecast
            verify_new_forecast(d,old,proof)
        check_historical(root,old,d,proof);validate_coverage(m.parse_json(files['official.json']),proof['coverage']);validate_transition(m.parse_json(files['official.json']),oldpayload,payload)
        need(proof['historicalReview'] is not None or payload!=oldpayload or first_dual(old) or d.get('forecastExtension')!=old.get('forecastExtension'),'DUPLICATE_OPERATIONAL_RELEASE')
    elif ap['kind']==MANUAL_KIND:
        need(set(proof)=={'operational','operationalManifest','intent','ownerIntentSha256'} and old['contractVersion']==2,'DUAL_MANUAL_SCOPE')
        doc=proof['intent'];original=doc['details']['manualCommit'];g.verify_ancestor(root,original,commit)
        manual,details=c.manual_details(root,old,original,doc['details']['manualApprovalSha256'],old['codeCommit'])
        wanted=c.make_intent(c.MANUAL,attempt['parent'],raw,prior,pin,code,details)
        need(doc==wanted and proof['ownerIntentSha256']==l.sha(m.canon(doc)),'DUAL_MANUAL_INTENT')
        if expected_run is not None:c.require_owner(wanted)
        expected_payload=manual_reconcile(m.parse_json(files['official.json']),oldpayload)
        expected_d,_=compose(root,manual,expected_payload,old['releaseId'],policy,d['formedAt'])
        need(d==expected_d and payload==expected_payload,'DUAL_MANUAL_RECONCILIATION')
    else:
        need(set(proof)=={'operational','operationalManifest','intent','ownerIntentSha256','changedSiteFiles'}|extra and ap['runAttempt']=='1' and old['contractVersion']==2,'DUAL_CODE_SCOPE')
        wanted=app.make_intent(root,attempt['parent'],raw,prior,old,d['codeCommit'],pin,code,live=expected_run is not None)
        need(proof['intent']==wanted and proof['ownerIntentSha256']==l.sha(m.canon(wanted)) and proof['changedSiteFiles']==app.code_delta(old,d) and all(old[k]==d[k] for k in EXTRA-{'previousReleaseId'}) and payload==oldpayload,'DUAL_CODE_BINDING')
        need(d.get('forecastExtension')==old.get('forecastExtension'),'CODE_FORECAST_CHANGED')
        if expected_run is not None:app.require_code_intent(wanted)
    files['release-manifest.json']=m.canon({**d,'approvalRecord':ap,'approvalSha256':l.sha(r['auto-approval.json']),'releaseCommit':commit});need(not m.inspect_bytes('release-manifest.json',files['release-manifest.json']),'DUAL_MANIFEST_AUDIT');return files,d

# R17 extension wrappers: no-extension v2 uses exact legacy verifier.
def descriptor_body(d,legacy_keys):
    import r17_authority as f
    return f.descriptor(d,legacy_keys,_descriptor_body_legacy)
def materialize(root,d,proof,policy):
    import r17_authority as f
    return f.materialize(root,d,proof,policy,_materialize_legacy)
def compose(root,base_descriptor,payload,old_release,policy,at):
    import r17_authority as f
    return f.compose(root,base_descriptor,payload,old_release,policy,at,_compose_legacy)

def prepare_code(store,out,pol,pin,code,h,s):
    import r17_authority as f
    return f.prepare_code(store,out,pol,pin,code,h,s,_prepare_code_legacy)
