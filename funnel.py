"""Funnel maxxing (11-12 Benson): finished native ad -> Advertorial / Listicle tab -> copy that picks up where the native ended
-> one of Benson's designs -> Kie images + looping "GIF" clips -> published to Shopify the /shopify-listicle-builder way
(named unpublished build theme, never the live theme, one base64 file per mutation, sizes verified, preview link).
Diagnosis loop: CPC/CTR = the ad; bounce + add to cart = the handoff; Clarity scroll depth per reason = the page."""
import os, re, json, time, base64, subprocess, threading, urllib.request, html as H

DATA = os.environ.get('ADGEN_DATA', '/data')
SHOP = 'u5bwq8-zf.myshopify.com'
STORE = 'https://celani.us'
API_V = '2025-10'
BUILD_THEME = 'Listicle Build — Celani'

# real offer from the live PDP + Shopify (pulled 11-12); the page never claims anything beyond this
OFFER_PDP = ('Celani Odor Gun, $99.99 on the product page, comes with 2 bottles of the enzyme formula. Free with every order: a Pet Hair '
             'Brush Glove and a pack of Activated Charcoal Bags. 30-day money-back guarantee, starting when it arrives: if the smell comes back, email within 30 days '
             'of delivery, send it back, get refunded (return required; never "no questions asked"). Free shipping over $124.99, otherwise '
             '$4.99. Ships in 1-3 business days. Reviews: rated 4.8 out of 5 from 350+ verified reviews, 95% five-star. Never invent '
             'discounts, deadlines, countdowns, stock limits or "selling out".')
TRUST = dict(rating='4.8', reviews='350+', five='95%')
CHECKS = ['Breaks old pet smells down instead of covering them', 'Fine mist sinks into couches, rugs and pet beds',
          'Barely damp: nothing gets soaked', 'Safe to use around pets and kids']

SEVEN_JOBS = """THE 7 JOBS (Zakaria): every numbered reason does exactly ONE of these, and says which in "job":
A reinforce desire (add heat, not info: make her want it more)   B sharpen how it works (one vivid, near-unbelievable detail)
C extend the usage (open new occasions: the car, the dog bed, before guests)   D new proof (fresh evidence and REAL numbers only)
E new mechanism (a part that works better: the engine of the page)   F remove a limit (kill a drawback; "without" converts best)
G change the image (the door to identity: who she gets to be). Use at least 5 different jobs. Include exactly one E early (reason 1 or 2,
the mechanism in the native's own words), one D (only the real review numbers given), at least one F, one G near the end; the last
reason is the risk-free guarantee (an F)."""

LOCKS = """HANDOFF (Zakaria's Native Ad System): she just read the native ad below and clicked. The native already walked her from
problem-aware to product-aware: she knows the real cause and that Celani exists. This page catches her THERE and only tightens
"I want it" into "I must buy this". Never retell her story, never re-explain the problem from scratch, never open a new frame.
Hold the page next to the ad; three things must carry across or she bounces:
LOCK 1 FRAME: the page pays off the exact frame the native set up (its last lines and its CTA). If the native ended on "the smell is in
the couch, not the air", the page opens on the couch, not on "the #1 odor gun".
LOCK 2 VOICE: same point of view, same plain voice, same credibility basis. A first-person confession cannot hand off to glossy brand polish.
LOCK 3 AWARENESS: open at product-aware. Name Celani in the first lines and claim why this one, then prove it reason by reason.
RESPONSE = (WANT x TRUST x MIRROR) / (TIRED x COST): crank WANT and TRUST, show her people like her (MIRROR), feature the mechanism because
she is tired of claims (TIRED), and crush COST with the real offer: guarantee, free gifts, no effort, price per use if it helps."""

HANDOFF_LIST = """SHAPE (benefit listicle; Benson 11-12: "each reason needs to be a specific benefit. the first one should always be the
unique mechanism and tie it into the main concept... be direct and be punchy do not write confusing copy. headlines... not all caps just first letter"):
INTRO (key "intro", ONE paragraph, 1-2 sentences, 20-40 words, no subhead; Benson 11-12: "should be more compact and only 1-2 lines"):
written by the publication (Pet Owner Hacks, "we"), not a character. Name what the reader already tried for the odor, name Celani, and
say what the list shows. Example: "After seeing the Celani Odor Gun everywhere, we wanted to know what actually made it different from the
sprays, deodorizers and air fresheners pet owners have already tried." No backstory, no names.
Then exactly {n} numbered reasons (keys "item1".."item{n}"). EVERY reason = ONE specific, concrete benefit she gets. Each has:
- "subhead": "N. Title In Title Case" (first letter of every word capitalized), 4-10 words, the benefit or the contrast stated bluntly. Never cute, never vague, never a story
  beat. Good: "1. Air Purifiers Can't Reach The Odor. Celani Can.", "2. Cordless. 15 Minutes, 1-2 Times A Week.",
  "3. Safe To Use Around Pets And Kids", "4. One Gun For The Couch, Beds, Rugs And Car", "7. Try It For 30 Days Or Get Your Money Back".
  Bad: "It goes where my purifier never could: down in the foam", "The day somebody walks in and doesn't brace".
- "text": 35-75 words, 2-3 very short paragraphs, talking straight to "you". Say the benefit, say exactly how Celani delivers it in
  plain words, end on a short punchy line. One idea per reason. No anecdotes, no names, no metaphors that need decoding, no
  "here's the thing". A tired 65-year-old must get it in one read.
- "job": one letter A-G (from the jobs below)
- "image": a photo that LITERALLY shows this reason's title, so a reader who only looks at the picture gets the point (Benson 11-12:
  "images aren't even congruent to each reason point"). One clear subject, one clear action, no clutter, no text or screens with
  numbers. Ideas (side by side vs the failed fix, the fine mist sinking into a cushion, one hand
  holding the cordless gun, a dog asleep on a freshly sprayed bed, the gun on the couch, the car seat, the gift bundle)
ODOR FIRST (Benson 11-12: "no one gives a fuck about the couch they care about the odor"): every title and payoff is about the SMELL
she lives with, never about the furniture. The couch, rugs and beds are only where the odor hides, never the subject or the promise.
ORDER (adapt to the native's concept, keep the spirit):
1 THE UNIQUE MECHANISM, tied to the native's core concept and its failed fix (job E). Name what the failed fix can't do, then what
  Celani does instead: a super fine mist that carries the enzyme formula down into the fabric, where the enzymes break down the odor
  on a molecular level, so nothing is left to come back. This is the engine of the page; make it crystal clear.
2 Cordless and easy: spray about 15 minutes, 1-2 times a week; no bucket, no scrubbing, no deep cleaning (job F).
3 Safe to use around pets and kids: the enzymes break the smell down instead of masking it with harsh chemicals
  (approved wording is exactly "safe to use around pets and kids"; never "pet-safe", "100% safe" or "non-toxic") (job F).
4 Works on every soft surface the smell hides in: couch, pet beds, rugs, mattress, car seats (job C).
5 The smell doesn't come back on the first warm day, because it's broken down, not covered with perfume (job A or B).
6 Proof: the REAL numbers only (4.8/5 from 350+ reviews, 95% 5-star) and what owners say (job D).
7 Risk-free: 30-day money-back guarantee from delivery (job F).
With fewer items, keep 1, 2, 3 and the guarantee. With more, add real benefits (the free gifts, ships in 1-3 days, the blue light that
shows where you're spraying) never filler.
Then the close: "proof" (1-2 lines framing 3 REAL reviews chosen by id), "offer" (the real offer and the free gifts, short and plain),
"guarantee" (2 lines), "close" (one direct line and the button). No FAQ.
{jobs}
LENGTH: about {words} words of body copy at most; shorter and punchier wins."""


def caps(t):
    """listicle headlines and reason titles: First Letter Of Every Word capitalized (Benson 11-12: "not all caps just first letter")"""
    def w(x):
        m = re.match(r'^([^A-Za-z]*)([A-Za-z].*)$', x)
        return x if not m else m.group(1) + m.group(2)[:1].upper() + m.group(2)[1:].lower()
    return ' '.join(w(x) for x in (t or '').split(' '))


HANDOFF_ADV_KEYS = ['lead', 'root_cause', 'mechanism', 'reveal', 'proof', 'future', 'offer', 'guarantee', 'close', 'faq']
HANDOFF_ADV_LEAD = ('Lead (handoff): pick up exactly where the native ended, in its voice. She already knows the real cause and has heard of '
                    'Celani; do not retell her story. In 80-150 words: name what she just learned, promise the full breakdown, keep the loop open.')


def ad_block(text, head=1400, tail=2600):
    """the native's ending matters most for the handoff, so keep its opening and its whole ending"""
    t = (text or '').strip()
    return t if len(t) <= head + tail + 200 else t[:head] + '\n[...middle of the native...]\n' + t[-tail:]


# ---------------- designs (Benson's: the lp1 listicle that performs, and the Musabela "Foot Health Insider" advertorial) ----------------
DESIGNS = {
    'hacks': dict(name='Pet Owner Hacks (your lp1 listicle)', site='Pet Owner Hacks', byline='Anna Hawthorne'),
    'insider': dict(name='Home Health Insider (Musabela style)', site='Home Health Insider', byline=''),
    'classic': dict(name='Plain editorial (old export)', site='', byline=''),
}

SALE_LABEL = 'Black Friday Sale'        # 11-12 Benson: the kicker on every offer box (change when the sale ends)
STICKY_LABEL = 'Claim Your Offer'       # 11-12 Benson: the sticky mobile button
AUTHOR_IMG = 'https://cdn.shopify.com/s/files/1/0751/5458/7839/files/author_profile_picture.jpg?v=1787210768'   # lp1's author photo

FONT = '<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800&family=Poppins:wght@400;500;600&display=swap" rel="stylesheet">'
HIDE_THEME = ('.shopify-section-group-header-group,.shopify-section-group-footer-group,#shopify-section-announcement-bar,'
              '.announcement-bar-section,.header-wrapper{display:none!important}')

CSS_HACKS = """
.cxf{--ink:#1c1c1c;--blue:#2f5cc4;--band:#93a8d3;--yel:#fffbd2;font-family:Poppins,Arial,sans-serif;color:var(--ink);background:#fff;font-size:18px;line-height:1.6}
.cxf *{box-sizing:border-box}.cxf img,.cxf video{width:100%;height:auto;display:block}
.cxf .w{max-width:1000px;margin:0 auto;padding:28px 18px 110px}
.cxf h1{font:800 clamp(30px,5.4vw,44px)/1.18 Montserrat,Arial,sans-serif;max-width:760px;margin:0 auto 14px;padding:0 4px}
.cxf .by{display:flex;gap:10px;align-items:center;max-width:760px;margin:0 auto 16px;font-size:14px;color:#777}
.cxf .by i{width:42px;height:42px;border-radius:50%;background:#e9c8a8;color:#fff;font:700 18px/42px Montserrat;text-align:center;font-style:normal;flex:0 0 42px}
.cxf .by img{width:52px;height:52px;border-radius:50%;object-fit:cover;flex:0 0 52px}.cxf .by b{color:#222;letter-spacing:.3px}.cxf .intro{max-width:760px;margin:0 auto 26px;background:var(--yel);padding:14px 20px;font-weight:600;letter-spacing:.3px;font-size:17px;line-height:1.5}.cxf .intro p{margin:0}
.cxf .it{display:grid;grid-template-columns:1fr 1fr;gap:28px;align-items:center;padding:26px 22px}
.cxf .it.solo{grid-template-columns:1fr;max-width:760px;margin:0 auto}.cxf .it.alt{background:var(--band);color:#fff}.cxf .it.alt .md{order:2}
.cxf .it h2{font:700 24px/1.25 Montserrat,Arial,sans-serif;margin:0 0 12px}.cxf .it p{margin:0 0 12px;font-size:17px}
.cxf .it p:last-child{font-weight:700}.cxf .md{border-radius:4px;overflow:hidden}
.cxf .ob{max-width:560px;margin:26px auto}.cxf .ob .pim{max-width:340px;margin:0 auto 14px}
.cxf .ob .bx{border:2px solid #b9cf6e;padding:18px;text-align:center}
.cxf .ob .k{font:700 11px Montserrat;letter-spacing:.12em;color:var(--blue);text-transform:uppercase}
.cxf .ob h3{font:800 24px/1.2 Montserrat;color:var(--blue);margin:6px 0 12px;text-transform:uppercase}
.cxf .btn{display:block;background:var(--blue);color:#fff!important;text-decoration:none;font:700 15px Montserrat;text-transform:uppercase;padding:14px;border-radius:2px;text-align:center}
.cxf .ob .g{color:#d33;font:700 13px Montserrat;margin-top:10px}.cxf .ob .s{color:var(--blue);font-size:13px}
.cxf .stars{color:#f4b400;letter-spacing:2px}
.cxf .rvs{max-width:1000px;margin:34px auto;text-align:center}.cxf .rvs h2{font:800 28px/1.2 Montserrat,Arial,sans-serif;margin:0 0 8px}
.cxf .rvs .sum{display:inline-flex;align-items:center;gap:10px;font:600 15px Poppins;color:#444;margin-bottom:18px}.cxf .rvs .sum big{font:800 30px Montserrat;color:#1c1c1c}
.cxf .rvs .stars{font-size:20px}.cxf .rvg{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;text-align:left}
.cxf .rv{background:#f5f7fc;border-radius:12px;padding:18px;font-size:15px;line-height:1.55;display:flex;flex-direction:column;gap:8px}
.cxf .rv p{margin:0;flex:1}.cxf .rv .stars{font-size:16px}.cxf .rv b{font:700 14px Montserrat}.cxf .rv .vb{color:#1a8f4c;font-size:13px;font-weight:600}
@media(max-width:760px){.cxf .rvg{grid-template-columns:1fr}.cxf .rvs h2{font-size:24px}}
.cxf .rv-x{display:none}.cxf .ft{max-width:760px;margin:30px auto 0;border-top:1px solid #eee;padding-top:16px;font-size:12px;color:#888}
.cxf .stk{position:fixed;left:0;right:0;bottom:0;background:var(--blue);padding:10px;z-index:99;display:none}
.cxf .stk a{max-width:420px;margin:0 auto;background:#fff;color:var(--blue)!important}
@media(max-width:760px){.cxf{font-size:17px}.cxf .it{grid-template-columns:1fr;gap:14px;padding:22px 16px}.cxf .it.alt .md{order:0}
.cxf .ob{grid-template-columns:1fr}.cxf .stk.on{display:block}}
"""

CSS_INSIDER = """
.cxf{--ink:#2b2b2b;--blue:#0e72ad;--green:#2e7d32;font-family:Montserrat,Arial,sans-serif;color:var(--ink);background:#fff;font-size:18px;line-height:1.6}
.cxf *{box-sizing:border-box}.cxf img,.cxf video{width:100%;height:auto;display:block}
.cxf .mast{background:var(--blue);color:#fff;text-align:center;font:800 clamp(24px,4vw,34px)/1.2 Roboto,Arial,sans-serif;padding:12px}
.cxf .w{max-width:1080px;margin:0 auto;padding:16px 16px 110px;display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:30px;align-items:start}
.cxf .crumb{font-size:13px;color:#777;margin:4px 0 10px}
.cxf h1{font:700 clamp(26px,4.6vw,34px)/1.3 Montserrat;color:var(--blue);margin:0 0 16px}.cxf h1 span{color:#444;font-size:.85em}
.cxf .lead p{font-size:17px;margin:0 0 14px}
.cxf .it{display:grid;grid-template-columns:42% 1fr;gap:18px;margin:22px 0;align-items:start}
.cxf .md{position:relative;border-radius:14px;overflow:hidden}.cxf .md .n{position:absolute;left:0;top:0;background:var(--blue);color:#fff;font:italic 800 34px/1 Montserrat;padding:10px 16px;z-index:2}
.cxf .it h2{font:700 22px/1.3 Montserrat;margin:0 0 10px}.cxf .it p{font-size:16px;margin:0 0 12px}.cxf b{font-weight:700}
.cxf .bonus{background:#3b84bf;color:#fff;border-radius:16px;padding:18px;display:grid;grid-template-columns:42% 1fr;gap:16px;margin:24px 0}
.cxf .bonus h2{font:800 22px/1.25 Montserrat;margin:0 0 8px}.cxf .bonus p{font-size:16px;margin:0 0 10px}
.cxf .offer{border:2px solid #333;border-radius:22px;padding:20px;text-align:center;margin:26px 0}
.cxf .offer h3{font:800 32px/1.15 Montserrat;color:var(--blue);margin:0 0 8px}.cxf .offer p{font-size:15px}
.cxf .btn{display:block;background:var(--green);color:#fff!important;text-decoration:none;font:800 19px Montserrat;padding:15px;border-radius:6px;text-align:center;margin:14px 0}
.cxf .side{position:sticky;top:14px;border:1px solid #bbb;padding:14px;text-align:center}
.cxf .side h4{font:700 20px Montserrat;margin:0}.cxf .stars{color:#f4b400;letter-spacing:2px;font-size:20px}
.cxf .chk{text-align:left;font-size:13px;margin:10px 0}.cxf .chk div{margin:6px 0}.cxf .chk div:before{content:"\\2714";color:#fff;background:#2fa84f;border-radius:3px;font-size:11px;padding:0 3px;margin-right:6px}
.cxf .rv{border:1px solid #ddd;border-radius:10px;padding:12px 14px;margin:10px 0;font-size:15px}
.cxf .ft{grid-column:1/-1;background:var(--blue);color:#fff;text-align:center;font-size:11px;padding:18px;margin-top:20px}
.cxf .stk{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid #ddd;padding:8px 12px;z-index:99;display:none}
.cxf .stk a{margin:0 auto;max-width:440px}
.cxf .mside{display:none}
@media(max-width:860px){.cxf .w{grid-template-columns:1fr}.cxf .side{display:none}.cxf .mside{display:block}
.cxf .it{grid-template-columns:1fr}.cxf .it .md{order:2}.cxf .bonus{grid-template-columns:1fr}.cxf .stk.on{display:block}}
"""

STICKY_JS = ("<script>(function(){var s=document.querySelector('.cxf .stk');if(!s)return;function f(){s.classList.toggle('on',"
             "window.scrollY>500)}window.addEventListener('scroll',f,{passive:true});f()})()</script>")


def _paras(t, last_bold=False):
    ps = [p.strip() for p in re.split(r'\n\s*\n', t or '') if p.strip()]
    out = []
    for i, p in enumerate(ps):
        h = H.escape(p).replace('\n', '<br>')
        out.append(f'<p><b>{h}</b></p>' if last_bold and i == len(ps) - 1 and len(ps) > 1 else f'<p>{h}</p>')
    return ''.join(out)


def media(m, alt=''):
    """m = dict(img=url, vid=url or None). A looping clip plays like a GIF (autoplay, muted, loop, inline) with the image as poster"""
    if not m or not m.get('img'):
        return ''
    if m.get('vid'):
        return (f'<video src="{H.escape(m["vid"])}" poster="{H.escape(m["img"])}" autoplay muted loop playsinline preload="metadata" '
                f'aria-label="{H.escape(alt)}"></video>')
    return f'<img src="{H.escape(m["img"])}" alt="{H.escape(alt)}" loading="lazy">'


def render(d, media_of, link, product_img='', in_shopify=False):
    """media_of(slot) -> dict(img, vid) or None. Returns one self-contained HTML block (scoped under .cxf)."""
    design = d.get('design') if d.get('design') in DESIGNS else 'hacks'
    page, h = d.get('page') or {}, d.get('headline') or {}
    secs = page.get('sections', [])
    items = [s for s in secs if s['key'].startswith('item')]
    get = lambda k: next((s for s in secs if s['key'] == k), None)
    labels = page.get('cta_labels') or ['See How Celani Works']
    from presell import _reviews
    revs = {r['n']: r for r in _reviews()}
    rv_html = ''.join(f'<div class="rv"><div class="stars">&#9733;&#9733;&#9733;&#9733;&#9733;</div><p>{H.escape(revs[i]["text"])}</p>'
                      f'<b>{H.escape(revs[i]["name"])}</b> &middot; verified buyer</div>' for i in page.get('review_ids') or [] if i in revs)
    title = h.get('headline') or page.get('title', '')
    intro = get('intro') or get('lead')
    btn = lambda i=0: f'<a class="btn" href="{H.escape(link)}">{H.escape(labels[i % len(labels)])}</a>'
    off, gua, clo = get('offer'), get('guarantee'), get('close')
    css = CSS_HACKS if design == 'hacks' else CSS_INSIDER
    out = [FONT, f'<style>{css}{HIDE_THEME if in_shopify else ""}</style><div class="cxf">']
    if design == 'insider':
        m = re.match(r'(.+?)\s*(\(.+\))\s*$', title)
        h1 = f'{H.escape(m.group(1))} <span>{H.escape(m.group(2))}</span>' if m else H.escape(title)
        side = (f'<h4>Recommended</h4><div class="stars">&#9733;&#9733;&#9733;&#9733;&#9733;</div><div><b>{TRUST["rating"]}</b> | '
                f'{TRUST["reviews"]} reviews</div><h4 style="color:#0e72ad;margin-top:8px">CELANI</h4><div class="chk">'
                + ''.join(f'<div>{H.escape(c)}</div>' for c in CHECKS) + '</div>'
                + (f'<img src="{H.escape(product_img)}" alt="Celani Odor Gun">' if product_img else '') + btn(0))
        out.append(f'<div class="mast">{H.escape(d.get("masthead") or DESIGNS["insider"]["site"])}</div><div class="w"><div class="main">'
                   f'<div class="crumb">Home &gt; Trending &gt; {H.escape(d.get("category") or "Pet Odor")}</div><h1>{h1}</h1>')
        out.append(media(media_of('hero'), title))
        if intro:
            out.append(f'<div class="lead">{_paras(intro["text"])}</div>')
        for i, s in enumerate(items, 1):
            m2 = re.match(r'\s*\d+[.)]\s*(.*)', s.get('subhead') or '')
            t = m2.group(1) if m2 else s.get('subhead', '')
            mm = media(media_of(s['key']), t)
            out.append(f'<div class="it"><div class="md">{"<span class=n>" + str(i) + "</span>" if mm else ""}{mm}</div>'
                       f'<div><h2>{i}. {H.escape(t)}</h2>{_paras(s["text"])}</div></div>')
        fm = media(media_of('faces'), 'Celani owners')
        if fm:
            out.append(f'<div class="md">{fm}</div>')
        if rv_html:
            out.append(rv_html)
        if off:
            gm = media(media_of('offer'), 'Free gifts')
            out.append(f'<div class="bonus"><div class="md">{gm}</div><div><h2>BONUS: Free Gifts With Every Order</h2>{_paras(off["text"])}</div></div>')
        out.append(f'<div class="offer"><h3>Try Celani<br>Risk-Free</h3>{_paras((gua or {}).get("text", ""))}'
                   f'<div class="mside">{side}</div>{_paras((clo or {}).get("text", ""))}{btn(1)}'
                   f'<p style="color:#2e7d32">30-Day Money-Back Guarantee</p></div>')
        out.append(f'</div><div class="side">{side}</div>'
                   f'<div class="ft">This is an advertisement and not a news article. The story above is shared by a Celani customer or '
                   f'written for Celani. Individual results vary. 30-day guarantee subject to Celani\'s return policy.</div></div>')
    else:
        by = DESIGNS['hacks']['byline']      # 11-12 Benson: the byline is the publication's author, exactly as on lp1
        out.append(f'<div class="w"><h1>{H.escape(title)}</h1><div class="by"><img src="{AUTHOR_IMG}" alt="Anna"><div>By <b>{H.escape(by)}</b><br>'
                   f'{H.escape(d.get("masthead") or DESIGNS["hacks"]["site"])} &middot; Updated {time.strftime("%B %Y")}</div></div>')
        if intro:
            out.append(f'<div class="intro">{_paras(intro["text"])}</div>')
        hero = media(media_of('hero'), title)
        if hero:
            out.append(f'<div style="max-width:760px;margin:0 auto 20px">{hero}</div>')
        def obox(k, t):
            pim = f'<div class="pim">{media(dict(img=product_img), "Celani Odor Gun")}</div>' if product_img else ''
            return (f'<div class="ob"><div class="bx">{pim}<div class="k">{k}</div><h3>{t}</h3>{btn()}'
                    f'<div class="g">Free Charcoal Bags + Pet Hair Brush Glove With Every Order</div><div class="s">30-Day Money-Back Guarantee &middot; '
                    f'Terms Apply</div></div></div>')
        for i, s in enumerate(items, 1):
            m2 = re.match(r'\s*\d+[.)]\s*(.*)', s.get('subhead') or '')
            t = m2.group(1) if m2 else s.get('subhead', '')
            mm = media(media_of(s["key"]), t)
            out.append(f'<div class="it{" alt" if i % 2 == 0 else ""}{"" if mm else " solo"}">{"<div class=md>" + mm + "</div>" if mm else ""}'
                       f'<div><h2>{i}. {H.escape(t)}</h2>{_paras(s["text"], True)}</div></div>')
            if i == 3 and len(items) > 4:
                out.append(obox(SALE_LABEL, 'Try the Celani Odor Gun today'))
        fm = media(media_of('faces'), 'Celani owners')
        if fm:
            out.append(f'<div style="max-width:760px;margin:20px auto">{fm}</div>')
        for s in (off, gua, clo):
            if s:
                out.append(f'<div style="max-width:760px;margin:0 auto">{_paras(s["text"])}</div>')
        out.append(obox(SALE_LABEL, 'Make your whole house smell like home again'))   # 11-12 Benson: offer box above the reviews
        if rv_html:
            cards = ''.join(f'<div class="rv"><div class="stars">&#9733;&#9733;&#9733;&#9733;&#9733;</div><p>{H.escape(revs[i]["text"])}</p>'
                            f'<div><b>{H.escape(revs[i]["name"])}</b> <span class="vb">&#10003; Verified Buyer</span></div></div>'
                            for i in page.get('review_ids') or [] if i in revs)
            out.append(f'<div class="rvs"><h2>What Pet Owners Are Saying</h2><div class="sum"><big>{TRUST["rating"]}</big>'
                       f'<span class="stars">&#9733;&#9733;&#9733;&#9733;&#9733;</span><span>from {TRUST["reviews"]} reviews</span></div>'
                       f'<div class="rvg">{cards}</div></div>')
        out.append(f'<div class="ft">&copy; {time.strftime("%Y")} {H.escape(d.get("masthead") or "Pet Owner Hacks")} &middot; Individual results '
                   f'may vary. 30-day guarantee subject to Celani return-policy terms. This page is an advertisement.</div></div>')
    out.append(f'<div class="stk"><a class="btn" href="{H.escape(link)}">{H.escape(STICKY_LABEL)}</a></div></div>{STICKY_JS}')
    return '\n'.join(x for x in out if x)


# ---------------- looping clips ("GIFs"): Kie Wan 3.0 480P, ~4s, silent; MP4 for the page + a small GIF backup ----------------
LOOP_USD = 0.2


def loop_prompt(idea):
    return ('Image1 is the exact first frame. Keep the same scene, people, product and framing exactly as Image1. Slow, subtle, '
            'realistic motion for a seamless loop, handheld phone feel, no cuts, no camera moves, no text, no music, no speech. '
            'Any product in frame stays exactly as in Image1. Motion: ' + (idea or 'a gentle natural movement'))


def make_loop(kie, spend, img_url, out_dir, name, idea):
    """returns dict(vid=..mp4, gif=..gif, usd)"""
    tid = kie('/api/v1/jobs/createTask', dict(model='wan/3-0-video', input=dict(
        prompt=loop_prompt(idea), reference_image_urls=[img_url], resolution='480P', aspect_ratio='4:3', duration=4, audio=False)))['taskId']
    t0 = time.time()
    while time.time() - t0 < 1500:
        time.sleep(8)
        r = kie('/api/v1/jobs/recordInfo?taskId=' + tid) or {}
        if r.get('state') == 'success':
            url = (json.loads(r.get('resultJson') or '{}').get('resultUrls') or [None])[0]
            import drama_api
            usd = float(r.get('creditsConsumed') or 0) * drama_api.KIE_USD_PER_CREDIT
            spend('kie', usd, r.get('creditsConsumed') or 0, f'funnel loop {name}')
            raw = f'{out_dir}/{name}_raw.mp4'
            urllib.request.urlretrieve(url, raw)
            mp4, gif = f'{out_dir}/{name}.mp4', f'{out_dir}/{name}.gif'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-an', '-vf', 'scale=720:-2', '-c:v', 'libx264', '-crf', '28',
                            '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', mp4], check=True, timeout=300)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-vf', 'fps=10,scale=360:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer',
                            gif], check=True, timeout=300)
            os.remove(raw)
            return dict(vid=os.path.basename(mp4), gif=os.path.basename(gif), usd=round(usd, 3))
        if r.get('state') == 'fail':
            raise RuntimeError(r.get('failMsg') or 'Kie task failed')
    raise RuntimeError('loop timed out')


# ---------------- publish to Shopify (the /shopify-listicle-builder rules) ----------------
def _token():
    try:
        return (json.load(open(DATA + '/keys.json')).get('shopify') or '').strip()
    except Exception:
        return ''


def gql(q, v=None):
    tok = _token()
    if not tok:
        raise RuntimeError('No Shopify Admin token yet. Add it in Settings (Shopify Admin API token).')
    req = urllib.request.Request(f'https://{SHOP}/admin/api/{API_V}/graphql.json', data=json.dumps(dict(query=q, variables=v or {})).encode(),
                                 headers={'Content-Type': 'application/json', 'X-Shopify-Access-Token': tok})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    if r.get('errors'):
        raise RuntimeError(str(r['errors'])[:400])
    return r['data']


def build_theme(log):
    """reuse the named unpublished build theme; create it as a duplicate of the live theme if missing. Never the live theme."""
    ts = gql('{ themes(first: 50) { nodes { id name role } } }')['themes']['nodes']
    main = next(t for t in ts if t['role'] == 'MAIN')
    hit = [t for t in ts if t['name'] == BUILD_THEME and t['role'] != 'MAIN']
    if hit:
        return hit[0]['id'], main
    log(f'Creating "{BUILD_THEME}" as a copy of the live theme "{main["name"]}"')
    r = gql('mutation($id: ID!, $n: String) { themeDuplicate(id: $id, name: $n) { newTheme { id name role } userErrors { field message } } }',
            dict(id=main['id'], n=BUILD_THEME))['themeDuplicate']
    if r['userErrors'] or not r.get('newTheme'):
        raise RuntimeError('Could not copy the live theme: ' + str(r['userErrors']))
    tid = r['newTheme']['id']
    for _ in range(60):   # the copy takes a moment to finish
        t = gql('query($id: ID!) { theme(id: $id) { id processing } }', dict(id=tid))['theme']
        if t and not t.get('processing'):
            break
        time.sleep(5)
    return tid, main


def upload_file(public_url, filename, kind='IMAGE'):
    """Shopify Files from a public URL; returns the CDN url once ready"""
    r = gql('mutation($f: [FileCreateInput!]!) { fileCreate(files: $f) { files { id fileStatus } userErrors { field message } } }',
            dict(f=[dict(originalSource=public_url, filename=filename, contentType=kind, alt=filename)]))['fileCreate']
    if r['userErrors']:
        raise RuntimeError(str(r['userErrors'])[:300])
    fid = r['files'][0]['id']
    for _ in range(90):
        n = gql('query($id: ID!) { node(id: $id) { ... on MediaImage { fileStatus image { url } } '
                '... on Video { fileStatus sources { url mimeType } } } }', dict(id=fid))['node'] or {}
        if n.get('fileStatus') == 'READY':
            if kind == 'IMAGE':
                return n['image']['url']
            src = [s for s in n.get('sources') or [] if 'mp4' in (s.get('mimeType') or '')] or n.get('sources') or []
            return src[0]['url'] if src else None
        if n.get('fileStatus') == 'FAILED':
            raise RuntimeError('Shopify could not process ' + filename)
        time.sleep(4)
    raise RuntimeError('Shopify file upload timed out: ' + filename)


def upsert(theme_id, filename, text):
    b64 = base64.b64encode(text.encode()).decode()
    r = gql('mutation($t: ID!, $f: [OnlineStoreThemeFilesUpsertFileInput!]!) { themeFilesUpsert(themeId: $t, files: $f) { '
            'upsertedThemeFiles { filename } userErrors { filename code message } } }',
            dict(t=theme_id, f=[dict(filename=filename, body=dict(type='BASE64', value=b64))]))['themeFilesUpsert']
    if r['userErrors']:
        raise RuntimeError(f'{filename}: {r["userErrors"]}')
    for _ in range(20):   # verify the size, like the skill does
        n = gql('query($t: ID!, $f: [String!]) { theme(id: $t) { files(filenames: $f, first: 1) { nodes { filename size } } } }',
                dict(t=theme_id, f=[filename]))['theme']['files']['nodes']
        if n and int(n[0]['size']) == len(text.encode()):
            return
        time.sleep(2)
    raise RuntimeError(f'{filename} did not save at the right size')


def section_liquid(html, name):
    return ('{% raw %}' + html.replace('{% endraw %}', '') + '{% endraw %}\n{% schema %}\n'
            + json.dumps(dict(name=name[:25], settings=[]), indent=1) + '\n{% endschema %}\n')
