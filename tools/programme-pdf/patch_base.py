#!/usr/bin/env python3
"""SKAA 2027 – writes base.pdf: the static pages with the current number of battles and the current main topics.

    python3 patch_base.py      # base-export.pdf -> base.pdf   (then python3 merge.py as usual)

base-export.pdf is the last complete PDF as it was exported (6 live battles, the main topics of autumn 2026) and is
never changed. Its source is not in the repository, so the script works on the PDF itself: on the cover (page 1,
box "N live battles" with the line "Orthopaedics vs <team> –"), on the welcome page (page 2, the two "Main topics"
boxes) and on the registration page (page 8, "The fee includes": the line with the name of the battles) it takes the
glyphs of the old texts out of the page (../pdfglyphs.py – nothing is covered, a text search or a screen reader no longer finds them)
and prints the new ones in the same typeface, size and place (measured on the PDF: the heading is Inter Display 800,
14 px; the paragraphs are Inter 400, 13.6 px / 1.45 in a column of 221.3 pt; the two single lines are Inter 400,
11.719 px #527178 and 11.594 px #1b3338). Needs node + playwright and the fonts.

Change BATTLES / TEAM / SHOULDER / KNEE below when the programme changes again; keep each paragraph within five lines
(the script stops when it does not fit). When base-export.pdf is replaced by a new export, adapt OLD below to its
texts. State of 23 December 2026: eight battles, rotator cuff lesion and knee arthrosis added, Rehabilitation team.
"""
import json
import pathlib
import subprocess
import sys

from pypdf import PdfReader, PdfWriter, Transformation

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from pdfglyphs import remove_text  # noqa: E402

BATTLES = '8'
TEAM = 'Rehabilitation'          # the second team: "Orthopaedics vs Rehabilitation" (until 23 December 2026: Physiotherapy)
COVER_LINE = f'Orthopaedics vs {TEAM} –'                              # page 1, under "N live battles"
FEE_LINE = f'Orthopaedics vs {TEAM} battles, re-live surgery'         # page 8, "The fee includes", second line of the first item
SHOULDER = ('Instability, rotator cuff lesion, frozen shoulder and arthroplasty – state-of-the-art lectures, Orthopaedics vs '
            'Rehabilitation battles and re-live surgery with the matching rehabilitation.')
KNEE = ('ACL injury, meniscus tear, patellar instability and knee arthrosis – state-of-the-art lectures, Orthopaedics vs '
        'Rehabilitation battles and re-live surgery with the matching rehabilitation.')

# the texts of base-export.pdf that go, per page (regular expressions over the text of the page, group 1 is removed)
OLD = {0: [r'(6) live battles', r'(Orthopaedics vs Physiotherapy –)'],
       1: [r'(Instability, frozen shoulder.*?rehabilitation\.)', r'(ACL injury, meniscus tear.*?rehabilitation\.)'],
       7: [r'(Orthopaedics vs Physiotherapy battles, re-live surgery)']}

# positions in pt from the top-left corner of the page
doc = f'''<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 0; }}
html, body {{ margin: 0; padding: 0; background: transparent; }}
.page {{ position: relative; width: 210mm; height: 297mm; overflow: hidden; page-break-after: always; break-after: page; }}
.page:last-child {{ page-break-after: auto; break-after: auto; }}
.h {{ position: absolute; left: 55.242pt; top: 606pt; font: 800 14px/1 "Inter Display"; color: #1f4a52; white-space: nowrap; }}
.p {{ position: absolute; top: 670.44pt; width: 221.3pt; font: 400 13.6px/1.45 "Inter"; color: #1b3338; margin: 0; }}
.l {{ position: absolute; font-family: "Inter"; font-weight: 400; line-height: 1; white-space: nowrap; }}
</style></head><body>
<div class="page"><div class="h">{BATTLES}</div><div class="l" style="left:55.24pt;top:624.91pt;font-size:11.719px;color:#527178">{COVER_LINE}</div></div>
<div class="page"><p class="p" style="left:56.25pt">{SHOULDER}</p><p class="p" style="left:318.62pt">{KNEE}</p></div>
<div class="page"><div class="l" style="left:53.74pt;top:263.68pt;font-size:11.594px;color:#1b3338">{FEE_LINE}</div></div>
</body></html>'''
(HERE / 'overlay.html').write_text(doc, encoding='utf-8')

res = subprocess.run(['node', str(HERE / 'overlay.js')], capture_output=True, text=True, check=True)
lines = json.loads(res.stdout.strip().splitlines()[-1])
if max(lines) > 5:
    raise SystemExit(f'a "Main topics" paragraph needs {max(lines)} lines – only five fit into the box; shorten the text')

w = PdfWriter(clone_from=PdfReader(HERE / 'base-export.pdf'))
over = PdfReader(HERE / 'overlay.pdf')
assert len(w.pages) == 8 and len(over.pages) == 3
for k, i in enumerate(sorted(OLD)):                       # overlay page k belongs to page i of the PDF
    page = w.pages[i]
    remove_text(page, w, OLD[i])
    # the positions are measured from the top of the page; the pages of the export are a little taller than a fresh A4 page
    dy = float(page.mediabox.height) - float(over.pages[k].mediabox.height)
    page.merge_transformed_page(over.pages[k], Transformation().translate(0, dy))
    page.compress_content_streams()
w.add_metadata({'/Title': 'SKAA 2027 – Scientific programme and general information', '/Author': 'SKAA 2027 Organising Committee'})
w.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)   # the replaced page contents
with open(HERE / 'base.pdf', 'wb') as f:
    w.write(f)
(HERE / 'overlay.html').unlink()
(HERE / 'overlay.pdf').unlink()
print('base.pdf written: cover, welcome and registration page corrected; lines per "Main topics" paragraph:', lines)
