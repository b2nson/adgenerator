"""Celani Ad Generator: script in, finished video ad out.  Runs on Railway with a volume at /data."""
import os, sys, json, time, uuid, hmac, hashlib, threading, subprocess, re, tarfile, queue, csv, shutil, urllib.request, urllib.error, datetime
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, RedirectResponse, PlainTextResponse
import picker
import urllib.parse

DATA = os.environ.get('ADGEN_DATA', '/data')
LIB, JOBS, APP = DATA + '/lib', DATA + '/jobs', os.path.dirname(os.path.abspath(__file__))
GEN = LIB + '/generated'
for d in (JOBS, GEN, DATA + '/tmp', DATA + '/vo_cache', DATA + '/thumbs_gen'):
    os.makedirs(d, exist_ok=True)
PASS = os.environ.get('APP_PASS', '')
INGEST = os.environ.get('INGEST_KEY', '')
SPEND = DATA + '/spend.csv'
VOICES = {'narrator': ('X03mvPuTfprif8QBAVeJ', 'Narrator (third person, like the CNA ads)'),
          'erin': ('BhoHMI4tnDVLZK6G6dDY', "Erin's cloned voice (first person)"),
          # ElevenLabs default library voices (every account has them)
          'sarah': ('EXAVITQu4vr4xnSDxMaL', 'Sarah, female: mature, warm, reassuring'),
          'matilda': ('XrExE9yKIg1WjnnlVkGX', 'Matilda, female: friendly storyteller'),
          'jessica': ('cgSgspJ2msm6clMCkdW9', 'Jessica, female: bright, young, conversational'),
          'brian': ('nPczCjzI2devNBz1zQrb', 'Brian, male: deep, resonant narrator'),
          'chris': ('iP95p4xoKVk53GoZ742B', 'Chris, male: charming, down to earth'),
          'bill': ('pqHfZKP75CvOlQylNhV4', 'Bill, male: older, wise, balanced')}
BUILTIN_VOICES = set(VOICES)
CLONES = DATA + '/voices.json'                     # instant clones made in the app: {key: {id, name, t}}


def _load_clones():
    try:
        cl = json.load(open(CLONES))
    except Exception:
        cl = {}
    for k in [k for k in VOICES if k not in BUILTIN_VOICES]:
        VOICES.pop(k)
    for k, v in cl.items():
        VOICES[k] = (v['id'], f"{v['name']} (cloned voice)")
    return cl


_load_clones()
KIE_MODELS = {   # est USD/second until a real run teaches the actual rate (kie_rates.json)
    'seedance2fast': dict(label='Seedance 2.0 Fast, 720p', model='bytedance/seedance-2-fast', res='720p', est=0.124),
    'seedance2fast480': dict(label='Seedance 2.0 Fast, 480p (draft)', model='bytedance/seedance-2-fast', res='480p', est=0.04),
    'seedance2':     dict(label='Seedance 2.0, 720p', model='bytedance/seedance-2', res='720p', est=0.16),
    # best model at 480p, then Topaz 2x on Kie (480x854 -> ~960x1708): $0.14/s + $0.04/s
    'seedance25up':  dict(label='Seedance 2.5 480p + Topaz 2x upscale', model='bytedance/seedance-2-5', res='480p', est=0.18, upscale=2),
    'kling3':        dict(label='Kling 3.0 std (720p, no sound)', model='kling-3.0/video', res='std', est=0.07),
}
GUN_WORDS = re.compile(r'\b(gun|spray\w*|sprayer|mist\w*|bottle|nozzle|product|celani|trigger|aerosol|can of)\b', re.I)

app = FastAPI()


# ---------------- auth ----------------
def _tok():
    return hmac.new(PASS.encode(), b'celani-adgen', hashlib.sha256).hexdigest()


import accounts                                         # noqa: E402  11-11 per-person logins
import costs                                            # noqa: E402  11-16 cost ledger (also hooks Gemini/Claude answers)


def current_user(req: Request):
    """'benson' / 'milo' from a signed session cookie, 'admin' for the server key, None if not signed in"""
    if INGEST and hmac.compare_digest(req.headers.get('x-key', ''), INGEST):
        xu = req.headers.get('x-user')
        return xu if (xu in accounts.NAMES or xu == 'grokbot') else 'admin'
    u = accounts.user_from_cookie(req.cookies.get('ag', ''))
    if u:
        return u
    if not accounts.active() and PASS and hmac.compare_digest(req.cookies.get('ag', ''), _tok()):   # shared passcode, until accounts exist
        return 'team'
    return None


def authed(req: Request):
    return bool(current_user(req))


# 11-16 roles: a creator makes ads but cannot launch to Meta, see costs, change keys/settings or manage people
CREATOR_DENY = [r'^/api/launch/go$', r'^/api/launch/[^/]+/resume$', r'^/api/launch/token', r'^/api/launch/pages$', r'^/api/costs',
                r'^/api/people', r'^/api/google', r'^/api/keys$', r'^/admin']


def need(req: Request):
    u = current_user(req)
    if not u:
        raise HTTPException(401, 'login required')
    if accounts.role(u) != 'owner' and any(re.match(x, req.url.path) for x in CREATOR_DENY):
        raise HTTPException(403, 'Only an owner can do this (launching to Meta, costs, settings and people).')


def need_owner(req: Request):
    u = current_user(req)
    if not u:
        raise HTTPException(401, 'login required')
    if accounts.role(u) != 'owner':
        raise HTTPException(403, 'Only an owner can see this.')


def need_key(req: Request):
    if not INGEST or not hmac.compare_digest(req.headers.get('x-key', ''), INGEST):
        raise HTTPException(401, 'bad key')


LOGIN = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Celani Studio</title>
<link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&display=swap" rel="stylesheet"><link rel="stylesheet" href="/static/ui.css">
<style>body{display:grid;place-items:center;min-height:100vh;margin:0}form{width:min(360px,calc(100% - 32px));display:grid;gap:12px;text-align:center}
form h1{font-size:30px;line-height:36px;font-weight:600;letter-spacing:-.02em;margin:8px 0 0}form .logo{width:48px;height:48px;border-radius:14px;margin:0 auto;
background:linear-gradient(135deg,#5b8cff,#f39a6b);display:grid;place-items:center;color:#fff;font-weight:700;font-size:20px}</style>
<form method=post action=/login class=card><span class=logo>C</span><h1>Celani Studio</h1><p class=mute style="margin:0 0 8px">Script, drama, Pixar and multiplier ads.</p>
__FIELDS____ERR__</form></html>"""
LOGIN_OLD = '<input type=password name=p placeholder="Team passcode" autofocus><button>Enter</button>'
LOGIN_USERS = ('<select name=u>__OPTS__</select>'
               '<input type=password name=p placeholder=Password autocomplete=current-password><button>Sign in</button>')
GOOGLE_BTN = ('<a class=gbtn href="/auth/google"><svg width=18 height=18 viewBox="0 0 48 48" aria-hidden=true><path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.6 5.4 2.7 13.3l7.9 6.1C12.5 13.6 17.8 9.5 24 9.5z"/>'
              '<path fill="#4285F4" d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.3 5.5-4.8 7.2l7.7 6c4.5-4.2 6.9-10.3 6.9-17.7z"/>'
              '<path fill="#FBBC05" d="M10.6 28.6c-.5-1.4-.8-3-.8-4.6s.3-3.2.8-4.6l-7.9-6.1C1 16.6 0 20.2 0 24s1 7.4 2.7 10.7l7.9-6.1z"/>'
              '<path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.7-6c-2.1 1.4-4.9 2.3-8.2 2.3-6.2 0-11.5-4.1-13.4-9.9l-7.9 6.1C6.6 42.6 14.6 48 24 48z"/></svg>'
              'Sign in with Google</a>')
LOGIN_CSS = ('<style>.gbtn{display:flex;align-items:center;justify-content:center;gap:10px;padding:11px 14px;border-radius:12px;border:1px solid var(--line);'
             'background:var(--card,#fff);color:var(--ink);font-weight:600}.gbtn:hover{background:var(--soft,#f6f7f9)}'
             '.or{font-size:12px;color:var(--mute);margin:6px 0 0}</style>')
SETUP = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Celani Studio</title>
<link rel="stylesheet" href="/static/ui.css"><style>body{display:grid;place-items:center;min-height:100vh;margin:0}form{width:min(380px,calc(100% - 32px));display:grid;gap:12px}</style>
<form method=post class=card><h1 style="margin:0">Set your password</h1><p class=mute style="margin:0">Hi __NAME__. Pick a password only you know (10+ characters). This link works once.</p>
<input type=password name=p placeholder="New password" autocomplete=new-password autofocus><input type=password name=p2 placeholder="Same password again" autocomplete=new-password>
<button>Save and sign in</button>__ERR__</form></html>"""


def _google_cfg():
    k = keys()
    return re.sub(r'\s', '', k.get('google_client_id') or ''), re.sub(r'\s', '', k.get('google_client_secret') or '')   # a copy from a wrapped line can carry spaces


def _login_html(err=''):
    g = all(_google_cfg())
    parts = [LOGIN_CSS]
    if g:
        parts.append(GOOGLE_BTN)
    if accounts.any_password():
        opts = ''.join(f'<option value="{k}">{v}</option>' for k, v in accounts.people().items())
        parts.append(('<p class=or>or with a password</p>' if g else '') + LOGIN_USERS.replace('__OPTS__', opts))
    if not accounts.active() and PASS:
        parts.append(('<p class=or>or, until someone signs in with Google</p>' if g else '') + LOGIN_OLD)
    if len(parts) == 1:
        parts.append('<p class=mute>Sign-in is not set up yet.</p>')
    return LOGIN.replace('__FIELDS__', ''.join(parts)).replace('__ERR__', err)


@app.middleware('http')
async def _no_stale_pages(request, call_next):
    """11-09: pages always revalidate, so a deploy shows up on a normal refresh (static assets keep their ?v= busting)"""
    r = await call_next(request)
    if 'text/html' in r.headers.get('content-type', ''):
        r.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return r


@app.middleware('http')
async def _who_pays(request, call_next):
    """11-16: tag everything this request starts (and the threads it spawns) with the person and the project, for the cost ledger"""
    try:
        if request.headers.get('x-agent-key'):
            u = 'grokbot'
        else:
            u = current_user(request)
        costs.USER.set(None if u in ('admin', None) else u)
        r = costs.ref_from_path(request.url.path)
        if r:
            costs.REF.set(r)
    except Exception:
        pass
    return await call_next(request)


@app.get('/login', response_class=HTMLResponse)
def login_page(req: Request):
    e = req.query_params.get('e') or ''
    msg = {'notlisted': 'That Google account is not on the team. Ask an owner to add your email on the People page.',
           'state': 'The sign-in took too long or was opened in another tab. Try again.',
           'google': 'Google did not confirm the sign-in. Try again.',
           'unverified': 'That Google account has no verified email.'}.get(e, '')
    return _login_html(f'<span style=color:#b00>{msg}</span>' if msg else '')


# ---------------- 11-16 Sign in with Google (OAuth 2.0 authorization code flow) ----------------
def _redirect_uri(req):
    return str(req.base_url).rstrip('/').replace('http://', 'https://') + '/auth/google/callback'


@app.get('/auth/google')
def google_start(req: Request):
    cid, sec = _google_cfg()
    if not (cid and sec):
        return RedirectResponse('/login')
    st = uuid.uuid4().hex + uuid.uuid4().hex
    q = urllib.parse.urlencode(dict(client_id=cid, redirect_uri=_redirect_uri(req), response_type='code', scope='openid email profile',
                                    state=st, prompt='select_account', access_type='online'))
    r = RedirectResponse('https://accounts.google.com/o/oauth2/v2/auth?' + q, 303)
    r.set_cookie('gst', st, max_age=600, httponly=True, secure=True, samesite='lax')
    return r


@app.get('/auth/google/callback')
def google_back(req: Request, code: str = '', state: str = ''):
    cid, sec = _google_cfg()
    if not (cid and sec):
        return RedirectResponse('/login')
    if not state or not hmac.compare_digest(state, req.cookies.get('gst', '')):
        return RedirectResponse('/login?e=state', 303)
    try:
        tok = json.load(urllib.request.urlopen(urllib.request.Request('https://oauth2.googleapis.com/token', data=urllib.parse.urlencode(dict(
            code=code, client_id=cid, client_secret=sec, redirect_uri=_redirect_uri(req), grant_type='authorization_code')).encode()), timeout=20))
        info = json.load(urllib.request.urlopen('https://oauth2.googleapis.com/tokeninfo?id_token=' + urllib.parse.quote(tok['id_token']), timeout=20))
    except Exception:
        return RedirectResponse('/login?e=google', 303)
    if info.get('aud') != cid or info.get('iss') not in ('accounts.google.com', 'https://accounts.google.com') or int(info.get('exp', 0)) < time.time():
        return RedirectResponse('/login?e=google', 303)
    if str(info.get('email_verified')).lower() != 'true':
        return RedirectResponse('/login?e=unverified', 303)
    uid = accounts.by_email(info.get('email'))
    if not uid:
        return RedirectResponse('/login?e=notlisted', 303)
    accounts.google_signed_in(uid, info.get('email'), info.get('name') or '')
    r = RedirectResponse('/', 303)
    r.set_cookie('ag', accounts.make_cookie(uid), max_age=accounts.SESSION_DAYS * 86400, httponly=True, secure=True, samesite='lax')
    r.delete_cookie('gst')
    return r


# ---------------- 11-16 People (owners only) ----------------
@app.get('/people', response_class=HTMLResponse)
def people_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    need_owner(req)
    return open(APP + '/people.html').read()


@app.get('/api/people')
def people_list(req: Request):
    need_owner(req)
    cid, sec = _google_cfg()
    return dict(people=accounts.list_people(), roles=accounts.ROLES, me=current_user(req),
                google=dict(client_id=cid, has_secret=bool(sec), redirect_uri=_redirect_uri(req), origin=str(req.base_url).rstrip('/').replace('http://', 'https://')),
                passcode_on=bool(PASS and not accounts.active()))


@app.post('/api/people')
async def people_save(req: Request):
    need_owner(req)
    try:
        uid = accounts.save_person(await req.json(), current_user(req))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(ok=True, id=uid)


@app.post('/api/people/{uid}/remove')
def people_remove(req: Request, uid: str):
    need_owner(req)
    try:
        accounts.remove_person(uid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(ok=True)


@app.post('/api/google/config')
async def google_config(req: Request):
    """the OAuth client from Google Cloud; the secret is never sent back"""
    need_owner(req)
    b = await req.json()
    k = keys()
    cid, sec = re.sub(r'\s', '', b.get('client_id') or ''), re.sub(r'\s', '', b.get('client_secret') or '')
    if cid:
        if not re.match(r'^[0-9]+-[0-9a-z]+\.apps\.googleusercontent\.com$', cid):
            raise HTTPException(400, 'That Client ID is not quite right. Use the copy button next to it in Google Cloud (it is all lowercase letters and numbers, so a capital O should be a zero).')
        k['google_client_id'] = cid
    if sec:
        k['google_client_secret'] = sec
    save_keys(k)
    return dict(ok=True)


def _ip(req):
    return (req.headers.get('cf-connecting-ip') or req.headers.get('x-forwarded-for', '').split(',')[0].strip()
            or (req.client.host if req.client else '?'))


@app.post('/login')
async def login(req: Request):
    f = accounts.form(await req.body())
    if f.get('u') or accounts.active():
        user, err = accounts.check_login(f.get('u', ''), f.get('p', ''), _ip(req))
        if not user:
            return HTMLResponse(_login_html(f'<span style=color:#b00>{err}</span>'), 401)
        r = RedirectResponse('/', 303)
        r.set_cookie('ag', accounts.make_cookie(user), max_age=accounts.SESSION_DAYS * 86400, httponly=True, secure=True, samesite='lax')
        return r
    if PASS and hmac.compare_digest(f.get('p', ''), PASS):
        r = RedirectResponse('/', 303)
        r.set_cookie('ag', _tok(), max_age=60 * 60 * 24 * 60, httponly=True, secure=True, samesite='lax')
        return r
    return HTMLResponse(_login_html('<span style=color:#b00>Wrong passcode</span>'), 401)


@app.get('/logout')
def logout():
    r = RedirectResponse('/login', 303)
    r.delete_cookie('ag')
    return r


@app.get('/setup/{tok}', response_class=HTMLResponse)
def setup_page(tok: str):
    u = accounts.setup_user(tok)
    if not u:
        return HTMLResponse('<p style="font-family:sans-serif;padding:40px">This setup link has expired or was already used.</p>', 410)
    return SETUP.replace('__NAME__', accounts.NAMES[u]).replace('__ERR__', '')


@app.post('/setup/{tok}')
async def setup_save(req: Request, tok: str):
    u = accounts.setup_user(tok)
    if not u:
        return HTMLResponse('<p style="font-family:sans-serif;padding:40px">This setup link has expired or was already used.</p>', 410)
    f = accounts.form(await req.body())
    if f.get('p') != f.get('p2'):
        return HTMLResponse(SETUP.replace('__NAME__', accounts.NAMES[u]).replace('__ERR__', '<span style=color:#b00>The two passwords don\'t match.</span>'), 400)
    user, err = accounts.set_password(tok, f.get('p', ''))
    if not user:
        return HTMLResponse(SETUP.replace('__NAME__', accounts.NAMES[u]).replace('__ERR__', f'<span style=color:#b00>{err}</span>'), 400)
    r = RedirectResponse('/', 303)
    r.set_cookie('ag', accounts.make_cookie(user), max_age=accounts.SESSION_DAYS * 86400, httponly=True, secure=True, samesite='lax')
    return r


@app.get('/admin/setup_link')
def admin_setup_link(req: Request, user: str):
    need_key(req)
    return dict(url=f"{str(req.base_url).rstrip('/').replace('http://', 'https://')}/setup/{accounts.new_setup_link(user)}")


costs._ctx.update(need_owner=need_owner, authed=authed, people=lambda: {**accounts.people(), 'grokbot': 'Grokbot', 'team': 'Team passcode'})
app.include_router(costs.router)


@app.get('/api/me')
def me(req: Request):
    u = current_user(req)
    if not u:
        raise HTTPException(401, 'login required')
    return dict(user=u, name=accounts.NAMES.get(u, u.title()), role=accounts.role(u), accounts=accounts.status())


@app.get('/', response_class=HTMLResponse)
def home(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/index.html').read()


@app.get('/health')
def health():
    return {'ok': True}


# ---------------- keys + spend ----------------
def keys():
    try:
        return json.load(open(DATA + '/keys.json'))
    except FileNotFoundError:
        return {}


def save_keys(k):
    json.dump(k, open(DATA + '/keys.json.tmp', 'w')); os.replace(DATA + '/keys.json.tmp', DATA + '/keys.json')


def spend(service, usd, credits, note):
    """11-16: every paid call lands in the cost ledger with who and which ad (costs.py); spend.csv is kept read-only as history"""
    costs.record(service, usd, credits, note)


@app.get('/api/status')
def api_status(req: Request):
    need(req)
    k = keys()
    today = datetime.date.today().isoformat()
    kie_today = costs.today_usd('kie') if today else 0.0
    el_left = kie_left = None
    if k.get('elevenlabs'):
        try:
            x = _get('https://api.elevenlabs.io/v1/user/subscription', {'xi-api-key': k['elevenlabs']})
            el_left = x['character_limit'] - x['character_count']
        except Exception:
            pass
    if k.get('kie'):
        try:
            x = _get('https://api.kie.ai/api/v1/chat/credit', {'Authorization': 'Bearer ' + k['kie']})
            kie_left = x.get('data') if x.get('code') == 200 else None
        except Exception:
            pass
    return dict(keys={n: bool(k.get(n)) for n in ('elevenlabs', 'gemini', 'kie', 'anthropic', 'higgsfield', 'fal', 'shopify')}, el_credits_left=el_left,
                kie_credits_left=kie_left, kie_usd_left=None if kie_left is None else round(kie_left * 0.005, 2),
                kie_spent_today=round(kie_today, 2), voices={k: v[1] for k, v in VOICES.items()}, voice_ids={k: v[0] for k, v in VOICES.items()},
                music={**{k: v['label'] for k, v in json.load(open(APP + '/engine/music.json')).items()},
                       **{k: '♪ ' + v['label'] for k, v in sorted(_songs().items(), key=lambda kv: -kv[1].get('t', 0))}},
                kie_models={k: dict(label=v['label'], usd_per_s=rate(k)[0], learned=rate(k)[1]) for k, v in KIE_MODELS.items()},
                library=len(picker.candidates()))


@app.post('/api/keys')
async def set_keys_ui(req: Request):
    """team can paste the Kie key in the settings panel; values are never sent back"""
    need(req)
    body = await req.json()
    k = keys()
    for n in ('kie', 'gemini', 'elevenlabs', 'anthropic', 'higgsfield', 'fal', 'research_pass', 'cliplib_user', 'cliplib_pass', 'capcut_user', 'shopify'):
        v = (body.get(n) or '').strip()
        if v:
            k[n] = v
    save_keys(k)
    return {'ok': True}


def _get(url, headers):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20))


# ---------------- library ----------------
@app.get('/api/library')
def api_library(req: Request, q: str = '', cat: str = ''):
    need(req)
    words = [w for w in q.lower().split() if w]
    out = []
    if cat in ('', 'all'):                       # the full library, safe clips first, flagged ones after with their reasons
        for c in sorted(picker.full_library(), key=lambda c: (bool(c['flags']), c['id'])):
            hay = ' '.join(str(c.get(k) or '') for k in ('id', 'shot', 'room', 'surface', 'pet', 'person', 'title', 'desc', 'src')).lower() + ' ' + ' '.join(c['flags'])
            if all(w in hay for w in words):
                out.append(c)
        return out
    for c in picker.candidates().values():
        hay = ' '.join(str(c[k] or '') for k in ('id', 'shot', 'room', 'surface', 'pet', 'person', 'title', 'desc', 'src')).lower()
        if all(w in hay for w in words) and (not cat or c['cat'].startswith(cat)):
            out.append(c)
    return out[:120]


BTYPES = ['Talking Head', 'Product Close-up', 'Product In Use', 'Problem Shot', 'Before / After', 'Cleaning Action', 'Pet Shot',
          'Lifestyle / Home', 'Text / Graphic', 'Other']
SHOT2BT = {'talking-head': 'Talking Head', 'product-closeup': 'Product Close-up', 'reveal-unbox': 'Product Close-up', 'store': 'Lifestyle / Home',
           'spray': 'Product In Use', 'light-scan': 'Product In Use', 'problem-reaction': 'Problem Shot', 'pet': 'Pet Shot',
           'lifestyle': 'Lifestyle / Home', 'before-after': 'Before / After', 'cleaning': 'Cleaning Action'}


def btype(c):
    if c.get('btype'):
        return c['btype']
    if 'text on screen' in (c.get('flags') or []) and c.get('shot') not in SHOT2BT:
        return 'Text / Graphic'
    return SHOT2BT.get(c.get('shot'), 'Other')


def csource(c):
    if c.get('src') == 'upload' or str(c.get('id', '')).startswith('u') and c.get('shot') in ('upload',) or (c.get('title') or '').startswith('Upload:'):
        return 'uploads'
    return 'ai' if c.get('ai') else 'library'


@app.get('/api/library2')
def api_library2(req: Request, q: str = '', src: str = 'library', bt: str = '', cat: str = 'all', star: int = 0):
    """the clip browser: Clip library vs AI generated vs your uploads, filtered by b-roll type, with counts for the sidebar"""
    need(req)
    words = [w for w in q.lower().split() if w]
    allc = picker.full_library() if cat == 'all' else [dict(c, flags=[]) for c in picker.candidates().values() if c['cat'].startswith(cat)]
    srcn, btn, out = {}, {k: 0 for k in BTYPES}, []
    for c in allc:
        c['btype'] = btype(c); c['source'] = csource(c)
        hay = ' '.join(str(c.get(k) or '') for k in ('id', 'shot', 'room', 'surface', 'pet', 'person', 'title', 'desc', 'src', 'btype')).lower() + ' ' + ' '.join(c.get('flags') or [])
        if words and not all(w in hay for w in words):
            continue
        srcn[c['source']] = srcn.get(c['source'], 0) + 1
        if c['source'] != src:
            continue
        if c.get('star'):
            btn['★ Starred'] = btn.get('★ Starred', 0) + 1
        if star and not c.get('star'):
            continue
        btn[c['btype']] = btn.get(c['btype'], 0) + 1
        if bt and c['btype'] != bt:
            continue
        out.append(c)
    out.sort(key=lambda c: (not c.get('star'), bool(c.get('flags')), c['id']))
    return dict(clips=out, sources=srcn, types=btn, sync=CLSYNC)


CLIPLIB = 'https://clip-library-production-8903.up.railway.app'


def cliplib_get(path, raw=False):
    """read from Benson's Clip Library app with the login saved in Settings (session cookie kept in memory)"""
    import http.cookiejar
    k = keys()
    if not (k.get('cliplib_user') and k.get('cliplib_pass')):
        raise HTTPException(400, 'Add the Clip Library username and password in Settings')
    jar = CLIPLIB_JAR.setdefault('jar', http.cookiejar.CookieJar())
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    for attempt in (0, 1):
        try:
            r = op.open(CLIPLIB + path, timeout=120)
            return r.read() if raw else json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 401 or attempt:
                raise HTTPException(502, f'Clip Library {path}: {e.code}')
            op.open(urllib.request.Request(CLIPLIB + '/api/login', data=json.dumps({'user': k['cliplib_user'], 'password': k['cliplib_pass']}).encode(),
                                           headers={'Content-Type': 'application/json'}), timeout=30)


CLIPLIB_JAR = {}
CL_MAP = {'talking-head': ('talking-head', 'Talking Head'), 'product-close-up': ('product-closeup', 'Product Close-up'),
          'product-closeup': ('product-closeup', 'Product Close-up'), 'product-in-use': ('spray', 'Product In Use'),
          'problem-shot': ('problem-reaction', 'Problem Shot'), 'before-after': ('before-after', 'Before / After'),
          'cleaning-action': ('cleaning', 'Cleaning Action'), 'pet-shot': ('pet', 'Pet Shot'), 'lifestyle-home': ('lifestyle', 'Lifestyle / Home'),
          'lifestyle': ('lifestyle', 'Lifestyle / Home'), 'text-graphic': ('text', 'Text / Graphic'), 'other': ('other', 'Other')}
CLSYNC = {'running': False, 'done': 0, 'total': 0, 'new': 0, 'errors': 0, 'last': None, 'error': None}


def cliplib_sync():
    """mirror Benson's Clip Library app: every clip (text-free version when it exists), its category, star and metadata"""
    if CLSYNC['running']:
        return
    CLSYNC.update(running=True, done=0, new=0, errors=0, error=None)
    try:
        clips = json.loads(cliplib_get('/api/clips', raw=True))
        CLSYNC['total'] = len(clips)
        d = LIB + '/cliplib'; os.makedirs(d, exist_ok=True)
        out = {}
        for c in clips:
            key = f"k{int(c['id']):05d}"
            rel = c.get('clean_path') if c.get('clean_status') == 'done' and c.get('clean_path') else c.get('path')
            dst = f'{d}/{key}.mp4'
            try:
                if not os.path.exists(dst) or os.path.getsize(dst) < 1000:
                    b = cliplib_get('/media/' + urllib.parse.quote(rel), raw=True)
                    open(dst + '.part', 'wb').write(b); os.replace(dst + '.part', dst); CLSYNC['new'] += 1
            except Exception as e:
                CLSYNC['errors'] += 1; print('cliplib download failed', key, e, flush=True); CLSYNC['done'] += 1; continue
            shot, bt = CL_MAP.get(c.get('category') or 'other', ('other', (c.get('category') or 'Other').replace('-', ' ').title()))
            out[key] = dict(kind='video', pool='cliplib', source_type='cliplib', usage='ok', id=key, path=dst, dur=float(c.get('duration') or 0),
                            title=(c.get('title') or '')[:80], desc=(c.get('description') or '')[:300], spoken=c.get('spoken') or '',
                            on_screen_text=c.get('on_screen_text') or '', clean=bool(rel == c.get('clean_path') and c.get('clean_status') == 'done'),
                            category=c.get('category'), shot=shot, btype=bt, favorite=bool(c.get('favorite')), is_hook=bool(c.get('is_hook')),
                            products=c.get('products') or [], tags=c.get('tags') or [], creator=c.get('creator'), cliplib_id=c['id'],
                            source=f"cl{c.get('source_id')}")
            CLSYNC['done'] += 1
        json.dump(out, open(DATA + '/cliplib.json.tmp', 'w')); os.replace(DATA + '/cliplib.json.tmp', DATA + '/cliplib.json')
        CLSYNC['last'] = time.time()
        if not CUTSCAN.get('running'):                 # new clips get their hidden cuts mapped right away
            threading.Thread(target=_cutscan_run, daemon=True).start()
    except Exception as e:
        CLSYNC['error'] = str(e)[:300]
    finally:
        CLSYNC['running'] = False


def _cliplib_loop():                     # keep stars and new clips in step: every 30 minutes
    time.sleep(20)
    while True:
        if keys().get('cliplib_user'):
            cliplib_sync()
        time.sleep(1800)


threading.Thread(target=_cliplib_loop, daemon=True).start()


@app.post('/api/cliplib/sync')
def api_cliplib_sync(req: Request):
    need(req)
    threading.Thread(target=cliplib_sync, daemon=True).start()
    return CLSYNC


@app.get('/api/cliplib/sync')
def api_cliplib_status(req: Request):
    need(req)
    return CLSYNC


@app.get('/admin/cliplib')
def admin_cliplib(req: Request, path: str = '/api/clips'):
    need_key(req)
    b = cliplib_get(path, raw=True)
    return PlainTextResponse(b[:200000].decode('utf-8', 'replace'))


@app.get('/api/meta')
def api_meta(req: Request, ids: str = ''):
    need(req)
    c = picker.candidates(only_present=False)
    return {i: c.get(i[:6]) for i in ids.split(',') if i}


VOICE_SAMPLE = {'narrator': "Most people can't smell it in their own home anymore. But the second a guest walks in, they can.",
                'erin': "Okay so I genuinely thought my couch was clean. Then my sister came over and asked if I'd washed the dog."}
NARR_SAMPLE = VOICE_SAMPLE['narrator']
FIRST_SAMPLE = VOICE_SAMPLE['erin']
for _k in ('sarah', 'matilda', 'brian', 'bill'):
    VOICE_SAMPLE[_k] = NARR_SAMPLE
for _k in ('jessica', 'chris'):
    VOICE_SAMPLE[_k] = FIRST_SAMPLE
VOICE_SET = {'X03mvPuTfprif8QBAVeJ': dict(stability=0.45, similarity_boost=0.8, style=0.2, use_speaker_boost=True),
             'BhoHMI4tnDVLZK6G6dDY': dict(stability=0.5, similarity_boost=0.85, style=0.15, use_speaker_boost=True)}


@app.get('/api/voices')
def api_voices(req: Request):
    need(req)
    return [dict(key=k, id=v[0], label=v[1], sample=VOICE_SAMPLE.get(k, FIRST_SAMPLE), clone=k not in BUILTIN_VOICES,
                 cached=os.path.exists(f'{DATA}/voice_previews/{k}.mp3')) for k, v in VOICES.items()]


def _el_req(method, path, data=None, ctype=None):
    k = keys().get('elevenlabs')
    if not k:
        raise HTTPException(400, 'ElevenLabs key missing (Settings)')
    h = {'xi-api-key': k}
    if ctype:
        h['Content-Type'] = ctype
    r = urllib.request.Request('https://api.elevenlabs.io' + path, data=data, headers=h, method=method)
    try:
        return json.loads(urllib.request.urlopen(r, timeout=180).read() or b'{}')
    except urllib.error.HTTPError as e:
        txt = e.read().decode('utf-8', 'replace')[:400]
        if e.code in (401, 403) and ('permission' in txt or 'voices_write' in txt or 'missing_permissions' in txt):
            raise HTTPException(400, 'Your ElevenLabs API key is not allowed to create voices. In ElevenLabs make a new key with '
                                     '"Voices: write" access turned on, then paste it in Settings.')
        if 'can_not_use_instant_voice_cloning' in txt or 'subscription' in txt.lower():
            raise HTTPException(400, 'Your ElevenLabs plan does not include instant voice cloning.')
        raise HTTPException(502, f'ElevenLabs {e.code}: {txt}')


@app.get('/api/voices/el_list')
def voice_el_list(req: Request):
    """voices this ElevenLabs account can use (premade + saved), for picking library voices"""
    need(req)
    r = _el_req('GET', '/v2/voices?page_size=100')
    return [dict(id=v['voice_id'], name=v['name'], cat=v.get('category'), labels=v.get('labels') or {}) for v in r.get('voices', [])]


@app.post('/api/voices/clone')
async def voice_clone(req: Request, name: str = '', fname: str = 'sample', denoise: int = 0, consent: int = 0):
    """instant voice clone: raw upload (audio or video) -> mono mp3 (max 4 min) -> ElevenLabs /v1/voices/add"""
    need(req)
    name = re.sub(r'\s+', ' ', name).strip()[:40]
    if not name:
        raise HTTPException(400, 'give the voice a name')
    if not consent:
        raise HTTPException(400, "confirm you have this person's permission to clone their voice")
    raw = await req.body()
    if len(raw) < 20000:
        raise HTTPException(400, 'that file is empty or too small')
    if len(raw) > 300e6:
        raise HTTPException(400, 'that file is over 300 MB; trim it to a few minutes first')
    d = f'{DATA}/tmp/clone_{uuid.uuid4().hex[:8]}'; os.makedirs(d)
    try:
        src = d + '/in' + (os.path.splitext(fname)[1][:6] or '.bin')
        open(src, 'wb').write(raw)
        out = d + '/sample.mp3'
        r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vn', '-ac', '1', '-ar', '44100', '-t', '240', '-b:a', '128k', out],
                           capture_output=True, text=True)
        if r.returncode or not os.path.exists(out):
            raise HTTPException(400, 'could not read audio from that file')
        secs = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out],
                                    capture_output=True, text=True).stdout or 0)
        if secs < 10:
            raise HTTPException(400, f'the sample is only {secs:.0f}s; ElevenLabs needs at least 10s (1 to 3 minutes is best)')
        b = '----x' + uuid.uuid4().hex
        parts = [('name', name), ('description', 'Instant clone made in Celani Studio'), ('remove_background_noise', 'true' if denoise else 'false')]
        body = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in parts)
        body += f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="sample.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n'.encode()
        body += open(out, 'rb').read() + f'\r\n--{b}--\r\n'.encode()
        res = _el_req('POST', '/v1/voices/add', body, 'multipart/form-data; boundary=' + b)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    vid = res.get('voice_id')
    if not vid:
        raise HTTPException(502, f'ElevenLabs did not return a voice: {str(res)[:300]}')
    cl = _load_clones()
    key = 'c_' + (re.sub(r'[^a-z0-9]+', '', name.lower())[:16] or 'voice') + '_' + uuid.uuid4().hex[:4]
    cl[key] = dict(id=vid, name=name, secs=round(secs), t=time.time())
    json.dump(cl, open(CLONES + '.tmp', 'w'), indent=1); os.replace(CLONES + '.tmp', CLONES)
    _load_clones()
    return dict(key=key, label=VOICES[key][1], secs=round(secs))


@app.post('/api/voices/{key}/delete')
def voice_delete(req: Request, key: str):
    need(req)
    cl = _load_clones()
    if key not in cl:
        raise HTTPException(400, 'only voices cloned here can be deleted')
    try:
        _el_req('DELETE', '/v1/voices/' + cl[key]['id'])
    except HTTPException as e:
        if '404' not in str(e.detail):
            raise
    cl.pop(key)
    json.dump(cl, open(CLONES + '.tmp', 'w'), indent=1); os.replace(CLONES + '.tmp', CLONES)
    _load_clones()
    try:
        os.remove(f'{DATA}/voice_previews/{key}.mp3')
    except OSError:
        pass
    return dict(ok=True)


@app.get('/api/voice_preview/{key}')
def voice_preview(req: Request, key: str):
    """one short sample per voice, made once in ElevenLabs (~100 credits) with the same settings the ads use, then cached"""
    need(req)
    if key not in VOICES:
        raise HTTPException(404)
    os.makedirs(DATA + '/voice_previews', exist_ok=True)
    p = f'{DATA}/voice_previews/{key}.mp3'
    if not os.path.exists(p):
        k = keys().get('elevenlabs')
        if not k:
            raise HTTPException(400, 'ElevenLabs key missing')
        vid = VOICES[key][0]
        body = dict(text=VOICE_SAMPLE.get(key, FIRST_SAMPLE), model_id='eleven_v4', voice_settings=VOICE_SET.get(vid, dict(stability=0.5, similarity_boost=0.8, style=0.15, use_speaker_boost=True)))
        r = urllib.request.Request(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_128', data=json.dumps(body).encode(),
                                   headers={'xi-api-key': k, 'Content-Type': 'application/json'})
        try:
            open(p + '.tmp', 'wb').write(urllib.request.urlopen(r, timeout=60).read()); os.replace(p + '.tmp', p)
        except urllib.error.HTTPError as e:
            txt = e.read().decode('utf-8', 'replace')
            if 'voice_access_denied' in txt or 'requires verification' in txt:
                raise HTTPException(400, 'ElevenLabs blocked this clone until it is verified (it thinks the sample may be someone else, '
                                         'e.g. a TV or AI voice). Open ElevenLabs > My Voices, find it and finish the verification, or '
                                         'delete it and clone from a clean recording of the real person.')
            raise HTTPException(502, f'ElevenLabs {e.code}: ' + txt[:300])
        spend('elevenlabs', 0, len(VOICE_SAMPLE.get(key, FIRST_SAMPLE)), f'voice preview {key}')
    return FileResponse(p, media_type='audio/mpeg')


@app.get('/thumb/{cid}')
def thumb(req: Request, cid: str):
    need(req)
    c = picker.candidates().get(cid[:6])
    if not c:
        lib0 = picker.load_lib()
        k0 = next((k for k in lib0 if k.startswith(cid[:6])), None)
        c = {'thumb': lib0[k0].get('thumb')} if k0 else None
    for p in ([DATA + '/thumbs_gen/' + cid[:6] + '.jpg'] +
              ([LIB + '/Studio/index/thumbs/' + c['thumb'], LIB + '/Studio/index/lib_thumbs/' + c['thumb']] if c and c.get('thumb') else [])):
        if os.path.exists(p):
            return FileResponse(p, headers={'Cache-Control': 'max-age=86400'})
    # make one on the fly
    lib = picker.load_lib()
    k = next((k for k in lib if k.startswith(cid[:6])), None)
    if not k:
        raise HTTPException(404)
    src = lib[k]['path'] if lib[k]['path'].startswith('/') else LIB + '/' + lib[k]['path']
    out = DATA + '/thumbs_gen/' + cid[:6] + '.jpg'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '0.8', '-i', src, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=240:-2', out])
    if not os.path.exists(out):
        raise HTTPException(404)
    return FileResponse(out)


@app.get('/clip/{cid}')
def clip_file(req: Request, cid: str):
    need(req)
    lib = picker.load_lib()
    k = next((k for k in lib if k.startswith(cid[:6])), None)
    if not k:
        raise HTTPException(404)
    p = lib[k]['path'] if lib[k]['path'].startswith('/') else LIB + '/' + lib[k]['path']
    return FileResponse(p, media_type='video/mp4')


# ---------------- plan (script -> storyboard) ----------------
def split_script(s):
    s = re.sub(r'\s+', ' ', s.replace('\n', ' ')).strip()
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z"“0-9])', s)
    return [p.strip() for p in parts if p.strip()]


@app.post('/api/plan')
async def api_plan(req: Request):
    need(req)
    b = await req.json()
    hook = b.get('hook', '').strip()
    body = [ln.strip() for ln in (b.get('lines') or split_script(b.get('script', ''))) if ln.strip()]
    if not hook or not body:
        raise HTTPException(400, 'Need a hook and at least one body line')
    alts = [a for a in (b.get('alts') or []) if (a.get('hook') or '').strip()]   # 11-09 Benson: bridges are optional
    extra = [x for a in alts for x in (a['hook'].strip(), (a.get('bridge') or '').strip()) if x]
    sizes = [1 + bool((a.get('bridge') or '').strip()) for a in alts]
    try:                                                  # 11-13 edit learning: the script he storyboards is his final version
        _el = [hook, '\n'.join(body)] + body + [a['hook'] for a in alts] + [a.get('bridge') or '' for a in alts]
        __import__('threading').Thread(target=__import__('editlearn').user_saved, args=('voiceover', _el), daemon=True).start()
    except Exception as e:
        print('[editlearn] plan hook failed', e, flush=True)
    picks = picker.pick([hook] + body + extra, angle=b.get('angle', ''), fmt=b.get('format') or 'cna', alt_from=1 + len(body), alt_sizes=sizes)
    sb = dict(hook=dict(text=hook, box=b.get('box', ''), **picks[0]),
              lines=[dict(text=t, **p) for t, p in zip(body, picks[1:1 + len(body)])])
    if alts:                                   # 11-08 Benson: every ad has Hook A/B/C, each with its own bridge, one shared body
        rest, at, out = picks[1 + len(body):], 0, []
        for a, sz in zip(alts, sizes):
            out.append(dict(hook=dict(text=a['hook'].strip(), box=a.get('box', ''), **rest[at]),
                            bridge=dict(text=a['bridge'].strip(), **rest[at + 1]) if sz == 2 else None))
            at += sz
        sb['alts'] = out
    return sb


def clip_meta(ids):
    c = picker.candidates(only_present=False)
    return {i: c.get(i[:6]) for i in ids}


@app.post('/api/quote')
async def api_quote(req: Request):
    """ElevenLabs credits this render will spend (cached sentences are free)."""
    need(req)
    b = await req.json()
    if b.get('talk'):                          # UGC / Podcast A-roll: the voice is already in the video, nothing to voice
        return dict(new_chars=0, max_credits=0, cached=len(b['lines']) + 1, lines=len(b['lines']) + 1)
    if b.get('voice', 'narrator') not in VOICES:
        raise HTTPException(400, f"unknown voice '{b.get('voice')}': pick one from the Voice list")
    voice = VOICES[b.get('voice', 'narrator')][0]
    sents = [b['hook']['text']] + [ln['text'] for ln in b['lines']] + [r['text'] for a in (b.get('alts') or []) for r in (a['hook'], a.get('bridge')) if r]
    if b.get('gifts', True):
        sents.append('Every order comes with three free gifts, and a thirty day money back guarantee.')
    model = os.environ.get('TTS_MODEL', 'eleven_v4')
    new_chars = retake = cached = 0
    for s in sents:
        base = s.replace('Celani', 'Selani')
        key = hashlib.md5(f'{voice}|{model}|{base}'.encode()).hexdigest()[:16]
        if os.path.exists(f'{DATA}/vo_cache/s_{key}.json'):
            cached += 1
            continue
        new_chars += len(base)
        if 'Selani' in base:
            retake += 2 * len(base)       # worst case: two pronunciation retakes
    return dict(new_chars=new_chars, max_credits=new_chars + retake, cached=cached, lines=len(sents))


# ---------------- render jobs ----------------
Q = queue.Queue()
RUNNING = {}


def worker():
    while True:
        jid = Q.get()
        jd = f'{JOBS}/{jid}'
        log = open(jd + '/log.txt', 'a')
        env = dict(os.environ, ADGEN_LIB=LIB, ADGEN_DATA=DATA, PYTHONUNBUFFERED='1')
        p = subprocess.Popen([os.sys.executable, APP + '/engine/run_job.py', jd], cwd=APP + '/engine', stdout=log,
                             stderr=subprocess.STDOUT, env=env)
        RUNNING[jid] = p
        p.wait()
        RUNNING.pop(jid, None)
        st = jstatus(jid)
        if st.get('state') == 'done' and st.get('tts_spent'):
            spend('elevenlabs', 0, st['tts_spent'], f'render {jid}')
        if st.get('state') not in ('done', 'failed'):
            st_set(jid, state='failed', error='render stopped unexpectedly, see log')


threading.Thread(target=worker, daemon=True).start()


def jstatus(jid):
    p = f'{JOBS}/{jid}/status.json'
    return json.load(open(p)) if os.path.exists(p) else {}


def st_set(jid, **kw):
    s = jstatus(jid); s.update(kw, updated=time.time())
    json.dump(s, open(f'{JOBS}/{jid}/status.json', 'w'))


def slug(t):
    return re.sub(r'[^A-Z0-9]+', '-', t.upper())[:40].strip('-') or 'AD'


@app.post('/api/render')
async def api_render(req: Request):
    need(req)
    b = await req.json()
    if b.get('approved_credits') is None:
        raise HTTPException(400, 'approve the voiceover cost first')
    jid = time.strftime('%m%d-%H%M%S-') + uuid.uuid4().hex[:4]
    jd = f'{JOBS}/{jid}'; os.makedirs(jd)
    alts = b.get('alts') or []
    allc = [c[0] for c in b['hook']['clips']] + [c[0] for ln in b['lines'] for c in ln['clips']] + \
        [c[0] for a in alts for r in (a['hook'], a.get('bridge')) if r for c in r['clips']]
    meta = clip_meta(allc + [c[0] for ln in b['lines'] for c in ln.get('spares', [])])
    if b.get('voice', 'narrator') not in VOICES:
        raise HTTPException(400, f"unknown voice '{b.get('voice')}': pick one from the Voice list")
    job = dict(name='CELANI-' + slug(b.get('title') or b['hook']['text']), voice=VOICES[b.get('voice', 'narrator')][0],
               hook=b['hook'], lines=b['lines'], gifts=b.get('gifts', True), cta=b.get('cta', True), static_caption=bool(b.get('static_caption')), music=b.get('music', 'hinoki'),
               tts_budget=int(b['approved_credits']) + 1, ai_ids=[i for i, m in meta.items() if m and m.get('ai')],
               title=b.get('title') or b['hook']['text'], created=time.time(), by=b.get('by', ''), format=b.get('format') or 'cna')
    if alts and not b.get('talk'):
        job['alts'] = alts
    if b.get('talk'):                          # UGC / Podcast tab: A-roll voice, b-roll over chosen lines
        import talk
        td = talk.load(b['talk'])
        A = td.get('aroll') or {}
        if not A:
            raise HTTPException(400, 'stitch the takes in the UGC tab first')
        miss = [ln.get('lid') for ln in [b['hook']] + b['lines'] if ln.get('lid') not in A['lines']]
        if miss:
            raise HTTPException(400, 'the script changed after stitching; re-stitch in the UGC tab, then reopen the storyboard')
        job.update(format='talk', gifts=False, cta=False, capcut_tighten=False, tts_budget=0,
                   talk=dict(id=td['id'], aroll=A['id'], lines=A['lines']),
                   name=('UGC-' if td['mode'] == 'ugc' else 'PODCAST-') + slug(b.get('title') or td.get('title') or b['hook']['text']))
    json.dump(job, open(jd + '/job.json', 'w'), indent=1)
    st_set(jid, state='queued', position=Q.qsize() + 1)
    Q.put(jid)
    return {'id': jid}


@app.post('/inbox/{tok}')
async def inbox(tok: str, req: Request):
    """11-09: one-shot drop box for data pulled in Benson's browser (e.g. Flow prompts). Guarded by a single-use
    token that only an admin can mint; the token file is deleted on first use."""
    tf = f'{DATA}/inbox_token'
    if not os.path.exists(tf) or not tok or open(tf).read().strip() != tok:
        raise HTTPException(404)
    os.remove(tf)
    os.makedirs(f'{DATA}/inbox', exist_ok=True)
    body = await req.body()
    out = f'{DATA}/inbox/{time.strftime("%Y%m%d-%H%M%S")}.json'
    open(out, 'wb').write(body[:50_000_000])
    return {'ok': True, 'bytes': len(body)}


@app.post('/admin/inbox_token')
def admin_inbox_token(req: Request):
    need_key(req)
    t = uuid.uuid4().hex
    open(f'{DATA}/inbox_token', 'w').write(t)
    return {'token': t}


@app.post('/api/vo/line')
async def api_vo_line(req: Request):
    """11-09 Benson: download the voiceover for one storyboard line (same voice + cache as the render)"""
    need(req)
    b = await req.json()
    text = (b.get('text') or '').strip()
    if not text:
        raise HTTPException(400, 'this line has no words')
    if b.get('voice', 'narrator') not in VOICES:
        raise HTTPException(400, f"unknown voice '{b.get('voice')}': pick one from the Voice list")
    voice = VOICES[b.get('voice', 'narrator')][0]
    import asyncio
    out = f'{DATA}/tmp/vo_{uuid.uuid4().hex[:8]}.mp3'
    os.makedirs(f'{DATA}/tmp', exist_ok=True)
    env = dict(os.environ, ADGEN_LIB=LIB, ADGEN_DATA=DATA, TTS_BUDGET=str(3 * len(text) + 50))
    r = await asyncio.to_thread(subprocess.run, [os.sys.executable, APP + '/engine/vo_line.py', voice, text, out],
                                cwd=APP + '/engine', capture_output=True, text=True, env=env, timeout=300)
    if r.returncode or not os.path.exists(out):
        raise HTTPException(500, 'voiceover failed: ' + ((r.stderr or r.stdout or '').strip().splitlines() or ['?'])[-1][:300])
    try:
        spent = json.loads(r.stdout.strip().splitlines()[-1]).get('spent', 0)
        if spent:
            spend('elevenlabs', 0, spent, 'line voiceover: ' + text[:60])
    except Exception:
        pass
    name = re.sub(r'[^A-Za-z0-9 _-]+', '', b.get('name') or 'line').strip() or 'line'
    return FileResponse(out, media_type='audio/mpeg', filename=f'{name}.mp3')


@app.get('/api/jobs')
def api_jobs(req: Request):
    need(req)
    out = []
    for jid in sorted(os.listdir(JOBS), reverse=True)[:60]:
        if os.path.exists(f'{JOBS}/{jid}/job.json'):
            j = json.load(open(f'{JOBS}/{jid}/job.json'))
            out.append(dict(id=jid, title=j.get('title'), name=j.get('name'), **jstatus(jid)))
    return out


@app.get('/api/jobs/{jid}')
def api_job(req: Request, jid: str):
    need(req)
    jd = f'{JOBS}/{os.path.basename(jid)}'
    if not os.path.exists(jd + '/job.json'):
        raise HTTPException(404)
    log = open(jd + '/log.txt').read()[-4000:] if os.path.exists(jd + '/log.txt') else ''
    return dict(id=jid, job=json.load(open(jd + '/job.json')), log=log, **jstatus(jid))


@app.get('/api/jobs/{jid}/video')
def api_video(req: Request, jid: str, dl: int = 0):
    need(req)
    st = jstatus(os.path.basename(jid))
    p = f'{JOBS}/{os.path.basename(jid)}/{st.get("video", "")}'
    if not st.get('video') or not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, media_type='video/mp4', filename=st['video'] if dl else None)


@app.get('/api/jobs/{jid}/piece/{L}')
def api_piece(req: Request, jid: str, L: str, dl: int = 0):
    """Hook B / Hook C finished piece (hook + its bridge, voice + captions, no music)"""
    need(req)
    st = jstatus(os.path.basename(jid))
    f = (st.get('pieces') or {}).get(L.upper()[:1])
    p = f'{JOBS}/{os.path.basename(jid)}/{f}' if f else ''
    if not p or not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, media_type='video/mp4', filename=os.path.basename(p) if dl else None)


# ---------------- Kie generation (cost shown first, approve to run) ----------------
def rate(mk):
    try:
        r = json.load(open(DATA + '/kie_rates.json')).get(mk)
        if r:
            return r, True
    except FileNotFoundError:
        pass
    return KIE_MODELS[mk]['est'], False


GENS = {}


@app.post('/api/gen/quote')
async def gen_quote(req: Request):
    need(req)
    b = await req.json()
    mk, secs = b.get('model', 'seedance2fast'), int(b.get('seconds', 5))
    import ugc
    bad = [] if ugc.has_product(b.get('cast')) else GUN_WORDS.findall(b.get('prompt', ''))
    r, learned = rate(mk)
    return dict(usd=round(r * secs, 2), usd_per_s=r, learned=learned, blocked=sorted(set(w.lower() for w in bad)),
                note=None if learned else 'Estimate: the first real run of this model records its true price.')


@app.post('/api/gen')
async def gen_start(req: Request):
    need(req)
    b = await req.json()
    k = keys().get('kie')
    if not k:
        raise HTTPException(400, 'Add the Kie API key in Settings first')
    import ugc
    prod = ugc.has_product(b.get('cast'))
    if not prod and GUN_WORDS.search(b.get('prompt', '')):
        raise HTTPException(400, 'AI shots must not show the product (AI draws the wrong gun). Remove product/spray words.')
    if not b.get('approved_usd'):
        raise HTTPException(400, 'approve the cost first')
    mk, secs = b.get('model', 'seedance2fast'), int(b.get('seconds', 5))
    m = KIE_MODELS[mk]
    import scriptgen as _sg
    b['prompt'] = _sg.debrand(b.get('prompt', ''))
    _leads = {'cine': 'Cinematic photorealistic movie scene. ', 'ugc': 'Photorealistic candid iPhone UGC footage. '}
    _an = (b.get('anim') or '').strip()
    if _an in _leads:                          # refined in one style, generated in another: the opening line follows the dropdown
        for _k, _v in _leads.items():
            if _k != _an and b['prompt'].startswith(_v.strip()):
                b['prompt'] = _leads[_an] + b['prompt'][len(_v.strip()):].lstrip()
    anim = (b.get('anim') or '').strip()
    refs = []
    if anim in ('ugc', 'cine'):                # realistic people (phone UGC or movie scene): cast pictures keep people and rooms consistent
        import ugc
        refs, leg = ugc.legend(b.get('cast') or [], int(b.get('shots') or 1) > 1)
        st, neg = (ugc.CINE_STYLE, ugc.CINE_NEG) if anim == 'cine' else (ugc.UGC_STYLE, ugc.UGC_NEG)
        prompt = (b['prompt'].strip() + (' ' + leg if leg else '') + ' Style: ' + st + '. Avoid: ' + neg + ', split screen, collage, stacked panels, brand names, logos or labels on any product. '
                  + ('Each shot fills the whole frame, shots follow each other in time with hard cuts. ' if int(b.get('shots') or 1) > 1 else '') + 'Vertical 9:16.')
    elif anim:                                 # animated b-roll: no phone-footage suffix, the style is in the prompt
        import scriptgen
        st = scriptgen.ANIM_STYLES.get(anim, '')
        pre = '' if not st or b['prompt'].strip().startswith(st.split(':')[0]) else st + '. '   # own words: add the style
        if prod:                               # his product picture goes in (composed into the first frame below)
            refs, leg = ugc.legend([i for i in (b.get('cast') or []) if (ugc.get(i) or {}).get('kind') == 'product'],
                                   int(b.get('shots') or 1) > 1)
            leg = leg.split(' Use the person and pet')[0]
        prompt = pre + b['prompt'].strip() + (' ' + leg if prod and leg else '') + (' Vertical 9:16, hard cuts between the shots as written' if int(b.get('shots') or 1) > 1
                                              else ' Vertical 9:16, one continuous shot') + ', no text, no captions, no logos, no brand labels, no watermark.'
    else:
        prompt = b['prompt'].strip() + ' Vertical 9:16 smartphone footage, realistic, natural light, no text, no logos.'
    if mk == 'kling3':
        inp = dict(prompt=prompt, sound=False, duration=str(secs), aspect_ratio='9:16', mode='std', multi_shots=False)
    else:
        inp = dict(prompt=prompt, resolution=m['res'], aspect_ratio='9:16', duration=secs, generate_audio=False)
    ff = re.sub(r'[^0-9a-zA-Z]', '', b.get('first_frame_from') or '')[:10]
    if ff and mk != 'kling3':                  # seamless chain: start on the previous clip's very last frame
        src = None
        try:
            src = libclip_path(ff)
        except Exception:
            pass
        if not src or not os.path.exists(src):
            raise HTTPException(400, f'could not find clip {ff} for the seamless start frame')
        os.makedirs(HOOKGEN, exist_ok=True)
        tok = uuid.uuid4().hex + uuid.uuid4().hex[:8]
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-sseof', '-0.08', '-i', src, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-q:v', '2', f'{HOOKGEN}/{tok}.jpg'], check=True)
        inp['first_frame_url'] = f"{str(req.base_url).rstrip('/').replace('http://', 'https://')}/pub/h/{tok}.jpg"
    compose = None
    if refs and not ff and mk != 'kling3':     # realistic UGC: compose the opening frame from the cast pictures (GPT Image 2, ~$0.03),
        root = str(req.base_url).rstrip('/').replace('http://', 'https://')       # then animate it; refs alone made Seedance cut
        compose = dict(urls=[f"{root}/pub/cast/{c['file']}" for c in refs], root=root,  # away to the reference photo's backdrop
                       prompt=(('The opening frame of this scene, as one vertical film still from a grounded prestige drama (cinema camera, '
                                '35-50mm lens, shallow depth of field, motivated window light, subtle film grain): ' if anim == 'cine' else
                                'The opening frame of this shot, as one candid vertical photo framed like a film shot (eye-level, subject first, rule of thirds, shallow depth of field, never from the floor or over furniture): ' if anim == 'ugc' else
                                f"The opening frame of this shot, as one vertical still in this look ({__import__('scriptgen').ANIM_STYLES.get(anim, anim)}). "
                                'The product keeps its exact real shape, colors, parts and label, rendered in this look: ') + _first_shot(b['prompt']) + ' ' + leg
                               + (' Use the room picture only for how the room looks (walls, furniture, decor, light); frame it from the '
                                  'camera angle this shot describes, never the same viewpoint as the room picture. '
                                  'Real people, real skin texture, lived-in home, nobody looks at the camera, no text. '
                                  if anim in ('ugc', 'cine') else ' No text. ')
                               + ('Any other product (air freshener, candle, can) is plain and unbranded, no logo or label. ')
                               + 'ONE single full-bleed image filling the whole frame: never a collage, grid, split screen, '
                               'stacked panels, diptych or borders.'))
    gid = uuid.uuid4().hex[:10]
    GENS[gid] = dict(state='submitting', model=mk, prompt=b['prompt'], seconds=secs)
    GENS[gid]['root'] = str(req.base_url).rstrip('/').replace('http://', 'https://')
    GENS[gid]['anim'] = anim
    GENS[gid]['first_frame_from'] = ff or None
    if compose:
        GENS[gid]['cast'] = [c['id'] for c in refs]
        threading.Thread(target=_ugc_compose_then_run, args=(gid, k, m['model'], inp, mk, secs, b['prompt'], compose), daemon=True).start()
    else:
        threading.Thread(target=_gen_run, args=(gid, k, m['model'], inp, mk, secs, b['prompt']), daemon=True).start()
    return {'id': gid}


def _first_shot(p):
    """the opening frame only shows shot 1: a multi-shot prompt made GPT Image draw a 2-panel collage (split-screen clips)"""
    p = p.strip()
    m = re.search(r'\bShot\s*2\b', p, re.I)
    if m:
        p = p[:m.start()]
    p = re.sub(r'\bShot\s*1\s*(\([^)]*\))?\s*:?', '', p, flags=re.I)
    p = re.sub(r'\b(cut to|then)\s*$', '', p.strip(), flags=re.I)
    return re.sub(r'\s+', ' ', p).strip()


def _ugc_compose_then_run(gid, key, model, inp, mk, secs, prompt, compose):
    import song
    g = GENS[gid]
    try:
        g['state'] = 'composing the first frame'
        url, usd = song._task(song.IMG_MODEL_I2I, dict(prompt=compose['prompt'][:3900], input_urls=compose['urls'], aspect_ratio='9:16',
                                                       resolution='1K'), f'ugc first frame {gid}', 900)
        os.makedirs(HOOKGEN, exist_ok=True)
        tok = uuid.uuid4().hex + uuid.uuid4().hex[:8]
        tmp = f'{HOOKGEN}/{tok}.src'
        urllib.request.urlretrieve(url, tmp)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-q:v', '2', f'{HOOKGEN}/{tok}.jpg'], check=True)
        os.remove(tmp)
        inp['first_frame_url'] = f"{compose['root']}/pub/h/{tok}.jpg"
        g['frame_usd'] = round(usd, 3)
    except Exception as e:
        g.update(state='failed', error='first frame: ' + str(e)[:300])
        return
    _gen_run(gid, key, model, inp, mk, secs, prompt)


def _kie(path, key, body=None):
    req = urllib.request.Request('https://api.kie.ai' + path, data=json.dumps(body).encode() if body else None,
                                 headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=60))


def _is_hevc(path):
    return subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name', '-of', 'csv=p=0', path],
                          capture_output=True, text=True).stdout.strip() in ('hevc', 'h265')


def _to_h264(path):
    """re-encode in place to H.264 + yuv420p + faststart, the format every phone, editor and Meta takes"""
    if not _is_hevc(path):
        return
    tmp = path + '.264.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', path, '-map', '0', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17',
                    '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', tmp], check=True)
    os.replace(tmp, path)


def _h264_backfill():
    """one pass at boot: clips upscaled before 11-19 are H.265; convert them so Save and Download work everywhere"""
    import glob as _g
    n = 0
    for p in _g.glob(DATA + '/songads/*/clip_*.mp4') + _g.glob(DATA + '/talk/*/*.mp4'):
        try:
            if _is_hevc(p):
                _to_h264(p)
                n += 1
        except Exception as e:
            print('[h264]', p, e, flush=True)
    print(f'[h264] converted {n} clips', flush=True)


threading.Thread(target=lambda: (time.sleep(20), _h264_backfill()), daemon=True).start()


def _fal_upscale(g, path, src_url):
    """upscale on fal.ai: Topaz (Proteus, 2x) first, ByteDance Upscaler (1080p) as the backup. Returns USD spent."""
    k = keys().get('fal')
    if not k:
        raise RuntimeError('no fal key')
    errs = []
    for app_id, inp, est in (('fal-ai/topaz/upscale/video', dict(video_url=src_url, upscale_factor=2), 0.02),
                             ('fal-ai/bytedance-upscaler/upscale/video', dict(video_url=src_url, target_resolution='1080p'), 0.0072)):
        try:
            h = {'Authorization': 'Key ' + k, 'Content-Type': 'application/json'}
            sub = json.load(urllib.request.urlopen(urllib.request.Request('https://queue.fal.run/' + app_id, data=json.dumps(inp).encode(),
                                                                          headers=h, method='POST'), timeout=60))
            g['upscale_task'] = sub.get('request_id'); g['upscaler'] = app_id
            t0 = time.time()
            while time.time() - t0 < 1500:
                time.sleep(6)
                st = json.load(urllib.request.urlopen(urllib.request.Request(sub['status_url'], headers=h), timeout=60))
                if st.get('status') == 'COMPLETED':
                    break
                if st.get('status') not in ('IN_QUEUE', 'IN_PROGRESS'):
                    raise RuntimeError(f"fal status {st.get('status')}")
            else:
                raise RuntimeError('timed out')
            res = json.load(urllib.request.urlopen(urllib.request.Request(sub['response_url'], headers=h), timeout=60))
            url = (res.get('video') or {}).get('url')
            if not url:
                raise RuntimeError(f"no video in fal result: {str(res)[:200]}")
            tmp = path + '.up.mp4'
            urllib.request.urlretrieve(url, tmp)
            w = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', tmp],
                               capture_output=True, text=True).stdout.strip()
            if not w:
                raise RuntimeError('upscaled file is unreadable')
            du = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', tmp],
                                      capture_output=True, text=True).stdout or 5)
            _to_h264(tmp)                          # 11-19: Topaz returns H.265; phones, CapCut and Meta call that "incompatible"
            os.replace(tmp, path)
            g['upscaled'] = w.replace(',', 'x') + (' (Topaz on fal)' if 'topaz' in app_id else ' (ByteDance upscaler on fal)')
            usd = round(est * du, 3)
            spend('fal', usd, 0, f'{app_id} {du:.1f}s')
            return usd
        except urllib.error.HTTPError as e:
            errs.append(f"{app_id.split('/')[1]}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:160]}")
        except Exception as e:
            errs.append(f"{app_id.split('/')[1]}: {str(e)[:160]}")
    raise RuntimeError('; '.join(errs))


def _kie_file_upload(key, path):
    """put a local file on Kie's own file host (kept 24 h) so their workers can always fetch it"""
    b = '----k' + uuid.uuid4().hex
    name = os.path.basename(path)
    body = (f'--{b}\r\nContent-Disposition: form-data; name="uploadPath"\r\n\r\nvideos/upscale\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="fileName"\r\n\r\n{uuid.uuid4().hex[:10]}_{name}\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: video/mp4\r\n\r\n').encode()
    body += open(path, 'rb').read() + f'\r\n--{b}--\r\n'.encode()
    rq = urllib.request.Request('https://kieai.redpandaai.co/api/file-stream-upload', data=body, method='POST',
                                headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'multipart/form-data; boundary=' + b})
    r = json.load(urllib.request.urlopen(rq, timeout=300))
    u = ((r.get('data') or {}).get('downloadUrl'))
    if not u:
        raise RuntimeError(f"Kie file upload failed: {r.get('msg')}")
    return u


def _kie_upscale(g, key, path, factor, src_url=None):
    return _kie_upscale_raw(g, key, path, str(factor), src_url)


def _kie_upscale_raw(g, key, path, factor, src_url=None):
    """send a finished clip to topaz/video-upscale on Kie, overwrite it with the result, return the credits used.
    Uses Kie's own result URL when there is one (Kie could not fetch the file back from Railway in time)"""
    tok = uuid.uuid4().hex + uuid.uuid4().hex[:8]
    pub = None
    if not src_url:
        os.makedirs(HOOKGEN, exist_ok=True)
        pub = f'{HOOKGEN}/{tok}.mp4'
        shutil.copy(path, pub)
        src_url = f"{g['root']}/pub/h/{tok}.mp4"
    try:
        r = _kie('/api/v1/jobs/createTask', key, dict(model='topaz/video-upscale',
                                                      input=dict(video_url=src_url, upscale_factor=factor)))
        if r.get('code') != 200:
            raise RuntimeError(f"Kie refused the upscale: {r.get('msg')}")
        tid = r['data']['taskId']; g['upscale_task'] = tid
        t0 = time.time()
        while time.time() - t0 < 1500:
            time.sleep(8)
            d = _kie('/api/v1/jobs/recordInfo?taskId=' + tid, key).get('data') or {}
            g['progress'] = d.get('progress')
            if d.get('state') == 'success':
                url = json.loads(d['resultJson'])['resultUrls'][0]
                tmp = path + '.up.mp4'
                urllib.request.urlretrieve(url, tmp)
                w = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', tmp],
                                   capture_output=True, text=True).stdout.strip()
                if not w:
                    raise RuntimeError('upscaled file is unreadable')
                os.replace(tmp, path)
                g['upscaled'] = w.replace(',', 'x')
                return float(d.get('creditsConsumed') or 0)
            if d.get('state') == 'fail':
                raise RuntimeError(d.get('failMsg') or 'Topaz upscale failed')
        raise RuntimeError('upscale timed out')
    finally:
        if pub:
            try:
                os.remove(pub)
            except OSError:
                pass


def _gen_run(gid, key, model, inp, mk, secs, prompt):
    g = GENS[gid]
    try:
        if model == 'bytedance/seedance-2-5' and inp.get('first_frame_url'):
            inp['aspect_ratio'] = 'adaptive'       # 2.5 rejects 9:16 with a first frame; our first frames are 9:16, so the clip is too
        r = _kie('/api/v1/jobs/createTask', key, dict(model=model, input=inp))
        if r.get('code') != 200:
            raise RuntimeError(f"Kie refused: {r.get('msg')}")
        tid = r['data']['taskId']; g.update(state='generating', task=tid)
        t0 = time.time()
        while time.time() - t0 < 1800:
            time.sleep(8)
            d = _kie('/api/v1/jobs/recordInfo?taskId=' + tid, key).get('data') or {}
            g['progress'] = d.get('progress')
            if d.get('state') == 'success':
                url = json.loads(d['resultJson'])['resultUrls'][0]
                cid = gid[:6]
                out = f'{GEN}/{cid}.mp4'
                urllib.request.urlretrieve(url, out)
                du = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out],
                                          capture_output=True, text=True).stdout or secs)
                credits = float(d.get('creditsConsumed') or 0)
                if KIE_MODELS.get(mk, {}).get('upscale') and g.get('root'):
                    try:                   # Topaz on Kie: the 480p take is replaced by the upscaled one before anyone sees it
                        g.update(state='upscaling with Topaz', progress=None)
                        if keys().get('fal'):       # fal.ai: Topaz, then ByteDance upscaler (Kie's Topaz kept timing out)
                            g['extra_usd'] = _fal_upscale(g, out, url)
                        else:
                            credits += _kie_upscale(g, key, out, KIE_MODELS[mk]['upscale'], src_url=_kie_file_upload(key, out))
                        du = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out],
                                                  capture_output=True, text=True).stdout or du)
                    except Exception as e:          # Kie's Topaz is down or refused: fall back to a clean server-side upscale
                        try:
                            tmp = out + '.ls.mp4'
                            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', out, '-vf',
                                            'scale=1080:1920:flags=lanczos,unsharp=5:5:0.6:5:5:0.0', '-c:v', 'libx264', '-crf', '17',
                                            '-preset', 'fast', '-c:a', 'copy', tmp], check=True)
                            os.replace(tmp, out); g['upscaled'] = '1080x1920 (basic)'
                        except Exception:
                            pass
                        g['warning'] = f"Kie's Topaz upscaler failed ({str(e)[:120]}), so this clip got a basic sharpen-upscale instead."

                usd = credits * 0.005
                if credits:
                    rates = json.load(open(DATA + '/kie_rates.json')) if os.path.exists(DATA + '/kie_rates.json') else {}
                    rates[mk] = round((usd + (g.get('extra_usd') or 0)) / secs, 4)   # includes the fal upscale
                    json.dump(rates, open(DATA + '/kie_rates.json', 'w'))
                spend('kie', usd, credits, f'{mk} {secs}s: {prompt}')
                lib = json.load(open(DATA + '/generated.json')) if os.path.exists(DATA + '/generated.json') else {}
                key10 = gid
                if g.get('anim'):          # animation: hand-placed only (never auto-picked), no phone look
                    lib[key10] = dict(kind='video', pool='kie', source_type='ai', usage='manual-animation', shot='animation', path=out, dur=du,
                                      title=f"Animation ({g['anim']}): " + prompt[:60], desc=prompt, id=key10, model=mk, style=g['anim'],
                                      continues=g.get('first_frame_from'))
                else:
                    lib[key10] = dict(kind='video', pool='kie', source_type='ai', usage='ok', shot='kie', path=out, dur=du,
                                      title='Kie: ' + prompt[:60], desc=prompt, id=key10, model=mk)
                json.dump(lib, open(DATA + '/generated.json', 'w'))
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '1', '-i', out, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=240:-2',
                                f'{DATA}/thumbs_gen/{cid}.jpg'])
                try:                       # vision-check the new clip like the rest of the no-product library
                    if g.get('anim'): raise RuntimeError('animation clip: realistic-footage audit skipped')
                    a = _audit_one(cid, out, du)
                    ap = DATA + '/audit.json'
                    allp = json.load(open(ap)) if os.path.exists(ap) else {}
                    allp[cid] = a; json.dump(allp, open(ap, 'w'))
                    if a.get('product_visible') or a.get('wet_fabric') or a.get('text_on_screen'):
                        g['warning'] = 'Vision check flagged this clip (product, wet fabric or text in frame). Review it before using.'
                except Exception as e:
                    print('audit of generated clip failed', e, flush=True)
                try:
                    cp = DATA + '/cuts.json'
                    allc = json.load(open(cp)) if os.path.exists(cp) else {}
                    allc[cid] = _cuts(out); json.dump(allc, open(cp, 'w'))
                except Exception as e:
                    print('cut scan of generated clip failed', e, flush=True)
                g.update(state='done', clip=cid, dur=du, usd=round(usd + (g.get('extra_usd') or 0), 2))
                return
            if d.get('state') == 'fail':
                raise RuntimeError(d.get('failMsg') or 'Kie generation failed')
        raise RuntimeError('timed out after 30 minutes')
    except Exception as e:
        g.update(state='failed', error=str(e))


@app.post('/api/upload_clip')
async def upload_clip(req: Request, seconds: float = 3.0, gun: int = 0, name: str = 'upload'):
    """add your own clip to the library and trim it to the line: skip the first moment, stay inside one shot (no hidden cuts),
    and use only as much as the line needs"""
    need(req)
    body = await req.body()
    if len(body) > 400 * 1024 * 1024:
        raise HTTPException(400, 'File too big (400 MB max)')
    cid = 'u' + uuid.uuid4().hex[:5]
    os.makedirs(LIB + '/uploads', exist_ok=True)
    raw, out = f'{DATA}/tmp/{cid}.src', f'{LIB}/uploads/{cid}.mp4'
    open(raw, 'wb').write(body)
    import asyncio
    def work():
        r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-map', '0:v:0', '-vf', "scale='min(1080,iw)':-2,fps=30,format=yuv420p",
                            '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-an', '-movflags', '+faststart', out], capture_output=True, text=True)
        os.remove(raw)
        if r.returncode or not os.path.exists(out):
            raise HTTPException(400, 'Could not read that video: ' + r.stderr[-200:])
        du = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out],
                                  capture_output=True, text=True).stdout or 0)
        cuts = _cuts(out)
        cp = DATA + '/cuts.json'
        allc = json.load(open(cp)) if os.path.exists(cp) else {}
        allc[cid] = cuts; json.dump(allc, open(cp, 'w'))
        ss, use = picker.clean_window(cid, du, min(0.3, du * 0.1), allc)
        if use < 1.0:
            ss, use = 0.0, du
        need_s = max(1.2, float(seconds) + 0.3)
        use = round(min(use, need_s), 2)
        lib = json.load(open(DATA + '/generated.json')) if os.path.exists(DATA + '/generated.json') else {}
        lib[cid] = dict(kind='video', pool='upload', source_type='upload', usage='ok', shot='spray' if gun else 'upload', path=out, dur=du,
                        title='Upload: ' + name[:60], desc=name[:120], id=cid)
        json.dump(lib, open(DATA + '/generated.json', 'w'))
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(min(ss + 0.5, max(0, du - 0.1))), '-i', out, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=240:-2',
                        f'{DATA}/thumbs_gen/{cid}.jpg'])
        return dict(id=cid, ss=round(ss, 2), use=use, dur=round(du, 2), cuts=len(cuts), trimmed=use < du - ss - 0.05)
    return await asyncio.to_thread(work)


def libclip_path(cid):
    lib = picker.load_lib()
    r = next((v for k, v in lib.items() if k.startswith(cid[:6])), None)
    if not r: return None
    return r['path'] if r['path'].startswith('/') else LIB + '/' + r['path']


@app.get('/api/animations')
def animations(req: Request):
    """every animation clip ever generated, newest first (they are saved in generated.json and the AI generated tab)"""
    need(req)
    lib = json.load(open(DATA + '/generated.json')) if os.path.exists(DATA + '/generated.json') else {}
    out = [dict(id=k[:6], style=v.get('style'), dur=v.get('dur'), desc=v.get('desc', '')[:200], continues=v.get('continues'),
                t=os.path.getmtime(v['path']) if os.path.exists(v.get('path', '')) else 0)
           for k, v in lib.items() if v.get('shot') == 'animation']
    return sorted(out, key=lambda x: -x['t'])[:30]


@app.get('/api/clipinfo/{cid}')
def clipinfo(req: Request, cid: str):
    """style + scene prompt of a generated animation (for seamless chains)"""
    need(req)
    lib = json.load(open(DATA + '/generated.json')) if os.path.exists(DATA + '/generated.json') else {}
    r = next((v for k, v in lib.items() if k.startswith(cid[:6])), None) or {}
    return {'id': cid, 'style': r.get('style'), 'desc': r.get('desc'), 'animation': r.get('shot') == 'animation'}


@app.get('/api/gen/{gid}')
def gen_status(req: Request, gid: str):
    need(req)
    if gid not in GENS:
        raise HTTPException(404)
    return GENS[gid]


# ---------------- admin (device uploads code, footage and keys) ----------------
@app.put('/admin/file/{path:path}')
async def admin_file(req: Request, path: str):
    need_key(req)
    dst = os.path.normpath(DATA + '/' + path)
    assert dst.startswith(DATA + '/')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst + '.part', 'wb') as f:
        async for chunk in req.stream():
            f.write(chunk)
    os.replace(dst + '.part', dst)
    return {'ok': True, 'bytes': os.path.getsize(dst)}


@app.put('/admin/untar/{path:path}')
async def admin_untar(req: Request, path: str):
    need_key(req)
    tmp = DATA + '/tmp/upload-' + uuid.uuid4().hex + '.tar'
    with open(tmp, 'wb') as f:
        async for chunk in req.stream():
            f.write(chunk)
    dst = os.path.normpath(DATA + '/' + path)
    assert dst.startswith(DATA)
    with tarfile.open(tmp) as t:
        t.extractall(dst, filter='data')
        n = len(t.getnames())
    os.remove(tmp)
    return {'ok': True, 'files': n}


@app.get('/admin/read/{path:path}')
def admin_read(req: Request, path: str):
    need_key(req)
    p = os.path.normpath(DATA + '/' + path)
    if not p.startswith(DATA + '/') or p.endswith('keys.json') or not os.path.isfile(p):
        raise HTTPException(404)
    return FileResponse(p)


@app.post('/admin/ffmpeg')
async def admin_ffmpeg(req: Request):
    """debug: run ffmpeg/ffprobe with the given args inside /data/tmp (admin key only)"""
    need_key(req)
    b = await req.json()
    tool = 'ffprobe' if b.get('probe') else 'ffmpeg'
    r = subprocess.run([tool] + [str(x) for x in b['args']], cwd=DATA + '/tmp', capture_output=True, text=True, timeout=600)
    return {'rc': r.returncode, 'out': r.stdout[-3000:], 'err': r.stderr[-3000:]}


@app.post('/admin/deljob/{jid}')
def admin_deljob(req: Request, jid: str):
    need_key(req)
    d = f'{JOBS}/{os.path.basename(jid)}'
    if os.path.isdir(d):
        shutil.rmtree(d)
    return {'ok': True}


def gemini_video(path, prompt, model='gemini-3.5-flash'):
    """upload a video to the Gemini Files API and ask about it (transcript, shots, structure)"""
    ks = [x for x in (keys().get('gemini'), keys().get('gemini2')) if x]
    k = ks[int(time.time()) % len(ks)]
    size = os.path.getsize(path)
    start = urllib.request.Request('https://generativelanguage.googleapis.com/upload/v1beta/files?key=' + k, method='POST',
                                   data=json.dumps({'file': {'display_name': os.path.basename(path)}}).encode(),
                                   headers={'X-Goog-Upload-Protocol': 'resumable', 'X-Goog-Upload-Command': 'start',
                                            'X-Goog-Upload-Header-Content-Length': str(size),
                                            'X-Goog-Upload-Header-Content-Type': 'video/mp4', 'Content-Type': 'application/json'})
    up = urllib.request.urlopen(start, timeout=60).headers['X-Goog-Upload-URL']
    fin = urllib.request.Request(up, data=open(path, 'rb').read(), method='POST',
                                 headers={'X-Goog-Upload-Offset': '0', 'X-Goog-Upload-Command': 'upload, finalize'})
    f = json.load(urllib.request.urlopen(fin, timeout=600))['file']
    for _ in range(90):
        if f.get('state') == 'ACTIVE':
            break
        time.sleep(4)
        f = json.load(urllib.request.urlopen(f"https://generativelanguage.googleapis.com/v1beta/{f['name']}?key={k}", timeout=30))
    body = dict(contents=[dict(parts=[dict(file_data=dict(mime_type='video/mp4', file_uri=f['uri'])), dict(text=prompt)])],
                generationConfig=dict(temperature=0.2, maxOutputTokens=30000))
    last = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={k}',
                                         data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=600))
            return ''.join(p.get('text', '') for p in r['candidates'][0]['content']['parts'])
        except urllib.error.HTTPError as e:
            last = f'{e.code} {e.read()[:300]!r}'; time.sleep(30 * (attempt + 1))
    raise RuntimeError(last)


ANALYSES = {}


def _analyze_run(aid, b):
    try:
        if b.get('url'):
            p = f'{DATA}/tmp/an_{aid}.mp4'
            urllib.request.urlretrieve(b['url'], p)
        else:
            p = os.path.normpath(DATA + '/' + b['path'])
        txt = gemini_video(p, b['prompt'], b.get('model', 'gemini-3.5-flash'))
        ANALYSES[aid] = {'state': 'done', 'text': txt}
    except Exception as e:
        ANALYSES[aid] = {'state': 'failed', 'error': str(e)}
    json.dump(ANALYSES[aid], open(f'{DATA}/tmp/analysis_{aid}.json', 'w'))


@app.post('/admin/analyze')
async def admin_analyze(req: Request):
    """{url | path, prompt} -> starts a Gemini read of the video; poll GET /admin/analyze/{id}"""
    need_key(req)
    b = await req.json()
    aid = uuid.uuid4().hex[:8]
    ANALYSES[aid] = {'state': 'running'}
    threading.Thread(target=_analyze_run, args=(aid, b), daemon=True).start()
    return {'id': aid}


@app.get('/admin/analyze/{aid}')
def admin_analyze_get(req: Request, aid: str):
    need_key(req)
    p = f'{DATA}/tmp/analysis_{aid}.json'
    return ANALYSES.get(aid) or (json.load(open(p)) if os.path.exists(p) else {'state': 'unknown'})


@app.post('/admin/keys')
async def admin_keys(req: Request):
    need_key(req)
    b = await req.json()
    k = keys(); k.update({n: v for n, v in b.items() if v}); save_keys(k)
    return {'ok': True, 'set': sorted(k)}


AUDIT = {'running': False, 'done': 0, 'total': 0, 'errors': 0}


def _audit_one(cid, path, dur):
    import base64
    tile = f'{DATA}/tmp/audit_{cid}.jpg'
    ts = [max(0.2, dur * f) for f in (0.15, 0.5, 0.85)]
    ins = sum((['-ss', f'{t:.2f}', '-i', path] for t in ts), [])
    subprocess.run(['ffmpeg', '-v', 'error', '-y'] + ins + ['-filter_complex',
                    '[0:v]scale=-2:420,setsar=1[a];[1:v]scale=-2:420,setsar=1[b];[2:v]scale=-2:420,setsar=1[c];[a][b][c]hstack=3',
                    '-frames:v', '1', '-pix_fmt', 'yuvj420p', tile], timeout=60)
    img = base64.b64encode(open(tile, 'rb').read()).decode()
    os.remove(tile)
    k = keys().get('gemini')
    prompt = ('Three frames from one short video clip (start, middle, end). Answer as JSON with keys: '
              'product_visible (true if any handheld spray gun, sprayer, spray bottle, aerosol can or cleaning product is visible), '
              'talking_to_camera (true if a person faces the camera and appears to be speaking), '
              'wet_fabric (true if a couch, rug or fabric looks visibly wet or soaked), '
              'text_on_screen (true if there are captions, subtitles or burned-in text), '
              'desc (one plain sentence describing what happens: who, where, action, pet if any).')
    body = dict(contents=[dict(parts=[dict(text=prompt), dict(inline_data=dict(mime_type='image/jpeg', data=img))])],
                generationConfig=dict(responseMimeType='application/json', temperature=0.1))
    err = None
    for attempt in range(6):
        m = 'gemini-flash-lite-latest' if attempt % 2 == 0 else 'gemini-3.5-flash'   # lite has the higher free-tier rate limit
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}',
                                         data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=60))
            return json.loads(r['candidates'][0]['content']['parts'][0]['text'])
        except urllib.error.HTTPError as e:
            err = e
            time.sleep(8 * (attempt + 1) if e.code == 429 else 2)
        except Exception as e:
            err = e; time.sleep(2)
    raise err


def _audit_run(force=False):
    AUDIT.update(running=True, done=0, errors=0)
    path = DATA + '/audit.json'
    res = json.load(open(path)) if os.path.exists(path) else {}
    lib = picker.load_lib()
    todo = []
    for kk, r in lib.items():
        c = picker.classify(kk, r)
        if c in ('noprod', 'noprod_real') and (force or kk[:6] not in res) and picker.present(r):
            todo.append((kk[:6], r['path'] if r['path'].startswith('/') else LIB + '/' + r['path'], float(r.get('dur') or 3)))
    AUDIT['total'] = len(todo)
    from concurrent.futures import ThreadPoolExecutor
    def one(t):
        try:
            res[t[0]] = _audit_one(*t)
        except Exception as e:
            AUDIT['errors'] += 1; print('audit fail', t[0], e, flush=True)
        AUDIT['done'] += 1
        if AUDIT['done'] % 5 == 0:
            json.dump(res, open(path, 'w'))
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, todo))
    json.dump(res, open(path, 'w'))
    AUDIT['running'] = False


CUTSCAN = {'running': False, 'done': 0, 'total': 0}


def _cuts(path):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-vf', "select='gt(scene,0.18)',showinfo", '-an', '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=180)
    return [round(float(x.split(':')[1]), 3) for x in re.findall(r'pts_time:[0-9.]+', r.stderr)]


def _cutscan_run():
    CUTSCAN.update(running=True, done=0)
    path = DATA + '/cuts.json'
    res = json.load(open(path)) if os.path.exists(path) else {}
    lib = picker.load_lib()
    todo = [(k[:6], r['path'] if r['path'].startswith('/') else LIB + '/' + r['path']) for k, r in lib.items()
            if picker.present(r) and k[:6] not in res]   # every clip, reel-only ones included (10-31: k00376 slipped through)
    CUTSCAN['total'] = len(todo)
    from concurrent.futures import ThreadPoolExecutor
    def one(t):
        try:
            res[t[0]] = _cuts(t[1])
        except Exception as e:
            print('cutscan fail', t[0], e, flush=True)
        CUTSCAN['done'] += 1
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, todo))
    json.dump(res, open(path, 'w'))
    CUTSCAN['running'] = False


@app.post('/admin/cutscan')
def admin_cutscan(req: Request):
    need_key(req)
    if not CUTSCAN['running']:
        threading.Thread(target=_cutscan_run, daemon=True).start()
    return CUTSCAN


@app.post('/admin/rescan_clips')
def admin_rescan_clips(req: Request, ids: str):
    """re-detect cuts for these clips from the video itself (overwrites the stored list)"""
    need_key(req)
    path = DATA + '/cuts.json'
    res = json.load(open(path)) if os.path.exists(path) else {}
    lib = picker.load_lib()
    out = {}
    for k in [x.strip()[:6] for x in ids.split(',') if x.strip()]:
        r = next((v for kk, v in lib.items() if kk[:6] == k), None)
        p = (r['path'] if r['path'].startswith('/') else LIB + '/' + r['path']) if r else None
        if not p:
            g = _gen_meta().get(k) if '_gen_meta' in globals() else None
            p = g and g.get('path')
        if p and os.path.exists(p):
            res[k] = out[k] = _cuts(p)
        else:
            out[k] = 'not found'
    json.dump(res, open(path, 'w'))
    return out


@app.get('/admin/cutscan')
def admin_cutscan_status(req: Request):
    need_key(req)
    return CUTSCAN


@app.post('/admin/audit')
def admin_audit(req: Request, force: int = 0):
    need_key(req)
    if not AUDIT['running']:
        threading.Thread(target=_audit_run, args=(bool(force),), daemon=True).start()
    return AUDIT


@app.get('/admin/audit')
def admin_audit_status(req: Request):
    need_key(req)
    a = picker.load_audit()
    return dict(AUDIT, flagged={k: v for k, v in a.items() if v.get('product_visible') or v.get('talking_to_camera') or v.get('wet_fabric') or v.get('text_on_screen')})


@app.get('/admin/apphash')
def admin_apphash(req: Request):
    """md5 of every app code file, so a deploy can refuse to overwrite changes another session pushed"""
    need_key(req)
    import hashlib
    root = os.path.dirname(os.path.abspath(__file__)); out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ('__pycache__', '.git')]
        for f in files:
            if f.endswith(('.py', '.html', '.js', '.css', '.json', '.md')):
                p = os.path.join(d, f); out[os.path.relpath(p, root)] = hashlib.md5(open(p, 'rb').read()).hexdigest()
    return out


@app.get('/admin/manifest')
def admin_manifest(req: Request):
    need_key(req)
    out = {}
    for root, _, files in os.walk(LIB):
        for f in files:
            p = os.path.join(root, f)
            out[os.path.relpath(p, LIB)] = os.path.getsize(p)
    return out


@app.post('/admin/upscale_test')
def admin_upscale_test(req: Request, clip: str, factor: str = '2', host: str = 'kie'):
    """probe Kie Topaz on an existing generated clip (copy; the original is untouched)"""
    need_key(req)
    k = keys().get('kie')
    src = f'{GEN}/{os.path.basename(clip)}.mp4'
    tmp = f'{DATA}/tmp/uptest_{uuid.uuid4().hex[:6]}.mp4'
    os.makedirs(DATA + '/tmp', exist_ok=True)
    shutil.copy(src, tmp)
    g = dict(root=str(req.base_url).rstrip('/').replace('http://', 'https://'))
    try:
        url = _kie_file_upload(k, tmp) if host == 'kie' else None
        g['src'] = url
        f = int(factor) if factor.isdigit() and host != 'str' else factor
        cr = _kie_upscale_raw(g, k, tmp, f, url)
        w = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', tmp],
                           capture_output=True, text=True).stdout.strip()
        return dict(ok=True, credits=cr, size=w, src=url)
    except Exception as e:
        return dict(ok=False, error=str(e)[:400], src=g.get('src'), task=g.get('upscale_task'))


@app.post('/admin/fal_upscale_test')
def admin_fal_upscale_test(req: Request, clip: str, inplace: int = 0):
    need_key(req)
    if not keys().get('fal'):
        return dict(ok=False, error='no fal key saved yet')
    tmp = f'{DATA}/tmp/faltest_{uuid.uuid4().hex[:6]}.mp4'
    os.makedirs(DATA + '/tmp', exist_ok=True)
    shutil.copy(f'{GEN}/{os.path.basename(clip)}.mp4', tmp)
    tok = uuid.uuid4().hex + uuid.uuid4().hex[:8]
    os.makedirs(HOOKGEN, exist_ok=True)
    shutil.copy(tmp, f'{HOOKGEN}/{tok}.mp4')
    g = {}
    try:
        src = _kie_file_upload(keys().get('kie'), tmp)
        usd = _fal_upscale(g, tmp, src)
        if inplace:
            os.replace(tmp, f'{GEN}/{os.path.basename(clip)}.mp4')
        return dict(ok=True, usd=usd, size=g.get('upscaled'), file=os.path.basename(tmp))
    except Exception as e:
        return dict(ok=False, error=str(e)[:500])


@app.get('/admin/hf_ready')
def admin_hf_ready(req: Request):
    """is a Higgsfield key available server-side + is the SDK installed (booleans only, never the key)"""
    need_key(req)
    import importlib.util, hf
    return dict(sdk=importlib.util.find_spec('higgsfield_client') is not None, key=hf.load_key())


@app.post('/admin/hf_example')
def admin_hf_example(req: Request):
    """run hf_example.py (billable Seedance 2.5 5 s 720p) and return its output (the key is never printed)"""
    need_key(req)
    r = subprocess.run([sys.executable, 'hf_example.py'], cwd=os.path.dirname(os.path.abspath(__file__)), capture_output=True,
                       text=True, timeout=1500)
    out = (r.stdout + r.stderr)[-3000:]
    k = os.environ.get('HF_KEY') or ''
    if k:
        out = out.replace(k, '[key]')
    return dict(code=r.returncode, output=out)


@app.get('/admin/busy')
def admin_busy(req: Request):
    """AI clips still being generated in memory (a restart would drop them)"""
    need_key(req)
    return dict(gens=[dict(id=k, state=v.get('state')) for k, v in GENS.items() if v.get('state') not in ('done', 'failed')],
                renders=[dict(id=k, state='rendering') for k in list(RUNNING)] + [dict(id='queued', n=Q.qsize())] * (1 if Q.qsize() else 0)
                + presell.busy() + avatarfile.busy() + editlearn.busy() + talk.busy())   # 11-11: Advertorial/Listicle writes and images too; Drama/Yapper outlines, scripts, stitches


@app.post('/admin/restart')
def admin_restart(req: Request):
    need_key(req)
    threading.Timer(0.5, lambda: os._exit(3)).start()
    return {'ok': True}


@app.post('/admin/warm')
def admin_warm(req: Request):
    """download + load the pronunciation model once so the first real render isn't slow (no API spend)"""
    need_key(req)
    code = ("import subprocess,nl2;subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=f=220:d=1','-ar','16000','-ac','1','/data/tmp/warm.wav']);"
            "print('phonemes:', nl2.phonemes('/data/tmp/warm.wav')[:40])")
    env = dict(os.environ, ADGEN_LIB=LIB, ADGEN_DATA=DATA, HF_HOME=DATA + '/hf')
    r = subprocess.run([os.sys.executable, '-c', code], cwd=APP + '/engine', capture_output=True, text=True, env=env, timeout=900)
    return {'rc': r.returncode, 'out': r.stdout[-500:], 'err': r.stderr[-800:]}


@app.get('/admin/selftest')
def admin_selftest(req: Request):
    need_key(req)
    out = {}
    for tool in ('ffmpeg', 'ffprobe'):
        out[tool] = shutil.which(tool) is not None
    out['candidates'] = len(picker.candidates())
    out['keys'] = sorted(keys())
    out['disk_free_gb'] = round(shutil.disk_usage(DATA).free / 1e9, 1)
    return out


import drama_api                                        # noqa: E402
drama_api.init(need, keys, spend)
app.include_router(drama_api.router)


@app.get('/drama/classic', response_class=HTMLResponse)
@app.get('/pixar', response_class=HTMLResponse)
@app.get('/animation', response_class=HTMLResponse)
def drama_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/drama.html').read()


@app.get('/static/{name}')
def static_file(name: str):
    p = APP + '/static/' + os.path.basename(name)
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, headers={'Cache-Control': 'public, max-age=300'})


FX_EDIT = """You are the in-app editor of Celani Studio (ad generator for the Celani Odor Gun, a cordless odor sprayer for pet owners).
The user highlighted part of some text and told you what to change. WHERE: {where}
FULL TEXT for context:
<<<
{text}
>>>
SELECTED PART to change:
<<<
{sel}
>>>
USER'S INSTRUCTION: {ask}

Write 3 DIFFERENT rewrites of only the selected part that each do what the user asks (3 genuinely different takes: different
angle, wording or rhythm, not 3 near-copies). If the instruction is empty, make it punchier, clearer and more emotional. Keep its format (line breaks, labels, numbering, markup, JSON
quoting if it sits inside JSON), its language and its person/voice, and keep it consistent with the rest of the text. If it is ad copy:
plain human words, no em dashes, no hype, no new health/UV/disinfect/"pet-safe"/"fragrance-free" claims (approved: "safe to use around
pets and kids"), no invented numbers, reviews or names. If the instruction would need other parts changed too, say so in "note".
Reply JSON only: {{"options": ["rewrite 1", "rewrite 2", "rewrite 3"], "note": "anything else to change, or empty"}}"""


@app.get('/admin/copy_context')
def admin_copy_context(req: Request):
    """11-15: read the copy context pack every writer gets (llm.context), admin key only"""
    need_key(req)
    import llm
    try:
        return PlainTextResponse(open(llm.CTX_PATH).read())
    except OSError:
        return PlainTextResponse('')


@app.put('/admin/copy_context')
async def admin_copy_context_put(req: Request):
    need_key(req)
    import llm
    t = (await req.body()).decode('utf-8')
    if len(t) < 50:
        raise HTTPException(400, 'too short')
    open(llm.CTX_PATH + '.bak', 'w').write(open(llm.CTX_PATH).read() if os.path.exists(llm.CTX_PATH) else '')
    open(llm.CTX_PATH, 'w').write(t)
    llm._CTX['t'] = 0
    return dict(ok=True, chars=len(t))


@app.get('/admin/agent_key')
def admin_agent_key(req: Request):
    need_key(req)
    import grokagent
    return dict(key=grokagent.key())


@app.post('/api/fx/edit')
async def fx_edit(req: Request):
    """11-12 Benson: highlight anything anywhere in the app -> wand -> tell AI what to change"""
    need(req)
    import llm, asyncio
    b = await req.json()
    text, a, z = str(b.get('text') or ''), int(b.get('start') or 0), int(b.get('end') or 0)
    ask = str(b.get('ask') or '').strip()[:1500] or '(no instruction: make it punchier, clearer and more emotional)'
    if not (0 <= a < z <= len(text)):
        raise HTTPException(400, 'highlight some text and say what to change')
    lo, hi = max(0, a - 6000), min(len(text), z + 6000)
    ctx = ('...' if lo else '') + text[lo:hi] + ('...' if hi < len(text) else '')
    r = await asyncio.to_thread(llm.copy, FX_EDIT.format(where=str(b.get('where') or 'a field')[:200], text=ctx, sel=text[a:z], ask=ask), 0.6, 'scripts')
    opts = [str(o) for o in ((r or {}).get('options') or []) if str(o).strip()][:3]
    if not opts and str((r or {}).get('text') or '').strip():
        opts = [str(r['text'])]
    if not opts:
        raise HTTPException(502, 'No rewrite came back. Try again.')
    return dict(options=opts, text=opts[0], note=str((r or {}).get('note') or ''))


import scriptgen                                        # noqa: E402
scriptgen.init(need, keys)
app.include_router(scriptgen.router)
import mult                                             # noqa: E402
mult.init(need, keys, spend)
app.include_router(mult.router)
import native                                           # noqa: E402
native.init(need)
app.include_router(native.router)
import presell                                          # noqa: E402  11-11 Advertorial + Listicle tabs
presell.init(need, gemini_video)
app.include_router(presell.router)
import avatarfile                                       # noqa: E402  11-13 Avatar files (Zakaria's Copywriting Masterclass)
avatarfile.init(need, lambda p, t: __import__('llm').copy(p, t, 'scripts'), scriptgen.research_store, scriptgen.avatars, native.scope)
app.include_router(avatarfile.router)
import editlearn                                        # noqa: E402  11-13 edit-learning loop
editlearn.init(need, lambda p, t: __import__('llm').copy(p, t, 'scripts'))
app.include_router(editlearn.router)
import song
song.init(need)
app.include_router(song.router)
import pixsong                                          # noqa: E402
pixsong.init(need, _fal_upscale, lambda p, q: gemini_video(p, q))
app.include_router(pixsong.router)
import research                                         # noqa: E402
research.init(need, authed, keys)
app.include_router(research.router)
import launch                                           # noqa: E402
launch.init(need, keys, save_keys, gemini_video)
app.include_router(launch.router)

import ugc
ugc.init(need, keys)
app.include_router(ugc.router)

import talk
talk.init(need, keys, spend)
app.include_router(talk.router)
import iter as iterations                               # noqa: E402  11-15 Native > Iterations (reword a winner + image variations)
iterations.init(need, keys, spend)
app.include_router(iterations.router)
import scenes
scenes.init(need, spend, _fal_upscale, gemini_video)
app.include_router(scenes.router)
import roadmap                                          # noqa: E402  Concept Roadmap tab (11-10)
roadmap.init(need, authed)
app.include_router(roadmap.router)
import adsync                                           # noqa: E402  11-16 roadmap <-> Ads Manager results
adsync._ctx.update(need=need); app.include_router(adsync.router); adsync.start()
import rename                                           # noqa: E402  11-17 concept-first ad set / ad names
rename._ctx.update(need=need); app.include_router(rename.router)
import assets                                           # noqa: E402  11-18 roadmap Download Assets column
assets._ctx.update(need=need); app.include_router(assets.router)
import learnings                                        # noqa: E402  11-13 daily swipe/research learnings every writer reads
learnings._ctx.update(authed=authed, need=need)
app.include_router(learnings.router)
import refs; refs._ctx.update(authed=authed, need=need); app.include_router(refs.router)
import grokagent                                        # noqa: E402  11-13 Grokbot's API (/api/grok/*)
grokagent._ctx.update(authed=authed, ingest=lambda: INGEST)
app.include_router(grokagent.router)
import griter                                           # noqa: E402  11-15 Native Iterations for Grokbot (/api/grok/iterations*)
app.include_router(griter.router)
import history                                         # noqa: E402
history._ctx['need'] = need
app.include_router(history.router)


@app.get('/roadmap', response_class=HTMLResponse)
def roadmap_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return HTMLResponse(open(os.path.join(os.path.dirname(__file__), 'roadmap.html')).read(), headers={'Cache-Control': 'no-store'})
import llm                                              # noqa: E402


@app.get('/api/prefs')
def get_prefs(req: Request):
    need(req)
    return dict(llm.prefs(), claude=llm.has_claude())


@app.post('/api/prefs')
async def post_prefs(req: Request):
    need(req)
    return dict(llm.set_prefs(await req.json()), claude=llm.has_claude())


@app.get('/advertorial', response_class=HTMLResponse)
@app.get('/listicle', response_class=HTMLResponse)
def presell_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/presell.html').read()


@app.get('/native', response_class=HTMLResponse)
def native_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/native.html').read()


@app.get('/launch', response_class=HTMLResponse)
def launch_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/launch.html').read()


@app.get('/song', response_class=HTMLResponse)
def song_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/pixsong.html').read()


@app.get('/song-classic', response_class=HTMLResponse)
def song_classic_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/song.html').read()


@app.get('/multiplier', response_class=HTMLResponse)
def mult_page(req: Request):
    if not authed(req):
        return RedirectResponse('/login')
    return open(APP + '/mult.html').read()


# ---------------- Suno songs via Kie (ai-music-api) ----------------
@app.post('/api/suno')
async def suno_create(req: Request):
    """{title, style, lyrics, duration?, vocal_gender?, model?} -> {task}. Uses the Kie key in Settings."""
    need(req)
    b = await req.json()
    k = keys().get('kie')
    if not k:
        raise HTTPException(400, 'add your Kie key in Settings')
    inp = dict(custom_mode=True, instrumental=bool(b.get('instrumental')), model=b.get('model') or 'V5_5',
               title=b['title'][:80], style=b.get('style', ''), lyrics=b.get('lyrics', ''),
               negative_tags=b.get('negative_tags', 'rap, heavy metal, screaming, explicit'))
    if b.get('duration'):
        inp['duration'] = int(b['duration'])
    if b.get('vocal_gender'):
        inp['vocal_gender'] = b['vocal_gender']
    r = _kie('/api/v1/jobs/createTask', k, dict(model='ai-music-api/generate', input=inp))
    if r.get('code') != 200:
        raise HTTPException(400, f"Kie refused: {r.get('msg')}")
    return {'task': r['data']['taskId']}


@app.get('/api/suno/{tid}')
def suno_status(tid: str, req: Request):
    need(req)
    k = keys().get('kie')
    d = _kie('/api/v1/jobs/recordInfo?taskId=' + re.sub(r'[^A-Za-z0-9_-]', '', tid), k).get('data') or {}
    return {'state': d.get('state'), 'result': d.get('resultJson'), 'fail': d.get('failMsg'), 'cost': d.get('costTime'),
            'credits': d.get('creditsConsumed')}



# ---------------- camera-spray hooks: image-to-video from a REAL frame of the ad ----------------
# The gun is in the real start frame, so the model only animates it toward the lens. Benson asked for this
# explicitly (10-31). Separate from /api/gen, which keeps the no-gun rule for text-only AI shots.
HOOKGEN = DATA + '/hookgen'


@app.post('/api/hookgen')
async def hookgen(req: Request):
    need(req)
    b = await req.json()
    k = keys().get('kie')
    if not k:
        raise HTTPException(400, 'Add the Kie API key in Settings first')
    secs = int(b.get('seconds', 5)); mk = b.get('model', 'seedance2fast'); m = KIE_MODELS[mk]
    r, _ = rate(mk)
    if float(b.get('approved_usd') or 0) < r * secs - 0.01:
        raise HTTPException(400, f'approve about ${r * secs:.2f} first')
    import base64
    os.makedirs(HOOKGEN, exist_ok=True)
    tok = uuid.uuid4().hex + uuid.uuid4().hex[:8]
    open(f'{HOOKGEN}/{tok}.jpg', 'wb').write(base64.b64decode(b['image_b64']))
    url = f"{str(req.base_url).rstrip('/').replace('http://', 'https://')}/pub/h/{tok}.jpg"
    inp = dict(prompt=b['prompt'], first_frame_url=url, resolution=m['res'], aspect_ratio='9:16', duration=secs, generate_audio=False)
    rr = _kie('/api/v1/jobs/createTask', k, dict(model=m['model'], input=inp))
    if rr.get('code') != 200:
        raise HTTPException(400, f"Kie refused: {rr.get('msg')}")
    return {'task': rr['data']['taskId']}


@app.get('/pub/h/{name}')
def hookgen_pub(name: str):
    if not re.fullmatch(r'[0-9a-f]{40}\.(jpg|mp4)', name) or not os.path.exists(f'{HOOKGEN}/{name}'):
        raise HTTPException(404)
    return FileResponse(f'{HOOKGEN}/{name}')


@app.get('/api/hookgen/{tid}')
def hookgen_status(tid: str, req: Request):
    need(req)
    d = _kie('/api/v1/jobs/recordInfo?taskId=' + re.sub(r'[^A-Za-z0-9_-]', '', tid), keys().get('kie')).get('data') or {}
    credits = float(d.get('creditsConsumed') or 0)
    if d.get('state') == 'success' and credits and not os.path.exists(f'{HOOKGEN}/{tid}.logged'):
        spend('kie', credits * 0.005, credits, f'hookgen {tid}'); open(f'{HOOKGEN}/{tid}.logged', 'w').write('1')
    return {'state': d.get('state'), 'result': d.get('resultJson'), 'fail': d.get('failMsg'), 'credits': credits}


# ---------------- CapCut: "Send to CapCut" + the Mac helper that imports projects automatically ----------------
CC_OUT, CC_Q = DATA + '/capcut_out', DATA + '/capcut_queue.json'


def _ccq():
    return json.load(open(CC_Q)) if os.path.exists(CC_Q) else []


def _cc_key():
    k = keys()
    if not k.get('capcut_key'):
        k['capcut_key'] = uuid.uuid4().hex + uuid.uuid4().hex; save_keys(k)
    return k['capcut_key']


def _cc_ok(key):
    return bool(key) and hmac.compare_digest(str(key), _cc_key())


@app.post('/api/jobs/{jid}/capcut')
async def api_capcut(req: Request, jid: str):
    """build this render as a CapCut project and queue it for the Mac helper"""
    need(req)
    jd = f'{JOBS}/{os.path.basename(jid)}'
    if not os.path.exists(jd + '/plan.json') or not os.path.exists(jd + '/stem_vo.wav'):
        raise HTTPException(400, 'This render was made before CapCut export existed. Re-render it once (the voiceover is cached), then send.')
    import asyncio
    def run():
        r = subprocess.run([os.sys.executable, APP + '/engine/capcut_export.py', jd], capture_output=True, text=True, cwd=APP + '/engine',
                           env=dict(os.environ, ADGEN_DATA=DATA, ADGEN_LIB=LIB), timeout=1200)
        if r.returncode:
            raise HTTPException(500, (r.stderr or r.stdout)[-500:])
        return json.loads(r.stdout.strip().splitlines()[-1])
    return await asyncio.to_thread(run)


@app.get('/api/capcut/queue')
def cc_queue(key: str = ''):
    """for the Mac helper: one line per waiting project, 'id<TAB>name'"""
    if not _cc_ok(key):
        raise HTTPException(403)
    return PlainTextResponse(''.join(f"{q['id']}\t{q['name']}\n" for q in _ccq() if not q.get('done')))


@app.get('/api/capcut/zip/{qid}')
def cc_zip(qid: str, key: str = ''):
    if not _cc_ok(key) or not re.fullmatch(r'[0-9a-f]{12}', qid) or not os.path.exists(f'{CC_OUT}/{qid}.zip'):
        raise HTTPException(404)
    return FileResponse(f'{CC_OUT}/{qid}.zip', media_type='application/zip')


@app.post('/api/capcut/ack/{qid}')
def cc_ack(qid: str, key: str = ''):
    if not _cc_ok(key):
        raise HTTPException(403)
    q = _ccq()
    for x in q:
        if x['id'] == qid: x['done'] = True; x['imported'] = time.time()
    json.dump(q, open(CC_Q, 'w'))
    try: os.remove(f'{CC_OUT}/{qid}.zip')
    except OSError: pass
    return {'ok': True}


@app.get('/api/capcut/status')
def cc_status(req: Request):
    need(req)
    q = _ccq()
    return {'waiting': [x['name'] for x in q if not x.get('done')], 'last_import': max([x.get('imported', 0) for x in q] or [0]),
            'install': f"curl -fsSL '{str(req.base_url).rstrip('/').replace('http://', 'https://')}/api/capcut/install.sh?key={_cc_key()}' | bash"}


@app.get('/api/capcut/install.sh')
def cc_install(req: Request, key: str = ''):
    if not _cc_ok(key):
        raise HTTPException(403)
    base = str(req.base_url).rstrip('/').replace('http://', 'https://')
    sh_ = open(APP + '/engine/capcut_helper.sh').read().replace('__URL__', base).replace('__KEY__', key)
    return PlainTextResponse(sh_)


# ---------------- custom songs: Suno (via Kie) instrumental beds written from the script ----------------
SONGS = DATA + '/songs.json'


def _songs():
    try:
        return json.load(open(SONGS))
    except (OSError, ValueError):
        return {}


@app.post('/api/song/brief')
async def song_brief(req: Request):
    """Claude reads the script and proposes an instrumental music bed (genre, mood, bpm, instruments) for Suno"""
    need(req)
    b = await req.json()
    import scriptgen, asyncio
    words = len((b.get('hook', '') + ' ' + b.get('body', '')).split())
    secs = int(min(180, max(20, words / 2.9 + 6)))
    prompt = f"""You are a music supervisor for short direct-response video ads on Instagram/TikTok (Celani Odor Gun, pet odor).
Pick the INSTRUMENTAL music bed for this ad. It sits under a voiceover, so no vocals, no choirs, no lyrics, nothing that fights speech
(keep the 1-4 kHz voice range uncluttered, no busy lead melody), loopable steady energy, a light lift near the end for the call to action.
Match the ad's emotional arc and format. Format: {b.get('format') or 'reel'} (reel = fast 1.2s cuts, wants a steady beat; cna = narrated, calmer).
Angle/audience: {b.get('angle') or '(none)'}
HOOK: {b.get('hook', '')}
BODY: {b.get('body', '')}
Return JSON: {{"title": "short song title (no artist names)", "style": "Suno style prompt, under 400 chars: genre, mood, BPM, key instruments,
production feel, 'instrumental, no vocals'", "negative_tags": "comma list of things to avoid (always include vocals, singing, choir, rap)",
"why": "one sentence: why this fits the ad", "seconds": {secs}}}
Never name real artists, songs or brands."""
    r = await asyncio.to_thread(scriptgen._gem, prompt, 0.8)
    r['seconds'] = int(r.get('seconds') or secs)
    return r


@app.post('/api/song/make')
async def song_make(req: Request):
    need(req)
    b = await req.json()
    k = keys().get('kie')
    if not k:
        raise HTTPException(400, 'add your Kie key in Settings')
    neg = b.get('negative_tags') or ''
    for w in ('vocals', 'singing', 'choir', 'rap', 'lyrics'):
        if w not in neg: neg = (neg + ', ' + w).strip(', ')
    inp = dict(custom_mode=True, instrumental=True, model='V5_5', title=(b.get('title') or 'Celani bed')[:80], style=b['style'][:1000],
               negative_tags=neg, duration=int(min(360, max(10, int(b.get('seconds') or 45)))))
    r = _kie('/api/v1/jobs/createTask', k, dict(model='ai-music-api/generate', input=inp))
    if r.get('code') != 200:
        raise HTTPException(400, f"Kie refused: {r.get('msg')}")
    return {'task': r['data']['taskId']}


def _song_takes(o):
    """Kie's Suno result -> list of {audio_url, title, duration, tags}, whatever nesting it comes in"""
    out = []
    def walk(v):
        if isinstance(v, dict):
            u = v.get('audio_url') or v.get('audioUrl') or v.get('source_audio_url') or v.get('sourceAudioUrl')
            if u:
                out.append(dict(audio_url=u, title=v.get('title'), duration=v.get('duration'), tags=v.get('tags')))
                return
            for x in v.values(): walk(x)
        elif isinstance(v, list):
            for x in v: walk(x)
        elif isinstance(v, str) and v.startswith('http') and re.search(r'\.(mp3|wav|m4a)(\?|$)', v):
            out.append(dict(audio_url=v))
    walk(o)
    return out


@app.get('/api/song/{tid}')
def song_status(tid: str, req: Request, title: str = ''):
    """poll; when done, both takes are downloaded to /data/lib/songs and added to the Music dropdown"""
    need(req)
    tid = re.sub(r'[^A-Za-z0-9_-]', '', tid)
    d = _kie('/api/v1/jobs/recordInfo?taskId=' + tid, keys().get('kie')).get('data') or {}
    if d.get('state') != 'success':
        return {'state': d.get('state'), 'fail': d.get('failMsg')}
    songs = _songs(); takes = []
    os.makedirs(LIB + '/songs', exist_ok=True)
    for i, x in enumerate(_song_takes(json.loads(d.get('resultJson') or '{}'))):
        key = f'song_{tid[:8]}_{i + 1}'
        p = f'{LIB}/songs/{key}.mp3'
        if not os.path.exists(p):
            urllib.request.urlretrieve(x['audio_url'], p)
            songs[key] = dict(label=f"{(title or x.get('title') or 'Custom song')[:40]} (take {i + 1})", path=p, ss=0, t=time.time(),
                              task=tid, dur=x.get('duration'), style=(x.get('tags') or '')[:300])
        takes.append(dict(key=key, label=songs[key]['label'], dur=x.get('duration'), url=f'/song/{key}'))
    if not takes:
        return {'state': 'fail', 'fail': 'Suno finished but returned no audio'}
    json.dump(songs, open(SONGS + '.tmp', 'w')); os.replace(SONGS + '.tmp', SONGS)
    credits = float(d.get('creditsConsumed') or 0)
    if credits and not os.path.exists(f'{LIB}/songs/{tid}.logged'):
        spend('kie', credits * 0.005, credits, f'suno song {tid}'); open(f'{LIB}/songs/{tid}.logged', 'w').write('1')
    return {'state': 'success', 'takes': takes}


@app.get('/song/{key}')
def song_file(key: str, req: Request):
    need(req)
    s = _songs().get(re.sub(r'[^A-Za-z0-9_]', '', key))
    if not s or not os.path.exists(s['path']):
        raise HTTPException(404)
    return FileResponse(s['path'], media_type='audio/mpeg')


import montage                                          # noqa: E402  11-11 Kie mist-montage frames + Kling i2v clips
montage.init(need, DATA, HOOKGEN)
app.include_router(montage.router)

import agent                                            # noqa: E402  11-11 the Studio agent (chat button on every page)
agent.init(app, need, current_user, INGEST)
app.include_router(agent.router)

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='0.0.0.0', port=int(os.environ.get('PORT', 8080)))
