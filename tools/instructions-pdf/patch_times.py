#!/usr/bin/env python3
"""SKAA 2027 – writes the current times of the Poster Battles and of the closing into the Instructions for authors.

    python3 patch_times.py          # base.pdf + programme.html  ->  assets/SKAA2027_Instructions_for_authors.pdf
    python3 patch_times.py check    # calibration only, see below

The PDF names these times in three places: twice on page 2 (table "Key dates", row "4–5 November 2027") and once on
page 3 (section 6). Its source document is not in the repository, so the script works on the exported PDF:

  base.pdf   the PDF as exported on 21 November 2026 (Poster Battles 16.00–17.00, closing 17.00–17.15), never changed
  1. the glyphs of the three old texts are taken out of the page (../pdfglyphs.py), so the old times are neither
     visible nor found by a text search or read by a screen reader;
  2. the current times, read from ../../programme.html, are printed in the same place, typeface and size
     (Inter 400, #1b3338; 12.25 px on page 2, 13.048 px on page 3).

Run it after every change of the programme that moves the Poster Battles or the closing; it stops if the two Poster
Battles do not share one time or if a new text no longer fits its line. Needs python3 (pypdf, bs4), node + playwright
(NODE_PATH) and the font Inter.

"check" prints the OLD texts over the untouched base.pdf positions into overlay.pdf and changes nothing: rendered
next to base.pdf the ink must fall on the same pixels – use it if the font or Chromium ever changes.
"""
import json
import pathlib
import re
import subprocess
import sys

from bs4 import BeautifulSoup
from pypdf import PdfReader, PdfWriter, Transformation

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
from pdfglyphs import remove_text  # noqa: E402
BASE = HERE / 'base.pdf'
OUT = ROOT / 'assets' / 'SKAA2027_Instructions_for_authors.pdf'
check = len(sys.argv) > 1 and sys.argv[1] == 'check'

# In base.pdf the brackets and the dash are separate glyphs that decode to private-use characters.
LP, RP, DASH = '\ue081', '\ue082', '\ue089'
TAIL = '; Best Poster Awards at the closing of the'
# page index, text in base.pdf, left edge (pt), top of the line box (pt from the top of the page), font size (px),
# right limit of the line (pt)
SPOTS = [(1, f'{LP}16.00{DASH}17.00{RP}{TAIL}', 305.57, 542.81, 12.25, 541.0),
         (1, f'{LP}17.00{DASH}17.15{RP}.', 270.17, 555.50, 12.25, 541.0),
         (2, f'{LP}16.00{DASH}17.00{RP}.', 476.79, 714.61, 13.048, 540.0)]


def times_from_programme():
    soup = BeautifulSoup((ROOT / 'programme.html').read_text(encoding='utf-8'), 'html.parser')
    span = lambda t: tuple(x.strip() for x in t.get_text(strip=True).split('–'))
    posters, closing = [], None
    for art in soup.select('section.day article.session'):
        h4 = art.select_one('.s-head h4')
        rows = art.select('.time')
        if h4 and h4.get_text(strip=True).startswith('Poster Battle'):
            posters.append(f'{span(rows[0])[0]}–{span(rows[-1])[1]}')
        t = art.select_one('.t')
        if t and t.get_text(strip=True).startswith('Closing of the symposium'):
            closing = '–'.join(span(rows[0]))
    assert len(posters) == 2 and closing, (posters, closing)
    if posters[0] != posters[1]:
        sys.exit(f'The two Poster Battles have different times ({posters[0]} and {posters[1]}): '
                 'the Instructions for authors name one time for both – reword the PDF by hand.')
    return posters[0], closing


poster, closing = ('16.00–17.00', '17.00–17.15') if check else times_from_programme()
new = [f'({poster}){TAIL}', f'({closing}).', f'({poster}).']
pages = {1: '', 2: ''}
for text, (pno, _, left, top, size, _) in zip(new, SPOTS):
    pages[pno] += f'<div class="t" style="left:{left}pt;top:{top}pt;font-size:{size}px">{text}</div>'
(HERE / 'overlay.html').write_text(f'''<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 0; }}
html, body {{ margin: 0; padding: 0; background: transparent; }}
.page {{ position: relative; width: 210mm; height: 297mm; overflow: hidden; page-break-after: always; break-after: page; }}
.page:last-child {{ page-break-after: auto; break-after: auto; }}
.t {{ position: absolute; font-family: "Inter"; font-weight: 400; line-height: 1; color: #1b3338; white-space: nowrap; }}
</style></head><body><div class="page">{pages[1]}</div><div class="page">{pages[2]}</div></body></html>''', encoding='utf-8')
rights = json.loads(subprocess.run(['node', str(HERE / 'overlay.js')], check=True, capture_output=True, text=True).stdout)
if check:
    print('overlay.pdf written with the texts of base.pdf (its page 1 belongs to page 2 of the PDF, its page 2 to page 3); nothing changed')
    sys.exit(0)
for text, right, spot in zip(new, rights, SPOTS):
    if right > spot[5]:
        sys.exit(f'"{text}" ends at {right:.1f} pt, the line ends at {spot[5]} pt: it no longer fits – reword the PDF by hand.')

w = PdfWriter(clone_from=PdfReader(BASE))
over = PdfReader(HERE / 'overlay.pdf')
assert len(w.pages) == 4 and len(over.pages) == 2
for pno in (1, 2):
    page = w.pages[pno]
    remove_text(page, w, [re.escape(s[1]) for s in SPOTS if s[0] == pno])
    o = over.pages[pno - 1]
    # base.pdf pages are 842.88 pt high, a fresh A4 page 841.92 pt: keep the tops together
    page.merge_transformed_page(o, Transformation().translate(0, float(page.mediabox.height) - float(o.mediabox.height)))
    page.compress_content_streams()
w.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)   # the replaced page contents
with open(OUT, 'wb') as f:
    w.write(f)
(HERE / 'overlay.html').unlink()
(HERE / 'overlay.pdf').unlink()
print(f'Instructions for authors written: Poster Battles {poster}, closing {closing}')
