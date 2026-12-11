"""R054E: independent app revision, immutable signer generations.
No network calls other than existing exact Git/attestation verifiers. No unsigned fallback.
"""
import os,re
from datetime import datetime
import r054a_generation as g

APP_BRANCH='f1-app'
APP_REF='refs/remotes/origin/'+APP_BRANCH
APP_FILES=frozenset({'app.mjs','style.css','index.html'})
APP_DATA_FILES=frozenset({'media-custom.json'})
APP_PATHS={'web/preview/'+n for n in APP_FILES}
APP_DATA_PATHS={'web/preview/'+n for n in APP_DATA_FILES}
APP_CONTRACT={'branch':APP_BRANCH,'files':sorted(APP_FILES),'approval':'owner_pinned_exact_app_state_v3'}
CODE_KIND='F1_CODE_APPROVAL_V3'
INTENT_KIND='F1_CODE_INTENT_V3'


def a():return g.core()
def modern(pol):return pol.get('version') in (2,3,4,5,6,7,8,9,10)
def sha(raw):return g.sha(raw)
def canon(obj):return a().canon(obj)
def validate_policy(raw,pin,code,old_validator):
    p=a().parse_json(raw);g.hexid(pin,64);g.hexid(code,40)
    if sha(raw)!=pin or set(p)!={'version','previous','intervalMinutes','basePolicy','codeOnly','manualAdmission','ownerRollback','interruptedRecovery','application'} or p['version']!=3 or p['application']!=APP_CONTRACT or p['codeOnly']!='owner_dispatch_app_only' or p['manualAdmission']!='owner_pinned_A_B_only' or p['ownerRollback']!='exact_previous_attested' or p['interruptedRecovery']!='owner_pinned_exact_current_attested':raise ValueError('R054E policy contract')
    prev=p['previous']
    if set(prev)!={'trustedCommit','policySha256'}:raise ValueError('predecessor contract')
    g.hexid(prev['trustedCommit'],40);g.hexid(prev['policySha256'],64)
    if prev['trustedCommit']==code or prev['policySha256']==pin:raise ValueError('authority self-reference')
    g.config(p['intervalMinutes']);base=canon(p['basePolicy']);old_validator(base,sha(base),g.OLD_CODE)
    return p


def chain(store,pol,pin,code):
    """Follow exact immutable policy bytes at ancestor commits, not mutable vars or arbitrary signer IDs."""
    m=a();seen=set();rows=[]
    while True:
        pair=(code,pin)
        if pair in seen or any(x[2]==code for x in rows):raise ValueError('generation cycle')
        seen.add(pair);rows.append((pol,pin,code))
        if pol['version']==1:
            if pair!=(g.OLD_CODE,g.OLD_PIN):raise ValueError('unrecognized root authority')
            return rows
        pc=pol['previous']['trustedCommit'];pp=pol['previous']['policySha256']
        if pc==code:raise ValueError('authority self-reference')
        m.p.reachable(store.repo,pc,code)
        path=g.OLD_POLICY if (pc,pp)==(g.OLD_CODE,g.OLD_PIN) else g.NEW_POLICY
        raw=store.git('show',pc+':'+path);old=m.policy_value(raw,pp,pc)
        if pol['basePolicy']!=(old if old['version']==1 else old['basePolicy']):raise ValueError('root policy semantics changed')
        if pol['version']==5 and (old['version']!=4 or any(pol[k]!=old[k] for k in ('basePolicy','intervalMinutes','application','codeOnly','manualAdmission','ownerRollback','interruptedRecovery','operational'))):raise ValueError('v5 predecessor semantics differ')
        if pol['version']==6 and (old['version']!=5 or any(pol[k]!=old[k] for k in ('basePolicy','intervalMinutes','application','codeOnly','manualAdmission','ownerRollback','interruptedRecovery','operational','forecast'))):raise ValueError('v6 predecessor semantics differ')
        if pol['version']==7 and (old['version']!=6 or any(pol[k]!=old[k] for k in ('basePolicy','intervalMinutes','application','codeOnly','manualAdmission','ownerRollback','interruptedRecovery','operational','forecast'))):raise ValueError('v7 predecessor semantics differ')
        if pol['version']==8 and (old['version']!=7 or any(pol[k]!=old[k] for k in ('basePolicy','intervalMinutes','application','codeOnly','manualAdmission','ownerRollback','interruptedRecovery','operational','forecast'))):raise ValueError('v8 predecessor semantics differ')
        if pol['version']==9 and (old['version']!=8 or any(pol[k]!=old[k] for k in ('basePolicy','intervalMinutes','application','codeOnly','manualAdmission','ownerRollback','interruptedRecovery','operational','forecast'))):raise ValueError('v9 predecessor semantics differ')
        if pol['version']==10 and (old['version']!=9 or any(pol[k]!=old[k] for k in ('basePolicy','intervalMinutes','application','codeOnly','manualAdmission','ownerRollback','interruptedRecovery','operational','forecast'))):raise ValueError('v10 predecessor semantics differ')
        if pol['version']==4 and (old['version']!=3 or any(pol[k]!=old[k] for k in ('intervalMinutes','application','codeOnly','manualAdmission','ownerRollback','interruptedRecovery'))):raise ValueError('v4 predecessor semantics differ')
        if pol['version']==3 and old['version'] not in (2,3):raise ValueError('skip predecessor generation')
        if pol['version']==2 and old['version']!=1:raise ValueError('invalid legacy predecessor')
        if old['version'] in (3,4,5,6,7,8,9,10) and old['application']!=pol['application']:raise ValueError('application scope changed without separate protocol')
        pol,pin,code=old,pp,pc


def authority(root,commit,pol,pin,code):
    m=a();m.p.reachable(root,commit,'refs/remotes/origin/f1-releases');r=m.p.tree_files(root,commit,m.AUTO_FILES);ap=m.parse_json(r['auto-approval.json'])
    for pp,ph,pc in chain(m.Store(root),pol,pin,code):
        if (ap.get('trustedCommit'),ap.get('policySha256'))==(pc,ph):return pp,ph,pc,ap
    raise ValueError('unknown release generation')


def read_state(store,head,pin,code):
    m=a();raw=m.p.tree_files(store.repo,head,{'state.json'})['state.json'];m.attest(raw,code);s=m.state_value(m.parse_json(raw),pin,code)
    if g.parent(store,head)!=s['parent']:raise ValueError('state parent mismatch')
    return raw,s


def migration_intent(head,raw,pol,pin,code):
    g.hexid(head,40);g.hexid(pin,64);g.hexid(code,40)
    return {'kind':'F1_R054E_OWNER_MIGRATION','oldStateCommit':head,'oldStateSha256':sha(raw),'oldTrustedCommit':pol['previous']['trustedCommit'],'oldPolicySha256':pol['previous']['policySha256'],'newTrustedCommit':code,'newPolicySha256':pin}


def require_migration_intent(head,raw,pol,pin,code,env=None):
    e=os.environ if env is None else env;doc=migration_intent(head,raw,pol,pin,code)
    if e.get('F1_R054A_OLD_STATE')!=head or e.get('F1_R054A_MIGRATION_SHA256')!=sha(canon(doc)):raise ValueError('owner migration intent missing or differs')
    return doc


def verify_lineage(store,head,pol,pin,code,*,current_anchor=True):
    """Verify every migration boundary back to root; the current anchor remains owner pinned.
    Ordinary historical appends are signed by their generation, and cannot rewrite the protected first-parent history.
    """
    m=a();rows=chain(store,pol,pin,code);tip=head;first=None
    for i,(p,ph,pc) in enumerate(rows[:-1]):
        _,current=read_state(store,tip,ph,pc)
        # Walk exact first parents. No fixed generation limit; never accept a pair change without migration.
        cursor=tip;s=current
        while s['event']!='migrated':
            cursor=g.parent(store,cursor);raw=m.p.tree_files(store.repo,cursor,{'state.json'})['state.json'];s=m.state_value(m.parse_json(raw),ph,pc)
            if g.parent(store,cursor)!=s['parent']:raise ValueError('lineage parent mismatch')
        raw,s=read_state(store,cursor,ph,pc);oldhead=s['parent'];prev,oh,oc=rows[i+1];oldraw,old=read_state(store,oldhead,oh,oc)
        g.validate_migrated(old,oldhead,s,ph,pc)
        require_quiescent_or_abandonable(store,old,oh,oc)
        if i==0:
            first=cursor
            if current_anchor:
                if p['version'] in (3,4,5,6,7,8,9,10):require_migration_intent(oldhead,oldraw,p,ph,pc)
                else:g.owner_intent(oldhead,oldraw,pc,ph)
        tip=oldhead
    if first is None:raise ValueError('no migration boundary')
    return first


def prior_for_migration(store,pol,pin,code,head):
    m=a();rows=chain(store,pol,pin,code);prev,ph,pc=rows[1];raw,s=read_state(store,head,ph,pc);require_migration_intent(head,raw,pol,pin,code)
    import r054d_recovery as recovery
    require_quiescent_or_abandonable(store,s,ph,pc)
    if prev['version'] in (3,4,5,6,7,8,9,10):verify_lineage(store,head,prev,ph,pc,current_anchor=False)
    elif prev['version']==2:
        # Verify the historic V1 -> V2 boundary without using the new generation's owner variables.
        verify_lineage(store,head,prev,ph,pc,current_anchor=False)
    for e in (s['current'],s['previous']):
        if e is not None:m.resolve_entry(store.repo,e,pol,pin,code)
    return raw,s


def require_quiescent_or_abandonable(store,s,ph,pc):
    """Migration must not proceed from an interrupted attempt unless the attempt is
    provably pre-publication: the release pointer set is unchanged from its parent,
    so no deployment or publication ever happened."""
    import r054d_recovery as recovery
    if not recovery.unresolved(s):
        return
    if s.get('event')!='attempt' or s.get('parent') is None:
        recovery.require_quiescent(s)
    praw,pstate=read_state(store,s['parent'],ph,pc)
    for key in ('current','previous','lastSuccessfulCheck'):
        if s.get(key)!=pstate.get(key):
            recovery.require_quiescent(s)


def migrate_create(store,out,pol,pin,code):
    m=a();g.migration_context(pol);h=m.remote_head(store,m.STATE);_,s=prior_for_migration(store,pol,pin,code,h);f,_=m.resolve_entry(store.repo,s['current'],pol,pin,code);m.check(f);m.write_state(out/'state.json',g.migrated_state(s,h,pin,code,os.environ['GITHUB_RUN_ID'],m.stamp()))


def migrate_commit(store,out,pol,pin,code):
    m=a();g.migration_context(pol);h=m.remote_head(store,m.STATE);_,old=prior_for_migration(store,pol,pin,code,h);raw=(out/'state.json').read_bytes();m.attest(raw,code);s=g.validate_migrated(old,h,m.parse_json(raw),pin,code)
    if s['runId']!=os.environ['GITHUB_RUN_ID']:raise ValueError('migration run replay')
    f,_=m.resolve_entry(store.repo,old['current'],pol,pin,code);m.check(f);new=m.make_commit(store,m.STATE,{'state.json':raw},h);m.push_commits(store,{m.STATE:(h,new)})
    print('MIGRATION_ATTESTED_APPEND_PASS; publication unchanged')


def changed(root,left,right):
    return set(a().p.git(root,'diff','--name-only','-z',left,right).decode().split('\0'))-{''}


def app_commit(root,target,signer,*,tip=False):
    """Only a protected app descendant of the exact signer, with non-UI tree unchanged."""
    m=a();g.hexid(target,40);g.hexid(signer,40);m.p.reachable(root,signer,target);m.p.reachable(root,target,APP_REF)
    if tip and m.p.git(root,'rev-parse',APP_REF).decode().strip()!=target:raise ValueError('application branch advanced')
    if changed(root,signer,target)-(APP_PATHS|APP_DATA_PATHS):raise ValueError('application changed trusted or non-UI files')
    for n in APP_PATHS:
        row=m.p.git(root,'ls-tree',target,'--',n).decode().split()
        if len(row)<4 or row[0]!='100644' or row[1]!='blob':raise ValueError('application asset type')
    for n in APP_DATA_PATHS:
        row=m.p.git(root,'ls-tree',target,'--',n).decode().split()
        if row and (len(row)<4 or row[0] not in ('100644','100755') or row[1]!='blob'):raise ValueError('application data asset type')
    return target


def code_delta(old,new):
    if old.get('contractVersion',1)!=new.get('contractVersion',1) or old.get('contractVersion',1)==2 and any(old[k]!=new[k] for k in ('operationalSha256','operationalManifestSha256','operationalPolicySha256')):raise ValueError('code-only operational layer changed')
    if new['codeCommit']==old['codeCommit'] or any(old[k]!=new[k] for k in g.SAME):raise ValueError('code-only altered sporting or media inputs')
    f,h=old['fileManifest'],new['fileManifest'];delta={k for k in f if f[k]!=h.get(k)}
    if set(f)!=set(h) or not delta or not delta<=(APP_FILES|APP_DATA_FILES):raise ValueError('code-only asset scope')
    return sorted(delta)


def make_intent(root,prior_head,prior_raw,prior,old,target,pin,signer,*,live=False):
    m=a();app_commit(root,target,signer,tip=live);m.p.reachable(root,old['codeCommit'],target)
    if target==old['codeCommit']:raise ValueError('already current or replay')
    tree=m.p.git(root,'rev-parse',target+'^{tree}').decode().strip();g.hexid(tree,40)
    return {'kind':INTENT_KIND,'stateCommit':prior_head,'stateSha256':sha(prior_raw),'baseline':prior['current'],'policySha256':pin,'trustedCommit':signer,'oldCodeCommit':old['codeCommit'],'newCodeCommit':target,'appTree':tree,'unchanged':{k:old[k] for k in (*g.SAME,*(('operationalSha256','operationalManifestSha256','operationalPolicySha256') if old.get('contractVersion',1)==2 else ()))}}


def require_code_intent(doc,env=None):
    e=os.environ if env is None else env
    if e.get('GITHUB_EVENT_NAME')!='workflow_dispatch' or e.get('GITHUB_RUN_ATTEMPT')!='1' or e.get('F1_AUTO_ENABLED')!='false' or e.get('F1_R054A_PUBLISH_CODE')!='true' or e.get('F1_R054A_CODE_RELEASE')!='true' or e.get('F1_R054E_APP_COMMIT')!=doc['newCodeCommit'] or e.get('F1_R054E_CODE_INTENT_SHA256')!=sha(canon(doc)):raise ValueError('exact application owner intent required')


def code_preflight(store,pol,pin,code,h,s):
    m=a();raw,prior=read_state(store,h,pin,code)
    if s!=prior:raise ValueError('state changed')
    f,old=m.resolve_entry(store.repo,s['current'],pol,pin,code);m.check(f)
    require_code_intent(make_intent(store.repo,h,raw,s,old,os.environ.get('F1_R054E_APP_COMMIT'),pin,code,live=True))


def prepare_code(store,out,pol,pin,code,h,s):
    m=a();import r054c_continuity as c
    raw,prior=c.prior_for_attempt(store,h,s,pin,code);f,old=m.resolve_entry(store.repo,prior['current'],pol,pin,code);m.check(f);target=os.environ.get('F1_R054E_APP_COMMIT');doc=make_intent(store.repo,s['parent'],raw,prior,old,target,pin,code,live=True);require_code_intent(doc)
    cand=m.p.describe(store.repo,code_commit=target,data_commit=old['dataCommit'],source_data_commit=old['sourceDataCommit'],media_commit=old['mediaCommit'],formed_at=m.stamp());body=m.p.descriptor_body(cand);body.update(verificationStatus='passed',publicationAuthorized=True);d=dict(body,releaseId=sha(canon(body)))
    proof=canon({'intent':doc,'ownerIntentSha256':sha(canon(doc)),'changedSiteFiles':code_delta(old,d)})
    ap=dict(kind=CODE_KIND,decision='publish_code_only',policySha256=pin,trustedCommit=code,releaseId=d['releaseId'],reviewSha256=sha(proof),baseline=s['current'],runId=os.environ['GITHUB_RUN_ID'],runAttempt=os.environ['GITHUB_RUN_ATTEMPT'],at=m.stamp(),stateCommit=h,**{k:d[k] for k in g.CODE_FIELDS})
    for n,b in [('release.json',canon(d)),('auto-approval.json',canon(ap)),('review.json',proof),('plan.json',canon({}))]:(out/n).write_bytes(b)
    return {'status':'CODE_CANDIDATE'},d


def code_files(root,commit,pol,pin,code,ap,*,expected_baseline=None,expected_run=None,expected_state=None,proof_verifier=None):
    m=a();import r054c_continuity as c
    if pol['version'] not in (3,4,5,6,7,8,9,10):raise ValueError('wrong application authority')
    r=m.p.tree_files(root,commit,m.AUTO_FILES);d=m.parse_json(r['release.json']);m.p.descriptor_body(d);proof=m.parse_json(r['review.json']);doc=proof['intent']
    expected=dict(kind=CODE_KIND,decision='publish_code_only',policySha256=pin,trustedCommit=code,releaseId=d['releaseId'],reviewSha256=sha(r['review.json']),**{k:d[k] for k in g.CODE_FIELDS})
    if set(ap)!=set(expected)|{'baseline','runId','runAttempt','at','stateCommit'} or any(ap.get(k)!=v for k,v in expected.items()) or canon(ap)!=r['auto-approval.json'] or canon(proof)!=r['review.json'] or (d['publicationAuthorized'],d['verificationStatus'],d['rightsStatus'])!=(True,'passed','verified'):raise ValueError('code approval binding')
    m.p.validate_time(ap['at']);m.p.commit_id(ap['stateCommit']);be=m.entry_valid(ap['baseline'])
    if not re.fullmatch(r'[0-9]+',ap['runId']) or ap['runAttempt']!='1':raise ValueError('code release run identity')
    if expected_baseline is not None and be!=expected_baseline or expected_run is not None and (ap['runId'],ap['runAttempt'])!=expected_run or expected_state is not None and ap['stateCommit']!=expected_state:raise ValueError('code release replay')
    (proof_verifier or m.attest)(r['auto-approval.json'],code)
    store=m.Store(root);_,attempt=c.read_state(store,ap['stateCommit'],pin,code);raw,prior=c.prior_for_attempt(store,ap['stateCommit'],attempt,pin,code)
    if attempt['runId']!=ap['runId'] or attempt['current']!=be:raise ValueError('wrong attested attempt')
    g.verify_ancestor(root,be['releaseCommit'],commit);_,old=m.resolve_entry(root,be,pol,pin,code)
    wanted=make_intent(root,attempt['parent'],raw,prior,old,d['codeCommit'],pin,code,live=expected_run is not None)
    if proof!={'intent':wanted,'ownerIntentSha256':sha(canon(wanted)),'changedSiteFiles':code_delta(old,d)}:raise ValueError('application receipt mismatch')
    if expected_run is not None:require_code_intent(wanted)
    cc,df,mf=m.p.resolve_inputs(root,d)
    if sha(mf['manifest.json'])!=d['mediaManifestSha256']:raise ValueError('media manifest mismatch')
    files=m.p.materialize(cc,df['official.json'],df['manifest.json'],mf['visual-media.json'],mf['rights-register.csv'],d);files['release-manifest.json']=canon({**d,'approvalRecord':ap,'approvalSha256':sha(r['auto-approval.json']),'releaseCommit':commit})
    if m.inspect_bytes('release-manifest.json',files['release-manifest.json']):raise ValueError('manifest audit blocked')
    return files,d
