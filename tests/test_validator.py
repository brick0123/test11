from datetime import datetime, timezone, timedelta
from src.models import post, timestamp
from src.validator import finalize, recent
NOW = datetime(2026,12,7,tzinfo=timezone.utc)
def make(**kwargs):
    data = dict(id='abc',title='Real fixture',created_utc=NOW.timestamp()-3600,permalink='/r/poker/comments/abc/test/',score=12,num_comments=4)
    data.update(kwargs)
    return post(data,'poker','hot',NOW.isoformat(),'test')
def test_timezone_and_missing():
    p=make(); assert p['created_at_kst']=='2026-12-07T08:00:00+09:00'
    assert p['body'] is None and p['upvote_ratio'] is None
    assert timestamp('garbage') is None
    assert timestamp('2026-12-07T00:00:00') is None
def test_boundary_and_future():
    assert recent((NOW-timedelta(hours=24)).isoformat(),NOW)
    assert not recent((NOW+timedelta(seconds=1)).isoformat(),NOW)
def test_dedup_and_exclusions():
    p=make(); q=make(); q['sort_type']=['top']
    fresh,_=finalize([p,q,make(id='ad',promoted=True),make(id='pin',stickied=True)],NOW)
    assert len(fresh)==1 and fresh[0]['sort_type']==['hot','top']
def test_old_requires_dated_discussion():
    p=make(created_utc=NOW.timestamp()-172800)
    assert finalize([p],NOW)==([],[])
    p['top_comments']=[{'created_at_utc':NOW.isoformat()}]
    fresh,older=finalize([p],NOW)
    assert not fresh and older[0]['recent_discussion_verified']
