"""Drama ads: AI-generated family/workplace confrontation dramas with a product payoff.

Reverse-engineered from Misu's top-impression drama ads (dailymisu.com, Oct 2026) and other long-running story ads.
Pipeline: brief -> script (Gemini, playbook below) -> cast portraits + location (Kie nano-banana-pro)
-> Omni characters + locked voices (Kie gemini-omni-character / -audio, free) -> one Kie video per shot
(gemini-omni-video, dialogue spoken by the locked voices) -> assembly (trim, real product cutaways, subtitles,
music, end card) in drama_render.py.
"""
import os, json, re, time, uuid, threading, urllib.request
import picker

DATA = os.environ.get('ADGEN_DATA', '/data')
DDIR = DATA + '/dramas'
os.makedirs(DDIR, exist_ok=True)

# Omni preset voices (gemini-omni-audio audio_id enum, a subset that covers ages/genders)
VOICES = {
    'female_warm_40s': ('kore', 'Warm, firm woman in her 40s, natural American conversational delivery, a little tired, real not theatrical.'),
    'female_older_60s': ('sulafat', 'Woman in her 60s, warm but proud, slightly raspy, Southern-American lilt, speaks plainly.'),
    'female_young_20s': ('leda', 'Young woman in her 20s, quick, casual, a little sarcastic, natural American.'),
    'female_bright_30s': ('aoede', 'Woman in her 30s, bright and direct, natural American, emotional when hurt.'),
    'male_40s': ('charon', 'Man in his 40s, low and calm, dry humor, natural American.'),
    'male_older_60s': ('algenib', 'Man in his 60s, gravelly, slow, stubborn, natural American.'),
    'male_young_20s': ('puck', 'Young man in his 20s, upbeat, casual, natural American.'),
}

AVATARS = {
    'dog': 'Dog owner whose house smells like dog. They bathe the dog and wash the bedding and still smell it walking in the door; '
           'the smell lives in the couch, carpet and dog bed. Nose blind at home; guests and in-laws notice. Core fear: being judged as a '
           'dirty, neglectful owner without knowing it. Failed fixes: Febreze/plug-ins ("dog smell with a side of tropical breeze"), '
           'baking soda, carpet shampoo, candles, washing everything every week.',
    'cat': 'Cat owner with cat pee smell. The cat peed on the rug/couch/carpet; they cleaned the spot and can still smell it, especially on '
           'humid days or when they come home. Urine soaks into the pad underneath. Failed fixes: sprays that perfume it, vinegar, '
           'baking soda, steam cleaning (which sets it). Fear: guests smelling it, being "the cat lady house".',
    'cna': 'CNAs / nursing-home and home-care workers and families caring for an elderly parent at home. Old urine soaks into carpet, '
           'mattress and recliner; the "nursing home smell" follows them home or lives in mom\'s room. Failed fixes: air fresheners, '
           'mopping, washing sheets ("you can wash the sheets, you can\'t wash a mattress"). Fear: their parent\'s home smelling like a '
           'nursing home, visitors noticing, the parent feeling ashamed.',
    'guests': 'Homeowner who just found out their house smells (a guest, in-law or new partner said something). Nose blind. The smell '
              'lives in soft surfaces: couch, rug, curtains, car seats. Failed fixes: candles, plug-ins, Febreze, baking soda.',
}

PRODUCT_FACTS = """PRODUCT: the Celani Odor Gun. A handheld cordless sprayer that turns Celani's enzyme odor formula into a very fine mist.
APPROVED CLAIMS (use only these, in plain words):
- The enzyme formula breaks down the urine/odor in the fibers instead of covering it with perfume.
- The fine mist reaches down into the couch/rug/mattress where the smell soaked in; sprays and wipes only touch the top.
- No scrubbing, no soaking, nothing stays wet.
- Safe to use around pets and kids when used as directed (never show spraying toward a pet or person).
- 30 day money back guarantee. Every order comes with 3 free gifts right now.
BANNED: UV, disinfecting/sanitizing/killing germs, "in 3 seconds", "100% safe", medical or health claims, doctors/vets/experts
endorsing it, studies or statistics, made-up numbers of customers, claiming it is a real customer's story."""

PLAYBOOK = """You write AI-generated DRAMA video ads in the exact style of Misu's top-spending ads on Facebook (4-5 minute family
confrontation dramas with ~40% product payoff). What makes them work, which you must copy:
1. COLD OPEN MID-CONFRONTATION. Line 1 is an accusation or exposed secret said to someone's face, e.g. "You told everybody I had my
   stomach done?" No intro, no narrator, no establishing shot. The viewer is dropped into the fight.
2. A RELATABLE ANTAGONIST from the hero's own circle (sister-in-law, mother-in-law, sister, coworker, neighbor) who judged, gossiped
   about or humiliated the hero over the problem. The antagonist is not evil: frustrated, jealous or ashamed, and becomes the convert.
3. A PROOF PROP in the first 15 seconds: a group-chat text, a photo, a comment someone left, a smell-related remark repeated.
4. PING-PONG DIALOGUE: one line per shot, 3 to 14 words (hard max 16; split longer thoughts across two shots), interruptions ("No. Here. Read it."), people talking over each other,
   plain everyday speech, contractions, no marketing language. Every 3-5 lines raise the stakes or reveal something new.
5. FALSE SOLUTIONS named by the characters (what they tried and why it failed) before any product.
6. AN EMOTIONAL ANCHOR MEMORY around the middle: a specific day the problem ruined (a party, a graduation, the in-laws' visit).
   This is the most human moment; keep it quiet and specific.
7. MECHANISM AS CURIOUS Q&A: the skeptic asks "what's that got to do with...", the mentor explains the mechanism in one or two simple
   sentences, the skeptic pushes back once, the mentor answers.
8. PRODUCT REVEAL feels incidental: pulled from a cabinet/closet ("You've been in this closet twice today"), named once, the skeptic
   handles it, the mentor shows it working on the problem spot, the skeptic reacts with surprise. Product first appears at 55-65% of
   runtime. Never earlier than 50%.
9. PAYOFF / VINDICATION: the antagonist apologizes or publicly takes it back (voice note to the family chat, says it at dinner).
10. NATURAL CTA in dialogue at the very end: one character asks for the link, the other mentions the deal and urgency
   ("they've got 3 free gifts with it right now, it sells out, so don't wait"), then a warm button line (photo, hug, dinner call).
STORY LOGIC THAT MAKES IT LAND (from the Misu winner "You told everybody I had my stomach done?"):
- The HERO already fixed the problem before the fight starts. The antagonist's accusation/gossip is outdated or wrong, so the
  confrontation turns into vindication. The HERO is also the mentor who explains the fix; the antagonist is the skeptic who converts.
- The antagonist never magically knows about the product. They hear about it from the hero.
BEATS, in order, with share of runtime (put the beat key on every shot):
 cold_open 0-8% (the accusation) | proof 8-15% (the text/photo/remark) | false_fixes 15-28% (what everyone tried) |
 memory 28-40% (the day it ruined, quiet and specific) | reversal 40-50% (antagonist notices it's different now: "it doesn't
 smell..." / "you look different") | mechanism 50-60% (skeptic asks how, hero explains simply, skeptic pushes back once) |
 reveal 60-72% (hero pulls it from a cabinet/closet, names it once; product_cutaway set) | test 72-80% (skeptic tries/smells, reacts) |
 apology 80-90% (antagonist takes it back to the family) | cta 90-100% (link + offer + urgency in dialogue, warm button line).
STAGING: ONE location, 2-3 recurring characters (+ optional walk-on), grounded realistic home lighting, shot/reverse-shot coverage,
mostly medium close-ups and over-the-shoulder two-shots, occasional wide two-shot for reactions. Characters are ordinary people of the
target age, not models.
AI LIMITS: AI video draws the product wrong, so the product must NEVER appear in an AI shot. Characters may hold it only off-frame or
talk about it; set "product_cutaway" to the surface being sprayed (e.g. "couch") on the 2-4 shots where the product should be seen,
and the editor will cut to real product footage for part of that shot while the dialogue continues.
This is a DRAMATIZATION with fictional characters. Never present it as a real customer or real event, never invent doctors, vets,
studies, statistics or reviews.
""" + """
PERFORMANCE CRAFT (from our editor's best Seedance/Flow prompts, 11-09). Every shot must feel like real people caught on a phone:
- Characters are ALREADY MID-ACTION in the first frame (entering, drying a dish, setting down a bag, scrolling a phone, folding laundry).
  Never two people standing still facing each other, never a posed tableau.
- Write 2-3 TIMED BEATS per shot ("0-2s she sets the casserole down", "on 'again' her smile drops", "2-4s he glances at the couch").
  Something visibly changes by the end of the shot. Tie each emotional turn to a specific word of the line.
- Listeners react while the speaker talks: a small nod, a jaw clench, eyes flicking to the couch, a forced polite smile.
- Background life where it fits: a dog crossing behind, a kid running past, a TV on low, a curtain moving.
- Micro-expressions over big acting: "her smile fades just a little", "a tiny exhausted breath". Never theatrical, no shouting,
  no exaggerated crying.
- Eye-line: in drama nobody looks at the camera. They look at each other, at the couch, at the phone in their hand.
- Camera is a PERSON in the room: give each shot a distance, height and angle ("about 1 m away, chest height, slightly off-center over
  Denise's shoulder"). Vary distance shot to shot (wide 2 m, medium 1 m, tight 60 cm close-up).
- Delivery notes: pace, the one word to stress, and the feeling underneath ("polite on top, hurt underneath, not theatrical").
- Shots of 6 seconds or more are filmed as 2-3 HARD-CUT camera setups inside the one clip (e.g. medium on the speaker, then a tight
  close-up on the listener's reaction, then a wider two-shot). Write one beat per setup so each beat can become its own cut.
- Shot 1 is the HOOK: it opens mid-crisis on the most dramatic moment and is filmed with a cinematic micro-drama look."""

SCHEMA = """Reply with JSON only:
{"title": "short internal title",
 "logline": "one sentence",
 "hook_text": "the first line, used as the ad's thumbnail text",
 "location": {"name": "e.g. Denise's living room", "description": "detailed visual description of ONE location: room, furniture,
   the problem surface (couch/rug/recliner), time of day, light, color palette. Realistic American home.",
   "set_dressing": ["5-8 specific lived-in props that stay in every shot, e.g. 'fridge with kids drawings'", "..."]},
 "cast": [{"name": "Ruth", "role": "hero|antagonist|mentor|walk-on", "age": 52, "gender": "female",
   "look": "ethnicity, build, face, hair, wardrobe (specific colors), one distinctive detail", "voice": "one of VOICE_KEYS",
   "personality": "how they talk", "voice_desc": "e.g. 58-year-old American woman, Southern lilt, warm but proud, slightly raspy"}],
 "shots": [{"n": 1, "beat": "cold_open", "speaker": "Ruth", "line": "exact spoken line", "listeners": ["Denise"],
   "framing": "medium close-up on Ruth over Denise's shoulder", "action": "what they physically do", "emotion": "hurt, sharp",
   "camera": "about 1 m away, chest height, slightly off-center over Denise's shoulder",
   "beats": ["0-2s: Ruth sets the casserole on the counter, already mid-sentence", "on 'everybody' her jaw tightens",
             "end: Denise's eyes flick to the couch, she says nothing"],
   "delivery": "low and controlled, stress 'everybody', hurt underneath, not theatrical",
   "seconds": 4, "product_cutaway": null}],
 "end_card": "short offer line for the end banner"}
Rules for shots: seconds is 4, 6, 8 or 10 and must fit the line spoken at a natural pace (about 2.5 words/second plus a beat);
every shot has exactly one speaker; the spoken words of ALL lines added together must be about TARGET_SECONDS x 2.4 words
(people speak ~2.7 words/second), so the finished ad lands at TARGET_SECONDS +/- 15%."""


PIXAR_NOTE = """STYLE: this is a 3D ANIMATED story (high-end animated feature film look). Characters are stylized, expressive and
warm, which lets the story be bigger and more emotional than live action: exaggerated reactions, visual metaphors, montages,
time jumps and flashbacks all work. Keep the dialogue/narration plain and human."""

PIXAR_NARRATOR_PLAYBOOK = """You write NARRATED 3D-ANIMATED STORY ads in the exact format of Misu's "Lisa" ad (8 minutes, Pixar-style 3D,
relaunched because it kept winning). What makes it work, which you must copy:
1. FIRST-PERSON NARRATOR who is a family member of the hero (stepdaughter, son, granddaughter, husband), telling it like a
   confession to a friend. Line 1 is a shocking personal reveal with a specific detail: "I was 25 when I caught my dad..." /
   "My mother-in-law said it out loud at Thanksgiving, in front of everyone." No brand, no product, no intro.
2. THE HERO IS SELFLESS AND WRONGED: show the years of devotion first (raising kids, caring for a sick parent, rescuing the dog),
   then the betrayal or humiliation (someone mocks her, leaves her, or the family stops visiting). The viewer must love her.
3. LOW POINT IN A MIRROR: the hero blames herself in one quiet, specific scene ("Maybe they're right. Maybe it's me.").
4. FAILURE MONTAGE: quick scenes of everything she tried (candles, Febreze, plug-ins, baking soda, carpet shampoo, scrubbing at
   midnight), each failing. One line of narration per failed fix.
5. THE NARRATOR INTERVENES and brings the fix home. Product named ONCE here (around 15-22% of runtime). set product_cutaway.
6. MECHANISM AS AN ANIMATED CROSS-SECTION, narrated simply: inside the couch/rug/mattress fibers, the old odor soaked deep down
   where sprays never reach; a fine mist drifting down into the fibers and the odor breaking apart. Never show the product itself in
   these shots, only fibers, droplets and the odor (drawn as murky clouds) dissolving.
7. TRANSFORMATION MONTAGE with time stamps ("Week 1...", "By week 3..."): small, believable wins first (she walks in and doesn't
   smell it), then social wins (guests stay, the dog is back on the couch, the grandkids visit).
8. VINDICATION SCENE: the person who mocked or left her walks in and is stunned; she is gracious, not cruel. Biggest emotional payoff.
9. PAY IT FORWARD: a stranger or friend with the same problem confides in her; she tells her what worked (second product mention,
   set product_cutaway). This re-sells the product through the hero.
10. EPILOGUE + CTA spoken by the narrator: a reflective line about the hero, then the offer and urgency in plain words
   ("They've got 3 free gifts with every order right now, and it sells out, so don't wait.").
BEATS, in order, with share of runtime (put the beat key on every shot):
 hook 0-3% | backstory 3-10% | betrayal 10-16% | low_point 16-20% | false_fixes 20-25% | intervention 25-30% (product named, cutaway) |
 mechanism 30-40% | transformation 40-58% | vindication 58-74% | pay_it_forward 74-82% (cutaway) | epilogue 82-90% | cta 90-100%.
STAGING: many short scenes in different places (home, car, kitchen, a restaurant, a doctor's waiting room...), a new image every
2.5-4 seconds. The NARRATOR speaks every line in voice-over; characters on screen act and react but never speak on screen.
AI LIMITS: AI draws the product wrong, so the product must NEVER be drawn. When the hero uses it, set "product_cutaway" to the surface
(e.g. "couch") and the editor cuts to real product footage for part of that shot while the narration continues.
This is a DRAMATIZATION with fictional characters. Never present it as a real customer or real event, never invent doctors, vets,
studies, statistics or reviews."""

HERO_NOTE = """THE HERO IS THE FORMULA, NOT THE GUN: in the mechanism scenes, the enzymes in Celani's formula appear as small
friendly animated characters (calm, confident little workers) going deep into the fabric fibers, where the odor lives as grumpy,
cute-gross smell blobs. The enzymes break the odor down on a molecular level until nothing is left, so the smell has nothing to come
back from. Never say they kill germs or disinfect. The Odor Gun itself is NEVER drawn or animated (AI draws it
wrong): set product_cutaway on the 2-4 shots where it should be seen and the editor cuts to real footage of the gun spraying that surface."""

CLAY_NOTE = """STYLE: high-end CLAYMATION stop-motion (Aardman / premium European stop-motion ads). Handmade, tactile, intimate and
trustworthy. The narration is intimate and a little hushed, like a friend telling you something they care about, not a salesperson:
slightly slower, let lines breathe. Characters NEVER speak on screen, even if a line is in first person from a character's point of view
(the voice-over does the personification). Stage scenes in MEDIUM shots (no extreme close-ups), keep motion simple and in place (slump,
shudder, look up, sigh) rather than walking, keep one hero character per frame with others still, and prefer one warm home set. Hard cuts
and soft dissolves both work. Visual metaphors in clay are welcome (a cross-section diorama of the couch cushion, odor as little clay
blobs)."""

TALK_PLAYBOOK = """You write PIXAR-STYLE TALKING-CHARACTER video ads (the format of Vue's nose patch, Flakes and +COOL ads): the problem and the
failed fixes are PERSONIFIED as expressive 3D animated characters who talk straight to camera with attitude and comedy, then the hero
characters arrive as the calm, confident fix. What makes it work, which you must copy:
1. HOOK: the PROBLEM CHARACTER speaks first, to camera, in its own setting, with a cocky or exasperated line that also tells the viewer
   something they did not know. E.g. a grumpy odor blob lounging deep inside a couch cushion: "Go ahead. Light another candle. I live
   in your couch, not in the air." No brand, no product in the first lines.
2. SYMPTOM / FAILED-FIX CHARACTERS each get their own scene and 1-3 lines: the air freshener can that admits it only covers it up, the
   scented candle, the carpet shampoo bottle that left it wet and worse, the couch cushion that is soaked through, the dog bed. Generic
   objects only, NO real brand names. Each one has a distinct personality (smug, sheepish, exhausted, panicked). Comedy and confession
   land the mechanism harder than narration.
3. THE MECHANISM comes out of the characters' mouths: the odor explains it is soaked deep in the fibers where sprays and wipes never reach.
4. THE HEROES are the enzyme characters from Celani's formula (see HERO NOTE). Calm, warm, confident voices. They explain
   the fix in one or two plain sentences each and deal with the odor blob (break it down, it fades away; never "kill").
5. REAL PRODUCT: the gun is named and shown only as real footage (product_cutaway) while a hero character keeps talking.
6. PAYOFF: the couch cushion / owner's home is fresh; the odor blob is gone or sulks off; a quick before/after beat.
7. CTA spoken by a hero character: offer + guarantee + "tap below", with a final confident button line.
RULES: one speaker per shot and every character gets its own shot to talk (vertical 9:16 frames crowd fast); 2 to 5 characters
total; lines are 4 to 14 words, punchy and conversational; match each voice to the character's archetype, not to a customer
demographic (a gravelly male voice for the grumpy odor, a bright voice for an enzyme). A human owner may appear silently in a
scene or two (sniffing the couch, smiling at the end) but does not speak.
This is an animated ad with fictional characters. Never present it as a real customer, never invent doctors, vets, studies,
statistics or reviews."""

TALK_SCHEMA = """Reply with JSON only:
{"title": "short internal title",
 "logline": "one sentence",
 "hook_text": "the first line, used as the thumbnail text",
 "location": {"name": "e.g. the living room couch", "description": "the main real-world set: a cozy American living room with the
   problem couch/rug, light and color palette. Microscopic scenes inside the fibers are described per shot in framing."},
 "cast": [{"name": "Odor", "role": "problem|failed_fix|hero|owner", "age": 45, "gender": "male",
   "look": "what the personified character IS and looks like: object/creature, size, colors, face, eyes, arms, one distinctive detail",
   "voice": "one of VOICE_KEYS (pick by archetype)", "personality": "how it talks"}],
 "shots": [{"n": 1, "beat": "hook|failed_fix|mechanism|hero|proof|cta", "speaker": "Odor", "line": "exact spoken line",
   "listeners": [], "framing": "where it is and the camera framing, e.g. medium close-up deep inside the couch cushion fibers",
   "action": "how it moves while talking (1-2 movements max: shakes, sloshes, glows, leans in)", "emotion": "delivery: smug, nervous, calm...",
   "seconds": 4, "product_cutaway": null}],
 "end_card": "short offer line for the end banner"}
Rules for shots: exactly one speaker per shot (listeners usually empty); seconds is 4, 6, 8 or 10 and must fit the line at about
2.7 words/second plus a beat; the spoken words of ALL lines together must be about TARGET_SECONDS x 2.4 words so the ad lands at
TARGET_SECONDS +/- 15%. product_cutaway is null or ONE surface word for the real footage (couch, rug, carpet, dog bed, mattress,
car seat). Age/gender only drive the voice; the look is the character."""

CLAY_STYLE = ('High-end claymation stop-motion animation still: every character, object and set piece sculpted from plasticine with '
              'visible clay texture and visible thumbprint impressions, miniature handcrafted set, soft warm diffused lighting, warm earthy '
              'color palette, NO cool blue-grey tones, medium shot framing (not extreme macro), tactile handmade quality, vertical 9:16. '
              'Human faces: smooth youthful clay skin with subtle thumbprint texture, soft features (not heavy or aged). No text, no '
              'subtitles, no logos, no music. No spray bottles, sprayers or cleaning products anywhere in frame.')

NARR_SCHEMA = """Reply with JSON only:
{"title": "short internal title",
 "logline": "one sentence",
 "hook_text": "the first narration line, used as the thumbnail text",
 "location": {"name": "the hero's home", "description": "detailed visual description of the hero's main room: furniture, the problem
   surface (couch/rug/recliner), light, color palette. Other scenes can be anywhere; describe them in each shot's visual."},
 "cast": [{"name": "Narrator name", "role": "narrator", "age": 25, "gender": "female", "look": "...", "personality": "..."},
          {"name": "Lisa", "role": "hero", "age": 52, "gender": "female",
   "look": "ethnicity, build, face, hair, wardrobe (specific colors), one distinctive detail", "personality": "..."}],
 "shots": [{"n": 1, "beat": "hook", "line": "exact narration for this scene (voice-over)", "characters": ["Lisa"],
   "visual": "what we SEE: place, who, what they do, expression, camera framing",
   "beats": ["2-3 timed beats, one per camera setup, e.g. '0-1.5s: medium two-shot, he gestures at the candles while she listens'",
             "'1.5-3s: close-up, her eyes slowly widen'", "'3-4s: slow push-in on the glowing plug-ins'"],
   "emotion": "the feeling this shot must land", "seconds": 4, "product_cutaway": null}],
 "end_card": "short offer line for the end banner"}
Rules: 2-4 recurring characters (narrator, hero, antagonist, optional friend); characters lists at most 3 names from cast (can be empty
for a cross-section or an object close-up); each line is 6 to 14 words of narration; seconds is 4, 6, 8 or 10 and must fit the line
read at ~2.6 words/second. HARD LENGTH LIMIT: the narration of ALL lines together must be at most TARGET_WORDS words (count them),
so the ad lands at TARGET_SECONDS. Cut backstory and montage lines before cutting the vindication or the CTA."""

PIXAR_STYLE = ('High-end 3D animated feature film still, modern Pixar/Disney-style CGI: stylized expressive characters with soft rounded '
               'features and big emotive eyes, subsurface scattering on skin, detailed cozy environments, warm cinematic lighting with soft '
               'shadows, shallow depth of field, rich warm color palette, vertical 9:16. No text, no subtitles, no logos, no music. '
               'No spray bottles, sprayers or cleaning products anywhere in frame.')


def _gem(prompt, temperature):
    ks = [x for x in (picker._key('gemini2'), picker._key('gemini')) if x]
    last = None
    models = ['gemini-3.5-flash', 'gemini-3.7-flash', 'gemini-flash-latest', 'gemini-3.5-flash', 'gemini-flash-lite-latest', 'gemini-3.5-flash']
    for attempt in range(6):
        k = ks[attempt % len(ks)]
        m = models[attempt]
        gc = dict(responseMimeType='application/json', temperature=temperature, maxOutputTokens=16000)
        if '3.' in m:
            gc['thinkingConfig'] = {'thinkingLevel': 'low'}
        body = dict(contents=[dict(parts=[dict(text=prompt)])], generationConfig=gc)
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}',
                                         data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=120))
            return json.loads(r['candidates'][0]['content']['parts'][0]['text'])
        except Exception as e:
            last = f'{m}: {e}'; time.sleep(4 * (attempt + 1))
    raise RuntimeError(f'script writer failed: {last}')


def is_pixar(brief):
    """any animated style (Pixar 3D or claymation); the Animation tab"""
    return (brief or {}).get('style') in ('pixar', 'clay')


def is_clay(brief):
    return (brief or {}).get('style') == 'clay'


def is_talk(brief):
    """Pixar talking-character cast: personified objects lip-sync to camera"""
    return (brief or {}).get('format') == 'talking' and not is_clay(brief)


def is_narr(brief):
    # claymation is always voice-over only: characters never move their mouths
    return (brief or {}).get('format') == 'narrator' or is_clay(brief)


AWARE_NOTE = dict(unaware='they do not know odor can be removed at the source; open on the situation, not the problem',
                  problem='they know the smell problem and feel it; open on the moment it hurts',
                  solution='they have tried sprays, candles and cleaners; open on the failed fixes',
                  product='they have seen odor guns; open on why this one is different',
                  most='they know Celani; open close to the offer')


def research_block(brief):
    """Research Map lines + the chosen angle, so the conflict and the dialogue come from real customer words"""
    out = []
    if brief.get('angle'):
        out.append(f"ANGLE TO BUILD THE WHOLE STORY ON: {brief['angle']}")
    if brief.get('emotion'):
        out.append(f"EMOTION TO HIT AT THE PEAK: {brief['emotion']}")
    if brief.get('awareness') in AWARE_NOTE and brief.get('research'):
        out.append(f"AUDIENCE AWARENESS: {AWARE_NOTE[brief['awareness']]}")
    if brief.get('research'):
        out.append("REAL CUSTOMER RESEARCH (ranked by how many people said it; R = Reddit, B = buyer post-purchase survey). "
                   "Build the conflict, the judging relative's lines, the failed fixes and the payoff from the most mentioned lines. "
                   "Put their exact phrases in the characters' (or narrator's) mouths where natural. Never invent quotes, studies or "
                   "testimonials, and only make product claims allowed by the product facts above.\n" + brief['research'])
    return '\n'.join(out)


def write_script(brief):
    target = int(brief.get('seconds') or 90)
    narr = is_narr(brief)
    shots_hint = max(10, round(target / (4.4 if narr else 4.6 if is_talk(brief) else 5.2)))
    talk = is_talk(brief)
    book = TALK_PLAYBOOK if talk else PIXAR_NARRATOR_PLAYBOOK if narr else PLAYBOOK
    style = (CLAY_NOTE if is_clay(brief) else PIXAR_NOTE) if is_pixar(brief) else ''
    if is_pixar(brief):
        style += '\n' + HERO_NOTE
    schema = TALK_SCHEMA if talk else NARR_SCHEMA if narr else SCHEMA
    prompt = f"""{book}
{style}

{PRODUCT_FACTS}

AUDIENCE / AVATAR: {AVATARS.get(brief.get('avatar'), brief.get('avatar') or AVATARS['dog'])}
{('STORY IDEA FROM THE FOUNDER: ' + brief['idea']) if brief.get('idea') else 'Invent the story: pick the most painful, specific, believable situation for this avatar.'}
{research_block(brief)}
OFFER FOR THE CTA: {brief.get('offer') or '3 free gifts with every order and a 30 day money back guarantee'}
TARGET_SECONDS: {target} (about {shots_hint} shots). Keep every beat; compress each beat for shorter targets.
VOICE_KEYS: {', '.join(VOICES)}

{schema.replace('TARGET_SECONDS', str(target)).replace('TARGET_WORDS', str(round(target * 2.4)))}"""
    s = _gem(prompt + __import__('learnings').block('video'), 0.95)
    s['target_seconds'] = target
    return normalize(s, narr)


def _split_long(shots, max_words=16):
    out = []
    for sh in shots:
        words = str(sh.get('line', '')).split()
        if len(words) <= max_words:
            out.append(sh); continue
        parts = [p.strip() for p in re.split(r'(?<=[.?!])\s+', sh['line']) if p.strip()]
        cur = []
        groups = []
        for p in parts:
            if cur and len(' '.join(cur + [p]).split()) > max_words:
                groups.append(' '.join(cur)); cur = []
            cur.append(p)
        if cur:
            groups.append(' '.join(cur))
        for k, g in enumerate(groups):
            x = dict(sh, line=g)
            if k:                                       # continuation: tighter framing, cutaway only once
                x['framing'] = ('close-up on ' + str(sh.get('speaker')) + ', continuing') if not sh.get('visual') else sh['visual'] + ' (closer angle, continuing)'
                if sh.get('visual'):
                    x['visual'] = x['framing']
                x['product_cutaway'] = None if not sh.get('product_cutaway') or k else sh['product_cutaway']
            out.append(x)
    return out


def normalize(s, narr=False):
    names = {c['name'] for c in s.get('cast', [])}
    s['shots'] = _split_long(s.get('shots', []), 22 if narr else 16)
    for i, sh in enumerate(s.get('shots', [])):
        sh['n'] = i + 1
        words = len(str(sh.get('line', '')).split())
        need = words / 2.7 + 1.0          # natural pace + a beat; the edit trims to the speech anyway
        sh['seconds'] = min([d for d in (4, 6, 8, 10) if d >= need] or [10])
        if narr:
            sh['speaker'] = 'Narrator'
            sh['characters'] = [x for x in (sh.get('characters') or []) if x in names][:3]
            sh['framing'] = sh.get('visual') or sh.get('framing') or ''
            sh['visual'] = sh['framing']
            sh['seconds'] = min([d for d in (4, 6, 8, 10) if d >= words / 2.6 + 0.6] or [10])
        elif sh.get('speaker') not in names and names:
            sh['speaker'] = next(iter(names))
        sh.setdefault('listeners', [])
        sh['product_cutaway'] = sh.get('product_cutaway') or None
    for c in s.get('cast', []):
        if c.get('voice') not in VOICES:
            g = str(c.get('gender', '')).lower()
            a = int(c.get('age') or 40)
            c['voice'] = ('male_' if g.startswith('m') else 'female_') + ('older_60s' if a >= 58 else 'young_20s' if a < 30 else ('40s' if g.startswith('m') else 'warm_40s'))
    return s


def lint_script(s, narr=False, talk=False):
    """flag banned claims and product-in-frame risks before anything is generated"""
    bad = []
    banned = re.compile(r'\b(uv|disinfect\w*|sanitiz\w*|kills? (germs|bacteria)|3 seconds|three seconds|100% safe|study|studies|'
                        r'doctor|vet|veterinarian|scientists?|clinically|proven|percent|totally safe|completely safe|guaranteed to)\b', re.I)
    for sh in s.get('shots', []):
        for m in banned.findall(sh.get('line', '')):
            bad.append(f"shot {sh['n']}: '{m if isinstance(m, str) else m[0]}' is a banned claim word")
        if re.search(r'\b(gun|sprayer|celani)\b' if talk else r'\b(gun|sprayer|spray bottle|bottle|celani)\b', (sh.get('action', '') + ' ' + str(sh.get('framing', ''))), re.I) and not sh.get('product_cutaway'):
            bad.append(f"shot {sh['n']}: action mentions the product but no product_cutaway is set (AI would draw the wrong gun)")
    shots = s.get('shots', [])
    words = sum(len(str(sh.get('line', '')).split()) for sh in shots)
    est = words / (2.6 if narr else 2.7) + (0.25 * len(shots) if narr else 0.4 * len(shots))
    if s.get('target_seconds') and est > s['target_seconds'] * 1.25:
        bad.append(f"runs about {est:.0f}s for a {s['target_seconds']}s target: cut some lines (product held back stays)")
    first = next((sh['n'] for sh in shots if re.search(r'celani', sh.get('line', ''), re.I)), None)
    if narr:
        if first and shots and first / len(shots) < 0.12:
            bad.append(f'product is named at shot {first} of {len(shots)}: the Lisa format holds it back until ~15-22%')
    elif first and shots and first / len(shots) < 0.45:
        bad.append(f'product is named at shot {first} of {len(shots)}: the winners hold it back until ~55-65%')
    return bad


# ---------------- storage ----------------
def path(did):
    return f'{DDIR}/{os.path.basename(did)}/drama.json'


def load(did):
    return json.load(open(path(did)))


_LOCK = threading.Lock()


def save(d):
    with _LOCK:
        os.makedirs(os.path.dirname(path(d['id'])), exist_ok=True)
        p = path(d['id'])
        json.dump(d, open(p + '.tmp', 'w'), indent=1)
        os.replace(p + '.tmp', p)


def update(did, fn):
    with _LOCK:
        d = json.load(open(path(did)))
        fn(d)
        p = path(did)
        json.dump(d, open(p + '.tmp', 'w'), indent=1)
        os.replace(p + '.tmp', p)
        return d


def new(brief, script):
    did = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    d = dict(id=did, created=time.time(), brief=brief, script=script, cast={}, location={}, shots={}, render={})
    save(d)
    return d


def listing():
    out = []
    for did in sorted(os.listdir(DDIR), reverse=True)[:40]:
        try:
            d = load(did)
            out.append(dict(id=did, title=d['script'].get('title'), shots=len(d['script'].get('shots', [])),
                            done=sum(1 for v in d['shots'].values() if v.get('state') == 'done'), render=d.get('render', {}).get('state'),
                            style=d['brief'].get('style') or 'cinematic', format=d['brief'].get('format') or 'dialogue'))
        except Exception:
            pass
    return out


# ---------------- prompts for Kie ----------------
STYLE = ('Photorealistic cinematic drama, shot on a modern cinema camera, natural soft window light, shallow depth of field, '
         'subtle handheld, realistic skin texture, ordinary people, warm grounded color grade, vertical 9:16. No text, no subtitles, '
         'no logos, no music. No spray bottles, sprayers or cleaning products anywhere in frame.')


PHONE_STYLE = ('Raw UGC drama recorded on an old iPhone 7 or cheap 2017 Android REAR camera, handheld by another person in the room: '
               'natural hand shake, imperfect framing, soft smartphone lens, mild autofocus breathing, occasional exposure pumping, '
               'subtle rolling shutter, slight motion blur, muted low-saturation colors, low contrast, low dynamic range, authentic '
               '480p-720p quality, realistic skin pores and fine lines, ordinary household light. It must look like a real family moment '
               'filmed on a phone, never like a commercial. Vertical 9:16.')
PHONE_NEG = ('no cinematic lighting, no commercial look, no DSLR, no gimbal, no tripod, no stabilization, no HDR, no beauty filter, no '
             'glossy or AI-smooth skin, no slow motion, no zoom effects')


HOOK_STYLE = ('Cinematic micro-drama hook, like the cold open of a premium streaming drama: photoreal, dramatic but believable light, '
              'a cool slightly desaturated grade, shallow depth of field, purposeful camera (a quick push-in on the key reaction, a low or '
              'overhead angle where it adds tension), subtle handheld energy, real skin pores and fine lines. Built to stop the scroll in '
              'the first second. Vertical 9:16.')


def is_phone(brief):
    return not is_pixar(brief) and not is_clay(brief) and (brief or {}).get('look', 'phone') == 'phone'


def style_of(brief):
    return CLAY_STYLE if is_clay(brief) else PIXAR_STYLE if is_pixar(brief) else PHONE_STYLE if is_phone(brief) else STYLE


def portrait_prompt(c, loc, brief=None):
    kind = 'claymation stop-motion character still' if is_clay(brief) else '3D animated character still' if is_pixar(brief) else 'photoreal smartphone photo' if is_phone(brief) else 'photoreal cinematic still'
    if is_talk(brief) and c.get('role') != 'owner':
        return (f"Vertical 9:16 {kind}, character design reference of {c['name']}, a personified Pixar character: {c.get('look')}. "
                f"Expressive face with big eyes, {c.get('personality', 'full of personality')}, centered, full body visible, in a simple "
                f"setting that fits it. {style_of(brief)}")
    return (f"Vertical 9:16 {kind}, medium close-up portrait of {c['name']}, a {c.get('age')}-year-old {c.get('gender')}: "
            f"{c.get('look')}. Standing in {loc.get('description', '')}. Neutral-to-{c.get('personality', 'natural')} expression, "
            f"looking slightly off camera as if mid-conversation. {style_of(brief)}")


def location_prompt(loc, brief=None):
    kind = 'claymation miniature set' if is_clay(brief) else '3D animated' if is_pixar(brief) else 'photoreal'
    return f"Vertical 9:16 {kind} establishing frame of an empty {loc.get('description', '')}. {style_of(brief)}"


def shot_names(sh, brief=None):
    if is_narr(brief):
        return list(sh.get('characters') or [])
    return [sh['speaker']] + [x for x in sh.get('listeners', []) if x != sh['speaker']]


def shot_prompt(s, sh, brief=None):
    cast = {c['name']: c for c in s['cast']}
    if is_narr(brief):
        inframe = [cast[n] for n in sh.get('characters') or [] if n in cast]
        who = '; '.join(f"{c['name']} ({c.get('age')}, {c.get('look')})" for c in inframe) or 'none (environment / close-up only)'
        mech = ('Cross-section diorama of a couch cushion sculpted like a miniature stage set, odor as small grumpy clay blobs deep in the '
                'fibers, tiny friendly clay enzyme characters breaking them down. No product, no bottle, no hands.') if is_clay(brief) else \
               ('Cross-section view inside soft fabric fibers, odor as grumpy cute-gross smell blobs deep in the fibers, tiny friendly glowing '
                'enzyme characters breaking them down as the blobs fade. No product, no bottle, no hands.') if is_pixar(brief) else \
               ('Macro cross-section view inside soft fabric fibers, odor drawn as murky green-grey clouds deep in the fibers, '
                'a fine glowing mist drifting down and the clouds breaking apart. No product, no bottle, no hands.')
        mood = {'mechanism': mech}.get(sh.get('beat'), '')
        clay = ("\nClaymation rules: soft warm diffused lighting matching the first scene, warm earthy palette, NO cool blue-grey tones; "
                "visible clay texture and thumbprint impressions on every surface; simple in-place motion, no walking; medium shot. ") if is_clay(brief) else ''
        return narr_prompt(s, sh, inframe, mood, clay, brief)
    sp = cast.get(sh['speaker'], {})
    others = [cast[n] for n in sh.get('listeners', []) if n in cast]
    if is_talk(brief):                                  # Kling/Veo talking-object structure: animate + character + dialogue + movement + closer
        rest = ('Any other character in frame keeps its mouth closed and listens silently. ' if others else '')
        return (f"{style_of(brief)}\nSetting: {sh.get('framing')}. Main set: {s['location'].get('description', '')}.\n"
                f"Animate this {sh['speaker']} character ({sp.get('look', '')}) talking {sh.get('emotion', 'directly')} to camera saying "
                f"\"{sh['line']}\" The {sh['speaker']} {sh.get('action') or 'gestures with small expressive movements'}. "
                f"Lip sync exactly to the line in its established voice. {rest}Subtle background motion only. "
                f"Natural ambient sound, no music. Pixar animation style.")
    return editor_prompt(s, sh, sp, others, brief)


def narr_prompt(s, sh, inframe, mood, clay, brief=None):
    """11-09 Benson: silent narrator-led shot (Animation tab: Pixar / claymation, or live) in our editor's format: animation
    style, character lock, environment continuity, timed multi-shot sequence, silent performance (VO added in the edit), negatives"""
    loc = s.get('location') or {}
    secs = int(sh.get('seconds') or 6)
    anim = is_pixar(brief) or is_clay(brief)
    kind = 'claymation stop-motion' if is_clay(brief) else 'Pixar-inspired 3D animated' if is_pixar(brief) else 'photoreal live-action'
    ids = '\n'.join(f"{c['name'].upper()}: use the exact {c['name']} character sheet. {c.get('age')}-year-old {c.get('gender', '')}, "
                    f"{c.get('look', '')}. Preserve the facial identity, hair, outfit and body proportions." for c in inframe) \
        or 'No characters: environment and close-up details only.'
    beats = sh.get('beats') or [x for x in (sh.get('visual'), sh.get('action')) if x]
    if isinstance(beats, str):
        beats = [beats]
    n = max(1, min(3, len(beats), int(secs / 1.3)))
    f = lambda x: ('%.1f' % x).rstrip('0').rstrip('.')
    cuts = [secs * k / n for k in range(n + 1)]
    sizes = ['MEDIUM SHOT', 'EMOTIONAL CLOSE-UP', 'ENVIRONMENT / DETAIL CLOSE-UP']
    seq = '\n'.join(f"SHOT {k + 1} ({f(cuts[k])}–{f(cuts[k + 1])}s) — {sizes[k % 3] if n > 1 else 'CONTINUOUS SHOT'}:\n"
                    f"{beats[k] if len(beats) == n else ' / '.join(beats[k * len(beats) // n:(k + 1) * len(beats) // n])}"
                    for k in range(n))
    dress = '; '.join(loc.get('set_dressing') or [])
    return f"""Create a premium-quality {kind} {'feature-film ' if anim else ''}sequence for a vertical ad. Match the exact visual quality and look of the previously established scenes.

{'ANIMATION STYLE' if anim else 'VISUAL STYLE'}:
{style_of(brief)}{(chr(10) + mood) if mood else ''}

CHARACTER REFERENCE LOCK:
{ids}

ENVIRONMENT CONTINUITY:
{sh.get('visual') or sh.get('framing') or ''}. Main location when at home: {loc.get('description', '')}.{(' Keep in place: ' + dress + '.') if dress else ''}

{secs}-SECOND {'MULTI-SHOT SEQUENCE' if n > 1 else 'SHOT'}:
{seq}
Everyone is already moving in the first frame; something visibly changes by the end. Expressive, readable faces; natural fluid motion.

CAMERA AND EDITING:
{('Distinct shots (medium, emotional close-up, environmental detail) joined by clean cuts, subtle camera push-ins, emotionally controlled pacing.' if n > 1 else 'One continuous shot with a slow motivated camera move.')}

AUDIO AND PERFORMANCE:
The narration is recorded separately and added in editing: "{sh.get('line', '')}"
Do not generate dialogue or vocals. No character lip-syncs, speaks, sings or moves their lips as if talking; they act and react silently.
Ambient sound only, no music.{clay}

NEGATIVE PROMPT:
{'No live action, no photorealistic humans, no cheap cartoon look, no 2D animation, ' if anim else 'No cartoon look, '}no character redesign, no face morphing, no distorted hands, no extra fingers, no dialogue, no lip-sync, no subtitles, no text overlays, no logos, no watermark. No spray bottles, sprayers or cleaning products in frame.

FORMAT: Vertical 9:16, exactly {secs} seconds.

MAIN DIRECTION: {sh.get('emotion') or 'land the feeling of this beat in the faces'}."""


def editor_prompt(s, sh, sp, others, brief=None):
    """11-09 Benson: the drama shot prompt in our editor's format (identity lock, environment lock, camera look, timed beats,
    exact dialogue + delivery, voice lock, audio rules, strict negatives, main direction)"""
    loc = s.get('location') or {}
    inframe = [c for c in [sp] + others if c]
    ids = '\n'.join(f"{c['name']}: use the exact {c['name']} reference. {c.get('age')}-year-old {c.get('gender', '')}, {c.get('look', '')}. "
                     f"Preserve the identical face, hair, outfit, age and body proportions. Personality: {c.get('personality', 'natural')}."
                     for c in inframe)
    dress = '; '.join(loc.get('set_dressing') or [])
    beats = sh.get('beats') or [x for x in (sh.get('action'),) if x]
    if isinstance(beats, str):
        beats = [beats]
    secs = sh.get('seconds', 6)
    listeners = ', '.join(c['name'] for c in others)
    vd = sp.get('voice_desc') or VOICES.get(sp.get('voice'), ('', 'natural American conversational voice'))[1]
    phone = is_phone(brief)
    # 11-09 Benson: hooks get the editor's cinematic micro-drama look, the rest of the story stays raw phone footage
    hook = phone and (str(sh.get('n')) == '1' or str(sh.get('beat', '')).lower() in ('cold_open', 'hook', 'open'))
    look = HOOK_STYLE if hook else style_of(brief)
    # 11-09 Benson: his multi-shot structure, 2-3 hard-cut camera setups inside one 6s+ clip, each with distance + height
    nshot = min(3, len(beats)) if secs >= 6 and len(beats) >= 2 else 1
    if nshot > 1:
        f = lambda x: ('%.1f' % x).rstrip('0').rstrip('.')
        cuts = [secs * k / nshot for k in range(nshot + 1)]
        setups = [sh.get('camera') or 'medium shot, about 1 m away, natural chest height, slightly off-center',
                  'tight close-up, about 60 cm away, eye level, on the face carrying the emotion of this beat',
                  'wider angle, about 2 m away, chest height, showing both people and the room']
        per = [beats[k] for k in range(nshot)] if len(beats) == nshot else \
              [' / '.join(beats[k * len(beats) // nshot:(k + 1) * len(beats) // nshot]) for k in range(nshot)]
        shots_txt = '\n'.join(f"SHOT {k + 1} — {f(cuts[k])}:00–{f(cuts[k + 1])}s | {setups[k % 3].upper()}\n{per[k]}" .replace(':00–', '–')
                              for k in range(nshot))
        cam_line = (f"Use {nshot} distinct natural camera setups with simple hard cuts inside this one clip (a real person moving "
                    f"the phone between moments). Keep screen direction, positions, light and background consistent across the cuts.")
    else:
        shots_txt = '\n'.join('- ' + b for b in beats)
        cam_line = 'One continuous take, the camera breathes with the person holding it.'
    return f"""{sh.get('beat', 'scene').upper().replace('_', ' ')} — SHOT {sh.get('n', '')} | {secs} SECONDS | VERTICAL 9:16
Create a realistic live-action family micro-drama moment using the exact character references. {'It must look like an ordinary moment filmed on a phone by someone in the room, never like a commercial.' if phone else 'Grounded, natural performances.'}

CHARACTER IDENTITY LOCK
{ids}
Never change or swap identities, outfits, ages or proportions. No extra people.

ENVIRONMENT LOCK
{loc.get('description', '')}
{('Keep these exactly in place in every shot: ' + dress + '.') if dress else ''}
Same room layout, furniture positions and light as the rest of the story.

CAMERA AND VISUAL STYLE
{look}
Framing: {sh.get('framing', '')}. Camera position: {sh.get('camera') or 'about 1 m away, natural chest height, slightly off-center'}.
{cam_line}

{'SHOT BREAKDOWN' if nshot > 1 else 'ACTION AND PERFORMANCE'} ({secs} seconds)
{shots_txt}
Everyone is already moving in the first frame; nobody holds a pose. {('While ' + sp['name'] + ' talks, ' + listeners + (' react' if len(others) > 1 else ' reacts') + ' silently with small natural expressions.') if listeners else ''}

DIALOGUE — EXACT
{sp['name']}: "{sh['line']}"
Delivery: {sh.get('delivery') or sh.get('emotion') or 'natural, conversational'}. Speak every word clearly and completely within {secs} seconds.
Only {sp['name']} speaks, with accurate lip sync. Everyone else keeps their mouth closed.

EYE-LINE LOCK
Nobody looks into the lens. {sp['name']} talks to {listeners or 'the person in front of them'}; eyes go to each other, the room or the problem spot.

VOICE LOCK
{sp['name']}: {vd}. Same voice, pitch, accent and pace as every other scene of this ad. A real person talking, not a voice actor.

AUDIO RULES
Only {sp['name']}'s line and quiet natural room tone (footsteps, fabric, a distant TV). ABSOLUTELY NO MUSIC of any kind: no score, no tension drone, no heartbeat, no stingers. No sound effects, no whooshes, no narration.

STRICT NEGATIVE PROMPT
No text, captions, subtitles, labels, logos or watermarks. No looking at the camera, no posing, no exaggerated acting or crying. No spray bottles, sprayers or cleaning products in frame. No identity or outfit changes, no duplicated people, no extra fingers, no morphing{', ' + PHONE_NEG if phone and not hook else ', no glossy commercial look, no plastic skin' if hook else ''}.

MAIN DIRECTION
{sh.get('emotion', '')} — this shot is the {sh.get('beat', 'story').replace('_', ' ')} beat; land the feeling in the faces, small and true."""
