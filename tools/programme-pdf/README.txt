SKAA 2027 – programme PDF generator (assets/SKAA2027_Programme_and_information.pdf)
================================================================================
Pages 3 (Faculty), 4 (Day 1) and 5 (Day 2) are generated from the website sources
(programme.html, faculty-data.js); pages 1, 2, 6, 7 and 8 are taken unchanged from base.pdf
(the last complete PDF). Requirements: python3 + bs4 + pypdf, node + playwright, the
"Inter Display" font installed on the machine.

  python3 build_pages.py   # programme.html + faculty-data.js -> pages.html
  node render.js           # pages.html -> pages.pdf (Chromium, A4)
  python3 merge.py         # base.pdf pages 1,2,6,7,8 + pages.pdf -> ../../assets/SKAA2027_Programme_and_information.pdf

Texts of the faculty page (how the symposium works, scientific programme) live in build_pages.py.
When the static pages change (fees, venue, call for abstracts), replace base.pdf with a PDF that has
them right (as base-export.pdf, then adapt OLD in patch_base.py), or extend build_pages.py. This folder is not deployed to public_html (.cpanel.yml).

When the number of battles or the topics change, two static pages change too: the cover says
"N live battles" and the welcome page lists the "Main topics" of both days. Set the three texts at the
top of patch_base.py and run it before merge.py. It writes base.pdf from base-export.pdf (the untouched
export): the old texts are taken out of the page (../pdfglyphs.py), the new ones printed in their place:

  python3 patch_base.py    # base-export.pdf -> base.pdf (needs node + playwright, fonts Inter and Inter Display)

When the Poster Battles or the closing move, the Instructions for authors name their times as well:

  python3 ../instructions-pdf/patch_times.py   # reads programme.html, writes ../../assets/SKAA2027_Instructions_for_authors.pdf

The name of the second team ("Rehabilitation team", until 23 December 2026 "Physiotherapy team") stands on the
static pages 1, 2 and 8 – TEAM in patch_base.py – and, with the number of battles, in the Invitation for sponsors:

  python3 ../sponsors-pdf/patch_invitation.py   # base.pdf -> ../../assets/SKAA2027_Invitation_for_sponsors.pdf

After every build look at the day pages: they are sized for up to 42 rows a day (pages.css) and a longer
day would run into the footer without any warning.
