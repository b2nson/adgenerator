"""Studio agent (11-11 Benson): a chat button on every page. You ask for anything the app can do ("write native ads for
C001-C004", "outline a 4 minute drama for C002", "make the hook punchier on the ad I have open") and it works in the
background through the app's own API while you do something else, leaving drafts you edit by hand.

Safety: it acts as the signed-in person; anything that costs money needs an Approve click in the chat (it can never spend
more than what you approved); it cannot launch ads to Meta, touch Settings/keys/accounts, call /admin, or delete anything."""
import os, re, json, time, threading, urllib.request, urllib.error, uuid
from fastapi import APIRouter, Request, HTTPException

import llm

router = APIRouter()
DATA = os.environ.get('ADGEN_DATA', '/data')
ADIR = DATA + '/agent'
os.makedirs(ADIR, exist_ok=True)
MODEL = 'claude-opus-5-5'
_ctx = {}
_run = {}          # user -> thread
_lock = threading.Lock()
BLOCK = re.compile(r'^/(admin|api/launch|api/keys|api/settings|api/prefs|api/voices/clone|login|logout|setup)|/delete\b|/clear\b', re.I)


def init(app, need, current_user, ingest):
    _ctx.update(app=app, need=need, user=current_user, ingest=ingest, port=int(os.environ.get('PORT', 8080)))


# ---------------------------------------------------------------- conversation store
def _path(u):
    return f'{ADIR}/{re.sub(r"[^a-z0-9_-]", "", u)}.json'


def load(u):
    try:
        return json.load(open(_path(u)))
    except (OSError, ValueError):
        return dict(msgs=[], state='idle', budget=0.0, spent=0.0, pending=None)


def save(u, d):
    tmp = _path(u) + '.tmp'
    json.dump(d, open(tmp, 'w'))
    os.replace(tmp, _path(u))


def upd(u, fn):
    with _lock:
        d = load(u)
        fn(d)
        save(u, d)
        return d


def _view(d):
    """what the chat panel shows: user and agent text, short step lines, pending approval"""
    out = []
    for m in d['msgs']:
        if m.get('show'):
            out.append(dict(role=m['show'], text=m.get('text', ''), t=m.get('t')))
    return dict(msgs=out[-80:], state=d['state'], pending=d.get('pending'), budget=round(d.get('budget', 0), 2), spent=round(d.get('spent', 0), 2))


# ---------------------------------------------------------------- tools
def _routes(q=''):
    out = []
    for r in _ctx['app'].routes:
        p = getattr(r, 'path', '')
        if not p.startswith('/api/') or BLOCK.search(p):
            continue
        doc = ((getattr(r, 'endpoint', None) and r.endpoint.__doc__) or '').strip().split('\n')[0][:160]
        line = f"{','.join(sorted(getattr(r, 'methods', []) - {'HEAD'}))} {p}" + (f'  ({doc})' if doc else '')
        if not q or q.lower() in line.lower():
            out.append(line)
    return '\n'.join(out[:400])


def _call(u, method, path, body=None):
    d = load(u)
    method = (method or 'GET').upper()
    if BLOCK.search(path or '') or not (path or '').startswith('/api/'):
        return dict(error='blocked: the agent cannot use this route (launching ads, settings, keys, accounts, admin and deleting are yours to do by hand)')
    usd = 0.0
    if isinstance(body, dict):
        for k in ('approved_usd', 'approved_credits'):
            if body.get(k) is not None:
                usd = float(body[k]) / (1 if k == 'approved_usd' else 100)
    if usd > 0 and usd > d.get('budget', 0) + 1e-6:
        return dict(error=f'needs money: ${usd:.2f}, approved budget left ${d.get("budget", 0):.2f}. Call request_approval first.')
    req = urllib.request.Request(f"http://127.0.0.1:{_ctx['port']}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None and method != 'GET' else None,
                                 headers={'x-key': _ctx['ingest'], 'x-user': u, 'content-type': 'application/json'})
    try:
        r = urllib.request.urlopen(req, timeout=900)
        txt = r.read().decode('utf-8', 'replace')
        if usd > 0:
            upd(u, lambda x: x.update(budget=max(0.0, x.get('budget', 0) - usd), spent=x.get('spent', 0) + usd))
        return txt
    except urllib.error.HTTPError as e:
        return dict(error=f'HTTP {e.code}: ' + e.read().decode('utf-8', 'replace')[:800])
    except Exception as e:
        return dict(error=str(e)[:400])


TOOLS = [
    dict(name='list_routes', description='List the app API routes (method, path, one-line purpose). Optional filter text, e.g. "native" or "sc".',
         input_schema=dict(type='object', properties=dict(filter=dict(type='string')))),
    dict(name='call_api', description='Call one app API route as the signed-in user. body is JSON for POST. Paid steps need approved_usd '
         'and an approved budget (see request_approval). Results longer than 6000 characters are cut.',
         input_schema=dict(type='object', properties=dict(method=dict(type='string', enum=['GET', 'POST', 'PUT']), path=dict(type='string'),
                                                           body=dict(type='object')), required=['method', 'path'])),
    dict(name='wait', description='Wait while background jobs run (writing, generating), then check again. 5 to 120 seconds.',
         input_schema=dict(type='object', properties=dict(seconds=dict(type='integer')), required=['seconds'])),
    dict(name='request_approval', description='Ask the user to approve spending before any paid step. Stops your turn until they click '
         'Approve (or say no). usd is the total you need for the next paid steps; what lists them.',
         input_schema=dict(type='object', properties=dict(usd=dict(type='number'), what=dict(type='string')), required=['usd', 'what'])),
    dict(name='note', description='Post a short progress line in the chat while you keep working (e.g. "C002 draft is writing").',
         input_schema=dict(type='object', properties=dict(text=dict(type='string')), required=['text'])),
]

SYSTEM = """You are the Celani Studio agent, built into Benson's ad generator web app. Benson or his partner Milo chats with you from
a button on any page; you do the work through the app's own API while they do something else, and leave finished drafts they can
edit by hand. Be a doer: plan briefly, then act. Run independent jobs in parallel (start them all, then poll).

How to work:
- Use list_routes to find the right endpoints (filter by tab: native, sc (Drama), talk (Yapper/Podcast), roadmap, cast, sg (Voiceover
  scripts), song, ps (Song tab), presell (Advertorial/Listicle)). GET a project to read it before changing it.
- Concepts live in the Concept Roadmap: GET /api/roadmap/concepts (id, batch like C001, concept, avatar, angle, awareness) and
  GET /api/roadmap/row/{id} (full brief + research context).
- A concept brief for any tab is plain text like:
  "C001 · It Was Never The Litter\\nAvatar: <persona>\\nAngle: <angle>\\nAwareness: <awareness>\\nCore desire/fear: ...\\nBelief to
  confirm, then redirect: ...\\nEmotion: ...\\nHer real words: ...\\nAlready tried and failed: ...\\nWatch-outs: ..." built from the row.
- NATIVE AD from a concept: POST /api/native/diagnose {avatar, focus: <brief>, concept_id: <roadmap id>, skip: true} -> returns the
  draft id S; then POST /api/native/{S}/write {angle: {name: "My concept", concept: "<C001 · Name>", big_idea: <angle>, hook: ""},
  words: 1600, awareness: "auto"} and poll GET /api/native/{S} until writing.state is not "writing" (1-4 min). Link: /native#S
- DRAMA from a concept: POST /api/sc/new {brief, secs (240 = 4 min), look: "phone", product: true}; poll GET /api/sc/{P} until
  jobs.outline is done. Link: /drama?p=P. Generating video costs money: only with approval.
- YAPPER / PODCAST: POST /api/talk/new {mode: "ugc" or "podcast", concept, secs}, then POST /api/talk/{P}/script ... Link: /yapper?p=P
- Edits to what the user has open: the PAGE line tells you the tab and the open project id (?p=, #id). Read it, change only what
  they asked (native: POST /api/native/{id}/revise to get options, or /save with the new copy; drama: /api/sc/{P}/scene/{cid}/save).

Hard rules:
- Money: before ANY step that costs money (images, video, voice, upscales: routes that take approved_usd), call request_approval with
  the total and stop. Never exceed the approved budget. Writing copy and outlines is free.
- You cannot launch ads, change settings/keys/passwords, or delete things. Say so and tell them where to do it.
- Celani copy rules: no em dashes, numbers as digits, no invented reviews/testimonials/customer counts, approved claims only
  ("safe to use around pets and kids", no "pet-safe", no UV/disinfect claims, 30-day guarantee).
- Reply in short plain language. When you finish, list what you made with links (e.g. "C001 native ad: /native#1111-2139-b03b").
  Never paste whole drafts into the chat; they are in the app."""


def _claude(messages):
    key = llm._key()
    if not key:
        raise RuntimeError('no Anthropic key in Settings')
    body = dict(model=MODEL, max_tokens=4000, system=[dict(type='text', text=SYSTEM, cache_control=dict(type='ephemeral'))],
                tools=TOOLS, messages=messages)
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
                                 headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    for i in range(3):
        try:
            return json.load(urllib.request.urlopen(req, timeout=300))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 529) and i < 2:
                time.sleep(10 * (i + 1)); continue
            raise RuntimeError(f'Claude HTTP {e.code}: {e.read().decode()[:300]}')


def _blocks(c):
    return [dict(type='text', text=c)] if isinstance(c, str) else list(c)


def _api_msgs(d):
    """the stored conversation as Claude messages: consecutive user turns merged, never starting on an orphan tool result"""
    out = []
    for m in [m for m in d['msgs'] if m.get('role')][-140:]:
        if out and out[-1]['role'] == m['role']:
            out[-1]['content'] = _blocks(out[-1]['content']) + _blocks(m['content'])
        else:
            out.append(dict(role=m['role'], content=m['content']))
    while out and (out[0]['role'] != 'user' or any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in _blocks(out[0]['content']))):
        out.pop(0)
    for m in out:                                   # tool results first inside a merged user turn
        if m['role'] == 'user' and not isinstance(m['content'], str):
            m['content'] = sorted(m['content'], key=lambda b: 0 if b.get('type') == 'tool_result' else 1)
    return out


def _loop(u):
    try:
        for step in range(80):
            d = load(u)
            if d.get('state') != 'running':
                return
            msgs = _api_msgs(d)
            while msgs and msgs[0]['role'] != 'user':
                msgs.pop(0)
            r = _claude(msgs)
            content = r.get('content', [])
            text = ''.join(c.get('text', '') for c in content if c.get('type') == 'text').strip()
            upd(u, lambda x: x['msgs'].append(dict(role='assistant', content=content, t=time.time(),
                                                   **(dict(show='agent', text=text) if text else {}))))
            uses = [c for c in content if c.get('type') == 'tool_use']
            if not uses:
                def fin(x):
                    q = x.pop('queue', [])
                    if q:
                        x['msgs'].append(dict(role='user', content='\n\n'.join(q), t=time.time()))
                    else:
                        x['state'] = 'idle'
                if load(u).get('queue'):
                    upd(u, fin); continue
                upd(u, fin)
                return
            results, stop = [], False
            for c in uses:
                name, inp = c['name'], c.get('input') or {}
                if name == 'list_routes':
                    out = _routes(inp.get('filter', ''))
                elif name == 'call_api':
                    out = _call(u, inp.get('method'), inp.get('path', ''), inp.get('body'))
                elif name == 'wait':
                    time.sleep(max(5, min(120, int(inp.get('seconds') or 30))))
                    out = 'waited'
                elif name == 'note':
                    upd(u, lambda x: x['msgs'].append(dict(show='step', text=str(inp.get('text', ''))[:300], t=time.time())))
                    out = 'posted'
                elif name == 'request_approval':
                    usd = round(float(inp.get('usd') or 0), 2)
                    upd(u, lambda x: x.update(pending=dict(usd=usd, what=str(inp.get('what', ''))[:400])))
                    out = 'waiting for the user to approve'
                    stop = True
                else:
                    out = 'unknown tool'
                s = out if isinstance(out, str) else json.dumps(out)
                results.append(dict(type='tool_result', tool_use_id=c['id'], content=s[:6000]))
            def put(x):
                x['msgs'].append(dict(role='user', content=results, t=time.time()))
                for q in x.pop('queue', []):        # messages typed while a step was running ride along with its results
                    x['msgs'].append(dict(role='user', content=q, t=time.time()))
            upd(u, put)
            if stop:
                upd(u, lambda x: x.update(state='waiting'))
                return
        upd(u, lambda x: (x.update(state='idle'), x['msgs'].append(dict(show='agent', text='I stopped after 80 steps. Say "continue" to keep going.', t=time.time()))))
    except Exception as e:
        upd(u, lambda x: (x.update(state='idle'), x['msgs'].append(dict(show='agent', text='Something went wrong: ' + str(e)[:300], t=time.time()))))
    finally:
        _run.pop(u, None)


def _start(u):
    if _run.get(u) and _run[u].is_alive():
        return
    t = threading.Thread(target=_loop, args=(u,), daemon=True)
    _run[u] = t
    t.start()


# ---------------------------------------------------------------- routes
def _user(req):
    _ctx['need'](req)
    u = _ctx['user'](req)
    return 'benson' if u in (None, 'team', 'admin') else u


@router.get('/api/agent')
def get_chat(req: Request):
    u = _user(req)
    d = load(u)
    if d['state'] == 'running' and not (_run.get(u) and _run[u].is_alive()):   # restarted mid-run: pick it back up
        _start(u)
    return _view(d)


@router.post('/api/agent/send')
async def send(req: Request):
    u = _user(req)
    b = await req.json()
    text = str(b.get('text') or '').strip()[:4000]
    if not text:
        raise HTTPException(400, 'type something')
    page = str(b.get('page') or '')[:300]

    def ap(x):
        live = x.get('state') == 'running' and _run.get(u) and _run[u].is_alive()
        if live:                                                  # mid-step: shown now, sent with the next tool results
            x['msgs'].append(dict(show='user', text=text, t=time.time()))
            x.setdefault('queue', []).append(f'PAGE: {page}\n\n(new message while you work) {text}')
        else:
            x['msgs'].append(dict(role='user', content=f'PAGE: {page}\n\n{text}', show='user', text=text, t=time.time()))
        if x.get('pending'):                                      # typing instead of approving = not approved
            x['pending'] = None
        x['state'] = 'running'
    d = upd(u, ap)
    _start(u)
    return _view(d)


@router.post('/api/agent/approve')
async def approve(req: Request):
    u = _user(req)
    b = await req.json()
    d = load(u)
    p = d.get('pending')
    if not p:
        raise HTTPException(400, 'nothing to approve')
    ok = bool(b.get('ok'))

    def ap(x):
        x['pending'] = None
        if ok:
            x['budget'] = x.get('budget', 0) + p['usd']
        x['msgs'].append(dict(role='user', content=(f'APPROVED: ${p["usd"]:.2f} for {p["what"]}. Go ahead.' if ok else 'NOT approved. Do not spend; finish the free parts.'),
                              show='user', text=(f'Approved ${p["usd"]:.2f}' if ok else 'Not approved'), t=time.time()))
        x['state'] = 'running'
    d = upd(u, ap)
    _start(u)
    return _view(d)


@router.post('/api/agent/stop')
def stop(req: Request):
    u = _user(req)
    return _view(upd(u, lambda x: (x.update(state='idle', pending=None, budget=0.0),
                                    x['msgs'].append(dict(show='step', text='Stopped.', t=time.time())))))


@router.post('/api/agent/new')
def new_chat(req: Request):
    u = _user(req)
    if _run.get(u) and _run[u].is_alive():
        raise HTTPException(400, 'stop the current job first')
    d = dict(msgs=[], state='idle', budget=0.0, spent=0.0, pending=None)
    save(u, d)
    return _view(d)
