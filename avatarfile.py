"""11-13 Avatar files (Zakaria's Copywriting Masterclass): one reusable, editable "avatar deep dive" per Research Map avatar.
Built once from the avatar's real Research Map lines (Reddit + buyer survey) with the masterclass extraction prompts (voice extraction,
hook-language mining, sensory language, open loops, buyer psychology, takeaway). Every copy tab gets it through scriptgen.digest()."""
import os, json, time, threading, re
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse

DATA = os.environ.get('ADGEN_DATA', '/data')
ADIR = DATA + '/avatar_files'
APP = os.path.dirname(os.path.abspath(__file__))
router = APIRouter()
_ctx = {}
_LOCK = threading.Lock()
RUNNING = set()

SECTIONS = [
    ('voice', 'Her voice', 'How she talks: vocabulary she repeats, sentence style, formality, dominant emotional tone, phrases to use, phrases to avoid, and a 5-sentence paragraph about her problem in HER voice.'),
    ('psychology', 'Buyer psychology blueprint', 'Primary and secondary buying emotion (relief, nurturance, belonging, identity, security, status) and the one to avoid; pain vs desire mode; intensity (acute, chronic or aspirational) and how to make it feel acute; buyer vs user if they differ; the emotional journey (interrupt, engage, agitate, believe, decide) with one example line each; the 4 hesitation emotions (fear, guilt, shame, skepticism) scored 1-10 with how to dissolve each; one-sentence summary.'),
    ('moments', 'Micro-moments and humiliation moments', '10 tiny visceral moments only someone living with this smell would know ("That thing where you..."), plus 8 humiliation moments (the times she felt exposed or ashamed).'),
    ('dialogue', 'Internal dialogue and relationship moments', '8 things she says to herself, and 8 moments with other people (what they said or did, how she caught them reacting).'),
    ('failed', 'Failed fixes in her words', 'Every fix she has tried, in the order she would really try it, with her words for why it failed (and money or time spent when the research gives it).'),
    ('sensory', 'Sensory bank', 'Before: the front-door moment, the sitting-down moment, the guest moment, the breaking-point moment, the alone moment (3+ senses each, smell first). After: the same moments solved. Then 15 short sensory phrases to drop into copy.'),
    ('loops', 'Open loops and bucket brigades', '8 open loops built from her frustrations, fears, wrong beliefs and enemies (story interrupt, counterintuitive reveal, what nobody tells you, before I tell you), and 12 bucket brigades (2-6 words) in her voice.'),
    ('transform', 'Transformation language and future-pacing scenes', 'How she would describe life with the problem gone ("I just want to be able to...", "I miss when..."), plus 2 future-pacing mini-movies: exact time and place, sensory trigger, the "wait, is this real?" moment, someone else reacting, the emotion in her body, "this is just a Tuesday now".'),
    ('hooks', 'Hook-ready lines', '12 hooks built from her language that do the 3 jobs (attention, qualification, open loop), each tagged with its hook type, plus 6 trigger-phrase starters that fit her (my daughter..., the man at the door..., I found out...).'),
    ('takeaway', 'Who it is NOT for / who it IS for', '4 honest disqualifiers and 4 qualifiers for Celani for this avatar, in her voice.'),
]

PROMPT = """You are building an AVATAR DEEP DIVE FILE for Celani ads, using Zakaria's Copywriting Masterclass extraction prompts
(voice extraction, mining customer language for hooks, sensory language, open loops, buyer psychology analyzer, takeaway copy).
Every copywriter on the team will paste this file into their prompts, so it must be specific, in HER words, and true to the research.

AVATAR: {name}
{scope}

RAW RESEARCH for this avatar (Reddit threads and our checkout survey; each line = a theme, how many people said it, real quotes):
{research}

RULES: build everything from the research above. Reuse her exact words and phrases wherever possible. Plain everyday words, no em
dashes, numbers as digits. No invented statistics, studies, reviews or customer counts. Stay strictly inside this avatar's smell and
situation (if it is not a pet avatar, never mention pets). Write each section as compact plain text with short lines or "- " bullets.

Return JSON: {{"sections": {{{keys}}}}} where each value is the section text:
{spec}"""


def init(need, copy_fn, store_fn, avatars_fn, scope_fn):
    _ctx.update(need=need, copy=copy_fn, store=store_fn, avatars=avatars_fn, scope=scope_fn)
    os.makedirs(ADIR, exist_ok=True)


def _p(aid):
    return f"{ADIR}/{re.sub(r'[^A-Za-z0-9_-]', '_', aid)}.json"


def load(aid):
    try:
        return json.load(open(_p(aid)))
    except (OSError, ValueError):
        return None


def save(d):
    with _LOCK:
        tmp = _p(d['id']) + '.tmp'
        json.dump(d, open(tmp, 'w'))
        os.replace(tmp, _p(d['id']))


def _research(aid):
    st = _ctx['store']()
    out = []
    for who in (aid, 'buyers'):
        items = sorted([it for it in st['items'] if it['avatar'] == who], key=lambda it: -(it.get('n') or 0))
        for it in items[:140 if who == aid else 30]:
            qs = sorted(it.get('quotes', []), key=lambda q: -(q.get('up') or 0))[:3]
            out.append(f"{'BUYER SURVEY ' if who == 'buyers' else ''}{it.get('lens', '').upper()} · {it.get('theme')} · said by {it.get('n')} · "
                       + ' | '.join('"' + q.get('t', '')[:240] + '"' for q in qs))
    return '\n'.join(out)[:42000]


def build(aid):
    name = next((a['name'] for a in _ctx['store']()['avatars'] if a['id'] == aid), aid)
    keys = ', '.join(f'"{k}": "..."' for k, _, _ in SECTIONS)
    spec = '\n'.join(f'- "{k}" ({t}): {w}' for k, t, w in SECTIONS)
    r = _ctx['copy'](PROMPT.format(name=name, scope=_ctx['scope'](aid)[:2500], research=_research(aid), keys=keys, spec=spec), 0.7)
    secs = r.get('sections') or {}
    if not secs:
        raise RuntimeError('the model returned no sections')
    old = load(aid) or {}
    d = dict(id=aid, name=name, built=time.time(), model=r.get('_model', ''),
             sections={k: (v if isinstance(v, str) else json.dumps(v, indent=1)) for k, v in secs.items()},
             edited=old.get('edited', {}))
    save(d)
    return d


def _run(aid):
    try:
        build(aid)
    except Exception as e:
        print('[avatarfile] build failed', aid, e, flush=True)
        d = load(aid) or dict(id=aid, sections={}, edited={})
        d['error'] = str(e)[:300]
        save(d)
    finally:
        RUNNING.discard(aid)


def start(aid):
    if aid in RUNNING:
        return
    RUNNING.add(aid)
    threading.Thread(target=_run, args=(aid,), daemon=True).start()


def busy():
    return [dict(id='avatar:' + a, state='running') for a in RUNNING]


def text(aid, limit=3600):
    """the compact block every copy prompt gets (Benson's edits win over the generated text)"""
    d = load(aid) if aid else None
    if not d or not d.get('sections'):
        return ''
    secs = dict(d['sections'])
    secs.update({k: v for k, v in (d.get('edited') or {}).items() if v.strip()})
    order = ['voice', 'psychology', 'moments', 'dialogue', 'failed', 'sensory', 'loops', 'transform', 'hooks', 'takeaway']
    per = max(250, limit // len(order))
    parts = []
    for k in order:
        v = (secs.get(k) or '').strip()
        if v:
            t = next((t for kk, t, _ in SECTIONS if kk == k), k)
            parts.append(f'## {t}\n' + (v if len(v) <= per else v[:per].rsplit('\n', 1)[0]))
    return ('AVATAR FILE (Benson\'s deep dive on this avatar: her voice, psychology, moments, sensory bank, loops. Write FROM it; use her '
            'words and moments, never quote it as a testimonial):\n' + '\n'.join(parts))[:limit + 400]


def _need(req):
    _ctx['need'](req)


@router.get('/avatars', response_class=HTMLResponse)
def page(req: Request):
    _need(req)
    return open(os.path.join(APP, 'avatars.html')).read()


@router.get('/api/avf')
def r_list(req: Request):
    _need(req)
    out = []
    for a in _ctx['avatars']():
        d = load(a['id']) or {}
        out.append(dict(id=a['id'], name=a['name'], n=a.get('lines'), built=d.get('built'), running=a['id'] in RUNNING,
                        error=d.get('error') if not d.get('sections') else '', edited=bool(any((d.get('edited') or {}).values()))))
    return dict(avatars=out, sections=[dict(k=k, t=t, w=w) for k, t, w in SECTIONS])


@router.get('/api/avf/{aid}')
def r_get(req: Request, aid: str):
    _need(req)
    d = load(aid) or dict(id=aid, sections={}, edited={})
    d['running'] = aid in RUNNING
    return d


@router.post('/api/avf/{aid}/build')
def r_build(req: Request, aid: str):
    _need(req)
    start(aid)
    return dict(ok=True, running=True)


@router.post('/api/avf/build-all')
def r_build_all(req: Request):
    _need(req)
    n = 0
    for a in _ctx['avatars']():
        if a['id'] not in RUNNING and not (load(a['id']) or {}).get('sections'):
            start(a['id'])
            n += 1
    return dict(ok=True, started=n)


@router.post('/api/avf/{aid}/save')
async def r_save(req: Request, aid: str):
    _need(req)
    b = await req.json()
    d = load(aid)
    if not d:
        raise HTTPException(404, 'build this avatar file first')
    ed = d.setdefault('edited', {})
    for k, v in (b.get('edited') or {}).items():
        if k in dict((x[0], 1) for x in SECTIONS):
            ed[k] = str(v)[:8000]
    save(d)
    return dict(ok=True)
