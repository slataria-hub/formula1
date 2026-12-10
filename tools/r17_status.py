"""Classify observed coverage without masking failed current-season checks."""
def classify(report,coverage,year):
    sessions=coverage['sessions'];attempts=coverage['attempts'];supp=coverage['supplemental'];expected=[]
    errors={'REVIEW_REQUIRED','CORRECTION_REVIEW_REQUIRED','CONFLICT','IDENTITY_REVIEW_REQUIRED','SOURCE_ERROR','RATE_LIMITED','NOT_FOUND','REQUEST_BUDGET','PARTIAL_SOURCE_RETAINED','HISTORICAL_INCOMPLETE','HISTORICAL_PENDING','PRELIMINARY_IDENTITY_PARTIAL','UNAVAILABLE_OR_REVIEW','UNAVAILABLE_OR_INCOMPLETE_RETAINED'}
    values=list(sessions.values())+list(attempts.values())
    for key,value in supp.items():
        if key.startswith('calendar_') and key[9:].isdigit() and int(key[9:])>year and value=='NO_DATA':expected.append(key)
        else:values.append(value)
    if report['status']!='NO_CHANGE':return 'F1DB_REVIEW_REQUIRED_OPERATIONAL_NO_CHANGE',False,expected
    if any(v in errors or v.startswith('STANDING_') for v in values):return 'OPERATIONAL_PARTIAL_OR_BLOCKED',False,expected
    # A valid empty response may leave an older provisional entry in place.
    # Report it as waiting (neutral in the workflow), never as a successful
    # check, while transport, identity, and correction failures stay blocking.
    if any(v in ('NO_DATA','NO_DATA_RETAINED','WAITING') for v in values) or not attempts:return 'OPERATIONAL_EXPECTED_DATA_WAITING',False,expected
    allowed={'OBSERVED','NO_CHANGE','SUPERSEDED','PRELIMINARY','HISTORICAL_MATCH','ACTIVE'}
    if any(v not in allowed for v in values):return 'OPERATIONAL_UNKNOWN_STATUS_BLOCKED',False,expected
    return 'F1DB_AND_OPERATIONAL_NO_CHANGE',True,expected
