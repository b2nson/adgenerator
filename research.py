"""Research tab: the Celani Research Map served inside the ad generator (one website, one login).
The map itself still runs on its own Railway service (its store, the nightly Zigpoll sync and the customer-research-miner pushes are
untouched); this module logs into it server-side with its passcode, fetches the page and its two data calls, and serves them under
/research so the browser only ever talks to the ad generator."""
import os, re, time, threading, urllib.request, urllib.parse, urllib.error
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, Response, RedirectResponse

router = APIRouter()
_ctx = {}
ORIGIN = 'https://research-map-production.up.railway.app'
DEFAULT_PASS = 'celani-sniff-5296'
_cookie = {'v': None, 't': 0}
_lock = threading.Lock()


def init(need, authed, keys):
    _ctx.update(need=need, authed=authed, keys=keys)


def _pass():
    return (_ctx['keys']() or {}).get('research_pass') or DEFAULT_PASS


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _login(force=False):
    """log into the map once and reuse its rm_auth cookie (valid a year on its side)"""
    with _lock:
        if _cookie['v'] and not force:
            return _cookie['v']
        op = urllib.request.build_opener(_NoRedirect)
        req = urllib.request.Request(ORIGIN + '/login', data=urllib.parse.urlencode({'pass': _pass()}).encode(), method='POST')
        try:
            r = op.open(req, timeout=30)
            hdrs = r.headers
        except urllib.error.HTTPError as e:
            if e.code not in (302, 303):
                raise HTTPException(502, 'The Research Map rejected its passcode. Update it in Settings (research_pass).')
            hdrs = e.headers
        m = re.search(r'rm_auth=([^;]+)', hdrs.get('Set-Cookie') or '')
        if not m:
            raise HTTPException(502, 'The Research Map did not log in.')
        _cookie.update(v='rm_auth=' + m.group(1), t=time.time())
        return _cookie['v']


def _get(path):
    for attempt in (0, 1):
        req = urllib.request.Request(ORIGIN + path, headers={'Cookie': _login(force=attempt == 1)})
        op = urllib.request.build_opener(_NoRedirect)
        try:
            r = op.open(req, timeout=120)
            return r.read(), r.headers.get('Content-Type', 'application/octet-stream')
        except urllib.error.HTTPError as e:
            if e.code in (302, 303, 401, 403) and attempt == 0:
                continue                                        # cookie expired or passcode changed: log in again
            if e.code == 404:
                raise HTTPException(404, 'not found on the Research Map')
            raise HTTPException(502, f'Research Map error {e.code}')
        except urllib.error.URLError as e:
            raise HTTPException(502, f'The Research Map is not answering: {e.reason}')
    raise HTTPException(502, 'The Research Map would not log in.')


NAV = '''<style>#cs-nav{position:fixed;left:50%;transform:translateX(-50%);bottom:14px;z-index:9999;display:flex;gap:4px;padding:6px;border-radius:14px;
background:rgba(255,255,255,.88);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);box-shadow:0 8px 24px -8px rgba(16,40,80,.3);border:1px solid rgba(15,16,18,.08);
font:500 13px Geist,system-ui,sans-serif;max-width:calc(100% - 24px);overflow-x:auto}
#cs-nav a{color:#6b6f76;text-decoration:none;padding:7px 11px;border-radius:9px;white-space:nowrap}#cs-nav a:hover{background:rgba(15,16,18,.06);color:#0f1012}
#cs-nav a.on{background:#0f1012;color:#fff}</style>
<nav id="cs-nav"><a href="/">Voiceover</a><a href="/drama">Drama</a><a href="/animation">Animation</a><a href="/native">Native</a><a href="/song">Song</a><a href="/ugc"><i class="ph ph-user-focus"></i>UGC</a><a href="/podcast"><i class="ph ph-microphone-stage"></i>Podcast</a>
<a href="/multiplier">Multiplier</a><a href="/research" class="on">Research</a><a href="/launch">Launch</a></nav>'''


@router.get('/research', response_class=HTMLResponse)
def r_page(req: Request):
    if not _ctx['authed'](req):
        return RedirectResponse('/login')
    body, _ = _get('/')
    html = body.decode('utf-8', 'replace')
    html = html.replace('"/api/quotes', '"/research/api/quotes').replace('"/api/store', '"/research/api/store')
    html = html.replace('location.href = "/login"', 'location.href = "/login"')
    html = html.replace('</body>', NAV + '</body>') if '</body>' in html else html + NAV
    return HTMLResponse(html, headers={'Cache-Control': 'no-store'})


@router.get('/research/api/store')
def r_store(req: Request, lite: str = ''):
    _ctx['need'](req)
    body, ct = _get('/api/store' + ('?lite=' + urllib.parse.quote(lite) if lite else ''))
    return Response(body, media_type=ct.split(';')[0] or 'application/json', headers={'Cache-Control': 'no-store'})


@router.get('/research/api/quotes')
def r_quotes(req: Request, id: str = ''):
    _ctx['need'](req)
    body, ct = _get('/api/quotes?id=' + urllib.parse.quote(id))
    return Response(body, media_type=ct.split(';')[0] or 'application/json', headers={'Cache-Control': 'no-store'})
