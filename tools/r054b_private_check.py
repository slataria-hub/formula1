"""Private OpenF1 comparison. No OpenF1 fields are emitted to release or logs.
Do not treat matching APIs as independent origin. Historical free access only.
"""
from datetime import timedelta
from urllib.parse import urlencode
import r054b_layer as l
OPEN='https://api.openf1.org/v1/'
NAMES={'race':'Race','qualifying':'Qualifying','sprint':'Sprint','sprint_qualifying':'Sprint Qualifying'}

def compare(base,ent,roster,results):
    ds={x['id']:x for x in base['drivers']};by={};mapped={};
    for r in roster:
        n=l.integer(r.get('driver_number'),1)
        if n is None or n in by:return 'REVIEW_REQUIRED'
        by[n]=r
    for r in results:
        n=l.integer(r.get('driver_number'),1)
        if n not in by:return 'REVIEW_REQUIRED'
        info=by[n];ids=[k for k,d in ds.items() if l.norm(d.get('givenName'))==l.norm(info.get('first_name')) and l.norm(d.get('familyName'))==l.norm(info.get('last_name'))]
        if len(ids)!=1 or ids[0] in mapped:return 'REVIEW_REQUIRED'
        mapped[ids[0]]=r
    expected={r['driverId']:r['values'] for r in ent['rows']}
    if set(expected)!=set(mapped):return 'PARTIAL_COMPARISON'
    checks=0
    for k,v in expected.items():
        r=mapped[k]
        # Only represented fields; no absent=absent proof; classified DNF can retain numeric rank.
        for f,other in [('position','position'),('laps','number_of_laps')]:
            if v.get(f) is None or r.get(other) is None:continue
            if v[f]!=l.integer(r[other],0):return 'CONFLICT'
            checks+=1
        for f,flag in [('dns','dns'),('dsq','dsq')]:
            if r.get(flag) is True and v.get('status')!=f:return 'CONFLICT'
    return 'MATCH_REPRESENTED_FIELDS' if checks else 'PARTIAL_COMPARISON'

def check(base,e,s,ent,client,now):
    # Conservative historical-only cutoff: next UTC day after event, then session end +30 min.
    if not getattr(client,'private_comparison',False) or now.date()<=l.date.fromisoformat(e['date']):return 'NOT_DUE'
    if e['season']<2023:return 'NOT_APPLICABLE'
    c=next(x for x in base['circuits'] if x['id']==e['circuitId']);country=c.get('country')
    if not country:return 'REVIEW_REQUIRED'
    def get(path,params):return client.get_private(OPEN+path+'?'+urlencode(params),ttl=900)[0]
    try:
        sessions=get('sessions',{'year':e['season'],'country_name':country});matches=[x for x in sessions if x.get('session_name')==NAMES[s['kind']] and x.get('date_end') and abs((l.dt(x['date_end']).date()-l.date.fromisoformat(e['date'])).days)<=3 and l.dt(x['date_end'])+timedelta(minutes=30)<=now]
        if len(matches)!=1:return 'REVIEW_REQUIRED'
        k=l.integer(matches[0]['session_key'],1);roster=get('drivers',{'session_key':k});results=get('session_result',{'session_key':k});return compare(base,ent,roster,results)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError,StopIteration):return 'UNAVAILABLE'
