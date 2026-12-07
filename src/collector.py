"""Public access diagnostics and bounded collection. No CAPTCHA or access bypass."""
import asyncio
import json
import logging
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
from playwright.async_api import async_playwright
from src.config import SUBREDDITS, SORTS, LIMIT, DETAIL_LIMIT
from src.models import post, timestamp
from src.validator import finalize, recent

LOG = logging.getLogger(__name__)
DOM = r"""() => Array.from(document.querySelectorAll('shreddit-post, div.thing.link')).slice(0,50).map(e => {
const a=n=>e.getAttribute(n); const q=s=>e.querySelector(s); const text=s=>q(s)?.textContent?.trim()||null;
const number=v=>v!==null && /^-?\d+$/.test(v)?Number(v):null;
return {id:(a('id')||a('data-fullname')||'').replace(/^t3_/,''),title:a('post-title')||text('a.title'),author:a('author')||a('data-author'),created_utc:a('created-timestamp')||q('time')?.getAttribute('datetime'),score:number(a('score')||a('data-score')),num_comments:number(a('comment-count')||a('data-comments-count')),permalink:a('permalink')||a('data-permalink'),link_flair_text:text('[slot="post-flair"],.linkflairlabel'),selftext:text('[slot="text-body"],.usertext-body'),stickied:a('stickied')==='true'||e.classList.contains('stickied'),promoted:a('promoted')==='true'||e.classList.contains('promoted'),media_urls:[a('content-href'),...Array.from(e.querySelectorAll('video[src],source[src]')).map(m=>m.src)].filter(u=>u&&/^https?:/.test(u)&&(/\.(jpg|jpeg|png|gif|webp|mp4)(\?|$)/i.test(u)||u.includes('v.redd.it/')))};})"""

class Collector:
    def __init__(self):
        self.now = datetime.now(timezone.utc)
        self.at = self.now.isoformat()
        self.health = {'run_at': self.at, 'chromium_started': False, 'communities': {}, 'status': 'failed'}
        self.posts = []
        self.counter = 0
        Path('data').mkdir(exist_ok=True)
        Path('debug').mkdir(exist_ok=True)

    async def visit(self, page, url, method, attempts):
        entry = {'url': url, 'method': method, 'attempts': [], 'success': False}
        attempts.append(entry)
        for retry in range(2):
            self.counter += 1
            result = {'attempt': retry+1, 'http_status': None, 'title': None, 'error': None, 'data_updated_at': None, 'checked_at': datetime.now(timezone.utc).isoformat()}
            entry['attempts'].append(result)
            try:
                response = await page.goto(url, wait_until='domcontentloaded', timeout=25000)
                await page.wait_for_timeout(1000)
                result['http_status'] = response.status if response else None
                result['title'] = await page.title()
                result['final_url'] = page.url
                headers = await response.all_headers() if response else {}
                result['last_modified'] = headers.get('last-modified')
                result['cache_age'] = headers.get('age')
                body = await response.text() if method in ('rss', 'json') and response else await page.locator('body').inner_text(timeout=5000)
                blocked = any(s in body.lower() for s in ('blocked by network security', 'whoa there', 'you have been blocked', 'verify you are human'))
                if not response or response.status >= 400 or blocked:
                    result['error'] = body[:1000]
                else:
                    entry['success'] = True
                    return body, entry
            except Exception as exc:
                result['error'] = str(exc)[:1000]
            prefix = f'debug/{self.counter:03d}-{method}'
            try:
                Path(prefix+'.html').write_text(await page.content(), encoding='utf-8')
                await page.screenshot(path=prefix+'.png', full_page=False)
                result['evidence'] = prefix
            except Exception:
                LOG.exception('Could not save diagnostic evidence')
            LOG.info('%s %s %s', method, result['http_status'], url)
            status = result['http_status']
            if status is not None and status not in (408, 500, 502, 503, 504):
                break
            if retry == 0:
                await asyncio.sleep(3)
        return None, entry

    def from_json(self, payload, sub, sort, source):
        children = payload.get('data', {}).get('children', []) if isinstance(payload, dict) else []
        out = []
        for child in children[:LIMIT]:
            if child.get('kind') != 't3':
                continue
            d = child['data'].copy()
            media = []
            u = d.get('url_overridden_by_dest')
            if u and (d.get('is_video') or re.search(r'\.(jpg|jpeg|png|gif|webp|mp4)(\?|$)', u, re.I)):
                media.append(u)
            for m in (d.get('media_metadata') or {}).values():
                s = m.get('s') or {}
                media.extend(v.replace('&amp;', '&') for k,v in s.items() if k in ('u','gif','mp4') and isinstance(v,str))
            video = (d.get('secure_media') or {}).get('reddit_video') or {}
            media.extend(video[k] for k in ('fallback_url','hls_url','dash_url') if video.get(k))
            d['media_urls'] = list(dict.fromkeys(media)) or None
            out.append(post(d, sub, sort, self.at, source))
        return out

    def from_rss(self, body, sub, sort):
        root = ET.fromstring(body)
        ns = {'a': 'http://www.w3.org/2005/Atom'}
        out = []
        for e in root.findall('a:entry', ns)[:LIMIT]:
            link = e.find('a:link', ns)
            d = {'id': (e.findtext('a:id', '', ns)).removeprefix('t3_'), 'title': e.findtext('a:title', None, ns), 'author': e.findtext('a:author/a:name', None, ns), 'created_utc': e.findtext('a:published', None, ns), 'permalink': link.get('href') if link is not None else None}
            # RSS content is rendered HTML, not a verified full post body.
            out.append(post(d, sub, sort, self.at, 'rss'))
        return out

    def from_redlisten(self, payload, sub):
        if not isinstance(payload, dict) or payload.get('subreddit', '').lower() != ('r/'+sub).lower():
            return []
        updated = timestamp(payload.get('updated'))
        if not recent(updated, self.now):
            return []
        rows = []
        for key, sort in (('top_threads_this_week', 'top_week'), ('newest_posts', 'new')):
            for item in payload.get(key, [])[:LIMIT]:
                url = item.get('url') or ''
                match = re.fullmatch(r'https://(?:www\.)?reddit\.com/r/([^/]+)/comments/([a-z0-9]+)/[^?#]*', url)
                if not match or match.group(1).lower() != sub.lower():
                    continue
                d = {'id': match.group(2), 'title': item.get('title'), 'created_utc': item.get('created_utc'), 'score': item.get('score'), 'num_comments': item.get('comments'), 'permalink': url}
                p = post(d, sub, sort, self.at, 'redlisten_preview')
                p.update(source_updated_at=updated, source_url=payload.get('page'), snippet=item.get('snippet'), moderation_flags_verified=False, original_verified=False, sticky=None, promoted=None)
                rows.append(p)
        return rows

    async def listing(self, page, sub, sort, attempts):
        base = f'https://www.reddit.com/r/{sub}/{sort}/'
        query = '?t=day' if sort == 'top' else ''
        paths = [('browser',base+query), ('rss',base.rstrip('/')+'.rss?limit=50'+('&t=day' if sort=='top' else '')), ('json',base.rstrip('/')+'.json?limit=50&raw_json=1'+('&t=day' if sort=='top' else '')), ('old',base.replace('www.reddit.com','old.reddit.com')+query)]
        for method,url in paths:
            body, entry = await self.visit(page,url,method,attempts)
            if body is None:
                continue
            try:
                if method == 'json':
                    rows = self.from_json(json.loads(body),sub,sort,method)
                elif method == 'rss':
                    # Chromium XML viewer can alter innerText; retrieve the actual response via document XML.
                    rows = self.from_rss(body,sub,sort)
                else:
                    rows = []
                    seen = set()
                    for _ in range(6):
                        for d in await page.evaluate(DOM):
                            if d['id'] and d['id'] not in seen:
                                seen.add(d['id']); rows.append(post(d,sub,sort,self.at,method))
                        if len(rows)>=LIMIT:
                            break
                        before = len(seen)
                        await page.evaluate('window.scrollTo(0,document.body.scrollHeight)')
                        await page.wait_for_timeout(1200)
                        if len(await page.query_selector_all('shreddit-post, div.thing.link')) <= before:
                            break
                rows = rows[:LIMIT]
                entry['parsed_count'] = len(rows)
                entry['attempts'][-1]['data_updated_at'] = max((r['created_at_utc'] for r in rows if r['created_at_utc']), default=None)
                if rows:
                    return rows
                entry['error'] = 'No recognized post records'
            except Exception as exc:
                entry['error'] = f'Parse error: {exc}'
            entry['success'] = False
            prefix = f'debug/{self.counter:03d}-{method}-parse'
            Path(prefix+'.html').write_text(await page.content(), encoding='utf-8')
            await page.screenshot(path=prefix+'.png', full_page=False)
            entry['evidence'] = prefix
        return []

    async def detail(self, page, p, attempts):
        body, entry = await self.visit(page,p['permalink'],'detail',attempts)
        if body is None:
            return
        p['detail_access'] = True
        content = await page.locator('[slot="text-body"], .entry .usertext-body').all_text_contents()
        if content:
            p['body'] = content[0].strip() or None
        comments = await page.evaluate(r"""() => Array.from(document.querySelectorAll('shreddit-comment')).map(e=>({author:e.getAttribute('author'),body:e.querySelector('[slot="comment"]')?.textContent?.trim()||null,score:/^-?\d+$/.test(e.getAttribute('score')||'')?Number(e.getAttribute('score')):null,created_at_utc:e.querySelector('time')?.getAttribute('datetime')||null,permalink:e.getAttribute('permalink')})).filter(c=>c.body).slice(0,20)""")
        for c in comments:
            c['created_at_utc'] = timestamp(c['created_at_utc'])
        p['top_comments'] = sorted(comments,key=lambda c:c['score'] or 0,reverse=True)[:5] or None
        p['comments_order'] = 'highest_score_among_loaded' if comments else None

    async def community(self, page, sub):
        h = {'attempts': [], 'access_success': False, 'collection_count':0, 'recent_24h_count':0, 'detail_success_count':0, 'comment_success_count':0}
        self.health['communities'][sub] = h
        rows = []
        try:
            for sort in SORTS:
                listed = await self.listing(page,sub,sort,h['attempts'])
                h.setdefault('sorts', {})[sort] = {'count': len(listed), 'recent_24h_count': sum(recent(p['created_at_utc'], self.now) for p in listed)}
                rows.extend(listed)
            if not rows:
                for url in (f'https://www.redlisten.com/r/{sub}',f'https://redlisten.com/r/{sub}?format=json'):
                    body, entry = await self.visit(page,url,'redlisten',h['attempts'])
                    if body:
                        prefix = f'debug/{self.counter:03d}-redlisten'
                        Path(prefix+'.html').write_text(await page.content(), encoding='utf-8')
                        await page.screenshot(path=prefix+'.png', full_page=False)
                        entry['evidence'] = prefix
                        try:
                            payload = json.loads(body)
                            Path(prefix+'.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2))
                            parsed = self.from_redlisten(payload,sub)
                            rows.extend(parsed)
                            entry['parsed_count'] = len(parsed)
                            entry['attempts'][-1]['data_updated_at'] = timestamp(payload.get('updated'))
                            entry['newest_post_at'] = max((p['created_at_utc'] for p in parsed if p['created_at_utc']), default=None)
                            entry['error'] = None if parsed else 'No recognized preview posts with source updated within 24 hours'
                        except (ValueError, TypeError):
                            entry['error'] = 'HTML preview only; structured JSON checked separately'
            token = os.getenv('REDDIT_ACCESS_TOKEN')
            h['authenticated_api'] = {'available':bool(token),'reason': 'Secret supplied' if token else 'REDDIT_ACCESS_TOKEN missing; Reddit API approval and OAuth credentials required'}
            if not rows and token:
                # Token is scoped to the official OAuth host; never sent to fallback providers.
                api = await page.context.request.get(f'https://oauth.reddit.com/r/{sub}/hot?limit=50',headers={'Authorization':f'bearer {token}','User-Agent':'poker-content-research/1.0 by brick0123'})
                h['authenticated_api']['http_status'] = api.status
                if api.ok:
                    rows.extend(self.from_json(await api.json(),sub,'hot','oauth'))
            unique, _ = finalize(rows,self.now)
            for p in unique[:DETAIL_LIMIT]:
                await self.detail(page,p,h['attempts'])
            # Inspect a bounded set of older high-ranking posts for recent discussion.
            older = [p for p in rows if p['created_at_utc'] and not recent(p['created_at_utc'],self.now) and not p['sticky'] and not p['promoted']]
            for p in older[:2]:
                await self.detail(page,p,h['attempts'])
            fresh, discussion = finalize(unique+older,self.now)
            self.posts.extend(fresh+discussion)
            h.update(access_success=any(a['success'] for a in h['attempts']),official_access_success=any(a['success'] for a in h['attempts'] if a['method'] in ('browser', 'rss', 'json', 'old')),accepted_data=bool(rows),collection_count=len(fresh)+len(discussion),recent_24h_count=len(fresh),newest_post_at=max((p['created_at_utc'] for p in rows if p['created_at_utc']),default=None),detail_success_count=sum(p['detail_access'] for p in fresh),comment_success_count=sum(bool(p['top_comments']) for p in fresh),methods=sorted({p['source'] for p in rows}),freshness_validation='passed' if fresh else 'failed_no_verified_recent_posts')
            h['success'] = bool(fresh) and all(p['title'] and p['score'] is not None and p['comment_count'] is not None for p in fresh) and h['detail_success_count']>0 and h['comment_success_count']>0 and any(p['body'] for p in fresh) and all(p['source'] != 'redlisten_preview' for p in fresh) and all(x['count'] for x in h['sorts'].values())
            h['failure_reason'] = None if h['success'] else 'Required recent post fields, detail body or comments unavailable; inspect attempts'
        except Exception as exc:
            h['success'] = False
            h['failure_reason'] = str(exc)
            LOG.exception('Community failed: %s',sub)
        LOG.info('%s: recent=%s success=%s',sub,h['recent_24h_count'],h['success'])

    async def run(self):
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                self.health['chromium_started'] = True
                self.health['chromium_version'] = browser.version
                context = await browser.new_context()
                page = await context.new_page()
                for sub in SUBREDDITS:
                    await self.community(page,sub)
                await browser.close()
        finally:
            fresh, older = finalize(self.posts,self.now)
            h = self.health
            ok = sum(c.get('success',False) for c in h['communities'].values())
            h['status'] = 'success' if ok==len(SUBREDDITS) else 'partial' if fresh else 'failed'
            h['completed_at'] = datetime.now(timezone.utc).isoformat()
            Path('data/latest.json').write_text(json.dumps({'collected_at':self.at,'posts':fresh,'older_active_discussions':older},ensure_ascii=False,indent=2))
            Path('data/health.json').write_text(json.dumps(h,ensure_ascii=False,indent=2))

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    asyncio.run(Collector().run())
