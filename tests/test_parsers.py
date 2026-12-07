from src.collector import Collector

def test_json_media_and_missing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    c=Collector()
    rows=c.from_json({'data':{'children':[{'kind':'t3','data':{'id':'a','title':'a','permalink':'/r/poker/comments/a/test','created_utc':c.now.timestamp(),'media_metadata':{'x':{'s':{'u':'https://i.redd.it/a.png?x=1&amp;y=2'}}}}}]}},'poker','top','json')
    assert rows[0]['media_urls']==['https://i.redd.it/a.png?x=1&y=2']
    assert rows[0]['score'] is None

def test_rss_published_not_updated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    xml='''<feed xmlns="http://www.w3.org/2005/Atom"><updated>2026-12-07T00:00:00Z</updated><entry><id>t3_abc</id><title>old</title><published>2020-01-01T00:00:00Z</published><updated>2026-12-07T00:00:00Z</updated><link href="https://www.reddit.com/r/poker/comments/abc/test"/></entry></feed>'''
    p=Collector().from_rss(xml,'poker','hot')[0]
    assert p['created_at_utc'].startswith('2020-01-01')
    assert p['score'] is None and p['body'] is None
