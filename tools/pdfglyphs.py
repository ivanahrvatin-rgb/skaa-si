"""SKAA 2027 – takes pieces of text out of a PDF page (shared by programme-pdf/patch_base.py and
instructions-pdf/patch_times.py).

Works on the PDFs that Chromium prints with the Inter variable fonts: every glyph is drawn by an operation of its
own (Tj with one single-byte code), placed by its own move, and every font carries a ToUnicode map. Removing the
glyph operations therefore leaves no trace – nothing is covered, the text is gone for the eye, for a search and
for a screen reader – and moves nothing else on the page.
"""
import re

from pypdf.generic import ContentStream

MOVES = (b'Td', b'TD', b'Tm', b'T*')


def _cmap(font):
    m = {}
    data = font['/ToUnicode'].get_data().decode('latin-1')
    for sec in re.findall(r'beginbfchar(.*?)endbfchar', data, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', sec):
            m[int(a, 16)] = bytes.fromhex(b).decode('utf-16-be', 'replace')
    for sec in re.findall(r'beginbfrange(.*?)endbfrange', data, re.S):
        for a, b, c in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', sec):
            for k in range(int(a, 16), int(b, 16) + 1):
                m[k] = chr(int(c, 16) + k - int(a, 16))
    return m


def page_text(page, pdf):
    """(content stream, [(operation index, character), ...]) in drawing order; lines follow each other without a space."""
    maps = {name: _cmap(f.get_object()) for name, f in page['/Resources']['/Font'].items()}
    cs = ContentStream(page.get_contents(), pdf)
    glyphs, font = [], None
    for i, (operands, op) in enumerate(cs.operations):
        if op == b'Tf':
            font = operands[0]
        elif op == b'Tj':
            b = getattr(operands[0], 'original_bytes', None) or operands[0].encode('latin-1')
            if len(b) != 1:
                raise ValueError('this page does not draw one glyph per operation – pdfglyphs cannot edit it')
            glyphs.append((i, maps[font].get(b[0], '\ufffd')))
        elif op in (b'TJ', b"'", b'"'):
            raise ValueError('this page does not draw one glyph per operation – pdfglyphs cannot edit it')
    return cs, glyphs


def remove_text(page, pdf, patterns):
    """Removes one piece of text per regular expression: group 1 of its match, or the whole match without a group.
    Each expression must match the text of the page exactly once (re.S; brackets and dashes may decode to private-use
    characters, see page_text). Returns the removed strings."""
    cs, glyphs = page_text(page, pdf)
    ops = cs.operations
    whole = ''.join(c for _, c in glyphs)
    gone, removed = set(), []
    for pattern in patterns:
        found = list(re.finditer(pattern, whole, re.S))
        if len(found) != 1:
            raise ValueError(f'{pattern!r} matches {len(found)} times on the page, expected once')
        a, b = found[0].span(1 if found[0].re.groups else 0)
        removed.append(whole[a:b])
        gone.update(i for i, _ in glyphs[a:b])
    shows = {i for i, _ in glyphs}
    for i in sorted(gone):                               # a glyph that stays must not depend on the advance of one that goes
        moved = False
        for j in range(i + 1, len(ops)):
            op = ops[j][1]
            if op == b'ET' or (j in shows and (moved or j in gone)):
                break
            if op in MOVES:
                moved = True
            elif j in shows:
                raise ValueError('a glyph after the removed text is placed by the advance of a removed glyph')
    stack = []                                           # /Span wrappers (/ActualText) that lose all their glyphs go too
    for i, (operands, op) in enumerate(ops):
        if op in (b'BDC', b'BMC'):
            stack.append(i)
        elif op == b'EMC':
            start = stack.pop()
            inner = [k for k in range(start + 1, i) if k in shows]
            if inner and all(k in gone for k in inner) and ops[start][0] and ops[start][0][0] == '/Span':
                gone.update((start, i))
    for i in sorted(gone, reverse=True):
        del ops[i]
    page.replace_contents(cs)
    return removed
