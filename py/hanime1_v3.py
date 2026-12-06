"""Experimental TVBox adapter, based on public search form conventions.
No authentication, challenge bypass, or extraction of protected streams.
Reference: Han1meViewer (Apache-2.0), independently implemented.
"""
import re
import json
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, parse_qs, urlencode
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import requests
from threading import RLock
try:
    from base.spider import Spider as BaseSpider
except ImportError:
    class BaseSpider: pass

class Node:
    def __init__(self, tag='', attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []
    def a(self, key): return self.attrs.get(key) or ''
    def has(self, name): return name in self.a('class').split()
    def text(self):
        return ' '.join(''.join(c.text() if isinstance(c, Node) else c for c in self.children).split())
    def nodes(self):
        yield self
        for c in self.children:
            if isinstance(c, Node): yield from c.nodes()
    def first(self, predicate): return next((x for x in self.nodes() if predicate(x)), None)

class DOM(HTMLParser):
    VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = Node(); self.stack = [self.root]; self.feed(html); self.close()
    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs); self.stack[-1].children.append(n)
        if tag not in self.VOID: self.stack.append(n)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID: self.handle_endtag(tag)
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag: del self.stack[i:]; break
    def handle_data(self, text): self.stack[-1].children.append(text)

def options(root, name):
    result = {}
    labels = {x.a('for'): x.text() for x in root.nodes() if x.tag == 'label' and x.a('for')}
    for n in root.nodes():
        if n.a('name') != name: continue
        if n.tag == 'select':
            for o in n.nodes():
                if o.tag == 'option' and o.a('value'): result[o.a('value')] = o.text() or o.a('value')
        elif n.tag == 'input' and n.a('type') in ('checkbox','radio') and n.a('value'):
            result[n.a('value')] = labels.get(n.a('id')) or n.a('value')
    return result

def tags_from(extend):
    if isinstance(extend, str): extend = json.loads(extend)
    if not isinstance(extend, dict): raise ValueError('invalid filters')
    values = extend.get('tags', extend.get('tags[]', []))
    if isinstance(values, str): values = json.loads(values) if values.lstrip().startswith('[') else [values]
    if not isinstance(values, (list, tuple)): raise ValueError('invalid tags')
    values = list(values) + [v for k,v in extend.items() if re.fullmatch(r'tag_\d+', k)]
    if any(not isinstance(v,str) for v in values): raise ValueError('invalid tag value')
    return list(dict.fromkeys(v.strip() for v in values if v.strip()))

def query_params(page=1, keyword='', genre='', sort='', tags=()):
    out = [('page', max(1,int(page)))]
    if keyword: out.append(('query', keyword))
    if genre: out.append(('genre', genre))
    if sort: out.append(('sort', sort))
    out.extend(('tags[]', t) for t in dict.fromkeys(tags))
    # Do not send broad: precision mode in the reference client.
    return out

def video_id(href, base):
    u = urlsplit(urljoin(base, href))
    if u.hostname != urlsplit(base).hostname or u.path.rstrip('/') != '/watch': return ''
    v = parse_qs(u.query).get('v',[''])[0]
    return v if re.fullmatch(r'[0-9]+', v) else ''

def http_url(base, href):
    if not href: return ''
    u = urljoin(base, href)
    return u if urlsplit(u).scheme == 'https' and urlsplit(u).hostname else ''

def parse_cards(root, base):
    results, seen = [], set()
    wrappers = [n for n in root.nodes() if n.has('content-padding-new') or n.has('home-rows-videos-wrapper')]
    for wrapper in wrappers:
        for n in wrapper.nodes():
            if not (any(c.startswith('horizontal-card') for c in n.a('class').split()) or n.tag == 'a'): continue
            a = n.first(lambda x: x.tag == 'a' and video_id(x.a('href'),base))
            title = n.first(lambda x: x.has('title') or x.has('video-title') or x.has('home-rows-videos-title'))
            img = n.first(lambda x: x.tag == 'img')
            if not (a and title and title.text() and img): continue
            vid = video_id(a.a('href'),base)
            if vid in seen: continue
            seen.add(vid)
            dur = n.first(lambda x: any(c.startswith('duration') for c in x.a('class').split()))
            results.append({'vod_id':vid,'vod_name':title.text(),'vod_pic':http_url(base,img.a('src') or img.a('data-src')),'vod_remarks':dur.text() if dur else ''})
    return results

def max_page(root, page):
    n = root.first(lambda x: x.a('id')=='skip-page-input')
    if n:
        m = re.search(r'validateNumberInput\(this,\s*\d+,\s*(\d+)\)', n.a('oninput'))
        if m: return max(page,int(m.group(1)))
    nums = [page]
    for x in root.nodes():
        if x.tag == 'a' and x.has('page-link'):
            p = parse_qs(urlsplit(x.a('href')).query).get('page',[''])[0]
            if p.isdecimal(): nums.append(int(p))
    return max(nums)

class Spider(BaseSpider):
    BASE = 'https://hanime1.me/'
    SLOTS = 5
    def __init__(self):
        super().__init__(); self.genres={}; self.tags={}; self.sorts={}; self.cards={}
        self._session = requests.Session()
        self._session.headers.update({'User-Agent': 'WebHTV-TVBox/1.0 (Python requests)', 'Accept': 'text/html,application/xhtml+xml'})
        self._session_lock = RLock()
    def getName(self): return 'Hanime1 (preview v3)'
    def init(self, extend=''): pass
    def _get(self, path, params=()):
        url=urljoin(self.BASE,path)
        with self._session_lock:
            r = self._session.get(url, params=params, timeout=(5,12))
        if r.status_code == 403:
            # Report only non-secret response metadata. Do not retry denied requests.
            mitigated = r.headers.get('cf-mitigated', '').lower()
            ray = r.headers.get('cf-ray', '')
            server = r.headers.get('Server', '')
            if mitigated == 'challenge':
                reason = 'Cloudflare challenge'
            elif ray or 'cloudflare' in server.lower():
                reason = '403 through Cloudflare (challenge not confirmed)'
            else:
                reason = '403 Forbidden (access denied)'
            ray = re.sub(r'[^a-zA-Z0-9-]', '', ray)[:80]
            suffix = ('; CF-Ray=' + ray) if ray else ''
            # Identify only a documented error number in the response, never dump its body.
            body = r.text[:20000]
            code = re.search(r'(?i)\berror\s*(?:code\s*)?(10\d{2})\b', body)
            if code: suffix += '; error-code=' + code.group(1)
            raise requests.HTTPError('Hanime1 v3: ' + reason + suffix + '; endpoint=' + path, response=r)
        r.raise_for_status()
        if urlsplit(r.url).hostname != urlsplit(self.BASE).hostname: raise ValueError('unexpected redirect')
        return DOM(r.text).root
    def _discover(self,root):
        self.genres.update(options(root,'genre')); self.tags.update(options(root,'tags[]')); self.sorts.update(options(root,'sort'))
    def _filters(self):
        tags=[{'n':'不限','v':''}]+[{'n':n,'v':v} for v,n in self.tags.items()]
        groups=[{'key':f'tag_{i}','name':f'子類別 {i}','value':tags} for i in range(1,self.SLOTS+1)]
        if self.sorts: groups.append({'key':'sort','name':'排序','value':[{'n':'預設','v':''}]+[{'n':n,'v':v} for v,n in self.sorts.items()]})
        return groups
    @lru_cache(maxsize=256)
    def _detail(self,vid):
        if not re.fullmatch(r'\d+',str(vid)): raise ValueError('invalid id')
        root=self._get('watch',[('v',vid)])
        tags=set()
        for n in root.nodes():
            if n.has('single-video-tag'):
                a=n.first(lambda x:x.tag=='a')
                if a: tags.add(a.text().split(' (',1)[0].lstrip('#').strip())
        def meta(key):
            n=root.first(lambda x:x.tag=='meta' and (x.a('property')==key or x.a('name')==key))
            return n.a('content') if n else ''
        return tags, {'vod_id':vid,'vod_name':meta('og:title') or self.cards.get(vid,{}).get('vod_name',''), 'vod_pic':http_url(self.BASE,meta('og:image')) or self.cards.get(vid,{}).get('vod_pic',''), 'vod_content':meta('description') or meta('og:description')}
    def _list(self, pg=1, keyword='', genre='', extend=None):
        page=max(1,int(pg or 1)); extend=extend or {}
        if isinstance(extend,str): extend=json.loads(extend)
        tags=tags_from(extend)
        root=self._get('search',query_params(page,keyword,genre,extend.get('sort',''),tags)); self._discover(root)
        items=parse_cards(root,self.BASE)
        self.cards.update({i['vod_id']:i for i in items})
        # Fail closed: verify all requested tags against detail labels where necessary.
        if tags:
            wanted={self.tags.get(t,t) for t in tags}
            def matches(item):
                try: return wanted.issubset(self._detail(item['vod_id'])[0])
                except (requests.RequestException,ValueError): return False
            with ThreadPoolExecutor(max_workers=4) as ex: items=[i for i,ok in zip(items,ex.map(matches,items)) if ok]
        # Page count is the remote candidate-page bound, not a known exact hit count.
        return {'list':items,'page':page,'pagecount':max_page(root,page),'limit':len(items)}
    def homeContent(self,filter=True):
        data=self._list(); classes=[{'type_id':'all','type_name':'全部'}]+[{'type_id':v,'type_name':n} for v,n in self.genres.items() if v!='all']
        result={'class':classes,'list':data['list']}
        if filter: result['filters']={c['type_id']:self._filters() for c in classes}
        return result
    def homeVideoContent(self): return {'list':self._list()['list']}
    def categoryContent(self,tid,pg,filter,extend): return self._list(pg,genre='' if tid=='all' else tid,extend=extend if filter else {})
    def searchContent(self,key,quick=False,pg='1'): return self._list(pg,keyword=key) if str(key or '').strip() else {'list':[],'page':1,'pagecount':1,'limit':0}
    def detailContent(self,ids):
        if isinstance(ids,str): ids=[ids]
        out=[]
        for vid in ids:
            tags,d=self._detail(str(vid)); d=dict(d); d['vod_tag']=' / '.join(sorted(tags)); d['vod_play_from']='原站'; d['vod_play_url']='原站頁面$'+str(vid); out.append(d)
        return {'list':out}
    def playerContent(self,flag,id,vipFlags=None):
        # The original page is not a verified direct media stream.
        return {'parse':1,'playUrl':'','url':urljoin(self.BASE,'watch?'+urlencode({'v':id})) if re.fullmatch(r'\d+',str(id)) else ''}
    def manualVideoCheck(self): return False
    def isVideoFormat(self,url): return urlsplit(str(url)).path.lower().endswith(('.mp4','.m3u8'))
    def localProxy(self,param): return [404,'text/plain','']
    def destroy(self):
        self._detail.cache_clear()
        with self._session_lock:
            self._session.close()
