#!/usr/bin/env python3
"""SKAA 2027 – corrects the two static pages of base.pdf that name the battles and the topics.

The cover (page 1) carries the box "N live battles", the welcome page (page 2) the two "Main topics" boxes.
Their source is not in the repository, so the old texts are covered with white and the new ones are printed
on top in the same typeface, size and place (measured on base.pdf: the heading is Inter Display 800, 14 px;
the paragraphs are Inter 400, 13.6 px / 1.45 in a column of 221.3 pt).

    python3 patch_base.py      # writes overlay.html, renders it (node overlay.js) and merges it into base.pdf
    python3 merge.py           # then build the programme PDF as usual

Change BATTLES / SHOULDER / KNEE below when the programme changes again; keep each paragraph within five lines
(the script stops when it does not fit). State of 23 December 2026: eight battles, SLAP lesion and knee arthrosis added.
"""
import json
import pathlib
import subprocess

from pypdf import PdfReader, PdfWriter, Transformation

HERE = pathlib.Path(__file__).resolve().parent

BATTLES = '8'
SHOULDER = ('Instability, SLAP lesion, frozen shoulder and arthroplasty – state-of-the-art lectures, Orthopaedics vs '
            'Physiotherapy battles and re-live surgery with the matching rehabilitation.')
KNEE = ('ACL injury, meniscus tear, patellar instability and knee arthrosis – state-of-the-art lectures, Orthopaedics vs '
        'Physiotherapy battles and re-live surgery with the matching rehabilitation.')

# positions in pt from the top-left corner of the page
rect = lambda x, y, w, h: f'<div style="position:absolute;left:{x}pt;top:{y}pt;width:{w}pt;height:{h}pt;background:#fff"></div>'
doc = f'''<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 0; }}
html, body {{ margin: 0; padding: 0; background: transparent; }}
.page {{ position: relative; width: 210mm; height: 297mm; overflow: hidden; page-break-after: always; break-after: page; }}
.page:last-child {{ page-break-after: auto; break-after: auto; }}
.h {{ position: absolute; left: 55.242pt; top: 606pt; font: 800 14px/1 "Inter Display"; color: #1f4a52; white-space: nowrap; }}
.p {{ position: absolute; top: 670.44pt; width: 221.3pt; font: 400 13.6px/1.45 "Inter"; color: #1b3338; margin: 0; }}
</style></head><body>
<div class="page">{rect(54.9, 606.2, 7.5, 9.8)}<div class="h">{BATTLES}</div></div>
<div class="page">{rect(55.6, 669.6, 232.0, 88.0)}{rect(318.0, 669.6, 232.0, 88.0)}
<p class="p" style="left:56.25pt">{SHOULDER}</p><p class="p" style="left:318.62pt">{KNEE}</p></div>
</body></html>'''
(HERE / 'overlay.html').write_text(doc, encoding='utf-8')

res = subprocess.run(['node', str(HERE / 'overlay.js')], capture_output=True, text=True, check=True)
lines = json.loads(res.stdout.strip().splitlines()[-1])
if max(lines) > 5:
    raise SystemExit(f'a "Main topics" paragraph needs {max(lines)} lines – only five fit into the box; shorten the text')

base = PdfReader(HERE / 'base.pdf')
over = PdfReader(HERE / 'overlay.pdf')
assert len(base.pages) == 8 and len(over.pages) == 2
w = PdfWriter()
for i, page in enumerate(base.pages):
    if i < 2:
        # the positions are measured from the top of the page; the pages of base.pdf are a little taller than a fresh A4 page
        dy = float(page.mediabox.height) - float(over.pages[i].mediabox.height)
        page.merge_transformed_page(over.pages[i], Transformation().translate(0, dy))
    w.add_page(page)
w.add_metadata({'/Title': 'SKAA 2027 – Scientific programme and general information', '/Author': 'SKAA 2027 Organising Committee'})
with open(HERE / 'base.pdf', 'wb') as f:
    w.write(f)
(HERE / 'overlay.html').unlink()
(HERE / 'overlay.pdf').unlink()
print('base.pdf: cover and welcome page corrected; lines per "Main topics" paragraph:', lines)
