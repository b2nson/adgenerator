"""Benson's video style guide (Cut30 Agent Video Style Kit, /data/style-kit/kit.json) applied to every render.

apply(nl2) swaps nl2's caption renderer and phrase chunker for ones driven by the kit's 9:16 settings:
- hook / CTA text ('[]', '[c]') -> kit "titles": white rounded bar, dark text, top-anchored box
- spoken captions ('[s]' and plain) -> kit "captions": white text with a dark outline, top-anchored box, 2-3 words
- quotation marks removed when quotationMarks is false
The kit is read fresh on every render, so editing kit.json changes the next video. If the kit is missing, nl2's own
captions are left alone.
"""
import os, json, re

DATA = os.environ.get('ADGEN_DATA', '/data')
KIT = os.environ.get('STYLE_KIT', DATA + '/style-kit/kit.json')


def load(ratio=None, preset=None):
    try:
        k = json.load(open(KIT))
    except (OSError, ValueError):
        return None, None
    pr = (k.get('presets') or {}).get(preset) if preset else None
    ratio = (pr or {}).get('format') or ratio or k.get('primaryFormat') or '9:16'
    fmt = json.loads(json.dumps(k['formats'][ratio]))
    if pr:                                                    # a preset overrides the format's captions / editing
        fmt['captions'] = dict(fmt['captions'], **pr.get('captions', {}))
        fmt['editing'] = dict(fmt.get('editing') or {}, **pr.get('editing', {}))
        fmt['font'] = pr.get('font'); fmt['hook'] = pr.get('hook'); fmt['preset'] = preset
    return k, fmt


def _hex(c, a=255):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def apply(nl2, preset=None):
    kit, fmt = load(preset=preset)
    if not kit:
        print('  style kit not found, using built-in captions', flush=True)
        return False
    from PIL import Image, ImageDraw
    W, H = nl2.W, nl2.H
    cw, ch = fmt['canvas']
    sx, sy = W / cw, H / ch                                   # kit pixels -> render pixels
    T, C = fmt['titles'], fmt['captions']
    crop = fmt.get('cropSafeArea')

    def clean(text, spec):
        if spec.get('quotationMarks') is False:
            text = re.sub(r'["“”]', '', text)
        return text.strip()

    from PIL import ImageFont, ImageFilter
    pfont = (fmt.get('font') or {}).get('file')
    pfont = nl2.S + '/fonts/' + pfont if pfont else None

    def fnt(spec, px):
        if pfont and spec is C and os.path.exists(pfont):
            return ImageFont.truetype(pfont, px)
        return nl2.font(px)

    def fit(d, text, spec, maxw, scale=1.0):
        size = spec['fontSize']
        while True:
            f = fnt(spec, round(size * sy * scale))
            lines = nl2.wrap(d, text, f, maxw)
            if len(lines) <= spec['maxLines'] or size <= spec['fontSize'] * 0.6:
                return f, lines, round(size * sy * scale)
            size -= 4

    def caption_png(text, top, path):
        img = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
        scale = 1.0
        m = re.match(r'\[p([0-9.]+)\]', text)
        if m:                                                 # pop-in frame: same caption drawn at this scale
            scale = float(m.group(1)); text = text[m.end():]
        is_title = text.startswith('[]') or text.startswith('[c]')
        for p in ('[c]', '[s]', '[]'):
            if text.startswith(p):
                text = text[len(p):]
        spec = T if is_title else C
        text = clean(text, spec)
        if spec.get('uppercase'):
            text = text.upper()
            if (spec.get('wordsPerChunk') or [0, 0])[1] == 1:
                text = re.sub(r'[.,!?;:]+', '', text)      # one-word reel captions carry no punctuation
        box = spec['placement']
        bx, by, bw = box['x'] * sx, box['y'] * sy, box['width'] * sx
        cx = bx + bw / 2
        pad = spec.get('padding', 0) * sx
        f, lines, px = fit(d, text, spec, bw - 2 * pad, scale)
        lh = round(px * spec['lineHeight'])
        cap_top = d.textbbox((0, 0), 'H', font=f, anchor='ls')[1]
        block = lh * len(lines)
        y0 = by + pad - (lh - round(spec['fontSize'] * sy * spec['lineHeight'])) / 2   # pop scales around the word's centre                                         # top anchor: placement.y is the outer box top
        if crop:                                              # never leave the 4:5 feed crop
            ymax = (crop['y'] + crop['height']) * sy - pad - spec.get('outlineWidth', 0) * sy
            y0 = min(y0, ymax - block)
        if is_title and spec.get('background'):              # 11-10: an empty background draws native outlined text, no bar
            tw = max(d.textlength(l, font=f) for l in lines)
            d.rounded_rectangle([cx - tw / 2 - pad, y0 - pad, cx + tw / 2 + pad, y0 + block + pad],
                                radius=spec.get('radius', 0) * sx, fill=_hex(spec['background']))
            for i, l in enumerate(lines):
                base = y0 + i * lh + lh / 2 - cap_top / 2
                d.text((cx, base), l, font=f, fill=_hex(spec['color']), anchor='ms')
        else:
            st = max(1, round(spec.get('outlineWidth', 0) * sx * scale))
            shd = spec.get('shadow')
            if shd:                                           # soft drop shadow under the outlined word
                sh_img = Image.new('RGBA', (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh_img)
                for i, l in enumerate(lines):
                    base = y0 + i * lh + lh / 2 - cap_top / 2
                    sd.text((cx + shd['x'] * sx, base + shd['y'] * sy), l, font=f, fill=_hex(shd['color'], int(255 * shd['opacity'])),
                            stroke_width=st, stroke_fill=_hex(shd['color'], int(255 * shd['opacity'])), anchor='ms')
                img.alpha_composite(sh_img.filter(ImageFilter.GaussianBlur(shd.get('blur', 0) * sx)))
            for i, l in enumerate(lines):
                base = y0 + i * lh + lh / 2 - cap_top / 2
                d.text((cx, base), l, font=f, fill=_hex(spec['color']), stroke_width=st,
                       stroke_fill=_hex(spec.get('outlineColor', '#000000')), anchor='ms')
        img.save(path)
        return path

    lo, hi = C.get('wordsPerChunk', [3, 5])
    orig_chunk = nl2.chunk_words

    def chunk_words(words, maxw=None, maxc=None):
        return orig_chunk(words, maxw=hi, maxc=max(16, hi * 8))

    nl2.caption_png = caption_png
    nl2.chunk_words = chunk_words
    if hi == 1:
        def one_word(words, maxw=None, maxc=None):
            return [w for w in words]
        nl2.chunk_words = one_word
    pop = (C.get('pop') or {}).get('frames')
    if pop:                                                   # each spoken caption starts with a frame per pop scale
        import captrack
        orig_build = captrack.build

        def build(caps, total, name, tmp, W_, H_, cp):
            out = []
            for cap in caps:
                a, b, text = cap[0], cap[1], cap[2]
                if text.startswith('[s]') and b - a > (len(pop) + 1) / 30:
                    for k, sc in enumerate(pop):
                        out.append((a + k / 30, a + (k + 1) / 30, f'[p{sc}]' + text[3:]) + tuple(cap[3:]))
                    out.append((a + len(pop) / 30, b, text) + tuple(cap[3:]))
                else:
                    out.append(cap)
            return orig_build(out, total, name, tmp, W_, H_, cp)
        captrack.build = build
    print(f"  style kit {kit.get('kitVersion')}{' preset ' + preset if preset else ''} applied ({kit.get('primaryFormat', '9:16')}): titles {T['fontSize']}px bar, "
          f"captions {C['fontSize']}px, {lo}-{hi} words", flush=True)
    return True
