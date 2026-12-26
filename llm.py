"""Copywriting model router: Claude Opus 5.5 (with the Celani copy context pack as a cached system prompt) when an
Anthropic key is in Settings, Gemini as the automatic fallback. Every caller gets parsed JSON back plus `_model`."""
import os, json, time, urllib.request, urllib.error
import scriptgen

DATA = os.environ.get('ADGEN_DATA', '/data')
CTX_PATH = DATA + '/copy-context.md'
MODEL = 'claude-opus-5-5'
_CTX = {'t': 0, 'text': ''}
PREFS_PATH = DATA + '/model_prefs.json'
PREF_DEFAULTS = dict(native_draft='gemini', native_edit='opus', scripts='opus')   # 'opus' | 'gemini'


def prefs():
    try:
        p = json.load(open(PREFS_PATH))
    except (OSError, ValueError):
        p = {}
    return {k: (p.get(k) if p.get(k) in ('opus', 'gemini') else v) for k, v in PREF_DEFAULTS.items()}


def set_prefs(b):
    p = prefs()
    for k in PREF_DEFAULTS:
        if b.get(k) in ('opus', 'gemini'):
            p[k] = b[k]
    json.dump(p, open(PREFS_PATH, 'w'))
    return p

INTRO = """You are Celani's senior direct-response copywriter and creative strategist (Eugene Schwartz, Breakthrough Advertising).
You write ad copy for the Celani Odor Gun that real customers believe. The context below is the brand's knowledge base: current
product truth, avatars, verbatim voice-of-customer research, copy craft rules and banned AI-copy patterns. Section 1 (product truth)
overrides anything older. Use the audience's own words. Never invent reviews, testimonials, customer counts, statistics or studies.
Every request asks for JSON: reply with the JSON object only, no prose and no code fences."""


def _key():
    return (scriptgen._ctx['keys']() or {}).get('anthropic')


def has_claude():
    return bool(_key())


def context():
    """the copy context pack, re-read from the volume at most once a minute"""
    if time.time() - _CTX['t'] > 60:
        try:
            _CTX['text'] = open(CTX_PATH).read()
        except OSError:
            _CTX['text'] = ''
        try:                                              # 11-13 Benson's learned edit rules (editlearn.py)
            import editlearn
            _CTX['text'] += editlearn.rules_text()
        except Exception as e:
            print('[llm] learned rules failed', e, flush=True)
        _CTX['t'] = time.time()
    return _CTX['text']


def _claude(prompt, temperature=0.8, max_tokens=16000):
    system = [dict(type='text', text=INTRO)]
    ctx = context()
    if ctx:
        system.append(dict(type='text', text=ctx, cache_control=dict(type='ephemeral')))   # cached: repeat calls are cheap
    body = dict(model=MODEL, max_tokens=max_tokens, system=system,   # Opus 5.5 rejects `temperature`
                messages=[dict(role='user', content=prompt + '\n\nReply with the JSON object only.')])
    last = None
    for attempt in range(3):
        t0 = time.time()
        try:
            req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
                                         headers={'x-api-key': _key(), 'anthropic-version': '2023-06-01',
                                                  'content-type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=600))
            text = ''.join(c.get('text', '') for c in r.get('content', []) if c.get('type') == 'text')
            out = scriptgen._loads(text)
            u = r.get('usage', {})
            print(f"[claude] ok {MODEL} in {time.time() - t0:.0f}s · in {u.get('input_tokens')} + cache read "
                  f"{u.get('cache_read_input_tokens')} / write {u.get('cache_creation_input_tokens')} · out {u.get('output_tokens')}", flush=True)
            _log_usage(u)
            return out
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors='ignore')[:300]
            last = f'HTTP {e.code}: {msg}'
            print(f'[claude] FAIL attempt {attempt + 1} after {time.time() - t0:.0f}s: {last}', flush=True)
            if e.code in (400, 401, 403, 404):
                break                                    # bad key / bad request: retrying will not help
            time.sleep(6 * (attempt + 1))
        except Exception as e:
            last = str(e)[:300]
            print(f'[claude] FAIL attempt {attempt + 1} after {time.time() - t0:.0f}s: {last}', flush=True)
            time.sleep(4)
    raise RuntimeError(f'Claude failed: {last}')


def _log_usage(u):
    """running token totals (for the Settings panel); billing itself is on the Anthropic console"""
    p = DATA + '/claude_usage.json'
    try:
        tot = json.load(open(p))
    except (OSError, ValueError):
        tot = {}
    day = time.strftime('%Y-%m-%d')
    d = tot.setdefault(day, dict(calls=0, input=0, cache_read=0, cache_write=0, output=0))
    d['calls'] += 1
    d['input'] += u.get('input_tokens') or 0
    d['cache_read'] += u.get('cache_read_input_tokens') or 0
    d['cache_write'] += u.get('cache_creation_input_tokens') or 0
    d['output'] += u.get('output_tokens') or 0
    json.dump(tot, open(p, 'w'))


def _remember(r):
    """11-13 edit learning: keep every draft the AI writes so a later save can be compared to it"""
    try:
        import editlearn
        editlearn.ai_seen(r)
    except Exception as e:
        print('[llm] remember failed', e, flush=True)


def copy(prompt, temperature=0.8, model='auto'):
    """model: 'auto' / 'opus' = Claude Opus 5.5 when the key is set (Gemini if it fails); 'gemini' = Gemini only;
    a pref name ('scripts', 'native_draft', 'native_edit') reads the saved setting"""
    if model in PREF_DEFAULTS:
        model = prefs()[model]
    if model != 'gemini' and has_claude():
        try:
            r = _claude(prompt, temperature)
            if isinstance(r, dict):
                r['_model'] = 'Claude Opus 5.5'
            _remember(r)
            return r
        except Exception as e:
            print(f'[claude] falling back to Gemini: {e}', flush=True)
    r = scriptgen._gem(prompt, temperature)
    _remember(r)
    if isinstance(r, dict):
        r['_model'] = 'Gemini' + (' (Claude failed, used as backup)' if model != 'gemini' and has_claude() else '')
    return r
