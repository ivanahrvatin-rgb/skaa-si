#!/usr/bin/env python3
"""Merges the static pages of base.pdf (1 cover, 2 welcome, 6 call for abstracts, 7 venue, 8 registration)
with the generated pages.pdf (faculty, day 1, day 2) into ../../assets/SKAA2027_Programme_and_information.pdf."""
import pathlib
from pypdf import PdfReader, PdfWriter
HERE = pathlib.Path(__file__).resolve().parent
base = PdfReader(HERE / 'base.pdf'); gen = PdfReader(HERE / 'pages.pdf')
assert len(gen.pages) == 3, f'expected 3 generated pages, got {len(gen.pages)}'
w = PdfWriter()
for pg in (base.pages[0], base.pages[1], gen.pages[0], gen.pages[1], gen.pages[2], base.pages[5], base.pages[6], base.pages[7]): w.add_page(pg)
w.add_metadata({'/Title': 'SKAA 2027 – Scientific programme and general information', '/Author': 'SKAA 2027'})
out = HERE.parent.parent / 'assets' / 'SKAA2027_Programme_and_information.pdf'
with open(out, 'wb') as f: w.write(f)
print('written', out, len(w.pages), 'pages')
