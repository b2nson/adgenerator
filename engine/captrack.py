"""One caption track instead of one overlay input per caption.
ffmpeg 7.1 (Railway's Debian image) drops timeline-enabled overlays fed by 60+ single-image inputs, so every caption
after the hook vanished. Here the active captions for each time slice are composited into one RGBA PNG and the slices
are joined with the concat demuxer (exact durations), giving a single input that overlays by its own timestamps."""
import os
from PIL import Image


def build(caps, total, name, tmp, W, H, caption_png):
    marks = sorted({0.0, round(total, 4)} | {round(min(max(a, 0), total), 4) for a, b, *_ in caps} |
                   {round(min(max(b, 0), total), 4) for a, b, *_ in caps})
    blank = f'{tmp}/{name}_cap_blank.png'
    Image.new('RGBA', (W, H), (0, 0, 0, 0)).save(blank)
    pngs = {}
    for k, (a, b, text, top) in enumerate(caps):
        pngs[k] = caption_png(text, top, f'{tmp}/{name}_c{k}.png')
    lines, combos = [], {}
    for s, e in zip(marks, marks[1:]):
        if e - s < 1e-3:
            continue
        mid = (s + e) / 2
        active = tuple(k for k, (a, b, *_) in enumerate(caps) if a <= mid < b)
        if not active:
            p = blank
        elif len(active) == 1:
            p = pngs[active[0]]
        else:
            if active not in combos:
                img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
                for k in active:
                    img.alpha_composite(Image.open(pngs[k]).convert('RGBA'))
                combos[active] = f'{tmp}/{name}_cc{len(combos)}.png'
                img.save(combos[active])
            p = combos[active]
        lines.append(f"file '{p}'\nduration {e - s:.4f}\n")
    lines.append(f"file '{blank}'\n")          # concat demuxer: last entry's duration needs a trailing file
    lst = f'{tmp}/{name}_caps.txt'
    open(lst, 'w').write(''.join(lines))
    # encode the slices into a real 30fps RGBA video: ffmpeg 7.1 overlays drop frames from the concat-image input directly
    mov = f'{tmp}/{name}_caps.mov'
    import subprocess
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-vf', 'fps=30,format=rgba',
                    '-t', f'{total:.3f}', '-c:v', 'qtrle', mov], check=True)
    return mov
