"""11-13 Edit-learning loop (Benson: "build the edit learning loop in every thing i edit").
1. every draft the AI writes passes through llm.copy() -> ai_seen() remembers its text
2. every save in the copy tabs calls user_saved(tab, texts) -> each saved text is matched to the AI draft it came from and the
   (AI draft, Benson's version) pair is stored (latest version wins)
3. every few new edits, learn() asks Opus what Benson consistently changes and keeps a rule list
4. llm.context() appends the rules, so every future prompt in every tab writes the way he edits
Benson sees, edits, locks or deletes the rules on /learned."""
import os, json, time, threading, hashlib, re, difflib
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse

DATA = os.environ.get('ADGEN_DATA', '/data')
DIR = DATA + '/editlearn'
APP = os.path.dirname(os.path.abspath(__file__))
AI_P, PAIRS_P, RULES_P, RULES_MD = DIR + '/ai.json', DIR + '/pairs.json', DIR + '/rules.json', DIR + '/rules.md'
LEARN_EVERY = 5            # new or updated edit pairs before an automatic learning pass
MAX_AI = 2500
router = APIRouter()
_ctx = {}
_L = threading.Lock()
_skip = threading.local()
STATE = dict(running=False, last=0, last_error='')
TABS = ['native', 'advertorial', 'listicle', 'yapper', 'podcast', 'drama', 'voiceover']


def init(need, copy_fn):
    _ctx.update(need=need, copy=copy_fn)
    os.makedirs(DIR, exist_ok=True)


def _load(p, d):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return d


def _save(p, obj):
    tmp = p + '.tmp'
    json.dump(obj, open(tmp, 'w'))
    os.replace(tmp, p)


def _norm(t):
    return re.sub(r'\s+', ' ', str(t or '')).strip()


def _words(t):
    return re.findall(r"[a-z0-9']+", t.lower())


# ---------- 1. remember what the AI wrote ----------
def _strings(o, out):
    """every prose string in a model reply, plus each list joined (beats, lines, sections -> the whole draft)"""
    if isinstance(o, str):
        if len(o) >= 30 and ' ' in o:
            out.append(o)
    elif isinstance(o, dict):
        for k, v in o.items():
            if not str(k).startswith('_'):
                _strings(v, out)
    elif isinstance(o, list):
        parts = []
        for v in o:
            _strings(v, out)
            if isinstance(v, str):
                parts.append(v)
            elif isinstance(v, dict):
                t = v.get('text') or v.get('line') or v.get('copy') or ''
                if isinstance(t, str) and t.strip():
                    parts.append(t)
        if len(parts) >= 2:
            out.append('\n\n'.join(parts))


def ai_seen(reply):
    if getattr(_skip, 'on', False):
        return
    out = []
    _strings(reply, out)
    if not out:
        return
    with _L:
        pool = _load(AI_P, [])
        have = {p['h'] for p in pool[-600:]}
        for t in out:
            t = _norm(t) if '\n' not in t else t.strip()
            h = hashlib.md5(t.encode()).hexdigest()[:16]
            if h not in have:
                pool.append(dict(h=h, t=t, at=time.time()))
                have.add(h)
        _save(AI_P, pool[-MAX_AI:])


# ---------- 2. match Benson's saved text to the draft it came from ----------
def _best(text, pool):
    w = set(_words(text))
    if len(w) < 4:
        return None, 0
    L = len(text)
    cands = []
    for p in pool:
        pl = len(p['t'])
        if not (0.4 * pl <= L <= 2.5 * pl):
            continue
        pw = set(_words(p['t']))
        j = len(w & pw) / max(1, len(w | pw))
        if j >= 0.25:
            cands.append((j, p))
    cands.sort(key=lambda c: -c[0])
    best, br = None, 0
    tw = _words(text)
    for _, p in cands[:4]:
        r = difflib.SequenceMatcher(None, _words(p['t']), tw, autojunk=False).ratio()
        if r > br:
            best, br = p, r
    return best, br


def user_saved(tab, texts):
    """called from every save endpoint with the texts Benson just saved"""
    try:
        texts = [t.strip() for t in texts if isinstance(t, str) and len(t.strip()) >= 25]
        if not texts:
            return
        texts.sort(key=len, reverse=True)                     # whole drafts first, then their pieces
        with _L:
            pool = _load(AI_P, [])
            pairs = _load(PAIRS_P, {})
            matched, changed = [], 0
            for t in texts:
                p, r = _best(t, pool)
                if not p or r < 0.45:
                    continue
                if any(p['t'] in m for m in matched):           # a piece of a draft already recorded whole
                    continue
                matched.append(p['t'])
                old = pairs.get(p['h'])
                same = r >= 0.985
                if old and _norm(old['user']) == _norm(t):
                    continue
                pairs[p['h']] = dict(tab=tab, ai=p['t'], user=t, ratio=round(r, 3), kept=same,
                                     first=(old or {}).get('first', time.time()), at=time.time(),
                                     saves=(old or {}).get('saves', 0) + 1, learned=False if not same else True)
                changed += 0 if same else 1
            if len(pairs) > 800:
                pairs = dict(sorted(pairs.items(), key=lambda kv: kv[1]['at'])[-800:])
            _save(PAIRS_P, pairs)
        if changed:
            maybe_learn()
    except Exception as e:
        print('[editlearn] user_saved failed', e, flush=True)


# ---------- 3. learn the rules ----------
def _diff(a, b, cap=1600):
    aw, bw = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, aw, bw, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            seg = aw[i1:i2]
            out.append(' '.join(seg) if len(seg) <= 12 else ' '.join(seg[:5]) + ' … ' + ' '.join(seg[-5:]))
        else:
            if i2 > i1:
                out.append('[-' + ' '.join(aw[i1:i2]) + '-]')
            if j2 > j1:
                out.append('{+' + ' '.join(bw[j1:j2]) + '+}')
    s = ' '.join(out)
    return s if len(s) <= cap else s[:cap] + ' …'


def rules():
    return _load(RULES_P, [])


def _write_md(rs):
    if not rs:
        txt = ''
    else:
        by = {}
        for r in rs:
            by.setdefault(r.get('scope') or 'all', []).append(r)
        lines = ["\n\n## 7. BENSON'S LEARNED EDIT RULES (learned from how he edits the drafts; these OVERRIDE anything above)",
                 'Every rule below comes from changes he made again and again to AI drafts. Apply them silently. Rules marked for a tab apply',
                 'only to that tab; "all" applies everywhere.']
        for sc in ['all'] + TABS:
            for r in by.get(sc, []):
                lines.append(f"- [{sc}] {r['rule']}")
        txt = '\n'.join(lines) + '\n'
    tmp = RULES_MD + '.tmp'
    open(tmp, 'w').write(txt)
    os.replace(tmp, RULES_MD)


def rules_text():
    try:
        return open(RULES_MD).read()
    except OSError:
        return ''


LEARN = """You are studying how Benson, the founder of Celani, edits the ad copy our AI writes, so the AI stops making the same mistakes.
Below are AI drafts and Benson's edited versions. Diff notation: [-removed words-] {{+added words+}}.

CURRENT RULES (rules with "locked": true were written or approved by Benson: keep them word for word):
{current}

EDITS (newest first):
{edits}

Work out what Benson CONSISTENTLY changes: words or phrases he deletes or swaps, how he shortens or restructures lines, tone, hook
style, how much he cuts, what he adds, how he formats, which beats he removes or moves, claims he softens or sharpens. Ignore one-off
content edits that only fix a fact of one specific story.

Return the COMPLETE updated rule list (keep good existing rules, merge duplicates, rewrite a rule if new edits refine it, drop a rule
if the new edits contradict it, unless it is locked). Max 40 rules. Each rule: one imperative sentence a copywriter can follow, specific
and concrete, with an example from his edits when it helps ("Cut 'Here's the thing' and similar bridges; he deletes them every time").
scope = "all" or one of: native, advertorial, listicle, yapper, podcast, drama, voiceover (use a tab only if the pattern shows up only there).
Return JSON: {{"rules": [{{"rule": "...", "scope": "all", "evidence": "what in the edits shows this, in 10 words", "count": 3, "locked": false}}],
"summary": "2 sentences: what he changes most"}}"""


def learn(force=False):
    with _L:
        if STATE['running']:
            return False
        STATE['running'] = True
    try:
        pairs = _load(PAIRS_P, {})
        fresh = sorted([p for p in pairs.values() if not p.get('kept')], key=lambda p: -p['at'])
        new = [p for p in fresh if not p.get('learned')]
        if not new and not force:
            return False
        use = (new + [p for p in fresh if p.get('learned')])[:30]
        edits = '\n\n'.join(f"#{i + 1} [{p['tab']}] ({int(round((1 - p['ratio']) * 100))}% changed)\n{_diff(p['ai'], p['user'])}"
                            for i, p in enumerate(use))[:60000]
        cur = rules()
        _skip.on = True
        try:
            r = _ctx['copy'](LEARN.format(current=json.dumps(cur, indent=1)[:12000] if cur else '(none yet)', edits=edits), 0.4)
        finally:
            _skip.on = False
        rs = r.get('rules') if isinstance(r, dict) else None
        if not isinstance(rs, list):
            raise RuntimeError('the model returned no rules')
        locked = [x for x in cur if x.get('locked')]
        lk = {x['rule'] for x in locked}
        clean = locked + [dict(rule=str(x.get('rule', ''))[:400], scope=x.get('scope') if x.get('scope') in TABS + ['all'] else 'all',
                               evidence=str(x.get('evidence', ''))[:160], count=int(x.get('count') or 1), locked=False, at=time.time())
                          for x in rs if isinstance(x, dict) and x.get('rule') and x.get('rule') not in lk]
        with _L:
            _save(RULES_P, clean[:45])
            _write_md(clean[:45])
            pairs = _load(PAIRS_P, {})
            for p in pairs.values():
                if p in new or any(p['ai'] == q['ai'] for q in new):
                    p['learned'] = True
            _save(PAIRS_P, pairs)
            meta = _load(DIR + '/meta.json', {})
            meta.update(summary=(r.get('summary') or '')[:500], at=time.time(), used=len(use), model=r.get('_model', ''))
            _save(DIR + '/meta.json', meta)
        STATE.update(last=time.time(), last_error='')
        print(f'[editlearn] learned {len(clean)} rules from {len(use)} edits', flush=True)
        return True
    except Exception as e:
        STATE['last_error'] = str(e)[:300]
        print('[editlearn] learn failed', e, flush=True)
        return False
    finally:
        STATE['running'] = False


def maybe_learn():
    pairs = _load(PAIRS_P, {})
    n = sum(1 for p in pairs.values() if not p.get('kept') and not p.get('learned'))
    if n >= LEARN_EVERY and not STATE['running'] and time.time() - STATE['last'] > 300:
        threading.Thread(target=learn, daemon=True).start()


def busy():
    return [dict(id='editlearn', state='running')] if STATE['running'] else []


# ---------- 4. the Learned page ----------
def _need(req):
    _ctx['need'](req)


@router.get('/learned', response_class=HTMLResponse)
def page(req: Request):
    _need(req)
    return open(os.path.join(APP, 'learned.html')).read()


@router.get('/api/learn')
def r_state(req: Request):
    _need(req)
    pairs = sorted(_load(PAIRS_P, {}).values(), key=lambda p: -p['at'])
    stats = {}
    for p in pairs:
        s = stats.setdefault(p['tab'], dict(n=0, edited=0, chg=[]))
        s['n'] += 1
        s['edited'] += 0 if p.get('kept') else 1
        if len(s['chg']) < 20:
            s['chg'].append(1 - p['ratio'])
    for s in stats.values():
        s['avg_change'] = round(100 * sum(s['chg']) / max(1, len(s['chg'])))
        del s['chg']
    pending = sum(1 for p in pairs if not p.get('kept') and not p.get('learned'))
    recent = [dict(tab=p['tab'], at=p['at'], change=int(round((1 - p['ratio']) * 100)), kept=p.get('kept'),
                   diff=_diff(p['ai'], p['user'], 2400)) for p in pairs[:40]]
    return dict(rules=rules(), stats=stats, pending=pending, every=LEARN_EVERY, running=STATE['running'],
                error=STATE['last_error'], meta=_load(DIR + '/meta.json', {}), recent=recent, tabs=['all'] + TABS)


@router.post('/api/learn/run')
def r_run(req: Request):
    _need(req)
    if STATE['running']:
        return dict(ok=True, running=True)
    threading.Thread(target=learn, kwargs=dict(force=True), daemon=True).start()
    return dict(ok=True, running=True)


@router.post('/api/learn/rules')
async def r_rules(req: Request):
    """Benson's own edits to the rule list: any rule he writes or changes is locked so learning never overwrites it"""
    _need(req)
    b = await req.json()
    rs = b.get('rules')
    if not isinstance(rs, list):
        raise HTTPException(400, 'rules must be a list')
    old = {r['rule']: r for r in rules()}
    clean = []
    for r in rs[:60]:
        t = str(r.get('rule') or '').strip()[:400]
        if not t:
            continue
        o = old.get(t)
        clean.append(dict(rule=t, scope=r.get('scope') if r.get('scope') in TABS + ['all'] else 'all',
                          evidence=(o or {}).get('evidence', 'written by Benson'), count=(o or {}).get('count', 1),
                          locked=bool(r.get('locked')) or o is None, at=(o or {}).get('at', time.time())))
    with _L:
        _save(RULES_P, clean)
        _write_md(clean)
    return dict(ok=True, rules=clean)
