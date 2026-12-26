"""Convert tab (2026-11-07, Benson's idea): a competitor's WINNING native ad -> rewritten for Celani (same structure, hook mechanics and
emotional arc; our product, mechanism, avatar and buyer words) -> saved as a Native draft -> one click into a Song ad (Song tab) and/or a
Drama / K-drama / Pixar ad (Drama and Animation tabs). Copy goes through llm.copy (Claude Opus with the copy context pack, Gemini backup)."""
import time, uuid, asyncio
from fastapi import APIRouter, Request, HTTPException
import scriptgen, llm, native, drama

router = APIRouter()
_ctx = {}


def init(need):
    _ctx['need'] = need


def _need(req):
    _ctx['need'](req)


KDRAMA = ("SHOOT AND SCORE IT AS A KOREAN DRAMA (K-drama), dialogue in English for a US audience: slow push-ins on faces at the emotional "
          "beats, a dramatic held look before the key line, a rainy-night or memory flashback, piano/strings swelling under the turn, "
          "a reserved and proud elder (mother-in-law or mother) whose approval is the stakes, and a quiet vindication scene where she "
          "notices without being told. Keep the characters and setting American unless the story says otherwise.")


def convert_prompt(b):
    dg, _ = scriptgen.digest(b.get('avatar') or '', b.get('notes') or '')
    beats = '\n'.join(f"- {k}: {t}. {how}" for k, t, how in native.STRUCTURE)
    words = int(b.get('words') or 1400)
    return f"""You adapt a COMPETITOR'S WINNING NATIVE AD (a long-form first-person story post that has been running profitably) into a NEW
native ad for Celani. The competitor's ad is proven: its structure, pacing, hook mechanics, emotional arc, the kind of narrator, the kind
of authority and the way it reveals the mechanism are what made it win. Keep those. Replace everything about THEIR product, problem,
mechanism, claims and audience with ours, so the result reads as an original Celani story.

STEP 1, ANALYSE the competitor ad: how the hook works, its beat structure in order, who the villain is, who the authority is and how it
is made believable, where and how the mechanism is revealed, the proof style, the emotional arc (where it peaks and turns), the CTA, and
in one line why it wins.

STEP 2, REWRITE for Celani:
- Same beat order, same pacing and roughly the same proportion of words per beat, same narrator type and hook mechanic. Map their
  problem onto the closest Celani pain from the research below (shame, guests, the smell that comes back, endless cleaning, self-blame).
- Their product becomes the Celani Odor Gun; their mechanism becomes OUR mechanism (approved claims only, below). Their villain becomes
  ours (masking sprays, candles, plug-ins, washing that never reaches the foam), never a named brand.
- Never copy their sentences: no run of more than 5 consecutive words from the competitor ad. New names, places and details.
- No invented doctors, vets, studies, statistics, review counts or star ratings (authority rule below). The offer is 3 free gifts
  with every order and a 30 day money back guarantee.
- Use the audience's own words from the research where they fit. Punchy, physical, specific (see the copy craft context).
- About {words} words. Split it into the Celani native beats below (every key, in order; a beat can be short).

{native.PRODUCT}

{native.AUDIENCE}

{native.AUTHORITY_RULE}

CELANI NATIVE BEATS (use these keys):
{beats}

RESEARCH LINES FOR THIS AVATAR (R = Reddit, B = Celani buyer survey; ranked by how many people said it):
{dg[:8000]}

{('BENSON NOTES: ' + b['notes']) if b.get('notes') else ''}
COMPETITOR: {b.get('brand') or 'unknown brand'}
THE COMPETITOR'S WINNING NATIVE AD:
<<<
{(b.get('text') or '')[:18000]}
>>>

Reply JSON only:
{{"analysis": {{"hook_mechanic": "", "beats": ["their beats in order, one line each"], "villain": "", "authority": "",
  "mechanism_reveal": "", "proof_style": "", "emotional_arc": "", "cta": "", "why_it_wins": ""}},
 "swaps": [{{"from": "what the competitor had", "to": "what the Celani version uses"}}],
 "title": "internal title", "beats": [{{"key": "hook", "text": "..."}}],
 "claims_check": ["every product claim made in the copy, each marked OK (approved) or NEEDS PROOF"]}}"""


def run_convert(sid, b):
    r = llm.copy(convert_prompt(b), 0.85, 'scripts')
    keys = [k for k, _, _ in native.STRUCTURE]
    bt = [dict(key=str(i.get('key') or ''), text=str(i.get('text') or '')) for i in (r.get('beats') or []) if isinstance(i, dict)]
    if not bt:
        raise RuntimeError('the writer returned no beats; try again')
    copy = '\n\n'.join(i['text'].strip() for i in bt if i['text'].strip())
    return dict(title=r.get('title') or 'Converted native', beats=bt, copy=copy, words=len(copy.split()), model=r.get('_model', ''),
                converted=dict(brand=b.get('brand', ''), analysis=r.get('analysis') or {}, swaps=r.get('swaps') or [],
                               claims_check=r.get('claims_check') or [], keys_missing=[k for k in keys if k not in {i['key'] for i in bt}]))


@router.post('/api/convert/new')
async def r_new(req: Request):
    _need(req)
    b = await req.json()
    if len((b.get('text') or '').split()) < 80:
        raise HTTPException(400, 'paste the full competitor native ad (at least ~80 words)')
    if not b.get('avatar'):
        raise HTTPException(400, 'pick the research avatar closest to this story')
    sid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    name = await asyncio.to_thread(native._avatar_name, b['avatar'])
    native.save(dict(id=sid, created=time.time(), avatar=b['avatar'], avatar_name=name,
                     focus='Converted from ' + (b.get('brand') or 'a competitor native'), diagnosis={}, angles=[], angle=None, ad=None,
                     concepts=[], images={}, source_ad=dict(brand=b.get('brand', ''), url=b.get('url', ''), text=(b.get('text') or '')[:20000])))
    return native._bg(sid, 'convert', lambda: run_convert(sid, b), lambda x, r: x.update(ad=r))


@router.get('/api/convert')
def r_list(req: Request):
    _need(req)
    import os
    out = []
    for f in sorted(os.listdir(native.NDIR), reverse=True):
        if not f.endswith('.json'):
            continue
        try:
            d = native.load(f[:-5])
        except Exception:
            continue
        if d.get('source_ad'):
            out.append(dict(id=d['id'], brand=d['source_ad'].get('brand', ''), title=(d.get('ad') or {}).get('title', ''),
                            created=d.get('created'), state=(d.get('job') or {}).get('state', 'done' if d.get('ad') else '')))
        if len(out) >= 30:
            break
    return out


@router.get('/api/convert/meta')
def r_meta(req: Request):
    _need(req)
    return dict(drama_avatars=list(drama.AVATARS), claude=llm.has_claude())


@router.post('/api/convert/{sid}/drama')
async def r_drama(req: Request, sid: str):
    """turn the converted native into a drama script (live drama, K-drama, Pixar talking characters or Pixar narrator)"""
    _need(req)
    b = await req.json()
    d = native.load(sid)
    cp = (d.get('ad') or {}).get('copy') or ''
    if not cp:
        raise HTTPException(400, 'convert the native first')
    kind = b.get('kind') or 'drama'
    brief = dict(avatar=b.get('drama_avatar') or 'dog', seconds=int(b.get('seconds') or 90),
                 offer='3 free gifts with every order and a 30 day money back guarantee',
                 style={'pixar_talk': 'pixar', 'pixar_narr': 'pixar'}.get(kind, 'drama'),
                 format={'pixar_talk': 'talking', 'pixar_narr': 'narrator'}.get(kind, 'dialogue'),
                 from_native=sid,
                 idea=("ADAPT THIS STORY into the video. It is a proven competitor native ad already rewritten for Celani: keep its hook, "
                       "its conflict, the moment the narrator learns WHY the smell keeps coming back, the turn and the payoff; compress "
                       "it into the beats and length below, as scenes and spoken lines, not narration of a blog post."
                       + ("\n" + KDRAMA if kind == 'kdrama' else '') + "\nTHE STORY:\n" + cp[:6000]))
    s = await asyncio.to_thread(drama.write_script, brief)
    dd = drama.new(brief, s)
    page = '/animation' if kind.startswith('pixar') else '/drama'
    native.update(sid, lambda x: x.setdefault('made', []).append(dict(kind=kind, id=dd['id'], page=page, t=time.time())))
    return dict(id=dd['id'], page=page, url=page + '#' + dd['id'])


@router.post('/api/convert/{sid}/song')
async def r_song(req: Request, sid: str):
    """note the song made from this native (the Song tab itself creates it via /api/songad/new with native_id)"""
    _need(req)
    b = await req.json()
    native.update(sid, lambda x: x.setdefault('made', []).append(dict(kind='song', id=b.get('id'), page='/song', t=time.time())))
    return dict(ok=True)
