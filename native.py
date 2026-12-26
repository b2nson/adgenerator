"""Native long-form ads: research diagnosis (Native Ads For Dummies, Phase 1) -> aggressive angles -> a long first-person
blog-style story by a 50+ woman, in the beat structure below -> native image concepts (phone-photo, no text, no product)
built from the competitor native image ads Benson supplied (Uvola, Sofyre, Rosabella, Metabolae, Visiovance, Pipitea...)."""
import os, json, time, uuid, re, threading, urllib.request, asyncio
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse
import scriptgen, drama_api, llm

router = APIRouter()
DATA = os.environ.get('ADGEN_DATA', '/data')
NDIR = DATA + '/native'
os.makedirs(NDIR, exist_ok=True)
IMG_EST = 0.09
LINK = 'https://celani.us/products/celani-odor-gun'
_ctx = {}
_LOCK = threading.Lock()


def init(need):
    _ctx['need'] = need


# ---------------- the frameworks ----------------
PRODUCT = """PRODUCT: the Celani Odor Gun, a cordless handheld nano-mist sprayer (pull the trigger, a fine mist comes out; nothing gets wet,
no scrubbing, no bending over a bucket). It mists an enzyme formula deep into the fabric, and the enzymes break down the odor on a
molecular level (urine, skin flakes, drool, dander), so the smell has nothing to come back from. Gets the smell out for good, even old
spots she gave up on. After: the room smells like nothing. Features (all real, use when they fit): brass nozzle, Deep and Fine mist
settings, a 300 ml tank, USB-C charging, comes with 2 x 240 ml bottles of formula. Works on couches, recliners, rugs, carpet, mattresses, pet beds, curtains, car seats. The blue light on the nozzle
is a spot finder (it helps you see where to spray). Product page link: https://celani.us/products/celani-odor-gun (the EDIT line gives this exact URL as plain text, never a placeholder). Offer: $100 for the Celani Odor Gun with 2 bottles of the enzyme formula, plus a free pet hair brush glove and a pack of activated charcoal bags. Guarantee: 30-day money-back guarantee (she returns the gun; never say "no questions asked")."""

POSITIONING = """POSITIONING (non-negotiable): Celani is NOT a nice-to-have freshener. It is the thing every pet owner over 50 MUST have, like a
smoke detector. Not having it costs her: her friends, her family's visits, her dignity, her energy, her health, her home's value, her
peace of mind. Make the reader feel what the smell is quietly costing her right now, and that doing nothing is the most expensive choice."""

AUDIENCE = """AUDIENCE TRUTHS (Benson's, use them): women 50+ with dogs or cats. Low energy, tired all the time, drained by cleaning that never
ends, often with no one to help (widowed, divorced, kids moved away, husband who won't notice). Often lonely, and the pet IS her
company, but people stopped coming over because of the smell, and she suspects it but nobody will say it. Nose blind in her own home.
Proud, does not want pity, ashamed to ask. Distrusts slick ads, trusts a woman like her who admits doubt and gives specific details."""

STRUCTURE = [
    ('hook', 'Gut-punching hook', 'First 1-3 lines (all that shows before "See more"). A confession, an accusation, or a moment so specific and painful she stops: a scene with a time, place or person, an open loop she must tap to close. No product, no brand, no category, no benefit, never the ending. The next lines delay the answer while raising curiosity.'),
    ('backstory', 'Backstory', 'Who the narrator is (name, age, pet, situation). Who she used to be. Mundane, specific everyday details in her own words, and the people in her life who are affected.'),
    ('lowest_point', 'Inciting incident / lowest point', 'The single visceral, irreversible SCENE where it hit bottom: the comment, the visit that never happened, the moment alone. She can feel it physically. Quiet and specific, never "I decided enough was enough".'),
    ('failed_fixes', 'Everything she tried', 'The failed fixes NAMED, in the order she really tried them, each with how long, how much, and WHY it failed (it sat on top, it covered it, it never reached the cushion). Sarcastic, tired, exact.'),
    ('future_fear', 'Who she is becoming', 'Added from the Uvola winner: she sees her future in someone (her mother, a neighbor, "the cat lady down the street") and is scared.'),
    ('discovery', 'Discovery (the trigger)', 'A specific moment that happens TO her: she meets the person who will explain it (the carpet cleaner at her door for a quote, a neighbor who fosters dogs, a woman in a Facebook group). Concrete scene, time and place. That person hints there is a real reason. She is skeptical. No realization yet.'),
    ('ump', 'Unique mechanism of the problem', 'The person from the discovery EXPLAINS why the smell keeps coming back: it is soaked deep in the fibers and padding and keeps feeding/rotting; sprays and scrubbing only touch the top; plain words, one analogy. She is still taking it in; the realization has not landed yet.'),
    ('revelation', 'Revelation', 'NOW it hits her, caused directly by the explanation she just heard ("That is when it hit me..."): it was never her fault and never about cleaning harder; she was cleaning the wrong layer the whole time. The old belief is the villain. Emotional release (relief, anger at the wasted months). Must come after the explanation, never before it.'),
    ('authority', 'Believable authority gives the solution', 'The same discovery person (see AUTHORITY RULE) tells her what actually fixes it.'),
    ('ums', 'Unique mechanism of the solution', 'How the enzyme nano-mist works (enzymes break down the odor on a molecular level), in her words, with an analogy. The product is named HERE for the first time (well past the middle of the post), casually, as a discovery, in the same voice; her own doubts about it come up and get answered as she convinces herself.'),
    ('social_proof', 'Social proof', 'SHORT: 3 to 5 lines. Right after the mechanism, while she is still deciding: people IN HER OWN STORY who already '
     'use it say what it did for them, casually, the way a friend talks ("I don\'t hold my nose when I walk in anymore", "I got one for my mom '
     'too, she can\'t be scrubbing at her age"): the authority character, her friend, a sister, a neighbor. Real-sounding, specific, short. '
     'Never invented customer reviews, star ratings or "people online said". The beat ends with her ordering it.'),
    ('timeline', 'Her own experience', 'What it was like for HER once it arrived, as her personal story, not a timeline: NO day counts, no "Day 1 / '
     'week 2" markers, no dated list. Pick up straight from the moment she ordered it (her doubt, trying it the first time), then 2 or 3 specific '
     'personal moments in her own house with her own pets and things (the couch, the cat bed, the corner she always smelled, coming home '
     'and not getting hit at the door), how she felt each time, honest and modest (not instant, not perfect). It builds quietly toward the '
     'Sell the dream beat and its last line leads straight into it.'),
    ('dream', 'Sell the dream', 'The payoff scene and the emotional peak: SOMEONE ELSE NOTICES and says it out loud (a daughter, a friend, a grandkid, a neighbor), people back in her home, the couch she sits on proudly. Emotional, specific.'),
    ('risk_reversal', 'Organic risk reversal', 'The 30-day money-back guarantee as something she checked before ordering, said the way a friend would, plus "what do you have to lose".'),
    ('cta', 'Soft CTA', 'Like the Uvola winner: "EDIT: so many of you asked what I use, here is the link" style, with loss aversion (what another month of waiting costs her) and urgency only in her voice ("the free gifts were still on when I ordered"), then a short P.S. stack that handles '
                         'the top objections (price, "my house doesn\'t smell", "I tried enzyme sprays", "I\'m too tired to clean more").'),
]

VOICE = """VOICE: written like a real 50+ woman's personal blog / Facebook post, not an ad. First person, plain words, run-on honesty, short
punchy lines mixed with longer ones, occasional ALL CAPS for emphasis, specific numbers and brand-free
everyday details (the Tuesday, the casserole dish, the recliner by the window). Admits doubt and embarrassment. No marketing words
(revolutionary, game-changer, unlock, elevate), no hashtags, no emojis except possibly one in the EDIT line. Paragraphs 1-3 sentences.
SWEARING: 2 to 3 censored swears at the emotional peaks (lowest point, failed fixes, revelation), written the way women type them on
Facebook: f*ck, f*cking, sh*t, p*ssed, b*tch, d*mn, "WTF". Always censored with *, never spelled out, never in the CTA or guarantee.
REAL-PERSON TYPOS: 2 to 3 small natural mistakes spread through the post, the kind a 60-year-old typing on her phone makes: a missing
apostrophe (dont, couldnt, its for it's), one common misspelling (definately, alot, wierd, recieve, untill), a lowercase "i" once, a
doubled word ("the the"), a missing comma in a run-on. Never misspell Celani, the offer, the guarantee, numbers, or any buyer quote."""

PROOF_RULE = """PROOF RULE (strict): never invent customer reviews, testimonials presented as real buyers, star ratings, customer counts,
study results or "women online said" quotes. Proof comes from the narrator's own story and the people in it (the authority character, a
friend, a sister, a neighbor who uses it), said casually in their own words. Results come only from people inside the story."""

AUTHORITY_RULE = """AUTHORITY RULE (Benson 11-13, following Zakaria): the authority is a character in her story. It can be a lived-experience person (a
carpet cleaner of 20 years, the woman who runs the local cat rescue, a pet groomer, an old upholsterer) OR a professional character: her
vet, her doctor, a nurse, her kid's pediatrician, an allergist. They explain WHY the smell lives in the fibers and what actually breaks it
down, can react with surprise to her result, and can point her to it inside the story. Never "vet recommended", "doctor approved",
"clinically proven" or "used in clinics", no invented studies or clinical numbers, never a real identifiable professional."""

IMAGE_FRAMEWORK = """NATIVE IMAGE FRAMEWORK (reverse-engineered from the competitor native ads Benson supplied):
Every native image looks like a real phone photo a normal person took and posted: candid, mundane, imperfect natural light, slightly
off framing, real clutter, square or 4:5. NO text, NO logos, NO product, NO before/after labels. It must feel like content, not an ad.
The image's job is to stop a 50+ woman because it is either HER life or a puzzle. Five archetypes:
1. PAIN SCENE (restriction/loneliness): the competitor shows plain rice next to the family's stir fry, an empty diner booth with two cups.
   Ours: a table set for guests that never came, one coffee cup on a porch at dusk, a row of half-burned candles and empty air freshener cans.
2. DREAM SCENE (sell the dream): pasta and garlic bread, a cruise breakfast, a smiling woman at a cafe, a couple walking at sunset.
   Ours: friends laughing on her couch with a cat in a lap, grandkids sprawled on the rug, a full dinner table at her house.
3. CURIOSITY / EVIDENCE (pattern interrupt): x-rays with arrows, a trail camera and pouch in a barn, a mole hole, a blurred vision spot.
   Ours: a carpet under a blacklight with old urine stains glowing, a cut-open couch cushion showing a dark stain deep in the foam,
   a hand pressing into a recliner seat.
4. THE NARRATOR (candid selfie or side-by-side): a woman 45-60 smiling at a cafe, a tired vs. happy selfie pair.
   Ours: the narrator, 55-65, natural, no makeup glamour, on her couch with her dog or cat, relaxed and proud.
5. QUIET MOOD: a porch chair with one cup at dusk, toast and honey at a kitchen table, an empty street at dawn. Melancholy, still.
Match the archetype to the copy's hook: pain/mood for loneliness hooks, evidence for mechanism/health hooks, dream for payoff hooks."""


PHOTO_RULE = """PHOTO REALISM RULE (Benson's basis for every native image prompt):
The image must look like a genuine photo taken casually on a normal smartphone camera by a real person. Describe it as
"a naturally captured casual smartphone photo". Never use the words screenshot, camera screenshot, iPhone, iPhone UI, phone interface,
camera app or anything that could make the model draw overlays or text. The image must contain NO time stamps, battery icons, signal
icons, camera UI overlays, phone borders, notification bars, random text, watermarks, captions or fake app interface elements.
The prompt must be extremely descriptive (subject, exact setting, ordinary clutter, where the light comes from, the casual angle and
framing a real person would use, small flaws like slight motion blur, a soft focus edge, a crooked horizon, mild noise in shadows).
Prioritize authenticity over beauty and make it socially believable. Avoid AI-looking polish, exaggerated sharpness, dramatic or
cinematic lighting, surreal perfection, perfect symmetry and glossy skin. Optimize for one test: this genuinely looks like a real
person casually took this photo."""


NATIVE_CRAFT = """NATIVE CRAFT (Zakaria's native-ad playbook: the Winner/Loser autopsies, Benson's 'direct response goat'). Follow every rule:
- FORMAT IN THE FEED: only the first 3 lines show before "See more". Their ONE job is earning that tap. She can click the link at any
  point once convinced, so every section must keep her reading AND leave her ready to click.
- HOOK (first 3 lines): start at a pivotal, emotionally charged MOMENT (a scene with a specific time, place or person: "At 3:17 AM",
  "last Tuesday", her daughter's name), never a summary ("For years I struggled..."). Open a loop that DEMANDS the tap. ZERO mention of
  the product, the brand, the category or the benefit, and NEVER close the loop ("I finally found a way to..." gives the ending away).
  It self-selects her through one concrete detail of her life (her age, the dog, the couch, the visit), not a broad callout ("anyone
  with ... should read this"). Novelty: something she has not read in a hundred other posts.
- THE NEXT LINES DELAY THE ANSWER while raising curiosity ("I'm going to tell you about the worst night in that house. And the one
  conversation after it that undid three years of it. But I need to start at the beginning."). As specifics arrive, the wrong reader
  drops off and the right one thinks "this is exactly me."
- WORLD BUILDING: details so specific she thinks "how does this woman know my life?" The MUNDANE daily reality, never the marketing
  version. Her exact words (use the research phrases). Other people affected (relationships are the stakes). The fear she won't say out
  loud. Real Person Test: it must read like a real woman talking about her life, not a marketer imagining it. A WebMD symptom list = dead.
- FAILED FIXES: named, in the ORDER she really tries them (see ALTERNATIVES in the diagnosis), each with WHY it failed (the gap: it sat
  on top, it covered it, it only worked on a fresh spot), with time and money. "I tried everything" without names kills credibility:
  she thinks "you didn't try what I tried." Each one adds weight toward the breaking point.
- INCITING INCIDENT: one visceral, irreversible SCENE she can feel physically (the comment at the door, the grandkid who wouldn't sit
  on the couch). Never "one day I decided enough was enough."
- MECHANISM through CONVERSATION with the authority character, never a textbook paragraph; the narrator reacts the way the reader would
  (skeptical, then it clicks). Build the bridge from what she already believes ("fabric holds smell") to the new idea one step at a
  time. ONE everyday analogy from her own world. 14-year-old test: explainable to a 14-year-old in under 2 minutes, yet it should feel
  like "why has nobody told me this?" Never overwhelm: she is reading at midnight, tired, half paying attention.
- LATE, INVISIBLE PRODUCT REVEAL: the product is not named before roughly 55-60% of the post. She discovers it inside the story and drops
  the name casually ("It's called Celani. It's a little trigger sprayer..."). The voice NEVER changes when it appears. Zero marketing
  words anywhere: revolutionary, breakthrough, proprietary, clinically proven, game-changer, introducing, "this formula", "click below
  to buy". The moment it sounds like a landing page, the native illusion breaks and she leaves.
- OBJECTIONS DISGUISED AS STORY: handled through her own skepticism and self-convincing ("I almost didn't, because...", "I figured it
  was another spray, but..."). Price, "does it work", "I've tried everything", how long it takes. No FAQ.
- RESULTS: gradual, modest and qualified ("didn't notice much the first day, but by day 4..."), told as specific MOMENTS, with one
  surprising non-obvious result. Never overnight or 100%. THE EMOTIONAL PEAK IS SOMEONE ELSE NOTICING (the Relationship Resolution: her
  daughter, a friend, the grandkid says it out loud).
- URGENCY AND OFFER IN HER VOICE, as the reasons she convinced herself ("the 3 free gifts were still on when I ordered, I don't know if
  they still are", "I read the 30-day guarantee twice before I ordered"). Never invent stock limits, deadlines or discounts. The CTA uses
  LOSS AVERSION: what she keeps losing every week she waits, not what she gains.
- OPEN LOOPS: one macro loop from the hook stays open until the reveal; a micro loop or cliffhanger every 5-10 lines; open the next
  loop before closing the last; end beats on unresolved tension.
- EMOTIONAL BEAT MAP (escalates, never flat): hook curiosity -> world recognition -> decline sadness/frustration -> failed fixes
  hopelessness -> inciting incident fear/urgency -> mechanism hope/relief "finally" -> reveal cautious optimism -> results joy/"I want
  that" -> someone notices deep satisfaction -> CTA loss aversion. Alternate slow reflective lines with fast tense ones.
- FORMAT: mostly one sentence per line, a blank line every 1-3 lines, 5-15 words per sentence on average, varied rhythm.
  "Make 700 lines feel like 70." Losing ads rush to the product and treat the story as a chore; winning ads treat the story as the
  entire point and the product as its natural conclusion."""

AWARENESS = {
    'unaware': """AWARENESS ARCHITECTURE: UNAWARE OF THE CAUSE (she knows the house smells, she does not know WHY it keeps coming back or that
it lives deep in the cushions and padding). Pure story hook: no hint of the smell problem in the first lines; the narrative reveals it.
Longest build: world building, decline and the inciting incident get the most room. The hidden cause is the payoff of the mechanism.""",
    'problem': """AWARENESS ARCHITECTURE: PROBLEM-AWARE. Shared-experience hook: a moment she instantly recognizes, so she self-selects in line 1.
Do NOT spend lines explaining what the smell problem is (she knows); spend them on WHY everything she tried failed.""",
    'solution': """AWARENESS ARCHITECTURE: SOLUTION-AWARE (she has tried the sprays, enzyme cleaners, candles and machines). Failed-solutions hook
(e.g. "Two gallons of enzyme cleaner went into that couch."). Introduce the mechanism earlier, shorter world building, more proof in her
own experience and more risk reversal. Never re-explain the problem to her.""",
}


def awareness_block(choice, dx):
    """'auto' reads the diagnosis' awareness pick; problem-aware is the default for cold native traffic"""
    c = (choice or 'auto').lower()
    if c not in AWARENESS:
        a = re.split(r'[,:;(.\-–]| because| with', str((dx or {}).get('awareness') or '').lower())[0][:40]   # the pick, not its reason
        c = 'solution' if 'solution' in a or 'product' in a else 'unaware' if 'unaware' in a else 'problem'
    return c, AWARENESS[c]


PLAIN = """PLAIN WORDS (strict, Benson 11-11): write like a normal 60-year-old types on Facebook, 5th grade reading level. Short everyday
words only. Never use words like: fastidious, migrated, off-gassing, compounds, penetrate, eliminate, essential, non-negotiable,
sanctuary, biological, microscopic, molecular level (except once in the mechanism, said simply), revolutionary, effortlessly, utilize,
whilst, furthermore, indeed. NO em dashes or en dashes anywhere, ever: use a period or a comma. Write EVERY number as digits: 3 cats,
63, 28 years, 4 bottles, 2 weeks, $20 (never three, sixty-three, twenty-eight, two)."""

CAT_MECH = """THE CAT LITTER TRUTH (use this mechanism for cat / litter avatars, in plain words): she is right that the box matters, keep scooping.
But every time a cat pees, some of it ends up outside the box: on paws, on the cat, in the air, on the couch, the cat bed, the rug.
Over months that smell soaks into the house itself. So she can change the litter 5 times and still smell cat pee and litter box,
because the smell is no longer in the box. Old cat pee dries into uric acid crystals deep in the fabric. Sprays, candles and air
purifiers sit on top or clean the air, they never reach those crystals, and every time it gets humid or warm the crystals give the
smell back. Celani mists an enzyme formula so fine it sinks down into the fabric, and the enzymes break down the uric acid crystals
and odor molecules on a molecular level, so the smell has nothing to come back from. Never say the litter does not matter."""

CONCEPT_LOCK = """CONCEPT LOCK (strict): the BRIEF below is the concept Benson picked. Every angle, hook, scene, villain, failed fix and
mechanism must argue THAT concept and its belief to confirm-then-redirect. Do not invent a different concept, a different villain or a
different main problem (no switching to ammonia and health, home value or anything else unless the brief says so). Use her real words
from the brief. Respect every watch-out in the brief."""


def plainify(t):
    """last line of defence for Benson's style rules: no em/en dashes, numbers as digits"""
    if not isinstance(t, str):
        return t
    t = re.sub(r'\s*[\u2014\u2013]\s*', ', ', t).replace(' -- ', ', ')
    t = re.sub(r', ([.!?])', r'\1', t)
    nums = dict(one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10, eleven=11, twelve=12, thirteen=13,
                fourteen=14, fifteen=15, sixteen=16, seventeen=17, eighteen=18, nineteen=19, twenty=20, thirty=30, forty=40, fifty=50,
                sixty=60, seventy=70, eighty=80, ninety=90, hundred=100)
    tens = dict(twenty=20, thirty=30, forty=40, fifty=50, sixty=60, seventy=70, eighty=80, ninety=90)
    def comp(m):
        return str(tens[m.group(1).lower()] + nums[m.group(2).lower()])
    t = re.sub(r'\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[- ](one|two|three|four|five|six|seven|eight|nine)\b', comp, t, flags=re.I)
    keep = {'one'}       # "no one", "the one thing", "one of" read wrong as digits
    def single(m):
        w = m.group(0)
        if w.lower() in keep:
            return w
        return str(nums[w.lower()])
    t = re.sub(r'\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\b', single, t, flags=re.I)
    t = re.sub(r'\b(a|one) 100\b', '100', t)
    t = re.sub(r'\b(Day|day|Week|week|Step|step) one\b', r'\1 1', t)
    return t


def concept_ctx(cid, focus=''):
    """11-11 Benson: the full saved research for the roadmap concept (what the Concept Context Doc is built from), for write and rewrite.
    Older drafts carry no concept id: the brief's first line ("C001 · ...") finds it."""
    m = re.match(r'\s*(C\d{2,4})\b', focus or '')
    if not (cid and cid != 'manual') and not m:
        return ''
    try:
        import roadmap
        rows = roadmap._load()['rows']
        row = next((r for r in rows if cid and r.get('id') == cid), None) or \
            next((r for r in rows if m and (r.get('batch') or '').upper() == m.group(1).upper()), None)
    except Exception:
        return ''
    c = (row or {}).get('context') or {}
    if not c:
        return ''
    keep = {k: c[k] for k in ('code', 'name', 'avatar_name', 'persona', 'lead', 'core', 'belief', 'big_idea', 'awareness', 'emotion',
                              'sheet', 'quotes', 'tables', 'hooks', 'angles', 'watchouts') if c.get(k)}
    return ('FULL CONCEPT CONTEXT (the concept\'s whole research sheet from the Research Map and buyer survey: avatar sheet, her real '
            'quotes, every theme table with counts, hooks, extra angles, watch-outs. Draw specifics from it: the real litters, fixes, '
            'objections and words she uses. When she names a litter, a fix or a product, use ONLY ones this research names (with the most '
            'mentioned first); never invent ones it does not mention. Quotes are language seeds, never testimonials; the hooks and angles are examples, never '
            'copy them):\n' + json.dumps(keep, ensure_ascii=False)[:14000])


def plain_ad(ad):
    """the post's copy and beats in Benson's style: digits, no em/en dashes"""
    ad = dict(ad)
    if isinstance(ad.get('copy'), str):
        ad['copy'] = plainify(ad['copy'])
    if isinstance(ad.get('beats'), list):
        ad['beats'] = [dict(x, text=plainify(x.get('text') or '')) if isinstance(x, dict) else x for x in ad['beats']]
        order = [x[0] for x in ad['structure']] if ad.get('structure') else [k for k, _, _ in STRUCTURE]   # 11-12: each draft keeps its framework's order
        bs = sorted(ad['beats'], key=lambda x: order.index(x.get('key')) if isinstance(x, dict) and x.get('key') in order else 99)
        if bs != ad['beats']:
            ad['beats'] = bs
            ad['copy'] = '\n\n'.join((x.get('text') or '').strip() for x in bs if isinstance(x, dict) and (x.get('text') or '').strip())
    return ad


def plain_all(x):
    if isinstance(x, str):
        return plainify(x)
    if isinstance(x, list):
        return [plain_all(i) for i in x]
    if isinstance(x, dict):
        return {k: plain_all(v) for k, v in x.items()}
    return x


PET_RX = re.compile(r"\b(pet|pets|dog|dogs|puppy|cat|cats|kitten|litter|pee|urine|marking)\b", re.I)


def is_pet(avatar, brief=''):
    return bool(re.search(r'dog|cat|pet', avatar or '', re.I) or PET_RX.search(brief or ''))


def scope(avatar, brief=''):
    """11-11 Benson: the copy stays inside the avatar and brief. A cooking-smell post never drifts into pet smell.
    Pet avatars keep the original pet frameworks; every other avatar gets the same intensity aimed at its own smell."""
    name = _avatar_name(avatar) if avatar else ''
    brief = (brief or '').strip()
    if is_pet(avatar, brief):
        cat = re.search(r'cat|litter', (avatar or '') + ' ' + brief, re.I)
        return (PRODUCT + '\n' + POSITIONING + '\n' + AUDIENCE + '\n' + PLAIN + ('\n' + CAT_MECH if cat else '')
                + (('\n' + CONCEPT_LOCK + '\nBRIEF:\n' + brief) if brief else ''))
    prod = PRODUCT.replace('(urine, skin flakes, drool, dander)', '(the grease, smoke residue, sweat and body oils that hold a smell)').replace(' pet beds,', '')
    low = name.lower() or 'a smell in her home'
    return f"""{prod}
POSITIONING (non-negotiable): Celani is NOT a nice-to-have freshener. For a woman 50+ living with {low}, it is a must-have, like a
smoke detector. Not having it costs her: her friends, her family's visits, her dignity, her energy, her home's value, her peace of mind.
Make the reader feel what this smell is quietly costing her right now, and that doing nothing is the most expensive choice.
AUDIENCE TRUTHS: women 50+ dealing with {low}. Low energy, drained by cleaning that never ends, often with no one to help. Nose blind
in her own home; she suspects people notice but nobody will say it. Proud, does not want pity, distrusts slick ads, trusts a woman like
her who admits doubt and gives specific details.
SCOPE RULE (strict): this ad is ONLY about {name or 'the avatar'}{(' and this brief: ' + brief) if brief else ''}. Every hook, scene,
failed fix, cause, authority figure and image stays on THAT smell and where it lives in her home. Do NOT mention pets, dogs, cats, pet
urine, litter boxes, dander or pet beds anywhere, and do not make the narrator a pet owner. The authority is someone who would really
know this smell (a carpet cleaner, an upholsterer, a restoration guy, a friend who had the same problem), never a vet, groomer or rescue.
{PLAIN}
{(CONCEPT_LOCK + chr(10) + 'BRIEF:' + chr(10) + brief) if len(brief) > 120 else ''}"""


def _avatar_name(aid):
    return next((a['name'] for a in scriptgen.research_store()['avatars'] if a['id'] == aid), aid)


PROOF_THEMES = re.compile(r'guests|noticed|embarrass|paranoid|calm|peace|retreat|confident|happy|whole house|furniture|pee|marking|'
                          r'game changer|life changer|constant cleaning|always cleaning|smell keeps|nothing else|avoids', re.I)
SKIP_QUOTE = re.compile(r"affect me at all|haven.?t (tried|recd)|not used|try it first|can.?t say|waste of money|don.?t buy|\$|charging|uv|question\?", re.I)


def _buyer_quotes(refs=None, n=10):
    """real Celani buyer-survey lines (asked at checkout, so: why they ordered, what they live with, what they want), never results"""
    st = scriptgen.research_store()
    items = [it for it in st['items'] if it['avatar'] == 'buyers' and it['lens'] in ('triggers', 'emotions', 'desires', 'language')
             and PROOF_THEMES.search(it.get('theme') or '')]
    items.sort(key=lambda it: -(it.get('n') or 0))
    out = []
    for it in items:
        for q in it.get('quotes', []):
            t = (q.get('t') or '').strip()
            if 18 < len(t) < 220 and not SKIP_QUOTE.search(t) and t not in out:
                out.append(t)
                break
    return out[:n]


# ---------------- storage ----------------
def _p(sid):
    return f'{NDIR}/{os.path.basename(sid)}/native.json'


def load(sid):
    return json.load(open(_p(sid)))


def save(d):
    with _LOCK:
        os.makedirs(os.path.dirname(_p(d['id'])), exist_ok=True)
        json.dump(d, open(_p(d['id']) + '.tmp', 'w'), indent=1)
        os.replace(_p(d['id']) + '.tmp', _p(d['id']))


def update(sid, fn):
    with _LOCK:
        d = json.load(open(_p(sid)))
        fn(d)
        json.dump(d, open(_p(sid) + '.tmp', 'w'), indent=1)
        os.replace(_p(sid) + '.tmp', _p(sid))
        return d


# ---------------- steps ----------------
def diagnose(b):
    dg, refs = scriptgen.digest(b['avatar'], b.get('focus') or '')
    prompt = f"""You run Phase 1 of the native-ad method ("Before you write a single word") for a long-form NATIVE ad (a blog-style story post)
aimed at women 50+. Use ONLY the research below plus the audience truths. Quote the audience's own words.
{scope(b['avatar'], b.get('focus'))}
AVATAR: {_avatar_name(b['avatar'])}. {('FOCUS: ' + b['focus']) if b.get('focus') else ''}
RESEARCH (R = Reddit, B = Celani buyer survey; ranked by how many people said it):
{dg}

The "alternatives" field is Alternative Solution Research (what she has already tried, loved, hated, thinks is best): use only what the
research shows, quote it, and never invent a product she tried.
Reply JSON only:
{{"who": "psychographic picture: her day, the moment she is in, what she is doing when she sees the ad",
 "tried": ["every failed fix with how it failed, in their words"],
 "tired_of": "the emotional exhaustion from living with it and trying to fix it (not the smell itself)",
 "believe_cause": ["what she believes causes it"],
 "not_cause": ["what she does NOT believe is the cause: this is the opening for the belief shift"],
 "afraid_next": "what she is afraid of trying next",
 "lens": "female: identity + relationships (how the problem shows up in her relationships and how she sees herself)",
 "awareness": "problem|solution|product (pick the best one for this avatar on cold traffic, with one line why)",
 "quadrant": "Easy|Education|Reframe|Hard sell, with one line why",
 "surface_pain": "what she says out loud",
 "real_pain": "what she thinks about at 2am",
 "emotion_level": "Shame/Hopeless|Grief/Defeated|Fear/Anxious|Anger/Frustrated|Skeptical|Neutral|Hopeful, and what the ad must do",
 "spike_moments": ["situations where it goes from background noise to unbearable"],
 "phrases": ["15-20 exact phrases from the research quotes, verbatim"],
 "alternatives": {{"tried_in_order": ["every alternative solution or product she has tried, NAMED (brands where the research names them), in the order she really reaches for them, cheapest/easiest first"],
   "liked": ["what she says worked or what she liked about any of them, verbatim quotes"],
   "hated": ["her exact frustrations and complaints about each, verbatim quotes, each tagged with the product"],
   "perceived_best": "the solution she currently thinks is best (or 'none, no loyalty') and her reasons, with a quote",
   "positioning": "how Celani beats the perceived best and the rest: what to remove from the pitch (what she hates) and what to double down on (what she loves)"}}}}"""
    r = scriptgen._gem(prompt, 0.6)
    return r, refs


def angles(b):
    dx = json.dumps(b.get('diagnosis') or {})[:6000]
    pet_ideas = ('- Lonely women keep pets for company, but the smell keeps people away.\n- Cat pee breaks down into ammonia; breathing it '
                 'every day can irritate your lungs and airways, the kind of thing that ends in a doctor visit.') if is_pet(b.get('avatar'), b.get('focus')) and len(b.get('focus') or '') <= 120 else ''
    prompt = f"""You are an aggressive direct-response creative strategist writing NATIVE long-form ads for women 50+.
{scope(b.get('avatar'), b.get('focus'))}
DIAGNOSIS (from the research): {dx}
BENSON'S AGGRESSIVE IDEAS (the bar to match or beat):
- Celani is mandatory, not a nice-to-have.
- Older women are exhausted; cleaning drains them and no one helps. Celani is the easy way: pull a trigger, no scrubbing.
- No one comes over anymore because the house smells. Make her feel it.
{pet_ideas}
{"Write 8 angles that are 8 different ways INTO THE SAME CONCEPT in the brief: same core idea, same belief to confirm-then-redirect, same mechanism. Vary only the door in: the moment that opens the story (who noticed, where, when), the failed fix she leads with, the cost she feels most (a visit, the grandkids, her pride, her tired body, money spent). Every hook must make sense to a woman who has never heard the concept, in plain words she would actually type." if len(b.get('focus') or '') > 120 else "Write 8 NEW angles at that intensity. Each one twists the knife on a real cost of the smell (relationships, loneliness, energy, health, dignity, home value, legacy, what the grandkids will remember, what people say after they leave) and makes Celani the obvious must-have."}
Ground every angle in the brief, the diagnosis and the research phrases. Every field in plain everyday words (see PLAIN WORDS).
Make at least ONE a "common bridge" angle built on the alternatives research: the fix she trusts most (her perceived best, or the
fix she keeps going back to) and why it never reached where the smell lives.
HOOK RULES (native playbook): each hook starts at a specific, emotionally charged moment (a time, a place or a person in the scene),
opens a loop she has to tap "See more" to close, self-selects her through one concrete detail of her life, and names NO product,
brand, category or benefit. Never give the ending away ("I finally found..."). Never a summary ("For years I...").
Reply JSON only:
{{"angles": [{{"name": "3-6 word name", "big_idea": "one sentence", "hook": "the gut-punch first line of the post, her voice",
 "real_pain": "what it makes her feel", "belief_shift": "old belief -> new belief", "why_mandatory": "why this makes Celani a must-have",
 "aggression": 1-5, "proof_needed": "what claim in this angle needs substantiation, or empty"}}]}}"""
    r = llm.copy(prompt, 0.85, (b.get('model') or 'auto'))
    a = r if isinstance(r, list) else (r.get('angles') or [])
    return plain_all([x for x in a if isinstance(x, dict)])


def write(b):
    import natfw
    dg, refs = scriptgen.digest(b['avatar'], (b.get('angle') or {}).get('big_idea', ''))
    quotes = _buyer_quotes()
    fwk = natfw.get(b.get('framework_id') or '') or natfw.get('zakaria_classic')
    classic = fwk['id'] == 'zakaria_classic'
    STRUCT = natfw.beats_of(fwk, STRUCTURE)
    words = int(b.get('words') or 0) or (sum(fwk['words']) // 2 if not classic else 1600)
    reveal = fwk.get('reveal') or 0.55
    p = b.get('persona') or {}
    beats = '\n'.join(f"- {k}: {t}. {how}" for k, t, how in STRUCT)
    voice = VOICE if classic else VOICE.split('SWEARING:')[0].strip()
    aw_key, aw = awareness_block(b.get('awareness'), b.get('diagnosis'))
    alts = (b.get('diagnosis') or {}).get('alternatives')
    prompt = f"""You are a world-class native-ad copywriter. Write ONE long-form native ad (a first-person blog / Facebook story post) that
reads like a real 50+ woman wrote it, and {"sells the Celani Odor Gun as a must-have." if classic else "earns the click: a real person's story where Celani is what she found, never a pitch."}
{scope(b['avatar'], b.get('focus'))}
{concept_ctx(b.get('concept_id'), b.get('focus'))}
{voice}
{NATIVE_CRAFT}
{'' if classic else natfw.EARN_THE_CLICK}
{'' if classic else natfw.LANGUAGE_FINDINGS}
{natfw.CELANI_TRUTH}
{natfw.prompt_block(fwk)}
{aw}
{('ALTERNATIVES SHE HAS TRIED (Alternative Solution Research; build the failed fixes from this, in this order, and position Celani against her perceived best): ' + json.dumps(alts)[:3000]) if alts else ''}
{PROOF_RULE}
{AUTHORITY_RULE if is_pet(b['avatar'], b.get('focus')) else ''}
WHY REAL BUYERS ORDERED (Celani checkout survey; language seeds for her feelings and wants only, never quote them or present them as reviews):
{chr(10).join('- ' + q for q in quotes[:8]) or '- (none)'}
DIAGNOSIS: {json.dumps(b.get('diagnosis') or {})[:5000]}
ANGLE: {json.dumps(b.get('angle') or {})}
{"THIS IS BENSON'S OWN CONCEPT: build the whole post around it faithfully, keep his specific ideas, facts and framing, and only add what the structure needs." if (b.get('angle') or {}).get('name') == 'My concept' else ''}
{"No hook was given: write the strongest gut-punch first line for this concept." if not (b.get('angle') or {}).get('hook') else "Open with this exact hook (light edits only if it breaks her voice)."}
NARRATOR: name {p.get('name') or '(pick a common name for a woman her age)'}, age {p.get('age') or ('(55-68)' if classic else '(see NARRATOR below)')}, {("pet " + (p.get('pet') or '(fits the avatar)') + ",") if is_pet(b['avatar'], b.get('focus')) else 'no pets,'}
situation {p.get('situation') or ('(widowed or living alone, kids grown and far away; pick what fits the angle)' if classic else '(pick fresh: see NARRATOR below)')}.
{'' if classic else "If the FRAMEWORK says the narrator is someone else (a pro who cleans homes, a son, a neighbor), the narrator is that person and the 50+ woman is the one they write about; keep the same plain voice."}
RESEARCH (use the audience's exact phrasing where it fits; never present a Reddit quote as a review):
{dg[:13000]}
STRUCTURE (write every beat, in this order, as flowing post text; the reader must never see the labels). CAUSALITY RULE: every beat
must be caused by the one before it. Nothing she realizes or decides can come out of nowhere: show the moment, person or thing that
triggered it first, then her reaction. Read the beats back in order and fix any jump in logic before replying:
{beats}
LENGTH: at least {int(words*0.9)} and about {words} words total (count them). The emotional beats (hook, lowest point, failed fixes,
future fear, dream) get the most room. The product's name must not appear before about {int(words*reveal)} words in.
BEFORE REPLYING, run the 8 long-format killers on your own draft and fix any you find: (1) product named too early, (2) generic pain
instead of lived details, (3) mechanism rushed or too dense, (4) tone switches to marketer at the reveal, (5) overclaimed or overnight
results, (6) architecture that ignores the awareness level above, (7) no stakes beyond her (no other people), (8) weak inciting incident.
Then read it once as a tired 60-year-old woman at midnight: wherever you would get bored, confused, or feel sold to, rewrite that part.
FORMAT: short paragraphs separated by blank lines (\n\n inside a beat's text). Her own experience: personal moments, never a day-by-day timeline or "Day N:" labels.
TRANSITIONS: every beat's first line picks up from the last line of the beat before it, and its last line leads into the next one. No beat may read like a separate section. {"""The cta beat
ends with a P.S. stack of 3 or 4 separate lines (P.S., P.P.S., P.P.P.S.), each knocking down ONE objection (price, "my house doesn't
smell", "I already tried enzyme sprays", "I'm too tired for another cleaning project").""" if classic else "The last beat closes exactly as the framework's CLOSE says (no P.S. stack unless it asks for one)."}
Also write 5 Meta headline options (under 40 characters, curiosity, no brand) and 3 short "description" lines.
After the copy, list every specific factual claim that needs substantiation (e.g. ammonia and lungs, "for good", any number) with the
kind of proof that would back it. Do not soften the copy because of this list.
Reply JSON only:
{{"title": "internal title", "beats": [{{"key": "hook", "text": "..."}}, ...one per beat key above...],
 "headlines": ["..."], "descriptions": ["..."], "substantiation": [{{"claim": "...", "proof": "..."}}]}}"""
    r = llm.copy(prompt + __import__('learnings').block('native'), 0.9, b.get('model') or 'auto')
    r = plain_all({k: v for k, v in r.items() if not k.startswith('_')}) | {k: v for k, v in r.items() if k.startswith('_')}
    r['buyer_quotes'] = quotes
    r['awareness'] = aw_key
    r['framework'] = dict(id=fwk['id'], name=fwk['name'], why=b.get('framework_why') or '', source=fwk.get('source', ''))
    r['structure'] = [[k, t] for k, t, _ in STRUCT]
    keys = [k for k, _, _ in STRUCT]
    r['beats'] = [x for x in r.get('beats', []) if x.get('text')]
    r['beats'].sort(key=lambda x: keys.index(x['key']) if x.get('key') in keys else 99)
    for x in r['beats']:                                  # any leftover link placeholder becomes the real product page
        x['text'] = re.sub(r'\[(?:[^\]]*\b(?:link|url|here)\b[^\]]*)\]', LINK, x['text'], flags=re.I)
    if not classic:                                       # 11-12: Kevin's edit pass, then rewrite stock phrases / swipefile copies / receipts
        r, cut = natfw.kevin_pass(r, b.get('model') or 'auto')
        r['kevin_cut_words'] = cut
        r, probs = natfw.repair(r, b.get('model') or 'auto')
        r['plain_check'] = dict(fixed=[f'{k}: {", ".join(v)}' for k, v in probs][:20], left=[f'{k}: {", ".join(v)}' for k, v in natfw.problems(r['beats'])][:20])
    r['copy'] = '\n\n'.join(x['text'].strip() for x in r['beats'])
    r['words'] = len(r['copy'].split())
    return r


_LENSES = ['the hook moment', 'her backstory before the smell', 'her lowest point', 'the fixes that failed', 'what she fears is coming',
           'the moment she discovered the cause', 'the first week after', 'the life she got back', 'a small telling detail in the house',
           'a different room of the house', 'a different time of day', 'the pet, not her', 'other people in her life', 'an outdoor or porch scene']


def _avoid_block(used):
    """every press of 'Write 5 image concepts' must give 5 new ideas: list what was already made and push to new moments"""
    import random
    lens = ', '.join(random.sample(_LENSES, 3))
    if not used:
        return f"For fresh variety, lean this batch toward: {lens}."
    past = '\n'.join(f'- {u[:220]}' for u in used[-40:])
    return f"""THESE IMAGES WERE ALREADY MADE FOR THIS AD. Do NOT repeat or lightly reword any of them: no same subject, same room, same
object, same composition or same moment. Every new one must be clearly distinct from all of these and from each other:
{past}
For this batch, draw from these parts of the story instead: {lens}."""


IDEA_MIX = """Create a mix across the 20 (roughly 2 to 3 of each, label each idea with its type):
- NORMAL: completely normal, realistic everyday photos
- UNUSUAL: extremely unusual or curiosity-inducing photos that make people stop scrolling
- GROSS: real but disgusting images of the problem (stains, soaked foam, crusted residue, yellowed padding, what's under the cushion)
- BAIT: a completely normal everyday photo with one thing in it that is clearly off, so people notice and comment "did anyone see that?"
- CLOSEUP: close-up detail shots
- PROOF: "proof" style images that support the story naturally (receipts are NOT allowed, no text; think physical evidence)
- XRAY: an x-ray or scan image with a noticeable abnormality, only if it fits the story (for a pet, a person or an object)
- AUTHORITY: a doctor, vet or other authority figure doing something weird that catches attention, only if it fits the story
- REDCIRCLE: a raw phone photo with one thick, hand-drawn red marker circle (or arrow) around the thing that matters, the way people
  mark up a photo in an Instagram story before sending it (a ring on the cushion, the yellowed seam, the spot by the door). No words.
Ugly beats polished: "polished creative = brand trying to sell, ugly creative = someone worth listening to." Crafted to look uncrafted.
CONGRUENCE: the image and the first 3 lines of the copy must complete each other (the fire-truck photo + "my wife made me promise to
tell other parents what happened"). At least 6 of the 20 must pair directly with the HOOK scene, so the image makes her read line 1."""


def image_concepts(b):
    """20 native image ideas per press, every one a different subject, place and composition"""
    prompt = f"""{PHOTO_RULE}

THE LONG-FORM NATIVE AD COPY:
{(b.get('copy') or '')[:9000]}

Using this long-form ad copy, generate 20 native image ideas that pair perfectly with the story and make the ad feel more authentic,
not more promotional. Be as unusual, weird or disgusting as the story allows. The images should feel like something a real person
would casually post on Facebook, upload to Reddit, or send to a friend, never like marketing or product photography.

{IDEA_MIX}

Every image must directly support the copy, especially the problem, emotional tension, or realization being discussed at that moment.
The goal is for someone scrolling Facebook to think "that looks like a real person's photo" while being curious enough to stop and read.

VARIETY IS MANDATORY: all 20 must differ from each other in subject, location, object, camera distance and composition. At most 2 ideas
may show the narrator, at most 2 may show the same piece of furniture, and no two may share a room AND a subject. Spread them across
different moments of the story from the first line to the last.
{_avoid_block(b.get('used') or [])}
Never show the product, a sprayer, a spray bottle, cleaning products, or any readable text. Stay on the smell the copy is about: no pets
unless the copy has a pet.

Reply JSON only: {{"images": [{{"archetype": "NORMAL|UNUSUAL|GROSS|BAIT|CLOSEUP|PROOF|XRAY|AUTHORITY|REDCIRCLE", "why": "one line: the moment in
the copy it pairs with and why it stops the scroll", "prompt": "in-depth description of exactly what the image shows, starting with
\"A naturally captured casual smartphone photo\", then subject, setting, light, casual handheld angle and small real-photo flaws"}}, x20]}}"""
    return [i for i in llm.copy(prompt, 0.95, 'native_edit').get('images', []) if isinstance(i, dict) and i.get('prompt')][:20]


def start_image(sid, prompt, archetype, aspect):
    k = str(int(time.time() * 1000)) + uuid.uuid4().hex[:3]
    update(sid, lambda x: x['images'].__setitem__(k, dict(state='generating', prompt=prompt, archetype=archetype, aspect=aspect, t=time.time())))
    threading.Thread(target=_img_run, args=(sid, k, prompt, aspect), daemon=True).start()
    return k


IMG_SUFFIX = (' A naturally captured casual smartphone photo taken by a real person: ordinary available light, mild noise, true-to-life colors, '
              'casual imperfect framing, ordinary American home details. Authentic over beautiful, socially believable. No AI polish, '
              'no exaggerated sharpness, no dramatic lighting, no surreal perfection. The image contains no text of any kind: no time stamps, '
              'no battery or signal icons, no camera interface or overlays, no phone borders, no notification bars, no captions, no watermarks, '
              'no logos, no app interface elements. No products, no spray bottles, no sprayers, no cleaning products anywhere in frame.')


_UIWORDS = [(r'(?i)\bcamera screenshot\b', 'smartphone photo'), (r'(?i)\bscreenshots?\b', 'photo'), (r'(?i)\biphone ui\b', 'smartphone'),
            (r'(?i)\bphone interface\b', 'smartphone'), (r'(?i)\bcamera app\b', 'smartphone camera'), (r'(?i)\bshot on (an )?iphone\b', 'taken on a smartphone'),
            (r'(?i)\biphone\b', 'smartphone')]


def clean_prompt(p):
    """strip words that make image models draw phone UI, time stamps or overlays"""
    for a, b in _UIWORDS:
        p = re.sub(a, b, p)
    return p


_LIVE = set()                                            # image jobs with a live poller in this process


def _img_poll(sid, k, tid, mark_fail=True):
    """poll one Kie task to the end; safe to re-run after a restart (the task id is saved on the image)"""
    _LIVE.add((sid, k))
    try:
        t0 = time.time()
        while time.time() - t0 < 1200:
            d = drama_api._kie('/api/v1/jobs/recordInfo?taskId=' + tid) or {}
            if d.get('state') == 'success':
                rj = json.loads(d.get('resultJson') or '{}')
                url = (rj.get('resultUrls') or (rj.get('data') or {}).get('result_urls') or [None])[0]
                usd = float(d.get('creditsConsumed') or 0) * drama_api.KIE_USD_PER_CREDIT
                fn = f'img_{k}.png'
                urllib.request.urlretrieve(url, f'{NDIR}/{sid}/{fn}')
                if not load(sid)['images'][k].get('logged'):
                    drama_api._ctx['spend']('kie', usd, d.get('creditsConsumed') or 0, f'native image {sid}')
                update(sid, lambda x: x['images'][k].update(state='done', file=fn, usd=round(usd, 3), logged=True))
                return
            if d.get('state') == 'fail':
                raise RuntimeError(d.get('failMsg') or 'Kie task failed')
            time.sleep(5)
        raise RuntimeError('timed out after 20 minutes')
    except Exception as e:
        if mark_fail:
            update(sid, lambda x: x['images'][k].update(state='failed', error=str(e)[:300]))
        else:
            raise
    finally:
        _LIVE.discard((sid, k))


IMG_MODELS = [   # tried in order: Pro first; Kie's standard Nano Banana if Pro is erroring out
    ('nano-banana-pro', lambda p, a: dict(prompt=p, image_input=[], aspect_ratio=a, resolution='1K', output_format='png')),
    ('google/nano-banana', lambda p, a: dict(prompt=p, output_format='png', image_size=a)),
]


def _img_run(sid, k, prompt, aspect, start=0):
    for i, (model, inp) in enumerate(IMG_MODELS[start:], start):
        try:
            tid = drama_api._kie('/api/v1/jobs/createTask', dict(model=model, input=inp(clean_prompt(prompt) + IMG_SUFFIX, aspect)))['taskId']
            update(sid, lambda x: x['images'][k].update(task=tid, model=model, state='generating', error=None))
        except Exception as e:
            update(sid, lambda x: x['images'][k].update(state='failed', error=f'{model}: {str(e)[:250]}'))
            continue
        try:
            _img_poll(sid, k, tid, mark_fail=False)
            return
        except Exception as e:
            err = f'{model}: {str(e)[:250]}'
            last = i == len(IMG_MODELS) - 1
            update(sid, lambda x: x['images'][k].update(state='failed' if last else 'generating', error=err))


def _resume(d):
    """after a restart: re-attach to images still marked generating"""
    for k, v in d.get('images', {}).items():
        if v.get('state') != 'generating' or (d['id'], k) in _LIVE:
            continue
        if v.get('task'):
            threading.Thread(target=_img_poll, args=(d['id'], k, v['task']), daemon=True).start()
        elif time.time() - v.get('t', 0) > 180:
            update(d['id'], lambda x: x['images'][k].update(state='failed', error='Interrupted by an app update before it started. Click Generate again.'))
            v['state'] = 'failed'


# ---------------- routes ----------------
def _need(req):
    _ctx['need'](req)


def _bg(sid, kind, fn, apply):
    """run a slow Gemini step in the background; the page polls GET /api/native/{sid} and reads d['job']"""
    update(sid, lambda x: x.update(job=dict(kind=kind, state='running', t=time.time())))
    def run():
        try:
            r = fn()
            update(sid, lambda x: (apply(x, r), x.update(job=None)))
        except Exception as e:
            update(sid, lambda x: x.update(job=dict(kind=kind, state='failed', error=str(getattr(e, 'detail', e))[:400])))
    threading.Thread(target=run, daemon=True).start()
    return load(sid)


@router.post('/api/native/diagnose')
async def r_diag(req: Request):
    _need(req)
    b = await req.json()
    if not b.get('avatar'):
        raise HTTPException(400, 'pick a research avatar')
    sid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    name = await asyncio.to_thread(_avatar_name, b['avatar'])
    save(dict(id=sid, created=time.time(), avatar=b['avatar'], avatar_name=name, focus=b.get('focus', ''), concept_id=b.get('concept_id', ''),
              diagnosis={}, angles=[], angle=None, ad=None, concepts=[], images={}))
    if b.get('skip'):     # 11-11 Benson: no diagnosis step, the concept brief already carries awareness, emotion, failed fixes and quotes
        m = re.search(r'^Awareness:\s*(.+)$', b.get('focus') or '', re.M)
        update(sid, lambda x: x.update(diagnosis={'awareness': m.group(1).strip()} if m else {}))
        return load(sid)
    return _bg(sid, 'diagnose', lambda: diagnose(b)[0], lambda x, r: x.update(diagnosis=r))


@router.post('/api/native/{sid}/angles')
async def r_angles(req: Request, sid: str):
    _need(req)
    b = await req.json()
    if b.get('diagnosis'):
        update(sid, lambda x: x.update(diagnosis=b['diagnosis']))
    dx = load(sid)['diagnosis']
    m = b.get('model')
    return _bg(sid, 'angles', lambda: angles(dict(diagnosis=dx, model=m, avatar=load(sid)['avatar'], focus=load(sid).get('focus', ''))), lambda x, r: x.update(angles=r))


def _write_run(sid, args):
    try:
        import natfw
        if not args.get('framework_id') or args['framework_id'] == 'auto':
            d0 = load(sid)
            used = []
            key0 = (args.get('focus') or '').strip().split('\n')[0][:80]   # 11-12: no concept id: same brief = same concept
            if args.get('concept_id') or key0:
                for f in os.listdir(NDIR):
                    try:
                        x = json.load(open(_p(f)))
                    except Exception:
                        continue
                    same = (args.get('concept_id') and x.get('concept_id') == args['concept_id']) or (key0 and (x.get('focus') or '').strip().split('\n')[0][:80] == key0)
                    if same and (x.get('ad') or {}).get('framework'):
                        used.append(x['ad']['framework']['id'])
            pk = natfw.pick((args.get('focus') or '') + '\n' + json.dumps(args.get('angle') or {})[:800] + '\nAvatar: ' + str(args.get('avatar')), used)
            args['framework_id'], args['framework_why'] = pk['id'], pk.get('why', '')
            update(sid, lambda x: x.update(writing=dict(state='writing', t=time.time(), framework=natfw.get(pk['id'])['name'])))
        ad = write(args)
        update(sid, lambda x: x.update(ad=ad, concepts=[], writing=None))
    except Exception as e:
        update(sid, lambda x: x.update(writing=dict(state='failed', error=str(getattr(e, 'detail', e))[:400])))


@router.post('/api/native/{sid}/write')
async def r_write(req: Request, sid: str):
    """long posts take 1-4 minutes, longer than a proxied request lives: run in the background, the page polls"""
    _need(req)
    d = load(sid)
    b = await req.json()
    args = dict(avatar=d['avatar'], focus=d.get('focus', ''), concept_id=d.get('concept_id', ''), diagnosis=d['diagnosis'], angle=b.get('angle'), persona=b.get('persona'), words=b.get('words'),
                model=b.get('model'), awareness=b.get('awareness') or 'auto', framework_id=b.get('framework') or 'auto')
    update(sid, lambda x: x.update(angle=b.get('angle'), persona=b.get('persona'), awareness=args['awareness'], writing=dict(state='writing', t=time.time())))
    threading.Thread(target=_write_run, args=(sid, args), daemon=True).start()
    return load(sid)


def resplit(beats, copy):
    """map an edited full post back onto its beats: each paragraph keeps the beat of the old paragraph it matches;
    new paragraphs join the beat of the paragraph before them, so the structure view always mirrors the post"""
    import difflib
    old_p, owner = [], []
    for i, bt in enumerate(beats):
        for para in [p for p in (bt.get('text') or '').split('\n\n') if p.strip()]:
            old_p.append(para.strip()); owner.append(i)
    new_p = [p.strip() for p in copy.split('\n\n') if p.strip()]
    if not beats:
        return [dict(key='post', text='\n\n'.join(new_p))]
    sm = difflib.SequenceMatcher(None, old_p, new_p, autojunk=False)
    assign = [None] * len(new_p)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        for k, j in enumerate(range(j1, j2)):
            if tag in ('equal', 'replace') and i1 + k < i2:
                assign[j] = owner[i1 + k]
            elif tag == 'replace' and i2 > i1:
                assign[j] = owner[i2 - 1]
    last = 0
    for j in range(len(assign)):                # inserted paragraphs inherit the previous beat
        if assign[j] is None:
            assign[j] = last
        last = assign[j]
    out = [dict(key=bt.get('key'), text='') for bt in beats]
    for j, para in enumerate(new_p):
        out[assign[j]]['text'] = (out[assign[j]]['text'] + '\n\n' + para).strip()
    return out


@router.post('/api/native/{sid}/save')
async def r_save(req: Request, sid: str):
    _need(req)
    b = await req.json()
    def fn(x):
        if x.get('ad') is not None and isinstance(b.get('beats'), list):     # edited in the structure view
            x['ad']['beats'] = [dict(key=str(i.get('key')), text=str(i.get('text') or '')) for i in b['beats']]
            b['copy'] = '\n\n'.join(i['text'].strip() for i in x['ad']['beats'] if i['text'].strip())
            x['ad']['beats_stale'] = False
        elif x.get('ad') is not None and 'copy' in b:                       # edited as one block: re-split it into the beats
            x['ad']['beats'] = resplit(x['ad'].get('beats', []), b['copy'])
            x['ad']['beats_stale'] = False
        if x.get('ad') is not None and 'copy' in b:
            x['ad']['copy'] = b['copy']; x['ad']['words'] = len(b['copy'].split())
        if x.get('ad') is not None:
            x['ad'] = plain_ad(x['ad'])
        if 'diagnosis' in b:
            x['diagnosis'] = b['diagnosis']
        if 'concepts' in b:
            x['concepts'] = b['concepts']
        if isinstance(b.get('pack'), dict):                                    # export selections: images, headline, description
            p = x.setdefault('pack', {})
            for k in ('images', 'headline', 'description', 'version'):
                if k in b['pack']:
                    p[k] = b['pack'][k][:2000] if isinstance(b['pack'][k], str) else b['pack'][k]
    _el = ([b['copy']] if isinstance(b.get('copy'), str) else []) + [str(i.get('text') or '') for i in (b.get('beats') or []) if isinstance(i, dict)]
    if _el:                                              # 11-13 edit learning
        __import__('threading').Thread(target=__import__('editlearn').user_saved, args=('native', _el), daemon=True).start()
    return update(sid, fn)


@router.post('/api/native/{sid}/copy_version')
async def r_copy_version(req: Request, sid: str):
    """keep a named snapshot of the copy, so later edits or rewrites never lose it"""
    _need(req)
    b = await req.json()
    def fn(x):
        if not x.get('ad'):
            raise HTTPException(400, 'write the ad first')
        cp = b.get('copy') if isinstance(b.get('copy'), str) else x['ad'].get('copy', '')
        v = dict(id=uuid.uuid4().hex[:8], label=(b.get('label') or '').strip()[:80] or time.strftime('Saved %b %d %H:%M'),
                 copy=cp, words=len(cp.split()), t=time.time())
        x.setdefault('copy_versions', []).append(v)
        x.setdefault('pack', {})['version'] = v['id']
    return update(sid, fn)


@router.post('/api/native/{sid}/copy_version/{vid}/delete')
async def r_copy_version_del(req: Request, sid: str, vid: str):
    _need(req)
    def fn(x):
        x['copy_versions'] = [v for v in x.get('copy_versions') or [] if v['id'] != vid]
        if (x.get('pack') or {}).get('version') == vid:
            x['pack']['version'] = ''
    return update(sid, fn)


@router.get('/api/native/{sid}/export')
def r_export(req: Request, sid: str, version: str = ''):
    """one zip: the copy exactly as written (line breaks and blank lines kept) + the selected images, in order"""
    _need(req)
    import zipfile, io
    from fastapi.responses import Response
    d = load(sid)
    pack = d.get('pack') or {}
    vid = version or pack.get('version') or ''
    v = next((x for x in d.get('copy_versions') or [] if x['id'] == vid), None)
    cp = (v or {}).get('copy') if v else (d.get('ad') or {}).get('copy', '')
    cp = (cp or '').replace('\r\n', '\n').strip('\n') + '\n'
    title = (d.get('ad') or {}).get('title') or sid
    slug = re.sub(r'[^A-Za-z0-9]+', '-', title).strip('-')[:50] or sid
    imgs = [k for k in pack.get('images') or [] if (d['images'].get(k) or {}).get('state') == 'done']
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(f'{slug}/copy.txt', cp.encode('utf-8'))
        extra = []
        if (pack.get('headline') or '').strip():
            extra.append('Headline:\n' + pack['headline'].strip())
        if (pack.get('description') or '').strip():
            extra.append('Description:\n' + pack['description'].strip())
        if extra:
            z.writestr(f'{slug}/headline_and_description.txt', ('\n\n'.join(extra) + '\n').encode('utf-8'))
        for i, k in enumerate(imgs, 1):
            im = d['images'][k]
            src = f"{NDIR}/{os.path.basename(sid)}/{im['file']}"
            if os.path.exists(src):
                tag = re.sub(r'[^A-Za-z0-9]+', '', (im.get('archetype') or 'image').split(':')[0].split('(')[0])[:20] or 'image'
                z.write(src, f'{slug}/images/{i:02d}_{tag}{os.path.splitext(src)[1] or ".png"}')
    return Response(buf.getvalue(), media_type='application/zip', headers={'Content-Disposition': f'attachment; filename="{slug}.zip"'})


def revise(b):
    prompt = f"""You are editing one passage of a long-form native ad written as a real 50+ woman's blog / Facebook post.
{scope(b.get('avatar'), b.get('focus'))}
{concept_ctx(b.get('concept_id'), b.get('focus'))}
{VOICE}
{PROOF_RULE}
THE WHOLE POST (context only, do not rewrite it):
{(b.get('context') or '')[:16000]}

{NATIVE_CRAFT}
THE PASSAGE BENSON HIGHLIGHTED (rewrite only this):
<<<{b['selection']}>>>

HIS FEEDBACK: {b['feedback']}

Write 3 genuinely different rewrites of ONLY that passage, each fixing exactly what he asked. Every option must fit seamlessly with the
text right before and after it in the post, keep her voice (plain, specific; censored swears and small natural typos only where they
already fit), and keep roughly the same length unless he asked for longer or shorter. Make the three take different approaches (e.g.
tighter and punchier / more emotional and specific / a different image or detail). Do not add quotes, numbers or claims that are not
already in the post unless he asked for them.
Reply JSON only: {{"options": [{{"text": "the rewritten passage", "note": "one short line: what this version does differently"}}, x3]}}"""
    r = llm.copy(prompt, 0.8, b.get('model') or 'auto')
    opts = [o for o in r.get('options', []) if isinstance(o, dict) and o.get('text')]
    if not opts and r.get('replacement'):
        opts = [dict(text=r['replacement'], note=r.get('note', ''))]
    return dict(options=plain_all(opts[:3]), model=r.get('_model'))


@router.post('/api/native/{sid}/revise')
async def r_revise(req: Request, sid: str):
    """highlight-and-fix: rewrite only the selected passage from Benson's feedback"""
    _need(req)
    b = await req.json()
    if not (b.get('selection') or '').strip() or not (b.get('feedback') or '').strip():
        raise HTTPException(400, 'highlight some text and say what to change')
    try:
        d = load(sid); b.setdefault('avatar', d.get('avatar')); b.setdefault('focus', d.get('focus', '')); b.setdefault('concept_id', d.get('concept_id', ''))
    except Exception:
        pass
    return await asyncio.to_thread(revise, b)


def image_ideas(b):
    """3 native image ideas for one highlighted passage of the post"""
    prompt = f"""{IMAGE_FRAMEWORK}
{PHOTO_RULE}
THE WHOLE POST (context):
{(b.get('context') or '')[:9000]}

THE PASSAGE BENSON HIGHLIGHTED (the image must go with THIS moment):
<<<{b['selection']}>>>
{('HIS DIRECTION: ' + b['feedback']) if (b.get('feedback') or '').strip() else ''}

Write 3 different native image ideas for this exact passage, each from a different archetype where it fits (pain, dream, evidence,
narrator, mood), matched to the story's specifics (her name, age, pet, house, the moment in this passage). Each must look like a naturally
captured casual smartphone photo a 50+ woman could have taken, never staged, glossy or AI-looking, with no text, no product, no sprayer, no bottles,
no cleaning products. Reply JSON only: {{"images": [{{"archetype": "...", "why": "one line: why it stops her scrolling and how it ties
to this passage", "prompt": "detailed image prompt: subject, setting, light, casual handheld angle, small real-photo flaws, following the PHOTO REALISM RULE; start with \"A naturally captured casual smartphone photo\", imperfections, 4:5"}}, x3]}}"""
    r = llm.copy(prompt, 0.85, b.get('model') or 'native_edit')
    return dict(images=[i for i in r.get('images', []) if isinstance(i, dict) and i.get('prompt')][:3], model=r.get('_model'))


@router.post('/api/native/{sid}/image_ideas')
async def r_image_ideas(req: Request, sid: str):
    _need(req)
    b = await req.json()
    if not (b.get('selection') or '').strip():
        raise HTTPException(400, 'highlight a passage first')
    return await asyncio.to_thread(image_ideas, b)


# ---------------- autopsy: Zakaria's Native Ad Autopsy (Winner + Loser editions) as a button ----------------
V2_VARIABLES = ['New first 3 lines (different open loop)', 'Deeper world building (more specific avatar details from research)',
                'Stronger inciting incident (more visceral, more irreversible)', 'Better mechanism analogy',
                'Expand the mechanism section (give it room to breathe)', "Rewrite the product reveal to stay in the narrator's voice",
                'Soften/qualify the results for believability', 'Add relationship stakes / emotional depth',
                'Fix pacing (more micro open loops, cut dead sections)', 'Change the awareness-level architecture',
                'New angle/story (same product, different narrative)', 'Fix formatting (one sentence per line, more white space)']


def _numbered(text):
    lines = [l for l in (text or '').replace('\r\n', '\n').split('\n')]
    return '\n'.join(f'{i + 1:>3}| {l}' for i, l in enumerate(lines))


def _classify(m):
    """Step 0 hard metrics -> the SOP's classification, decided in code so the model can't fudge it"""
    def f(k):
        try:
            return float(str(m.get(k)).replace('$', '').replace('%', '').strip())
        except (TypeError, ValueError):
            return None
    spend, days, cpa, tgt, ctr, cvr, share = (f(k) for k in ('spend', 'days', 'cpa', 'target_cpa', 'ctr', 'cvr', 'spend_share'))
    out = dict(read=[])
    if spend is None and cpa is None and ctr is None:
        out['class'] = 'NO METRICS (competitor ad or not launched): use the framework to steal or test the architecture'
        return out
    if days is not None and days >= 7 and share is not None and share < 10:
        out['class'] = 'NO SPEND: Meta did not give it budget. Move it to the Zombie cost-cap campaign before judging the copy.'
    elif cpa is not None and tgt and cpa <= tgt:
        out['class'] = ('SUPER WINNER' if (share or 0) >= 50 else 'WINNER' if (days or 0) >= 7 and (share or 0) >= 20 else 'EARLY WINNER (at target CPA)') + \
                       ': study WHY so the DNA can be replicated'
    elif (cpa is not None and tgt and cpa > tgt) or (spend and cpa is None):
        enough = spend is not None and tgt and spend >= 3 * tgt
        out['class'] = 'LOSER: find the fatal flaw' + ('' if enough else f' (spend is under 3x target CPA, so treat the read as early)')
    else:
        out['class'] = 'UNCLASSIFIED: add CPA and target CPA'
    if ctr is not None:
        out['read'].append(f"Unique outbound CTR {ctr}%: " + ('LOW, an AD problem: the copy/image is not earning the click' if ctr < 1 else 'decent' if ctr < 2 else 'good'))
    if cvr is not None:
        out['read'].append(f"On-page CVR {cvr}%: " + ('LOW: if CTR is fine this is the page or the ad-to-page congruence, not the copy' if cvr < 2 else 'decent' if cvr < 4 else 'good'))
    return out


def autopsy(b):
    text = (b.get('text') or '').strip()
    m = b.get('metrics') or {}
    cls = _classify(m)
    prompt = f"""You run Zakaria's NATIVE AD AUTOPSY (Winner + Loser editions) on one long-form primary-text native ad. Be brutally honest,
specific and quote the ad's own lines (with their line numbers). This is diagnosis, not cheerleading.
{NATIVE_CRAFT}
{('BRAND CONTEXT (only for the "adapt for Celani" column): ' + scope(b.get('avatar'), b.get('focus'))) if b.get('avatar') else ''}
WHOSE AD: {b.get('kind') or 'ours'}. HARD METRICS (Step 0, already classified in code: {cls['class']}; {'; '.join(cls['read']) or 'no CTR/CVR given'}):
{json.dumps(m)}
DELIVERY (Step 1 demographic check, if given): {b.get('demo') or 'not given'}. The avatar is women 50-65+; a mismatch is a SIGNAL problem
(image, first lines or narrator attracting the wrong people), not a copy-quality problem.
{('THE IMAGE THAT RUNS WITH IT: ' + b['image']) if b.get('image') else ''}

THE AD (numbered lines):
{_numbered(text)[:30000]}

Work through every step:
HOUSE RULE for Celani drafts (Benson 11-11): the social_proof beat is short, in-story proof from people in her life who already use it.
Do not recommend adding survey or review quotes.
STEP 2 awareness: which level is it written for (unaware of the cause / problem-aware / solution-aware / product-aware = wrong tool),
which should it be, does the architecture match?
STEP 2.5 gut check as a tired 60-year-old reading at midnight: did you feel anything, the one gut-punch line, did you forget it was an
ad. Then the self-check read: the line number where she would scroll past, first feel off, get bored, hit a logic break, find the
mechanism too complex, feel sold to (spell breaks), hit a claim her BS detector rejects, and feel no urgency. The line number that comes
up most is where the ad dies.
STEP 3 the 10-point architecture: hook, world building, decline & failed attempts, inciting incident, authority, mechanism (one-sentence
mechanism + the analogy), objections disguised as story, late product reveal (the line the product first appears and the total line
count), future pacing + relationship resolution + loss-aversion CTA, formatting. Each: verdict PASS / WEAK / FAIL + evidence.
STEP 4 open loops (macro loop, micro loops in the first 100 lines, nested) and the emotional beat map (expected vs actual, where the peak
is, flat or escalating) + the 6-question avatar relevance score out of 60.
The 8 long-format killers: guilty or not, with evidence.
THE FATAL FLAW in ONE sentence (or, for a winner, the ONE thing it does that most ads don't).
WHAT ACTUALLY WORKED (keep these; don't throw the baby out with the bathwater).
V2: pick exactly ONE variable from this list and write the hypothesis "If we change X, then [metric] will increase because [avatar
psychology reason]". Fix top to bottom: the earliest break wins. Variables: {json.dumps(V2_VARIABLES)}
STEAL THIS (fill for winners and competitor ads; for a loser, what to keep): hook/open loop, narrator, world-building details, inciting
incident, authority, mechanism + analogy, product-reveal technique, results timeline, relationship resolution, CTA/loss aversion,
formatting. For each: what they did, and how to adapt it for Celani.
Reply JSON only:
{{"awareness": {{"written_for": "...", "should_be": "...", "match": true, "note": "..."}},
 "gut": {{"felt": "...", "gut_line": "line N: ...", "forgot_ad": true, "verdict": "alive|dead on arrival"}},
 "self_check": [{{"moment": "scroll past|felt off|bored|logic break|mechanism too complex|felt like an ad|unbelievable claim|no urgency", "line": 0, "what": "..."}}],
 "dies_at": {{"line": 0, "why": "..."}},
 "architecture": [{{"section": "Hook|World building|Decline & failed attempts|Inciting incident|Authority|Mechanism|Objections|Product reveal|Future pacing & CTA|Formatting", "verdict": "PASS|WEAK|FAIL", "evidence": "quote + line", "fix": "..."}}],
 "mechanism_sentence": "...", "analogy": "...", "product_first_line": 0, "total_lines": 0,
 "loops": {{"macro": "...", "micro_first_100": 0, "nested": true, "note": "..."}},
 "emotion_map": [{{"section": "...", "expected": "...", "actual": "..."}}], "emotion_peak": "...", "escalates": true,
 "relevance": {{"score": 0, "notes": "..."}},
 "killers": [{{"n": 1, "name": "Revealing the product too early", "guilty": false, "evidence": "..."}}],
 "fatal_flaw": "one sentence", "worked": ["..."],
 "v2": {{"variable": "one item from the list", "hypothesis": "If we change ..., then ... will increase because ...", "how": "the concrete rewrite plan for that one variable"}},
 "steal": [{{"element": "...", "they_did": "...", "adapt": "..."}}],
 "learnings": ["2-3 things this ad teaches about long-form copy"]}}"""
    r = llm.copy(prompt, 0.4, b.get('model') or 'native_edit')
    r['classification'] = cls
    r['metrics'] = m
    return r


def write_v2(d, a):
    """rewrite the post changing ONLY the autopsy's one V2 variable; everything that worked stays"""
    ad = d['ad']
    keys = [x[0] for x in ad['structure']] if ad.get('structure') else [k for k, _, _ in STRUCTURE]
    prompt = f"""You are revising one long-form native ad (a real 50+ woman's Facebook / blog post) into V2.
{scope(d.get('avatar'), d.get('focus'))}
{VOICE}
{NATIVE_CRAFT}
{PROOF_RULE}
THE AUTOPSY'S ONE CHANGE (test ONE variable so we know what worked):
VARIABLE: {a['v2'].get('variable')}
HYPOTHESIS: {a['v2'].get('hypothesis')}
PLAN: {a['v2'].get('how')}
FATAL FLAW IT FIXES: {a.get('fatal_flaw')}
KEEP UNCHANGED (what worked): {json.dumps(a.get('worked') or [])}
THE CURRENT POST, by beat:
{json.dumps(ad.get('beats') or [dict(key='post', text=ad.get('copy', ''))])[:30000]}

Rewrite ONLY what the variable requires. Every beat the variable does not touch stays word for word. Keep the social_proof beat
short and in-story. Same narrator, same facts, same offer, roughly the same length unless the variable is about length. Never add invented proof.
Reply JSON only: {{"beats": [{{"key": "one of {keys}", "text": "..."}}], "changed": ["one line per change you made"]}}"""
    r = llm.copy(prompt, 0.7, 'native_edit')
    beats = [x for x in r.get('beats', []) if isinstance(x, dict) and x.get('text')]
    beats.sort(key=lambda x: keys.index(x['key']) if x.get('key') in keys else 99)
    for x in beats:
        x['text'] = re.sub(r'\[(?:[^\]]*\b(?:link|url|here)\b[^\]]*)\]', LINK, x['text'], flags=re.I)
    return dict(beats=plain_all(beats), changed=r.get('changed') or [], model=r.get('_model'))


@router.post('/api/native/{sid}/autopsy')
async def r_autopsy(req: Request, sid: str):
    """run the autopsy on this draft's copy (default) or on any pasted ad; runs in the background, the page polls"""
    _need(req)
    b = await req.json()
    d = load(sid)
    src = b.get('source') or 'draft'
    text = (b.get('text') or '').strip() if src == 'pasted' else (d.get('ad') or {}).get('copy', '')
    if len(text.split()) < 60:
        raise HTTPException(400, 'paste the full ad text (at least a few paragraphs)' if src == 'pasted' else 'write the ad first')
    args = dict(text=text, metrics=b.get('metrics') or {}, demo=b.get('demo') or '', image=b.get('image') or '', kind=b.get('kind') or ('ours' if src == 'draft' else 'competitor'),
                avatar=d.get('avatar'), focus=d.get('focus', ''), model=b.get('model'))
    def apply(x, r):
        r.update(id=uuid.uuid4().hex[:8], t=time.time(), source=src, label=(b.get('label') or '').strip()[:80] or
                 ('This draft' if src == 'draft' else 'Pasted ad'), words=len(text.split()))
        x['autopsies'] = (x.get('autopsies') or []) + [r]
    return await asyncio.to_thread(_bg, sid, 'autopsy', lambda: autopsy(args), apply)


@router.post('/api/native/{sid}/autopsy/{aid}/v2')
async def r_autopsy_v2(req: Request, sid: str, aid: str):
    """apply the autopsy's one V2 change to this draft: the current copy is kept as a saved version first"""
    _need(req)
    d = load(sid)
    a = next((x for x in d.get('autopsies') or [] if x.get('id') == aid), None)
    if not a or not (a.get('v2') or {}).get('variable'):
        raise HTTPException(400, 'that autopsy has no V2 plan')
    if not d.get('ad') or a.get('source') != 'draft':
        raise HTTPException(400, 'V2 rewrites apply to an autopsy of this draft')
    def apply(x, r):
        cp = x['ad'].get('copy', '')
        x.setdefault('copy_versions', []).append(dict(id=uuid.uuid4().hex[:8], label='Before V2 (' + (a['v2'].get('variable') or '')[:50] + ')',
                                                      copy=cp, words=len(cp.split()), t=time.time()))
        x['ad']['beats'] = r['beats']
        x['ad']['copy'] = '\n\n'.join(b_['text'].strip() for b_ in r['beats'])
        x['ad']['words'] = len(x['ad']['copy'].split())
        x['ad']['v2'] = dict(autopsy=aid, variable=a['v2'].get('variable'), changed=r['changed'], model=r['model'], t=time.time())
        x['ad']['beats_stale'] = False
    def fn():
        r = write_v2(d, a)
        if not r['beats']:
            raise RuntimeError('no rewrite came back, try again')
        return r
    return await asyncio.to_thread(_bg, sid, 'v2', fn, apply)


def own_concept(b):
    """Benson's own image idea in plain words -> one native image prompt"""
    prompt = f"""{IMAGE_FRAMEWORK}
{PHOTO_RULE}
THE POST THIS IMAGE GOES WITH (context):
{(b.get('context') or '')[:9000]}

BENSON'S OWN IMAGE IDEA (keep his idea; do not swap it for a different one):
<<<{b['idea']}>>>

Turn his idea into one detailed native image prompt that looks like a naturally captured casual smartphone photo a 50+ woman could have taken: candid,
never staged, glossy or AI-looking, no text overlays. Keep every specific he gave. Fill in what he left out (setting, light, camera,
small imperfections) to match the story. Reply JSON only: {{"archetype": "short label for the kind of image", "why": "one line: why it
stops her scrolling", "prompt": "detailed image prompt: subject, setting, light, casual handheld angle, small real-photo flaws, following the PHOTO REALISM RULE; start with \"A naturally captured casual smartphone photo\", imperfections"}}"""
    r = llm.copy(prompt, 0.7, b.get('model') or 'native_edit')
    if not r.get('prompt'):
        raise HTTPException(502, 'no prompt came back, try again')
    return dict(archetype=r.get('archetype') or 'YOUR IDEA', why=r.get('why', ''), prompt=r['prompt'], model=r.get('_model'))


@router.post('/api/native/{sid}/own_concept')
async def r_own_concept(req: Request, sid: str):
    _need(req)
    b = await req.json()
    if not (b.get('idea') or '').strip():
        raise HTTPException(400, 'describe your image idea first')
    d = load(sid)
    b['context'] = (d.get('ad') or {}).get('copy', '')
    c = await asyncio.to_thread(own_concept, b)
    m = c.pop('model', None)
    d = update(sid, lambda x: x.__setitem__('concepts', (x.get('concepts') or []) + [c]))
    return dict(d, _model=m)


@router.post('/api/native/{sid}/concepts')
async def r_concepts(req: Request, sid: str):
    _need(req)
    d = load(sid)
    if not d.get('ad'):
        raise HTTPException(400, 'write the ad first')
    cp = d['ad']['copy']
    used = list(d.get('concept_history') or []) + [c.get('prompt', '') for c in (d.get('concepts') or [])]
    used = list(dict.fromkeys(u for u in used if u))

    b = await req.json()
    aspect = b.get('aspect') if b.get('aspect') in ('4:5', '1:1', '9:16') else '4:5'
    auto = bool(b.get('generate')) and bool(drama_api._ctx['keys']().get('kie'))

    def apply(x, r):
        x['concepts'] = (x.get('concepts') or []) + r
        x['concept_history'] = (list(x.get('concept_history') or []) + [c.get('prompt', '') for c in r])[-80:]

    def fn():
        r = image_concepts(dict(copy=cp, used=used))
        if auto:                                   # Benson: generate every idea right away, no per-image click
            def kick():
                for c in r:
                    try:
                        start_image(sid, c['prompt'], c.get('archetype'), aspect)
                    except Exception as e:
                        print('[native] auto image failed to start:', e, flush=True)
                    time.sleep(1.5)
            threading.Thread(target=kick, daemon=True).start()
        return r
    return _bg(sid, 'concepts', fn, apply)


@router.post('/api/native/{sid}/image')
async def r_image(req: Request, sid: str):
    _need(req)
    b = await req.json()
    if float(b.get('approved_usd') or 0) < IMG_EST - 0.001:
        raise HTTPException(400, f'approve about ${IMG_EST} first')
    if not drama_api._ctx['keys']().get('kie'):
        raise HTTPException(400, 'add your Kie key in Settings')
    aspect = b.get('aspect') if b.get('aspect') in ('4:5', '1:1', '9:16') else '4:5'
    start_image(sid, b['prompt'], b.get('archetype'), aspect)
    return load(sid)


@router.post('/api/native/{sid}/image/{k}/delete')
async def r_image_del(req: Request, sid: str, k: str):
    _need(req)
    def rm(x):
        v = x['images'].pop(k, None)
        if v and v.get('file'):
            try:
                os.remove(f"{NDIR}/{os.path.basename(sid)}/{os.path.basename(v['file'])}")
            except OSError:
                pass
    update(sid, rm)
    return load(sid)


@router.get('/api/native')
def r_list(req: Request):
    _need(req)
    out = []
    for sid in sorted(os.listdir(NDIR), reverse=True)[:40]:
        try:
            d = load(sid)
            out.append(dict(id=sid, avatar=d.get('avatar_name'), title=(d.get('ad') or {}).get('title') or (d.get('angle') or {}).get('name') or 'diagnosis only',
                            words=(d.get('ad') or {}).get('words'), images=sum(1 for v in d['images'].values() if v.get('state') == 'done')))
        except Exception:
            pass
    return out


@router.get('/api/native/frameworks')
def r_frameworks(req: Request):
    _need(req)
    import natfw
    return dict(frameworks=natfw.all_frameworks(), language=natfw.LANGUAGE_FINDINGS)


@router.post('/api/native/frameworks/import')
async def r_fw_import(req: Request):
    """paste the FRAMEWORK LIBRARY json block from the daily analysis doc"""
    _need(req)
    import natfw
    b = await req.json()
    t = str(b.get('text') or '')
    m = re.search(r'\[[\s\S]*\]', t)
    try:
        items = json.loads(m.group(0) if m else t)
    except Exception:
        raise HTTPException(400, 'Paste the json block from the FRAMEWORK LIBRARY section (it starts with [ and ends with ]).')
    if isinstance(items, dict):
        items = items.get('frameworks') or [items]
    return dict(added=natfw.ingest(items, 'pasted from daily analysis ' + time.strftime('%Y-%m-%d')), total=len(natfw.all_frameworks()))


@router.get('/api/native/frameworks/list')
def r_fw_list(req: Request):
    """for the daily swipefile task: what is already in the library (so it only adds new skeletons)"""
    import natfw, hmac as _h
    if not _h.compare_digest(req.headers.get('x-fw-key', ''), natfw.key()):
        raise HTTPException(403)
    return dict(frameworks=[dict(id=x['id'], name=x['name'], source=x['source'], hook=x['hook'][:200],
                                 beats=[bt['title'] for bt in x['beats']]) for x in natfw.all_frameworks()])


@router.get('/admin/native_fw_key')
def r_fw_key(req: Request):
    import natfw, hmac as _h
    if not _h.compare_digest(req.headers.get('x-key', ''), os.environ.get('INGEST_KEY', '') or '\0'):
        raise HTTPException(403)
    return dict(key=natfw.key())


@router.post('/api/native/frameworks/ingest')
async def r_fw_ingest(req: Request):
    """the daily swipefile task adds new frameworks here (its own key, nothing else in the app accepts it)"""
    import natfw, hmac as _h
    if not _h.compare_digest(req.headers.get('x-fw-key', ''), natfw.key()):
        raise HTTPException(403)
    b = await req.json()
    return dict(added=natfw.ingest(b.get('frameworks') or [], str(b.get('source') or '')), total=len(natfw.all_frameworks()))


@router.get('/api/native/buyers')
def r_buyers(req: Request):
    """every Celani buyer-survey line in the Research Map, by lens, with its real quotes"""
    _need(req)
    st = scriptgen.research_store()
    return [dict(lens=it['lens'], theme=it.get('theme'), n=it.get('n'), quotes=[q.get('t') for q in it.get('quotes', [])][:6])
            for it in st['items'] if it['avatar'] == 'buyers']


@router.get('/api/native/meta')
def r_meta(req: Request):
    _need(req)
    import natfw
    return dict(structure=[dict(key=k, title=t, how=h) for k, t, h in STRUCTURE],
                frameworks=[dict(id=x['id'], name=x['name'], best_for=x['best_for'], source=x['source'], words=x['words'], builtin=x.get('builtin', False),
                                 beats=[[bt['key'], bt['title']] for bt in x['beats']]) for x in natfw.all_frameworks()], img_est=IMG_EST, claude=llm.has_claude(),
                context=bool(llm.context()))


@router.get('/api/native/{sid}')
def r_get(req: Request, sid: str):
    _need(req)
    d = load(sid)
    _resume(d)
    ad = d.get('ad') or {}
    if ad.get('copy') and not (d.get('writing') or {}).get('state') == 'writing' and plain_ad(dict(ad)) != ad:   # older drafts: digits, no dashes
        update(sid, lambda x: x.update(ad=plain_ad(x['ad'])))
    return load(sid)


@router.get('/api/native/{sid}/file/{fn}')
def r_file(req: Request, sid: str, fn: str, dl: int = 0):
    _need(req)
    p = f'{NDIR}/{os.path.basename(sid)}/{os.path.basename(fn)}'
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, filename=fn if dl else None)
