import os
import urllib.request
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import config
from .schemas import Page, Panel, Script

PW, PH, M, GAP = 1275, 1650, 50, 28
PAPER, INK, CAPTION_BG = (253, 250, 243), (25, 25, 25), (255, 241, 190)
LH, PAD = 32, 12
FONT_URL = 'https://github.com/google/fonts/raw/main/ofl/comicneue/ComicNeue-{style}.ttf'

_fonts: Dict[Tuple[str, int], ImageFont.FreeTypeFont] = {}
_measure = ImageDraw.Draw(Image.new('RGB', (10, 10)))


def font(style: str, size: int):
    if (style, size) not in _fonts:
        path = os.path.join(config.FONT_DIR, f'ComicNeue-{style}.ttf')
        try:
            if not os.path.exists(path):
                os.makedirs(config.FONT_DIR, exist_ok=True)
                urllib.request.urlretrieve(FONT_URL.format(style=style), path)
            _fonts[(style, size)] = ImageFont.truetype(path, size)
        except Exception:
            _fonts[(style, size)] = ImageFont.load_default(size=size)
    return _fonts[(style, size)]


def wrap(text: str, f, max_w: float) -> List[str]:
    lines, cur = [], ''
    for w in text.split():
        trial = (cur + ' ' + w).strip()
        if _measure.textlength(trial, font=f) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _caption(pn: Panel, cell_w: int):
    if not pn.caption:
        return [], 0
    lines = wrap(pn.caption, font('Regular', 25), cell_w - 2 * PAD)
    return lines, LH * len(lines) + 2 * PAD + 8


def _dialogue(pn: Panel, cell_w: int):
    blocks, h = [], 0
    for d in pn.dialogue:
        label = f'{d.speaker}: '
        indent = _measure.textlength(label, font=font('Bold', 25))
        lines = wrap(d.line, font('Regular', 25), cell_w - 2 * PAD - indent)
        blocks.append((label, indent, lines))
        h += LH * len(lines)
    return blocks, (h + 2 * PAD if blocks else 0)


def _row_plan(n: int) -> List[int]:
    return {1: [1], 2: [1, 1], 3: [1, 2]}.get(n, [2] * (n // 2) + [1] * (n % 2))


def render_page(page: Page, panel_images: Dict[Tuple[int, int], Image.Image], title: str = None) -> Image.Image:
    f_txt, f_bold = font('Regular', 25), font('Bold', 25)
    canvas = Image.new('RGB', (PW, PH), PAPER)
    draw = ImageDraw.Draw(canvas)
    W, top, bottom = PW - 2 * M, M, PH - M - 30
    if title:
        f_title = font('Bold', 54)
        draw.text(((PW - draw.textlength(title, font=f_title)) / 2, top), title, font=f_title, fill=INK)
        top += 90

    pns = sorted(page.panels, key=lambda x: x.panel)
    rows, i = [], 0
    for k in _row_plan(len(pns)):
        cw = (W - GAP * (k - 1)) // k
        cells = []
        for pn in pns[i:i + k]:
            img = panel_images[(page.page, pn.panel)].convert('RGB')
            blocks, dh = _dialogue(pn, cw)
            cap, ch = _caption(pn, cw)
            cells.append(dict(img=img, cw=cw, ih=int(cw * img.height / img.width),
                              blocks=blocks, dh=dh, cap=cap, ch=ch))
        rows.append(cells)
        i += k

    avail = bottom - top - GAP * (len(rows) - 1)
    img_total = sum(max(c['ih'] for c in r) for r in rows)
    txt_total = sum(max(c['dh'] for c in r) + max(c['ch'] for c in r) for r in rows)
    scale = min(1.0, (avail - txt_total) / img_total)
    extra = max(0, avail - txt_total - img_total) // (len(rows) + 1)
    y = top + extra

    for row in rows:
        row_ch = max(c['ch'] for c in row)
        row_ih = int(max(c['ih'] for c in row) * scale)
        row_dh = max(c['dh'] for c in row)
        x = M
        for c in row:
            cw = c['cw']
            if c['cap']:
                draw.rectangle([x, y, x + cw, y + c['ch'] - 8], fill=CAPTION_BG, outline=INK, width=3)
                for j, line in enumerate(c['cap']):
                    draw.text((x + PAD, y + PAD - 4 + j * LH), line, font=f_txt, fill=INK)
            ay = y + row_ch
            canvas.paste(ImageOps.fit(c['img'], (cw, row_ih), centering=(0.5, 0.4)), (x, ay))
            draw.rectangle([x, ay, x + cw, ay + row_ih], outline=INK, width=4)
            if c['blocks']:
                sy = ay + row_ih + 8
                draw.rounded_rectangle([x, sy, x + cw, sy + c['dh'] - 8], radius=16,
                                       fill='white', outline=INK, width=3)
                ty = sy + PAD - 4
                for label, indent, lines in c['blocks']:
                    draw.text((x + PAD, ty), label, font=f_bold, fill=INK)
                    for line in lines:
                        draw.text((x + PAD + indent, ty), line, font=f_txt, fill=INK)
                        ty += LH
            x += cw + GAP
        y += row_ch + row_ih + row_dh + GAP + extra

    num = str(page.page)
    f_small = font('Regular', 20)
    draw.text(((PW - draw.textlength(num, font=f_small)) / 2, PH - M), num, font=f_small, fill=INK)
    return canvas


def build_pdf(script: Script, panel_images, pdf_path: str) -> List[Image.Image]:
    pages = [render_page(p, panel_images, title=script.title if p.page == 1 else None)
             for p in sorted(script.pages, key=lambda p: p.page)]
    pages[0].save(pdf_path, save_all=True, append_images=pages[1:], resolution=150)
    return pages
