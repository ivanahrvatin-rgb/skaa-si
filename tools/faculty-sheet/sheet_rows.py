#!/usr/bin/env python3
"""SKAA 2027 – rows of the Google Sheet "SKAA 2027 – Faculty, lectures and session times" from programme.html.

The sheet does not refresh itself: after every change of the programme its tabs Sessions and Speakers are
written again from the website. The tab Faculty (contacts, dinner, accommodation) is filled in by hand.

    python3 tools/faculty-sheet/sheet_rows.py programme.html speakers.json

speakers.json is the current content of Speakers!A1:H as the Sheets API returns it ({"values": [[...]]}).
The script writes two files into the current folder:

  sessions_new.json   rows for Sessions!A2:H – one block a row (Day, Date, Session block, From, To, Expert jury,
                      Lectures (speaker), Battle). When the number of blocks grows, first insert the missing rows
                      after the last one with "inherit formatting from the row before".
  speakers_new.json   {"B": [[role]], "DG": [[session, block time, contribution, time]]} for Speakers!B2:B and
                      Speakers!D2:G. The speaker blocks of column A (merged cells) and the dates of column C stay
                      as they are; inside a block the rows are in the order of the programme.

It stops short of writing: it prints "problems" when a speaker's appearances are no longer the ones in the sheet
(somebody was added to or taken off the programme) and lists people without a block – then the blocks of
column A have to be changed first (new rows, merged name cell, a row in the tab Faculty). Battles and juries
that still read "To be announced" have no person and therefore no row in Speakers.
All cells are plain text (times such as "16.00" must not become numbers).
"""
import html, json, re, sys

def clean(s): return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()
def mins(t):
    h, m = t.split('.'); return int(h) * 60 + int(m)

src = open(sys.argv[1], encoding='utf-8').read()
days = []
for m in re.finditer(r'<section class="day" id="day-(\d)">(.*?)</section>', src, re.S):
    sec = m.group(2)
    head = re.search(r'<h3>(.*?)</h3><span class="date">(.*?)</span>', sec, re.S)
    day = {'n': int(m.group(1)), 'label': clean(head.group(1)), 'date': clean(head.group(2)), 'sessions': []}
    for a in re.findall(r'<article class="session">(.*?)</article>', sec, re.S):
        title = re.search(r'<h4>(.*?)</h4>', a); jury = re.search(r'<b>Expert jury:</b>\s*(.*?)</p>', a, re.S)
        rows = []
        for part in re.split(r'(?=<div class="row)', a):
            if not part.startswith('<div class="row'): continue
            time = clean(re.search(r'class="time">(.*?)</div>', part, re.S).group(1))
            if part.startswith('<div class="row battle"'):
                sides = dict((clean(k), clean(v)) for k, v in re.findall(r'<span class="side"><small>(.*?)</small>(.*?)</span>', part, re.S))
                rows.append({'time': time, 'battle': True, 'ortho': sides['Orthopaedics team'], 'physio': sides['Physiotherapy team']})
            else:
                t = re.search(r'class="t(?: [^"]*)?">(.*?)</div>', part, re.S); w = re.search(r'class="w(?: [^"]*)?">(.*?)</div>', part, re.S)
                rows.append({'time': time, 'battle': False, 'title': clean(t.group(1)), 'who': clean(w.group(1)) if w else ''})
        day['sessions'].append({'title': clean(title.group(1)) if title else '', 'jury': clean(jury.group(1)) if jury else '', 'rows': rows})
    days.append(day)

TBA = 'To be announced'
def span(s):
    a = s['rows'][0]['time'].split('–')[0].strip(); b = s['rows'][-1]['time'].split('–')[-1].strip() if '–' in s['rows'][-1]['time'] else ''
    return a, b

# ---- Sessions tab: one block a row
sessions = []
for d in days:
    for s in d['sessions']:
        a, b = span(s)
        if not s['title']:                                   # registration / welcome, dinner, closing
            name = ' / '.join(r['title'] for r in s['rows'])
            lect = '; '.join(f"{r['title']} ({r['who']})" for r in s['rows'] if r['who'] and r['title'].startswith('Welcome'))
            sessions.append([d['label'], d['date'], name, a, b, '', lect, ''])
            continue
        lect = '; '.join(f"{r['title']} ({r['who']})" for r in s['rows'] if not r['battle'] and r['who'] and not s['title'].startswith('Poster') and r['title'] != 'Discussion')
        bt = next((r for r in s['rows'] if r['battle']), None)
        battle = '' if not bt else ('to be announced' if TBA in (bt['ortho'], bt['physio']) else f"{bt['ortho']} vs {bt['physio']}")
        sessions.append([d['label'], d['date'], s['title'], a, b, '' if s['jury'] == TBA else s['jury'], lect, battle])
json.dump(sessions, open('sessions_new.json', 'w', encoding='utf-8'), ensure_ascii=False)

# ---- Speakers tab: every appearance of every person
app = {}
def add(name, day, start, order, row): app.setdefault(name, []).append((day['n'], start, order, row))
for d in days:
    for s in d['sessions']:
        a, b = span(s); block = f'{a} – {b}'
        if not s['title']:
            for r in s['rows']:
                if r['title'].startswith('Welcome'):
                    for name in r['who'].split(', '):
                        add(name, d, mins(r['time'].split('–')[0].strip()), 0, ['Welcome', d['date'], r['title'], r['time'], r['title'], r['time']])
            continue
        if s['jury'] and s['jury'] != TBA:
            for name in s['jury'].split(', '):
                add(name, d, mins(a), 0, ['Expert jury', d['date'], s['title'], block, '', ''])
        if s['title'].startswith('Poster'): continue
        for r in s['rows']:
            st = mins(r['time'].split('–')[0].strip())
            if r['battle']:
                for team, name in (('Orthopaedics', r['ortho']), ('Physiotherapy', r['physio'])):
                    if name != TBA:
                        add(name, d, st, 1, [f'Battle ({team} Team)', d['date'], s['title'], block, 'Fastest Way to Return to Play! – battle', r['time']])
            elif r['who']:
                add(r['who'], d, st, 1, ['Lecture', d['date'], s['title'], block, r['title'], r['time']])
for k in app: app[k].sort(key=lambda x: x[:3])

cur = json.load(open(sys.argv[2], encoding='utf-8'))['values'][1:]
cur = [r + [''] * (8 - len(r)) for r in cur]
blocks, name = [], None
for i, r in enumerate(cur):
    if r[0]: name = r[0]; blocks.append([name, i, []])
    blocks[-1][2].append(r)
out, problems, moved = [], [], 0
for name, start, rows in blocks:
    new = [x[3] for x in app.get(name, [])]
    key = lambda r: (r[0], r[1], r[2], r[4])                 # role, date, session, contribution
    old_keys = sorted((r[1], r[2], r[3], r[5]) for r in rows); new_keys = sorted(key(r) for r in new)
    if old_keys != new_keys: problems.append((name, [k for k in old_keys if k not in new_keys], [k for k in new_keys if k not in old_keys]))
    if [r[2] for r in rows] != [r[1] for r in new]: problems.append((name, 'dates per row differ'))
    if [(r[1], r[3], r[5]) for r in rows] != [(r[0], r[2], r[4]) for r in new]: moved += 1
    out += new
missing = sorted(set(app) - {b[0] for b in blocks})
print('speaker blocks:', len(blocks), 'rows now:', len(cur), 'rows new:', len(out), '| people on the programme without a block:', missing)
print('blocks whose rows change order:', moved, '| problems:', problems)
changed = sum(1 for o, n in zip(cur, out) if [o[1], o[3], o[4], o[5], o[6]] != [n[0], n[2], n[3], n[4], n[5]])
print('rows with a changed cell:', changed)
json.dump({'B': [[r[0]] for r in out], 'DG': [[r[2], r[3], r[4], r[5]] for r in out]}, open('speakers_new.json', 'w', encoding='utf-8'), ensure_ascii=False)
print(len(sessions), 'session rows written to sessions_new.json,', len(out), 'speaker rows to speakers_new.json')
