from datetime import datetime, timezone
from src.config import KST

def timestamp(value):
    if value is None:
        return None
    try:
        dt = datetime.fromtimestamp(float(value), timezone.utc) if isinstance(value, (float, int)) else datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return dt.astimezone(timezone.utc).isoformat() if dt.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None

def post(data, subreddit, sort, collected, source):
    created = timestamp(data.get('created_utc'))
    link = data.get('permalink')
    if link and link.startswith('/'):
        link = 'https://www.reddit.com' + link
    return dict(subreddit=subreddit, post_id=data.get('id'), title=data.get('title'), author=data.get('author'), body=data.get('selftext'), created_at_utc=created, created_at_kst=datetime.fromisoformat(created).astimezone(KST).isoformat() if created else None, score=data.get('score'), comment_count=data.get('num_comments'), upvote_ratio=data.get('upvote_ratio'), flair=data.get('link_flair_text'), permalink=link, media_urls=data.get('media_urls'), top_comments=None, sort_type=[sort], collected_at=collected, source=source, sticky=bool(data.get('stickied')), promoted=bool(data.get('promoted')), detail_access=False)
