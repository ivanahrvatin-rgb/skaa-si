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
them right, or extend build_pages.py. This folder is not deployed to public_html (.cpanel.yml).
