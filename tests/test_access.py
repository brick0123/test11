import asyncio
from src.collector import Collector

class Response:
    def __init__(self, status): self.status=status
    async def all_headers(self): return {}
    async def text(self): return 'error'
class Locator:
    async def inner_text(self, **kwargs): return 'blocked by network security'
class Page:
    url='https://www.reddit.com/r/poker/'
    def __init__(self,status): self.status=status; self.calls=0
    async def goto(self,*args,**kwargs): self.calls+=1; return Response(self.status)
    async def wait_for_timeout(self,*args): pass
    async def title(self): return 'Blocked'
    def locator(self,*args): return Locator()
    async def content(self): return '<html>blocked</html>'
    async def screenshot(self,**kwargs): pass

def test_forbidden_not_retried(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    page=Page(403); attempts=[]
    body,entry=asyncio.run(Collector().visit(page,page.url,'browser',attempts))
    assert body is None and page.calls==1
    assert entry['attempts'][0]['http_status']==403
    assert list((tmp_path/'debug').glob('*.html'))

def test_network_error_retried_once(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    async def no_sleep(*args): pass
    monkeypatch.setattr(asyncio,'sleep',no_sleep)
    page=Page(503); attempts=[]
    asyncio.run(Collector().visit(page,page.url,'browser',attempts))
    assert page.calls==2 and len(attempts[0]['attempts'])==2
