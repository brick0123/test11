from datetime import datetime, timedelta

def recent(value, now):
    if not value:
        return False
    try:
        dt = datetime.fromisoformat(value)
        return now - timedelta(hours=24) <= dt <= now
    except (ValueError, TypeError):
        return False

def finalize(posts, now):
    unique = {}
    for p in posts:
        if not p.get('post_id') or not p.get('permalink') or p.get('sticky') or p.get('promoted'):
            continue
        key = p['post_id']
        if key in unique:
            old = unique[key]
            old['sort_type'] = list(dict.fromkeys(old['sort_type'] + p['sort_type']))
            for k, v in p.items():
                if old.get(k) is None and v is not None:
                    old[k] = v
        else:
            unique[key] = p.copy()
    fresh, older = [], []
    for p in unique.values():
        if recent(p['created_at_utc'], now):
            fresh.append(p)
        elif any(recent(c.get('created_at_utc'), now) for c in (p.get('top_comments') or [])):
            p['recent_discussion_verified'] = True
            older.append(p)
    rank = lambda p: (any(s in p['sort_type'] for s in ('hot', 'top')), p.get('score') or 0, p.get('comment_count') or 0)
    return sorted(fresh, key=rank, reverse=True), sorted(older, key=rank, reverse=True)
