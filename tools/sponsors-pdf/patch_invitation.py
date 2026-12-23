#!/usr/bin/env python3
"""SKAA 2027 – writes the current team name and number of battles into the Invitation for sponsors.

    python3 patch_invitation.py          # base.pdf -> ../../assets/SKAA2027_Invitation_for_sponsors.pdf
    python3 patch_invitation.py check    # calibration only, see below

The source of the PDF is not in the repository, so the script works on the exported PDF:

  base.pdf   the PDF as exported on 21 November 2026 ("Physiotherapy team", six battles), never changed
  1. the glyphs of the old texts are taken out of page 1 (../pdfglyphs.py), so they are neither visible nor found by
     a text search or read by a screen reader;
  2. the new texts are printed in the same place, typeface and size (body: Inter 400 / bold 700, 13.594 px, #1b3338;
     the digit in the "Format" box: Inter Display 800, #1f4a52).

Three places on page 1: two lines of the paragraph "The programme is single-track …" (the name of the team; "Six
battles") and the digit in "One room, two teams, N live battles". Set TEAM / COUNT_WORD / COUNT_DIGIT below; the
script stops if a line no longer fits the column. Needs python3 (pypdf), node + playwright (NODE_PATH) and the fonts
Inter and Inter Display.

"check" prints the OLD texts into overlay.pdf and changes nothing: rendered next to base.pdf the ink must fall on the
same pixels – use it if the fonts or Chromium ever change.
State of 23 December 2026: Rehabilitation team (formerly Physiotherapy team), eight battles.
"""
import json
import pathlib
import subprocess
import sys

from pypdf import PdfReader, PdfWriter, Transformation

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
from pdfglyphs import remove_text  # noqa: E402

BASE = HERE / 'base.pdf'
OUT = ROOT / 'assets' / 'SKAA2027_Invitation_for_sponsors.pdf'
check = len(sys.argv) > 1 and sys.argv[1] == 'check'

TEAM = 'Physiotherapy team' if check else 'Rehabilitation team'
COUNT_WORD = 'Six' if check else 'Eight'
COUNT_DIGIT = '6' if check else '8'

BODY = "font-family:'Inter';font-weight:400;font-size:13.594px;color:#1b3338"
DIGIT = "font-family:'Inter Display';font-weight:800;font-size:%spx;color:#1f4a52"
RIGHT = 553.0            # right edge of the text column (pt)
# text in base.pdf (regular expression, group 1 goes), new text (HTML), left, top (pt from the top-left corner), style, right limit
SPOTS = [(r'(continues with a live battle between the Orthopaedics team and the Physiotherapy team on the fastest)',
          f'continues with a live battle between the <b>Orthopaedics team</b> and the <b>{TEAM}</b> on the fastest', 42.75, 438.03, BODY, RIGHT),
         (r'(way back to play, and closes with a re-live surgery block paired with the matching rehabilitation\. Six)',
          f'way back to play, and closes with a re-live surgery block paired with the matching rehabilitation. {COUNT_WORD}', 42.69, 453.03, BODY, RIGHT),
         (r'two teams, (6) live', COUNT_DIGIT, 152.36, 739.73, DIGIT % '14.1', 161.0)]

page = ''.join(f'<div class="t" style="left:{left}pt;top:{top}pt;{style}">{new}</div>' for _, new, left, top, style, _ in SPOTS)
(HERE / 'overlay.html').write_text(f'''<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 0; }}
html, body {{ margin: 0; padding: 0; background: transparent; }}
.page {{ position: relative; width: 210mm; height: 297mm; overflow: hidden; }}
.t {{ position: absolute; line-height: 1; white-space: nowrap; }}
.t b {{ font-weight: 700; }}
</style></head><body><div class="page">{page}</div></body></html>''', encoding='utf-8')
rights = json.loads(subprocess.run(['node', str(HERE / 'overlay.js')], check=True, capture_output=True, text=True).stdout)
if check:
    print('overlay.pdf written with the texts of base.pdf (for page 1); nothing changed')
    sys.exit(0)
for (_, new, *_rest, limit), right in zip(SPOTS, rights):
    if right > limit:
        sys.exit(f'"{new}" ends at {right:.1f} pt, the limit is {limit} pt: it no longer fits – reword the PDF by hand.')

w = PdfWriter(clone_from=PdfReader(BASE))
over = PdfReader(HERE / 'overlay.pdf')
assert len(w.pages) == 3 and len(over.pages) == 1
p1 = w.pages[0]
remove_text(p1, w, [s[0] for s in SPOTS])
# base.pdf pages are 842.88 pt high, a fresh A4 page 841.92 pt: keep the tops together
p1.merge_transformed_page(over.pages[0], Transformation().translate(0, float(p1.mediabox.height) - float(over.pages[0].mediabox.height)))
p1.compress_content_streams()
w.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)   # the replaced page contents
with open(OUT, 'wb') as f:
    w.write(f)
(HERE / 'overlay.html').unlink()
(HERE / 'overlay.pdf').unlink()
print(f'Invitation for sponsors written: {TEAM}, {COUNT_WORD.lower()} battles')
