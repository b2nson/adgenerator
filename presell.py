# Advertorial + Listicle tabs (2026-11-11). Built from Zakaria's "Advertorial Mastery" course (Benson's
# ~/Downloads/3. Advertorial Mastery): the advertorial blueprint (hook > lead > background story > root cause >
# regret > unique mechanism > product build-up > reveal > close) and the casual listicle ("persuasion in disguise").
# One backend for both kinds; the page at /advertorial and /listicle is the same file (presell.html).
import os, re, json, time, uuid, threading, urllib.request, secrets, html as H
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
import llm, scriptgen, drama_api, native, funnel

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
PDIR = DATA + '/presell'
os.makedirs(PDIR, exist_ok=True)
APP = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.Lock()
IMG_EST = 0.09
PDP = 'https://celani.us/products/celani-odor-gun'


def init(need, video_qc=None):
    _ctx['need'] = need
    _ctx['video'] = video_qc


READ_AD = """You are reading a Facebook/Instagram ad so a presell page can continue it seamlessly (scent match). It is a {kind}.
Extract exactly what the viewer sees and hears. Reply JSON only:
{{"kind": "static | video | native", "headline": "the main headline or hook text EXACTLY as written on screen / in the image (verbatim,
keep their capitalization); for a video, the first on-screen caption or the first spoken line", "spoken_hook": "first spoken line, verbatim, or empty",
"other_text": "every other on-screen text and any visible primary text, verbatim", "visual": "what the image or first 3 seconds show,
one or two sentences", "angle": "the one idea the ad argues", "emotion": "the feeling it leaves", "promise": "what it promises or teases",
"core_concept": "one line: what she already tried that failed, the real hidden cause the ad reveals, and the outcome it promises"}}"""


def _gem_image(path, mime, prompt):
    import base64, picker
    k = picker._key('gemini') or picker._key('gemini2')
    body = dict(contents=[dict(parts=[dict(inline_data=dict(mime_type=mime, data=base64.b64encode(open(path, 'rb').read()).decode())),
                                      dict(text=prompt)])], generationConfig=dict(temperature=0.2, responseMimeType='application/json'))
    last = None
    for m in ('gemini-3.5-flash', 'gemini-flash-latest', 'gemini-3.5-flash'):
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}',
                                         data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=180))
            return r['candidates'][0]['content']['parts'][0]['text']
        except Exception as e:
            last = e; time.sleep(5)
    raise RuntimeError(f'could not read the image: {last}')


def ad_summary(r):
    lines = [f"AD TYPE: {r.get('kind', '')}", f"AD HEADLINE (for reference only, do not copy it): {r.get('headline', '')}"]
    if str(r.get('core_concept') or '').strip():
        lines.append(f"CORE CONCEPT (the page headline must carry this): {r['core_concept']}")
    for k, lab in (('spoken_hook', 'Spoken hook'), ('other_text', 'Other text (opening)'), ('visual', 'Visual'), ('angle', 'Angle'),
                   ('emotion', 'Emotion'), ('promise', 'Promise')):
        if str(r.get(k) or '').strip():
            v = str(r[k]).strip()
            lines.append(f'{lab}: {v[:400] + "…" if len(v) > 400 else v}')
    return '\n'.join(lines)


def _need(req):
    _ctx['need'](req)


# ---------------- what the course teaches (condensed into rules the writer follows) ----------------
COPY_BIBLE = """ZAKARIA'S COPYWRITING BIBLE (follow it):
- This is sales copy wearing the disguise of an editorial. It must not feel like selling, but it sells hard. Every sentence sells the next.
- One reader, one pain, one hope, one action. Write to her, in her words (the research), not to everyone. "Mass copy = no copy."
- Emotion first (System 1), logic second (System 2): hook with a felt moment, then justify with a simple mechanism. Let the logic
  feel like gut sense: short, clear, conversational. "Would a tired, distracted person still get it right away?"
- Specificity = believability ("pulled another clump of hair from the shower drain" beats "struggles with hair loss").
- Tension creates movement: open loops, contrast, unmet desire. Momentum: if a line doesn't earn its place, cut it.
- Sell the transformation, not the product: the product is the vehicle from where she is to where she quietly hopes to be.
- Externalize the problem: give her a villain (a system, a misinformation loop, a hidden mechanism) so it stops being her fault.
- Loss aversion and anticipated regret through her lived story, not generic fear lines a smart reader calls manipulation.
- Future pacing: let her feel the result in specific moments that mean something to HER, not generic benefits.
- Self-Determination: she must feel in control (autonomy), able to do it (competence) and understood (connection). COM-B: she
  understands it, can get it today, and cares enough to act now.
- Processing fluency: short lines, 3-4 line paragraphs max, plain words a 4th grader gets (KISS / "Granny test"), visual breaks.
- Copy sounds spoken and finishes the sentence in her head: "wait... how did they know I was thinking that?"
- Schwartz: you don't create desire, you channel what is already there; never fight a belief head-on, enter it then redirect it."""

HEADLINE_RULES = """HEADLINE RULES (Zakaria + Schwartz): the headline's only job is to stop her and make her read the next line. It does not
have to sell, mention the product or the main appeal. It must have: RELATABILITY (benefit oriented, mirrors her lived experience, her
exact words, the fixes she already tried and the feelings she hides), TENSION (a contradiction, a moment where logic breaks, a question
she needs answered), real CURIOSITY (hint the answer, never reveal it, never clickbait), HUMANITY (raw lived experience in first person,
or emotional truth in an authority/reporting voice; no polish, no marketing voice), and CONTEXT (it continues the exact ad she just
clicked; it is a bridge, not a reset). It filters: the right woman leans in, the wrong one leaves. Think in ECOSYSTEMS: headline +
hero image + subheadline stack together and set expectations. Generic headlines ("Struggling with pet odor?") fail in a sophisticated
market; get specific (the exact condition, the exact failed fix, the exact moment). Final check for each: stops the scroll? mirrors
something she lived? matches her awareness? opens a big loop? aligned with the ad? feels real, could pass as a DM or a raw post?
filters the right person? would YOU feel something?"""

ADV_SECTIONS = [
    ('lead', 'Lead', 'The lead SELLS THE READ, not the product ("the advertorial sells the product, the lead sells the read"). Qualify '
     'her ("if you ... read this before you do anything else"), set the narrator\'s voice and why she should listen (lived experience or '
     'real expertise, stated with specifics). Remind her why she is still looking: everything she tried failed. Mirror her now ("I know '
     'you light a candle before anyone comes over") and put her in the same trap the narrator was in, including the outlier feeling '
     '("why does it work for everyone but me?"). Tease the skeleton of the whole page and the transformation without giving away the how, '
     'the mechanism or the product. Pivot fast so it doesn\'t read like another sad story. Future anticipation: what keeps getting worse if '
     'she doesn\'t read on. The information must feel too valuable to skip.'),
    ('story', 'Background story', 'The emotional engine. 1) establish the narrator and her lens; 2) a small grounded human moment, not a big '
     'drama, that makes her say "that\'s familiar"; 3) the weight: what it costs physically, emotionally, socially, what it MEANS; 4) the '
     '"tried everything" loop: the real fixes in the order she tried them, the false hope and letdowns (not why they failed yet); 5) the '
     'breaking point when it could no longer be ignored; 6) the search for answers, truth not band-aids; 7) the turn: something '
     'clicks (a person, a post, a phrase) and the lens changes, setting up the real cause. Make it feel stolen from her journal.'),
    ('root_cause', 'Root cause', 'Reframe, don\'t lecture. Make everything she lived finally make sense: the symptoms, the failed fixes, '
     'the frustration all connect. Name the hidden reason and a VILLAIN (what kept her stuck: the masking-spray industry, bad advice, '
     'the hidden place the smell lives) so it stops being her fault. Explain why every past fix only touched part of it. One visual '
     'analogy from everyday life. Plain words; a half-asleep reader gets it: "oh. that makes sense." Relief, clarity, curiosity.'),
    ('regret', 'What happens if nothing changes', 'Negative future pacing through her story, never generic fear: what she saw happen '
     'to others, what it looks like in 6 more months, what it costs her (the visits, the pride, her home). Truthful tension; the cost of '
     'doing nothing must feel scarier than trying something.'),
    ('mechanism', 'Unique mechanism', 'Not the product yet: the method that logically and uniquely undoes the root cause just named. It '
     'clicks the moment it is said, feels obvious in hindsight ("why has no one explained it like this before?"), fixes exactly that '
     'root cause, one analogy, everyday words. "This is how we fight back."'),
    ('buildup', 'Product build-up', 'Build anticipation and value BEFORE naming it: why the right solution didn\'t exist (everything she '
     'found was a cover-up or a liquid that sat on top), how she found the one that actually did it (Discovery + Recommendation: someone '
     'in her story pointed her to it) and what it took to get it right. Earned solution = higher value. Hint at quality without a spec dump.'),
    ('reveal', 'Product reveal', 'A confirmation, not a pitch: "Ah. There it is." Name it, tie each part directly to the mechanism and root '
     'cause (no new concepts), make starting feel easy (pull the trigger, nothing gets wet, no scrubbing), say why it isn\'t what she '
     'already tried, and give an honest expectation of how long it takes. She should start selling herself: "this is for me".'),
    ('proof', 'Real reviews', 'Introduce 3 REAL reviews (chosen by id from the list given; the page inserts them word for word) that '
     'crush objections, plus 1-2 lines framing them. Pick reviews that speak to her pain and the deep win, not just "it works".'),
    ('future', 'Future pacing', 'Her emotional destination once it works: what she is finally doing, what weight is gone, who comes back '
     'over, how she feels walking in. Specific moments, felt like they already happened. No day counts or dated lists.'),
    ('value', 'Price justification', 'Before any price: 1-2 callbacks to what went into it and what she has already spent on fixes that '
     'failed, so "this must be expensive" feels logical.'),
    ('compare', 'Unfair comparisons', 'Casually dismiss the cheap stuff (a $10 spray, candles every week) without sounding defensive, and '
     'reframe the comparison: not against a spray bottle, against what she has already wasted, a pro cleaning that came back, or a new couch.'),
    ('offer', 'The offer', 'Anchor high with real alternatives, then the real price and options exactly as given in OFFER FACTS, bundle logic '
     'and cost per day if it helps, then the value stack (the free gifts, framed as practical help: "so you\'re not guessing"). Never '
     'invent prices, discounts, stock limits or deadlines that are not in the offer facts. Urgency only from real reasons or the cost '
     'of waiting.'),
    ('guarantee', 'Guarantee', 'Spell out the guarantee exactly as in the offer facts and what it really means for her, in a warm human '
     'voice ("if it doesn\'t work, I want you to get your money back"). Clears the final friction.'),
    ('close', 'Close', 'Soft regret ("or you can keep doing what you\'ve been doing...") then a clear, easy final call to action.'),
    ('faq', 'FAQ', '4-6 short questions and answers for the fence-sitters: does it work on old smells, is it safe around pets, how long it '
     'takes, how to use it, refills, the guarantee. Format: "Q: ...\\nA: ..." pairs separated by blank lines.'),
]

STYLES = {
    'advertorial': {
        'handoff': 'From a finished native ad (handoff): picks up where the native ended, she already knows the cause and that Celani exists; '
                   'root cause in one beat, the mechanism, the reveal, real reviews, the offer. Never retells her story.',
        'pov': 'Personal journey (first person): a woman like her tells what happened and what finally worked.',
        'expert': 'Expert voice: a lived-experience expert (a carpet cleaner or upholsterer of 20+ years, a restoration guy) explains '
                  'what he sees in homes like hers, or a vet, doctor or nurse character (no "vet recommended" or clinical claims).',
        'news': 'Investigative / news report: an editorial reporter voice, objective tone, quoting real people in the story; borrows '
                'authority without inventing studies or stats.',
        'discovery': 'Discovery / secret revealed: the hidden reason nobody told her and the simple thing that finally fixes it.',
        'compare': 'Comparison: walks through what she has tried (sprays, candles, enzyme cleaners, shampooers, pro cleaning) against the '
                   'one approach that reaches where the smell lives.',
    },
    'listicle': {
        'handoff': 'From a finished native ad (handoff, product aware): "N Reasons" that continue the native\'s frame and voice; every reason '
                   'does one of Zakaria\'s 7 jobs; the last one is the guarantee.',
        'reasons': 'Reasons women choose it (product/solution aware traffic): "7 Reasons [her people] Are Choosing Celani To [her deepest want]". '
                   'Each reason is one of her real buying motivations, and the last one is the risk-free guarantee.',
        'hybrid': 'Story + root cause, then the list (problem aware / ugly-image ad traffic): a short emotional open and why nothing worked, '
                  'THEN "N Ways Celani [fixes it]". Never pitch the product before the root cause clicks.',
        'mistakes': 'Mistakes she is making: "N Mistakes That Keep Your House Smelling Like [X]" each mistake leads to the fix.',
        'compare': 'Comparison list: "N Things I Tried That Didn\'t Work (And The 1 That Did)".',
    },
}


OFFER_DEFAULT = funnel.OFFER_PDP   # 11-12: the live PDP offer (buttons go to the PDP)

PROOF = """PROOF RULE (strict): never invent reviews, testimonials, star ratings, customer counts, studies or statistics. The only reviews you
may use are the REAL REVIEWS listed below, chosen BY ID; the page inserts their exact words, so never rewrite or paraphrase them.
People inside the story may speak in their own words. Results come from the narrator's story and the real reviews only."""


def _reviews():
    try:
        return json.load(open(APP + '/celani_reviews.json'))
    except Exception:
        return []


def _review_block(n=40):
    return '\n'.join(f"- id {r['n']} ({r['name']}): {r['text'][:420]}" for r in _reviews()[:n])


# ---------------- storage ----------------
def _p(sid):
    return f'{PDIR}/{os.path.basename(sid)}/doc.json'


def load(sid):
    try:
        return json.load(open(_p(sid)))
    except FileNotFoundError:
        raise HTTPException(404, 'not found')


def save(d):
    os.makedirs(f"{PDIR}/{d['id']}", exist_ok=True)
    tmp = _p(d['id']) + '.tmp'
    json.dump(d, open(tmp, 'w'), indent=1, ensure_ascii=False)
    os.replace(tmp, _p(d['id']))


def update(sid, fn):
    with _LOCK:
        d = load(sid)
        fn(d)
        d['t'] = time.time()
        save(d)
        return d


RUNNING = set()     # (sid, kind) jobs alive in this process; /admin/busy lists them so a deploy waits, and a restart can't leave one "running"
IMGRUN = set()


def _bg(sid, kind, fn, apply):
    update(sid, lambda x: x.update(job=dict(kind=kind, state='running', t=time.time())))
    RUNNING.add(sid)
    def run():
        try:
            r = fn()
            update(sid, lambda x: (apply(x, r), x.update(job=None)))
        except Exception as e:
            update(sid, lambda x: x.update(job=dict(kind=kind, state='failed', error=str(getattr(e, 'detail', e))[:400])))
        finally:
            RUNNING.discard(sid)
    threading.Thread(target=run, daemon=True).start()
    return load(sid)


def _ctxblock(d):
    """product, positioning, plain-words rule, concept lock and the concept's full research (shared with the Native tab)"""
    return '\n'.join(x for x in [native.scope(d['avatar'], d.get('focus')), native.concept_ctx(d.get('concept_id'), d.get('focus'))] if x)


def _research(d):
    try:
        dg, _ = scriptgen.digest(d['avatar'], d.get('focus', '')[:300])
        return dg[:12000]
    except Exception:
        return ''


def _clean(x):
    return native.plain_all(x)


def _setup(d):
    k = d['kind']
    return f"""PAGE: a {('long-form ADVERTORIAL presell page' if k == 'advertorial' else 'casual numbered LISTICLE presell page')} for the Celani Odor Gun.
STYLE: {STYLES[k].get(d.get('style')) or list(STYLES[k].values())[0]}
AWARENESS: {d.get('awareness') or 'problem'} aware. Meet her exactly there (unaware of the cause: story first, reveal the cause;
problem aware: open on the moment it hurts, spend the words on why fixes failed; solution aware: open on the failed fixes and the new
mechanism; product aware: open on the product and the objection).
THE AD THAT SENDS HER HERE (the page must continue it, same idea, same emotion; if blank, assume a native image ad on this concept):
{funnel.ad_block(d.get('ad_text')) or '(not given)'}
OFFER FACTS (use exactly, never invent beyond them): {d.get('offer') or OFFER_DEFAULT}
PRODUCT PAGE: {d.get('pdp') or PDP}"""


# ---------------- headlines ----------------
PUNCH_RULES = """PUNCH TEST (Benson 11-12: "this invokes no emotion. not punchy and boring. why would anyone wanna read this"):
- The headline is about HER and what she FEELS, never about the product or a report of what happened. It must hit a nerve in under
  2 seconds: embarrassment (guests smell it, family stops visiting), self-blame ("I did everything right"), betrayal (the fix she paid
  for lied to her), or a blunt contradiction she can picture.
- Use the rawest true words from the ad and the research (cat p*ss, stink, smells like a litter box, nose-blind, "do I smell?").
  Concrete beats clever. A specific picture beats a summary.
- Write it the way a tired 63-year-old would say it out loud to a friend. If she would not read it twice, it fails.
- FLAT = FAIL. Never: "Here Are 7 Reasons [Product] Did What [Thing] Couldn't", "N Reasons [Product] Works", "Why I Switched To X",
  "How X Changed My Home", any headline where the product is the subject, any headline that only reports a fact ("I Had 4 Purifiers
  Running"). The product name may appear only as the payoff at the end, if at all.
- Good shape examples (for the purifier/couch native): "7 Reasons Your House Still Smells Like Cat With A Purifier In Every Room",
  "I Clean Houses For A Living And Mine Smelled Like Cat P*ss. 7 Things I Wish I'd Known", "Your Guests Smell Your Cats The Second
  They Walk In. 7 Reasons Your Purifier Can't Stop It", "Changed The Litter But Your House Smells Like Cat P*ss? Here's Why."
- Add "emotion" (1-10: would she feel it in her stomach) to each. Drop anything under 8. Order by emotion first, then match."""

HANDOFF_HEADS = ("HANDOFF HEADLINES: the native ad above is the one she just finished. The headline continues its frame and its feeling "
  "(same woman, same pain, same hidden cause) so the click feels like the next page of the same story. She is product-aware now, but "
  "the headline still sells the FEELING and the reveal, not the product. For a listicle: a numbered headline (\"7 ...\") built on her "
  "pain or her failed fix, in the native's own words. Keep her voice, never brand polish.")


def headlines(d):
    prompt = f"""You are Zakaria (a top direct-response copywriter). Write 8 headline ECOSYSTEMS for this page.
{_ctxblock(d)}
{_setup(d)}
{HEADLINE_RULES}
{COPY_BIBLE}
RESEARCH (her real words; use them):
{_research(d)}
CONCEPT MATCH (Benson 11-11, replaces the old verbatim rule): the page headline is NOT the ad's headline copied. It is a punchy
advertorial headline that carries the ad's CORE CONCEPT (the fix she already tried, the real hidden cause, the feeling), so the click
feels like the same story continuing. Speak to her directly or as a reporter, name her failed fix in her words, promise the reveal.
Short and blunt, 6 to 14 words, title case, a question or a hard statement plus "Here's Why" / "This Is Why" style payoff is fine.
Example: native ad about a grandma who changed the litter for 2 years but her couch still smelled of old cat pee ->
"Changed The Litter But Your House Still Smells Like Cat P*ss? Here's Why." Never copy a sentence from the ad, never switch to a
different concept, cause or promise than the ad's. Mild censored words (P*ss, D*mn) are fine when they sound like her.
Add "match" (1-10: how clearly it carries the ad's core concept) to each and weight it heavily when ordering.
{(funnel.LOCKS + chr(10) + HANDOFF_HEADS) if d.get('style') == 'handoff' else ''}
{PUNCH_RULES}
ONE CONCEPT, EVERY HEADLINE (Benson 11-12: "if its talking about purifiers it should be about purifiers... congruency is key"):
First name the ad's single core concept in a few words ("core") and the one ANCHOR word for the fix she already tried or the thing
the ad is about ("anchor", e.g. "purifier", "litter", "candle", "carpet shampoo"). EVERY headline must be about that same concept and
must contain the anchor word (or its plural). Vary only the emotion and the angle (embarrassment, self-blame, betrayal, contradiction,
her own voice), never the topic. Side details from the ad (a realtor, scooping, a name) never become the headline's subject.
Each ecosystem: the headline, a subheadline that qualifies her and deepens the tension, a hero image idea (a raw, real-looking photo
that makes the problem or the moment visually clear and matches the ad she came from), a byline idea (who is "writing" it, believable;
a vet, nurse or doctor character is fine, no clinical claims), and a one-line reason it works. Mix: first-person raw, authority/reporting voice, failed-fix callout,
contradiction, curiosity. For a listicle, every headline is a numbered list headline ("7 ...") in that style. Score each 1-10 on the
headline checklist and order best first. Plain words, digits for numbers, no em dashes.
Reply JSON only: {{"core": "...", "anchor": "...", "headlines": [{{"headline": "...", "sub": "...", "hero": "...", "byline": "...", "why": "...", "score": 9, "match": 9, "emotion": 9}}]}}"""
    r = llm.copy(prompt + __import__('learnings').block('page'), 0.95, d.get('model') or 'auto')
    hs = [h for h in r.get('headlines', []) if isinstance(h, dict) and h.get('headline')]
    bad = re.compile(r"(reasons?|why) (celani|the celani|this (gun|sprayer)) |did what (they|it) couldn|why i switched|changed my (home|house)", re.I)
    hs = [h for h in hs if not bad.search(h['headline'])] or hs
    anc = re.sub(r'(es|s)$', '', (r.get('anchor') or '').strip().lower())
    if anc:
        hs = [h for h in hs if anc in h['headline'].lower()] or hs
    hs.sort(key=lambda h: (-(h.get('emotion') or 0), -(h.get('match') or 0)))
    hs = _clean(hs)[:10]
    if d.get('kind') == 'listicle':
        for h in hs:
            h['headline'] = funnel.caps(h['headline'])
    return dict(list=hs, model=r.get('_model'), core=r.get('core'), anchor=r.get('anchor'))


# ---------------- writing ----------------
LIST_INTRO = ('intro', 'Intro', '')
LIST_CLOSE = [
    ('proof', 'Real reviews', ADV_SECTIONS[7][2]),
    ('offer', 'The offer', ADV_SECTIONS[11][2]),
    ('guarantee', 'Guarantee', ADV_SECTIONS[12][2]),
    ('close', 'Close', ADV_SECTIONS[13][2]),
    ('faq', 'FAQ', ADV_SECTIONS[14][2]),
]
LISTICLE_CRAFT = """LISTICLE CRAFT (Zakaria, "The Art of Persuasion in Disguise: how casual listicles quietly outsell your hardest pitches"):
- Why it exists: cold traffic is scrolling for entertainment, not shopping. Sending it from a curiosity ad straight to an offer page
  "breaks the ladder of awareness" and triggers the "I'm being sold to" defense. The listicle is the bridge: casual, skimmable editorial
  that educates and warms her, so by the end she is asking "where do I get this?". Readers who invested time reading believe it was
  made for them.
- It should not be "some insane thing": find her HIGH-MOTIVATION buying reasons (struggles, beliefs, hopes, goals, victories) and
  present them clearly and simply. Each item = her emotional driver in her own words + a quick tie to the real cause + how Celani
  handles it + who she gets to be again. Items also quietly destroy objections (time, effort, "does it work", "is it safe", "I tried
  everything") and the LAST item is the risk-free guarantee.
- Match the awareness of the ad that sends her: curiosity / ugly-image / story ads bring PROBLEM-aware readers, so open with a short
  emotional story and the root cause (why every fix failed) BEFORE any product reason; product-aware UGC traffic can go straight to
  the reasons about the product.
- Item titles are punchy and benefit-led in her language ("Your Couch Stops Greeting People At The Door"), never feature labels.
- Don't push heavy fear on an exhausted audience: too much negative psychology makes her freeze. Lead with relief, ease and identity.
- Real, imperfect phone photos of real homes and real people (no studio models or stock), so it reads like social proof.
- No brand frameworks copied: build it from THIS avatar, THIS ad and her words."""


def write(d):
    h = d.get('headline') or {}
    words = int(d.get('words') or (2600 if d['kind'] == 'advertorial' else 1500))
    hand = d.get('style') == 'handoff'
    if d['kind'] == 'advertorial':
        adv = [(k, t, funnel.HANDOFF_ADV_LEAD if k == 'lead' else how) for k, t, how in ADV_SECTIONS if not hand or k in funnel.HANDOFF_ADV_KEYS]
        secs = '\n'.join(f'- {k}: {t}. {how}' for k, t, how in adv)
        shape = f"""SECTIONS (write every one, in this order; the advertorial pyramid: each one must be caused by the one before it and its last
line must pull into the next; if one fails, everything below it is wasted):
{secs}
SUBHEADS: give each section (except lead and story) a short editorial subhead that teases the next part (curiosity, not a label).
LENGTH: about {words} words of body copy (stay within 10%; cut before you add)."""
        schema = '"sections": [{"key": "lead", "subhead": "", "text": "...", "image": "image idea or empty"}, ...one per key...]'
    else:
        n = int(d.get('items') or 7)
        if hand:
            shape = funnel.LOCKS + '\n' + funnel.HANDOFF_LIST.format(n=n, words=min(words, 120 * n + 150), jobs=funnel.SEVEN_JOBS)
            schema = '"sections": [{"key": "intro", "subhead": "", "text": "...", "image": ""}, {"key": "item1", "subhead": "1. ...", "text": "...", "job": "E", "image": "..."}, ...]'
        hyb = d.get('style') == 'hybrid' or (d.get('awareness') in ('unaware', 'problem') and d.get('style') != 'reasons')
    if d['kind'] != 'advertorial' and not hand:
        root = (', then a root-cause section (key "root_cause": ' + ADV_SECTIONS[2][2] + ' Keep it short, 120-250 words, with a subhead)') if hyb else ''
        shape = f"""{LISTICLE_CRAFT}
SHAPE: an intro (key "intro"){root}, then exactly {n} numbered items (keys "item1".."item{n}"), then the close sections:
{chr(10).join(f'- {k}: {t}. {how}' for k, t, how in LIST_CLOSE)}
INTRO (120-250 words, no subhead): open on a relatable moment that names her inner state ("If you've ever lit a candle 10 minutes
before someone came over..."), continue the ad she clicked, qualify her, and promise what the list will show her.
Each item: the subhead is "N. Title" (a punchy benefit-led title in her words), then 50-140 words, and an image idea. Product-led
items only after the root cause is clear. The last item is the risk-free guarantee.
LENGTH: about {words} words of body copy."""
        schema = '"sections": [{"key": "intro", "subhead": "", "text": "...", "image": ""}, {"key": "item1", "subhead": "1. ...", "text": "...", "image": "..."}, ...]'
    prompt = f"""You are Zakaria, a world-class direct-response copywriter. Write the full {d['kind']} for Celani.
{_ctxblock(d)}
{_setup(d)}
THE HEADLINE ECOSYSTEM HE PICKED (the page opens on it; the lead continues its loop):
HEADLINE: {h.get('headline', '')}
SUBHEADLINE: {h.get('sub', '')}
HERO IMAGE: {h.get('hero', '')}
BYLINE: {h.get('byline', '')}
{COPY_BIBLE}
{native.AUTHORITY_RULE}
{PROOF}
REAL REVIEWS (choose by id):
{_review_block()}
RESEARCH (her real words; use her phrasing, never present a Reddit line as a review):
{_research(d)}
{shape}
FORMAT: plain text inside each section, short paragraphs separated by blank lines (\\n\\n), 1-3 sentences each. No markdown, no emojis,
digits for numbers, no em dashes. CTA lines say what happens next in plain words ("See how Celani works", "Get Celani with the 3 free gifts"), never imply stock or a deadline.
BEFORE REPLYING: read it as a tired 60-year-old at midnight; wherever she would get bored, confused, feel sold to or doubt a claim, fix it.
Also give 3 CTA button labels (soft and honest, e.g. "See how Celani works"; never "still available" or anything that implies stock or a deadline), and a list of claims that need substantiation.
Reply JSON only: {{"title": "internal title", {schema}, "review_ids": [3 ids], "cta_labels": ["..."], "substantiation": [{{"claim": "...", "proof": "..."}}]}}"""
    r = llm.copy(prompt + __import__('learnings').block('page'), 0.85, d.get('model') or 'auto')
    secs = [s for s in r.get('sections', []) if isinstance(s, dict) and s.get('text')]
    out = dict(title=r.get('title') or h.get('headline', ''), sections=_clean(secs), review_ids=[int(x) for x in r.get('review_ids', []) if str(x).isdigit()][:3],
               cta_labels=_clean(r.get('cta_labels') or [])[:3], substantiation=r.get('substantiation') or [], model=r.get('_model'), t=time.time())
    if hand:   # 11-12: Kevin's edit pass + stock-phrase/copied-line check, same as the Native tab
        import natfw
        out, cut = natfw.kevin_pass(dict(out, beats=out['sections']), d.get('model') or 'auto')
        out, probs = natfw.repair(out, d.get('model') or 'auto')
        out.pop('beats', None)
        out['kevin_cut_words'] = cut
    if d['kind'] == 'listicle':
        for s in out['sections']:
            if s.get('subhead'):
                s['subhead'] = funnel.caps(s['subhead'])
    out['words'] = sum(len(s['text'].split()) for s in out['sections'])
    return out


def _page_view(page):
    """the sections as the reader sees them, real reviews included"""
    revs = {r['n']: r for r in _reviews()}
    out = []
    for s in page['sections']:
        x = dict(key=s['key'], subhead=s.get('subhead'), text=s['text'])
        if s['key'] == 'proof':
            x['real_reviews_shown_below'] = [f"{revs[i]['text']} ({revs[i]['name']})" for i in page.get('review_ids') or [] if i in revs]
        out.append(x)
    return out


def rewrite(d, key, note):
    page = d['page']
    sec = next((s for s in page['sections'] if s['key'] == key), None)
    if not sec:
        raise HTTPException(404, 'no such section')
    prompt = f"""Rewrite ONE section of this {d['kind']} for Celani. Keep it congruent with the sections around it.
{_ctxblock(d)}
{_setup(d)}
{COPY_BIBLE}
{PROOF}
THE WHOLE PAGE (for context):
{json.dumps(_page_view(page), ensure_ascii=False)[:24000]}
SECTION TO REWRITE: {key}
BENSON'S NOTE: {note or '(make it hit harder, more specific, more in her words)'}
{('LISTICLE REASON RULES: ' + funnel.HANDOFF_LIST.split('ORDER (adapt')[0]) if d['kind'] == 'listicle' else ''}
Plain words, digits for numbers, no em dashes, short paragraphs separated by blank lines.
Reply JSON only: {{"subhead": "...", "text": "...", "image": "image idea or empty"}}"""
    r = llm.copy(prompt, 0.85, 'native_edit')
    out = _clean({k: r.get(k) for k in ('subhead', 'text', 'image') if r.get(k) is not None}) | {'model': r.get('_model')}
    if d['kind'] == 'listicle' and out.get('subhead') and key.startswith('item'):
        out['subhead'] = funnel.caps(out['subhead'])
    return out


def check(d):
    page = d['page']
    prompt = f"""Run Zakaria's FINAL SANITY CHECK on this {d['kind']} before it ships. Be strict and specific; quote the lines.
{_setup(d)}
THE HEADLINE: {json.dumps(d.get('headline') or {}, ensure_ascii=False)}
THE PAGE: {json.dumps(_page_view(page), ensure_ascii=False)[:30000]}
(The real reviews shown in the proof section are inserted word for word from Celani's review file: they are real, not invented.)
Checklist (answer each PASS / WEAK / FAIL with the evidence and the exact fix):
1 written for ONE reader with one pain, one goal, one action
2 a tired, stressed, half-scrolling reader still gets it (processing fluency, short lines, plain words)
3 the headline and first 3 lines hit, and continue the ad she clicked (congruence)
4 the emotional shift is obvious from start to CTA
5 the cost of doing nothing is real (loss aversion through her story, not generic fear)
6 System 1 first: emotional and human before logical
7 Self-Determination: she feels seen, capable and in control (no pressure)
8 COM-B: she understands it, can get it today, cares enough to act now
9 Narrative identity: she can see herself in the story
10 a villain takes the blame off her
11 future pacing: she feels what success looks like for HER
12 the root cause makes everything she lived make sense, with one simple analogy
13 the mechanism clicks instantly and fixes exactly that root cause
14 the product reveal feels like confirmation, not a pitch; the tone never turns into a landing page
15 the close: real proof, price framed against what she already wasted, real urgency only, the guarantee clear
16 would YOU stop scrolling for this, or is it boring, safe or overwritten?
17 SPECIFICITY (masterclass): every claim has a number, time, scene, person, process or comparison from her story; nothing says amazing, fast, effective, game changer or life changing
18 OPEN LOOPS + BUCKET BRIGADES keep her sliding: a loop opens before the last closes; short bridges at the transitions
19 SENSORY: passes the camera test; the smell is named exactly and the after is felt (sight, touch, sound, smell, body)
20 TRUST: a damaging admission (a real limitation) appears before the close; rhythm mixes short punches with longer lines; zero copywriter voice
Then list the sections to fix, by key, with a one-line instruction each.
Reply JSON only: {{"items": [{{"n": 1, "check": "...", "verdict": "PASS|WEAK|FAIL", "evidence": "...", "fix": "..."}}], "fix_sections": [{{"key": "...", "note": "..."}}], "verdict": "ship|fix first", "summary": "..."}}"""
    r = llm.copy(prompt, 0.4, 'native_edit')
    r['t'] = time.time()
    return r


# ---------------- images (Kie Nano Banana, same as the Native tab) ----------------
IMG_SUFFIX = native.IMG_SUFFIX


def _product_url():
    import ugc
    c = next((c for c in ugc.load() if c.get('kind') == 'product' and c.get('file') and 'celani' in c.get('name', '').lower()), None)
    return f"{ugc.base()}/pub/cast/{c['file']}" if c else ''


PRODUCT_SUFFIX = (IMG_SUFFIX.split(' No products,')[0] + ' The handheld sprayer in this image is the Celani Odor Gun copied EXACTLY from the '
                  'reference image (same white body, shape, blue light ring, label and clear bottle; never redesigned, no other brand name on '
                  'it). Any mist it puts out is a soft fine haze, never a wet stream, surfaces never look wet.')


def _img_run(sid, k, prompt, aspect):
    IMGRUN.add((sid, k))
    try:
        prod = bool(re.search(r'celani|odor gun|the gun|sprayer|mist', prompt, re.I)) and _product_url()
        tid = drama_api._kie('/api/v1/jobs/createTask', dict(model='nano-banana-pro', input=dict(
            prompt=native.clean_prompt(prompt) + (PRODUCT_SUFFIX if prod else IMG_SUFFIX), image_input=[prod] if prod else [],
            aspect_ratio=aspect, resolution='1K', output_format='png')))['taskId']
        update(sid, lambda x: x['images'][k].update(task=tid))
        t0 = time.time()
        while time.time() - t0 < 1200:
            r = drama_api._kie('/api/v1/jobs/recordInfo?taskId=' + tid) or {}
            if r.get('state') == 'success':
                rj = json.loads(r.get('resultJson') or '{}')
                url = (rj.get('resultUrls') or [None])[0]
                usd = float(r.get('creditsConsumed') or 0) * drama_api.KIE_USD_PER_CREDIT
                fn = f'img_{k}.png'
                urllib.request.urlretrieve(url, f'{PDIR}/{sid}/{fn}')
                drama_api._ctx['spend']('kie', usd, r.get('creditsConsumed') or 0, f'presell image {sid}')
                update(sid, lambda x: x['images'][k].update(state='done', file=fn, usd=round(usd, 3)))
                return
            if r.get('state') == 'fail':
                raise RuntimeError(r.get('failMsg') or 'Kie task failed')
            time.sleep(5)
        raise RuntimeError('timed out')
    except Exception as e:
        update(sid, lambda x: x['images'][k].update(state='failed', error=str(e)[:300]))
    finally:
        IMGRUN.discard((sid, k))


def image_prompt(d, slot, idea):
    prompt = f"""Turn this image idea for a Celani {d['kind']} into one image-generation prompt.
PAGE CONTEXT: {json.dumps(d.get('headline') or {}, ensure_ascii=False)}
SLOT: {slot}. IDEA: {idea}
{native.PHOTO_RULE}
Advertorial images look like real phone photos a reader trusts (the problem scene, the moment, a real home), never a polished ad.
No text in the image. {'The Celani Odor Gun MAY appear when the reason is about using it (a hand holding it, the fine mist sinking into a cushion, a hand pressing a barely damp cushion): say "the Celani Odor Gun" so the real product photo is used as the reference. A side-by-side comparison is two photos next to each other with no labels. For a faces slot: a natural grid-like collage of 6 different real-looking 55-75 year old pet owners at home with their dogs or cats.' if d.get('style') == 'handoff' else 'The Celani gun is never drawn by the AI (use the real product photos for product shots).'}
Reply JSON only: {{"prompt": "starts with \\"A naturally captured casual smartphone photo\\" ..."}}"""
    return llm.copy(prompt, 0.8, 'gemini').get('prompt') or idea


# ---------------- HTML export (GemPages / Shopify Custom HTML ready, scoped under .cxp) ----------------
CSS = """
.cxp{--ink:#1b1d21;--mute:#6b7078;--line:#e7e3dc;--acc:#c0392b;--cta:#1a7f4b;--bg:#fff;font-family:Georgia,'Times New Roman',serif;color:var(--ink);background:var(--bg);line-height:1.6;font-size:19px}
.cxp *{box-sizing:border-box}.cxp img{max-width:100%;height:auto;display:block;border-radius:6px}
.cxp .cxp-top{background:#f6f3ee;border-bottom:1px solid var(--line);font:600 12px/1.4 Arial,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:var(--mute);padding:10px 16px;text-align:center}
.cxp .cxp-w{max-width:720px;margin:0 auto;padding:20px 16px 120px}
.cxp .cxp-cat{font:700 12px Arial,sans-serif;letter-spacing:.1em;text-transform:uppercase;color:var(--acc)}
.cxp h1{font:800 clamp(28px,6vw,40px)/1.15 Georgia,serif;margin:8px 0 12px}
.cxp .cxp-sub{font-size:20px;color:#3d4047;margin:0 0 14px}
.cxp .cxp-by{font:13px Arial,sans-serif;color:var(--mute);border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:8px 0;margin-bottom:18px}
.cxp h2{font:800 25px/1.25 Georgia,serif;margin:34px 0 10px}
.cxp p{margin:0 0 16px}.cxp figure{margin:18px 0}
.cxp .cxp-n{display:inline-block;background:var(--acc);color:#fff;font:800 18px Arial,sans-serif;border-radius:50%;width:36px;height:36px;line-height:36px;text-align:center;margin-right:8px}
.cxp .cxp-rev{border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:12px 0;background:#fcfbf8;font-size:17px}
.cxp .cxp-stars{color:#f4b400;letter-spacing:2px;font-size:16px}.cxp .cxp-rev b{font:700 14px Arial,sans-serif}
.cxp .cxp-btn{display:block;text-align:center;background:var(--cta);color:#fff!important;text-decoration:none;font:800 19px Arial,sans-serif;padding:17px 18px;border-radius:10px;margin:22px 0;box-shadow:0 4px 0 #125c36}
.cxp .cxp-offer{border:2px dashed var(--cta);border-radius:12px;padding:16px;margin:20px 0;background:#f3fbf6}
.cxp .cxp-g{display:flex;gap:12px;align-items:center;border:1px solid var(--line);border-radius:12px;padding:14px;margin:18px 0}
.cxp .cxp-g .seal{flex:0 0 64px;height:64px;border-radius:50%;background:var(--cta);color:#fff;font:800 13px/1.1 Arial,sans-serif;display:flex;align-items:center;justify-content:center;text-align:center}
.cxp details{border-bottom:1px solid var(--line);padding:12px 0}.cxp summary{font:700 17px Arial,sans-serif;cursor:pointer}
.cxp .cxp-stick{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid var(--line);padding:10px 14px;z-index:50;display:flex;justify-content:center}
.cxp .cxp-stick a{max-width:560px;width:100%;margin:0}
@media(max-width:600px){.cxp{font-size:18px}.cxp h2{font-size:22px}}
"""


def _paras(t):
    return ''.join(f'<p>{H.escape(p.strip()).replace(chr(10), "<br>")}</p>' for p in re.split(r'\n\s*\n', t or '') if p.strip())


def _img_url(d, file, base):
    return f"{base}/pub/pre/{d['tok']}/{file}"


def render(d, base='', in_shopify=False, media_map=None):
    if d.get('design') in ('hacks', 'insider'):        # 11-12 Benson's designs (funnel.py)
        imgs = {v.get('slot'): v for v in (d.get('images') or {}).values() if v.get('state') == 'done' and v.get('use')}
        def media_of(slot):
            if media_map is not None:
                return media_map.get(slot)
            v = imgs.get(slot)
            if not v:
                return None
            return dict(img=_img_url(d, v['file'], base), vid=_img_url(d, v['loop'], base) if v.get('loop') else None)
        prod = (media_map or {}).get('_product', {}).get('img') if media_map is not None else _product_url()
        return funnel.render(d, media_of, d.get('pdp') or PDP, prod or '', in_shopify)
    page = d.get('page') or {}
    h = d.get('headline') or {}
    link = d.get('pdp') or PDP
    labels = page.get('cta_labels') or ['See how Celani works']
    imgs = {v.get('slot'): v for v in (d.get('images') or {}).values() if v.get('state') == 'done' and v.get('use')}
    def fig(slot):
        v = imgs.get(slot)
        return f'<figure><img src="{_img_url(d, v["file"], base)}" alt="" loading="lazy"></figure>' if v else ''
    revs = {r['n']: r for r in _reviews()}
    out = [f'<div class="cxp"><style>{CSS}</style>',
           f'<div class="cxp-top">{H.escape(d.get("masthead") or "Home & Health Report")}</div><div class="cxp-w">',
           f'<div class="cxp-cat">{H.escape(d.get("category") or ("Home" if d["kind"] == "advertorial" else "Pet Owners"))}</div>',
           f'<h1>{H.escape(h.get("headline", page.get("title", "")))}</h1>',
           f'<p class="cxp-sub">{H.escape(h.get("sub", ""))}</p>' if h.get('sub') else '',
           f'<div class="cxp-by">{H.escape(h.get("byline") or "")} &middot; <span class="cxp-date"></span></div>',
           fig('hero')]
    cta_i = 0
    for s in page.get('sections', []):
        k = s['key']
        sub = s.get('subhead') or ''
        if k.startswith('item'):
            m = re.match(r'\s*(\d+)[.)]\s*(.*)', sub)
            num, title = (m.group(1), m.group(2)) if m else (k[4:], sub)
            out.append(f'<h2><span class="cxp-n">{H.escape(num)}</span>{H.escape(title)}</h2>')
        elif sub:
            out.append(f'<h2>{H.escape(sub)}</h2>')
        out.append(fig(k))
        if k == 'faq':
            for qa in re.split(r'\n\s*\n', s['text']):
                m = re.match(r'\s*Q:\s*(.+?)\s*\n\s*A:\s*(.+)', qa, re.S)
                if m:
                    out.append(f'<details><summary>{H.escape(m.group(1))}</summary>{_paras(m.group(2))}</details>')
            continue
        body = _paras(s['text'])
        if k == 'offer':
            body = f'<div class="cxp-offer">{body}</div>'
        if k == 'guarantee':
            body = f'<div class="cxp-g"><div class="seal">30-DAY<br>MONEY<br>BACK</div><div>{body}</div></div>'
        out.append(body)
        if k == 'proof':
            for rid in page.get('review_ids') or []:
                r = revs.get(rid)
                if r:
                    out.append(f'<div class="cxp-rev"><div class="cxp-stars">&#9733;&#9733;&#9733;&#9733;&#9733;</div><p>{H.escape(r["text"])}</p><b>{H.escape(r["name"])}</b></div>')
        if k in ('reveal', 'offer', 'close') or (k.startswith('item') and k == f"item{max(1, len([x for x in page.get('sections', []) if x['key'].startswith('item')]) // 2)}"):
            out.append(f'<a class="cxp-btn" href="{H.escape(link)}">{H.escape(labels[cta_i % len(labels)])} &rarr;</a>')
            cta_i += 1
    out.append(f'</div><div class="cxp-stick"><a class="cxp-btn" href="{H.escape(link)}">{H.escape(labels[0])} &rarr;</a></div>')
    out.append("<script>(function(){var e=document.querySelectorAll('.cxp-date'),d=new Date();e.forEach(function(x){x.textContent=d.toLocaleDateString('en-US',{month:'long',day:'numeric',year:'numeric'})})})()</script></div>")
    return '\n'.join(x for x in out if x)


# ---------------- routes ----------------
def _new(b):
    kind = b.get('kind') if b.get('kind') in ('advertorial', 'listicle') else 'advertorial'
    sid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    d = dict(id=sid, kind=kind, tok=secrets.token_urlsafe(12), t=time.time(), images={}, history=[])
    return d


FIELDS = ('design', 'native_id', 'avatar', 'focus', 'concept_id', 'style', 'awareness', 'ad_text', 'offer', 'pdp', 'words', 'items', 'model', 'masthead', 'category')


@router.put('/api/pre/read_ad')
async def read_ad(req: Request):
    """11-11 Benson: upload the ad (static image, video, or a native ad screenshot) and get its exact headline + angle back
    for the 'ad that sends traffic here' box"""
    _ctx['need'](req)
    ct = (req.headers.get('content-type') or '').split(';')[0].strip().lower()
    kind = req.query_params.get('kind') or ('video' if ct.startswith('video') else 'static')
    data = await req.body()
    if ct.startswith('text/'):   # 11-11: a .txt of the ad copy (native ad body, primary text, script)
        import asyncio, llm
        body = data.decode('utf-8', 'replace').strip()[:20000]
        if not body:
            raise HTTPException(400, 'the text file is empty')
        tk = 'native ad (its text)' if kind == 'native' else 'video ad (its script)' if kind == 'video' else 'ad (its copy as text)'
        r = await asyncio.to_thread(llm.copy, READ_AD.format(kind=tk) + '\nFor text, "headline" is the title or first line exactly as written, '
                                    '"other_text" is only the next 2 or 3 lines, "visual" is empty unless the text describes the image.\n\nTHE AD:\n<<<\n' + body + '\n>>>', 0.2)
        r = {k: v for k, v in (r or {}).items() if not k.startswith('_')}
        r['kind'] = kind
        return dict(read=r, text=ad_summary(r))
    if not (ct.startswith('image/') or ct.startswith('video/')):
        raise HTTPException(400, 'upload an image (png/jpg), a video (mp4) or a .txt of the copy')
    if len(data) > 300 * 1024 * 1024:
        raise HTTPException(400, 'file too big (300 MB max)')
    tmp = f'/tmp/readad_{uuid.uuid4().hex[:8]}' + ('.mp4' if ct.startswith('video') else '.img')
    open(tmp, 'wb').write(data)
    try:
        prompt = READ_AD.format(kind='video ad' if ct.startswith('video') else ('native ad (a screenshot)' if kind == 'native' else 'static image ad'))
        if ct.startswith('video'):
            if not _ctx.get('video'):
                raise HTTPException(500, 'video reading is not set up')
            import asyncio
            txt = await asyncio.to_thread(_ctx['video'], tmp, prompt)
        else:
            import asyncio
            txt = await asyncio.to_thread(_gem_image, tmp, ct, prompt)
        r = scriptgen._loads(txt)
        if kind == 'native':
            r['kind'] = 'native'
        return dict(read=r, text=ad_summary(r))
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


@router.post('/api/pre/new')
async def r_new(req: Request):
    _need(req)
    b = await req.json()
    if not b.get('avatar') or not (b.get('focus') or '').strip():
        raise HTTPException(400, 'pick a concept (or a research avatar and a brief) first')
    d = _new(b)
    d.update({k: b.get(k) for k in FIELDS if b.get(k) is not None})
    d['avatar_name'] = native._avatar_name(d['avatar'])
    save(d)
    return _bg(sid := d['id'], 'headlines', lambda: headlines(load(sid)), lambda x, r: x.update(headlines=r))


@router.post('/api/pre/{sid}/setup')
async def r_setup(req: Request, sid: str):
    _need(req)
    b = await req.json()
    return update(sid, lambda x: x.update({k: b.get(k) for k in FIELDS if b.get(k) is not None}))


@router.post('/api/pre/{sid}/headlines')
async def r_heads(req: Request, sid: str):
    _need(req)
    return _bg(sid, 'headlines', lambda: headlines(load(sid)), lambda x, r: x.update(headlines=r))


@router.post('/api/pre/{sid}/write')
async def r_write(req: Request, sid: str):
    """pick a headline ecosystem (or send an edited one) and write the whole page in the background"""
    _need(req)
    b = await req.json()
    h = b.get('headline')
    if not (h or {}).get('headline'):
        raise HTTPException(400, 'pick or write a headline first')
    update(sid, lambda x: x.update(headline=h, **{k: b.get(k) for k in FIELDS if b.get(k) is not None}))
    def fn():
        d = load(sid)
        if d['kind'] == 'listicle':
            d['_listicle_rules'] = LISTICLE_RULES
        return write(d)
    def apply(x, r):
        if x.get('page'):
            x.setdefault('history', []).append(dict(t=time.time(), label='Before rewrite', page=x['page']))
        x['page'] = r
        x.pop('check', None)
    return _bg(sid, 'write', fn, apply)


@router.post('/api/pre/{sid}/save')
async def r_save(req: Request, sid: str):
    """the page's own edits: headline fields and section text/subheads"""
    _need(req)
    b = await req.json()
    def fn(x):
        if b.get('headline'):
            x['headline'] = b['headline']
        if b.get('sections') and x.get('page'):
            by = {s['key']: s for s in b['sections']}
            for s in x['page']['sections']:
                if s['key'] in by:
                    s.update({k: native.plainify(by[s['key']].get(k)) for k in ('subhead', 'text') if by[s['key']].get(k) is not None})
            x['page']['words'] = sum(len(s['text'].split()) for s in x['page']['sections'])
        if b.get('cta_labels') and x.get('page'):
            x['page']['cta_labels'] = [native.plainify(str(t))[:60] for t in b['cta_labels']][:4]
        if b.get('review_ids') is not None and x.get('page'):
            x['page']['review_ids'] = [int(i) for i in b['review_ids']][:3]
        for k in FIELDS:
            if b.get(k) is not None:
                x[k] = b[k]
    out = update(sid, fn)
    _el = [str(s.get('text') or '') for s in (b.get('sections') or []) if isinstance(s, dict)]
    _el += [v for v in (b.get('headline') or {}).values() if isinstance(v, str)] if isinstance(b.get('headline'), dict) else []
    if _el:                                              # 11-13 edit learning
        __import__('threading').Thread(target=__import__('editlearn').user_saved, args=((load(sid) or {}).get('kind', 'advertorial'), _el), daemon=True).start()
    return out


@router.post('/api/pre/{sid}/rewrite')
async def r_rewrite(req: Request, sid: str):
    _need(req)
    b = await req.json()
    key = b.get('key')
    def apply(x, r):
        x.setdefault('history', []).append(dict(t=time.time(), label=f'Before rewriting {key}', page=json.loads(json.dumps(x['page']))))
        for s in x['page']['sections']:
            if s['key'] == key:
                s.update({k: v for k, v in r.items() if k in ('subhead', 'text', 'image')})
        x['page']['words'] = sum(len(s['text'].split()) for s in x['page']['sections'])
    return _bg(sid, 'rewrite', lambda: rewrite(load(sid), key, b.get('note', '')), apply)


@router.post('/api/pre/{sid}/check')
async def r_check(req: Request, sid: str):
    _need(req)
    return _bg(sid, 'check', lambda: check(load(sid)), lambda x, r: x.update(check=r))


@router.post('/api/pre/{sid}/fixall')
async def r_fixall(req: Request, sid: str):
    """rewrite every section the sanity check flagged, one after another"""
    _need(req)
    d = load(sid)
    fixes = (d.get('check') or {}).get('fix_sections') or []
    if not fixes:
        raise HTTPException(400, 'run the check first (nothing flagged)')
    def fn():
        out = []
        for f in fixes[:8]:
            try:
                out.append((f['key'], rewrite(load(sid), f['key'], f.get('note', ''))))
            except Exception:
                pass
        return out
    def apply(x, r):
        x.setdefault('history', []).append(dict(t=time.time(), label='Before fixing the check', page=json.loads(json.dumps(x['page']))))
        for key, v in r:
            for s in x['page']['sections']:
                if s['key'] == key:
                    s.update({k: v2 for k, v2 in v.items() if k in ('subhead', 'text', 'image')})
        x['page']['words'] = sum(len(s['text'].split()) for s in x['page']['sections'])
        x['check'] = dict(x.get('check') or {}, fixed=True)
    return _bg(sid, 'fixall', fn, apply)


@router.post('/api/pre/{sid}/restore/{i}')
async def r_restore(req: Request, sid: str, i: int):
    _need(req)
    def fn(x):
        h = x.get('history') or []
        if not 0 <= i < len(h):
            raise HTTPException(404)
        cur = x.get('page')
        x['page'] = h[i]['page']
        h.append(dict(t=time.time(), label='Before restoring a version', page=cur))
    return update(sid, fn)


@router.post('/api/pre/{sid}/image')
async def r_image(req: Request, sid: str):
    """generate one image for a slot (hero or a section key); the page shows the cost first"""
    _need(req)
    b = await req.json()
    d = load(sid)
    slot = b.get('slot') or 'hero'
    idea = (b.get('prompt') or '').strip()
    if not idea:
        raise HTTPException(400, 'no image idea for this slot')
    prompt = idea if idea.lower().startswith('a naturally captured') else image_prompt(d, slot, idea)
    k = str(int(time.time() * 1000)) + uuid.uuid4().hex[:3]
    def fn(x):
        for v in x['images'].values():
            if v.get('slot') == slot:
                v['use'] = False
        x['images'][k] = dict(slot=slot, state='generating', prompt=prompt, aspect=b.get('aspect') or '4:3', use=True, t=time.time())
    update(sid, fn)
    IMGRUN.add((sid, k))
    threading.Thread(target=_img_run, args=(sid, k, prompt, b.get('aspect') or '4:3'), daemon=True).start()
    return load(sid)


@router.post('/api/pre/{sid}/image/{k}/use')
async def r_img_use(req: Request, sid: str, k: str):
    _need(req)
    def fn(x):
        slot = x['images'][k]['slot']
        for v in x['images'].values():
            if v.get('slot') == slot:
                v['use'] = False
        x['images'][k]['use'] = True
    return update(sid, fn)


@router.post('/api/pre/{sid}/image/{k}/drop')
async def r_img_drop(req: Request, sid: str, k: str):
    """11-12 Benson: take an image off the page (kept in the history, just not used)"""
    _need(req)
    def fn(x):
        slot = x['images'][k]['slot']
        for v in x['images'].values():
            if v.get('slot') == slot:
                v['use'] = False
    return update(sid, fn)


@router.get('/api/pre/{sid}/preview', response_class=HTMLResponse)
def r_preview(req: Request, sid: str):
    _need(req)
    d = load(sid)
    return '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body style="margin:0">' + render(d, '') + '</body>'


@router.get('/api/pre/{sid}/export')
def r_export(req: Request, sid: str, fmt: str = 'html'):
    """html: one block to paste into GemPages Custom Code or a Shopify Custom HTML section; md: the copy as text"""
    _need(req)
    d = load(sid)
    base = str(req.base_url).rstrip('/').replace('http://', 'https://')
    name = re.sub(r'[^A-Za-z0-9]+', '-', ((d.get('headline') or {}).get('headline') or d['kind']))[:60].strip('-')
    if fmt == 'md':
        p = d.get('page') or {}
        h = d.get('headline') or {}
        revs = {r['n']: r for r in _reviews()}
        t = [f"# {h.get('headline', '')}", h.get('sub', ''), f"_{h.get('byline', '')}_", '']
        for s in p.get('sections', []):
            if s.get('subhead'):
                t.append('## ' + s['subhead'])
            t.append(s['text'])
            if s['key'] == 'proof':
                t += [f'> "{revs[i]["text"]}" ({revs[i]["name"]})' for i in p.get('review_ids', []) if i in revs]
            t.append('')
        body, mt, fn = '\n\n'.join(t), 'text/markdown', f'{d["kind"]}-{name}.md'
    else:
        body, mt, fn = render(d, base), 'text/html', f'{d["kind"]}-{name}.html'
    return HTMLResponse(body, media_type=mt, headers={'Content-Disposition': f'attachment; filename="{fn}"'})


@router.get('/pub/pre/{tok}/{fn}')
def r_pub(tok: str, fn: str):
    """public image links for exported pages (unguessable per-page token); upload them to Shopify Files for production"""
    for sid in os.listdir(PDIR):
        try:
            d = json.load(open(_p(sid)))
        except Exception:
            continue
        if d.get('tok') == tok:
            p = f'{PDIR}/{sid}/{os.path.basename(fn)}'
            if os.path.exists(p):
                return FileResponse(p)
    raise HTTPException(404)


@router.get('/api/pre/{sid}/file/{fn}')
def r_file(req: Request, sid: str, fn: str):
    _need(req)
    p = f'{PDIR}/{os.path.basename(sid)}/{os.path.basename(fn)}'
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


@router.get('/api/pre')
def r_list(req: Request, kind: str = ''):
    _need(req)
    out = []
    for sid in sorted(os.listdir(PDIR), reverse=True):
        try:
            d = load(sid)
        except Exception:
            continue
        if kind and d.get('kind') != kind:
            continue
        out.append(dict(id=sid, kind=d['kind'], title=(d.get('headline') or {}).get('headline') or (d.get('focus') or '')[:60],
                        words=(d.get('page') or {}).get('words'), avatar=d.get('avatar_name')))
        if len(out) >= 40:
            break
    return out


@router.get('/api/pre/meta')
def r_meta(req: Request):
    _need(req)
    return dict(designs={k: v['name'] for k, v in funnel.DESIGNS.items()}, loop_usd=funnel.LOOP_USD, shopify=bool(funnel._token()),
                styles=STYLES, offer=OFFER_DEFAULT, pdp=PDP, img_est=IMG_EST, claude=llm.has_claude(),
                adv_sections=[dict(key=k, title=t) for k, t, _ in ADV_SECTIONS], reviews=len(_reviews()))


def busy():
    return [dict(id=s, state='writing') for s in RUNNING] + [dict(id=f'{s}/{k}', state='image') for s, k in IMGRUN] + \
        [dict(id=f'{s}/{k}', state='loop') for s, k in LOOPRUN]


# ---------------- 11-12 funnel maxxing: native in, loops, publish ----------------
@router.get('/api/pre/natives')
def r_natives(req: Request):
    """finished native ads from the Native tab, newest first, to drop into this tab"""
    _need(req)
    out = []
    for f in os.listdir(native.NDIR):
        try:
            x = json.load(open(native._p(f)))
        except Exception:
            continue
        a = x.get('ad') or {}
        if a.get('copy'):
            out.append(dict(id=x['id'], t=x.get('t') or 0, title=(a.get('title') or a['copy'][:60]).strip(), words=a.get('words'),
                            framework=(a.get('framework') or {}).get('name', '')))
    return sorted(out, key=lambda x: -x['t'])[:60]


@router.get('/api/pre/natives/{nid}')
def r_native_one(req: Request, nid: str):
    _need(req)
    x = native.load(nid)
    a = x.get('ad') or {}
    return dict(id=nid, avatar=x.get('avatar'), focus=x.get('focus'), concept_id=x.get('concept_id') or '',
                ad_text='NATIVE AD (full copy, she read all of it and clicked the link at the end):\n' + (a.get('copy') or ''))


LOOPRUN = set()


@router.post('/api/pre/{sid}/image/{k}/loop')
async def r_loop(req: Request, sid: str, k: str):
    """turn a finished image into a looping clip that plays like a GIF (~$0.2, Kie Wan 3.0 480P)"""
    _need(req)
    b = await req.json()
    d = load(sid)
    v = (d.get('images') or {}).get(k)
    if not v or v.get('state') != 'done':
        raise HTTPException(400, 'make the image first')
    import ugc
    url = f"{ugc.base()}/pub/pre/{d['tok']}/{v['file']}"
    update(sid, lambda x: x['images'][k].update(loop_state='making', loop_error=None))
    def run():
        LOOPRUN.add((sid, k))
        try:
            r = funnel.make_loop(drama_api._kie, drama_api._ctx['spend'], url, f'{PDIR}/{sid}', f'loop_{k}', b.get('motion') or '')
            update(sid, lambda x: x['images'][k].update(loop=r['vid'], gif=r['gif'], loop_usd=r['usd'], loop_state='done'))
        except Exception as e:
            update(sid, lambda x: x['images'][k].update(loop_state='failed', loop_error=str(e)[:300]))
        finally:
            LOOPRUN.discard((sid, k))
    threading.Thread(target=run, daemon=True).start()
    return load(sid)


@router.post('/api/pre/{sid}/image/{k}/noloop')
async def r_noloop(req: Request, sid: str, k: str):
    _need(req)
    return update(sid, lambda x: x['images'][k].update(loop=None, gif=None, loop_state=None))


def publish(sid, log):
    """the /shopify-listicle-builder way: named unpublished build theme (copy of live), never the live theme; media to Shopify Files;
    one section + one page template, base64, one file per mutation, sizes verified; page created; preview link back"""
    import ugc
    d = load(sid)
    if not d.get('page'):
        raise RuntimeError('write the page first')
    base = ugc.base()
    theme_id, main = funnel.build_theme(log)
    mm = {}
    used = {v.get('slot'): (k, v) for k, v in (d.get('images') or {}).items() if v.get('state') == 'done' and v.get('use')}
    for slot, (k, v) in used.items():
        log(f'Uploading the {slot} image to Shopify Files')
        img = funnel.upload_file(f"{base}/pub/pre/{d['tok']}/{v['file']}", f"cx-{sid}-{slot}.png")
        vid = None
        if v.get('loop'):
            log(f'Uploading the {slot} loop')
            try:
                vid = funnel.upload_file(f"{base}/pub/pre/{d['tok']}/{v['loop']}", f"cx-{sid}-{slot}.mp4", 'VIDEO')
            except Exception as e:
                log(f'Loop upload failed, the {slot} image is used instead ({e})')
        mm[slot] = dict(img=img, vid=vid)
    pu = _product_url()
    if pu:
        mm['_product'] = dict(img=funnel.upload_file(pu, 'cx-celani-odor-gun.png'))
    suffix = 'cx-' + re.sub(r'[^a-z0-9]+', '-', sid.lower()).strip('-')
    html = render(d, base, in_shopify=True, media_map=mm)
    log('Writing the section and page template to the build theme')
    funnel.upsert(theme_id, f'sections/{suffix}.liquid', funnel.section_liquid(html, f'Funnel {sid}'))
    funnel.upsert(theme_id, f'templates/page.{suffix}.json',
                  json.dumps(dict(sections={'main': dict(type=suffix, settings={})}, order=['main']), indent=1))
    handle = d.get('handle') or re.sub(r'[^a-z0-9]+', '-', ((d.get('headline') or {}).get('headline') or d['kind']).lower()).strip('-')[:60] + '-' + sid[-4:]
    pg = funnel.gql('query($q: String!) { pages(first: 1, query: $q) { nodes { id handle } } }', dict(q='handle:' + handle))['pages']['nodes']
    if not pg:
        log('Creating the page')
        r = funnel.gql('mutation($p: PageCreateInput!) { pageCreate(page: $p) { page { id handle } userErrors { field message } } }',
                       dict(p=dict(title=(d.get('headline') or {}).get('headline') or 'Celani', handle=handle, templateSuffix=suffix,
                                   isPublished=True, body='')))['pageCreate']
        if r['userErrors']:
            raise RuntimeError(str(r['userErrors']))
    num = theme_id.rsplit('/', 1)[-1]
    return dict(theme=funnel.BUILD_THEME, theme_id=theme_id, live_theme=main['name'], handle=handle, suffix=suffix,
                preview=f'{funnel.STORE}/pages/{handle}?preview_theme_id={num}', live=f'{funnel.STORE}/pages/{handle}', t=time.time())


@router.post('/api/pre/{sid}/publish')
async def r_publish(req: Request, sid: str):
    _need(req)
    if not funnel._token():
        raise HTTPException(400, 'Add the Shopify Admin API token in Settings first.')
    def log(m):
        update(sid, lambda x: x.update(pub_log=(x.get('pub_log') or [])[-12:] + [m]))
    update(sid, lambda x: x.update(pub_log=[]))
    return _bg(sid, 'publish', lambda: publish(sid, log), lambda x, r: x.update(published=r))


@router.get('/api/pre/{sid}')
def r_get(req: Request, sid: str):
    _need(req)
    d = load(sid)
    j = d.get('job') or {}
    if j.get('state') == 'running' and sid not in RUNNING:          # the app restarted mid-job
        d = update(sid, lambda x: x.update(job=dict(j, state='failed', error='Interrupted by an app update. Click the button again.')))
    stale = [k for k, v in (d.get('images') or {}).items() if v.get('state') == 'generating' and (sid, k) not in IMGRUN]
    if stale:
        d = update(sid, lambda x: [x['images'][k].update(state='failed', error='Interrupted by an app update. Generate again.') for k in stale])
    return d


LISTICLE_RULES = ''   # filled from the listicle lesson below
