#!/usr/bin/env python3
"""SKAA 2027 – rows of the Google Sheet "SKAA 2027 – Faculty, lectures and session times" from the website.

The sheet does not refresh itself: after every change of the programme its tabs Sessions and Speakers are
written again from programme.html and faculty-data.js. The tab Faculty (contacts, dinner, accommodation) is
filled in by hand – a new speaker gets a row there too.

    python3 tools/faculty-sheet/sheet_rows.py programme.html faculty-data.js [speakers.json]

speakers.json (optional) is the current content of Speakers!A1:H as the Sheets API returns it
({"values": [[...]]}); with it the script says whether the speaker blocks are still the same.
It writes two files into the current folder:

  sessions_new.json   rows for Sessions!A2:H – one block a row (Day, Date, Session block, From, To, Expert jury,
                      Lectures (speaker), Battle). When the number of blocks grows, first insert the missing
                      rows inside the table with "inherit formatting from the row before".
  speakers_new.json   {"rows": [[A..H]], "blocks": [[first, last]]} for Speakers!A2:H – one block of rows for
                      every person of faculty-data.js, in that order (the two teams, captain first), the rows
                      of a block in the order of the programme. "blocks" are the 1-based sheet rows of every
                      block: column A is merged over a block, and the first row of a block has a thick line
                      on top. When the blocks are unchanged it is enough to write columns B and D–G.

Somebody on the programme who is not in faculty-data.js, or two appearances of one person at the same time,
stop the script. Battles, juries and contributions that still read "To be announced" have no person and
therefore no row in Speakers; in Sessions they read "to be announced".
All cells are plain text (times such as "16.00" must not become numbers).
"""
import html, json, re, sys

def clean(s): return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()
def mins(t):
    h, m = t.split('.'); return int(h) * 60 + int(m)
def bounds(time):
    a, b = (x.strip() for x in time.split('–')); return mins(a), mins(b)

TBA = 'To be announced'
src = open(sys.argv[1], encoding='utf-8').read()
people = [m.group(1) for m in re.finditer(r'\{name:"([^"]*)",\s*team:"(?:ortho|physio)"', open(sys.argv[2], encoding='utf-8').read())]
assert len(people) >= 20, 'faculty-data.js: could not read the faculty list'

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
                rows.append({'time': time, 'battle': True, 'ortho': sides['Orthopaedics team'], 'physio': sides['Rehabilitation team']})
            else:
                t = re.search(r'class="t(?: [^"]*)?">(.*?)</div>', part, re.S); w = re.search(r'class="w(?: [^"]*)?">(.*?)</div>', part, re.S)
                rows.append({'time': time, 'battle': False, 'title': clean(t.group(1)), 'who': clean(w.group(1)) if w else ''})
        day['sessions'].append({'title': clean(title.group(1)) if title else '', 'jury': clean(jury.group(1)) if jury else '', 'rows': rows})
    days.append(day)

def span(s):
    a = s['rows'][0]['time'].split('–')[0].strip(); b = s['rows'][-1]['time'].split('–')[-1].strip() if '–' in s['rows'][-1]['time'] else ''
    return a, b
low = lambda n: 'to be announced' if n == TBA else n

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
        lect = '; '.join(f"{r['title']} ({low(r['who'])})" for r in s['rows'] if not r['battle'] and r['who'] and not s['title'].startswith('Poster') and r['title'] != 'Discussion')
        bt = next((r for r in s['rows'] if r['battle']), None)
        battle = '' if not bt else ('to be announced' if bt['ortho'] == TBA and bt['physio'] == TBA else f"{low(bt['ortho'])} vs {low(bt['physio'])}")
        sessions.append([d['label'], d['date'], s['title'], a, b, '' if s['jury'] == TBA else s['jury'], lect, battle])
json.dump(sessions, open('sessions_new.json', 'w', encoding='utf-8'), ensure_ascii=False)

# ---- Speakers tab: every appearance of every person
app, busy = {}, {}
def add(name, day, start, order, row, interval=None):
    app.setdefault(name, []).append((day['n'], start, order, row))
    if interval: busy.setdefault(name, []).append((day['n'], interval[0], interval[1], row[2] + ' · ' + (row[4] or row[0])))
for d in days:
    for s in d['sessions']:
        a, b = span(s); block = f'{a} – {b}'
        if not s['title']:
            for r in s['rows']:
                if r['title'].startswith('Welcome'):
                    for name in r['who'].split(', '):
                        add(name, d, bounds(r['time'])[0], 0, ['Welcome', d['date'], r['title'], r['time'], r['title'], r['time']], bounds(r['time']))
            continue
        if s['jury'] and s['jury'] != TBA:
            for name in s['jury'].split(', '):
                add(name, d, mins(a), 0, ['Expert jury', d['date'], s['title'], block, '', ''])
        if s['title'].startswith('Poster'): continue
        for r in s['rows']:
            if r['battle']:
                for team, name in (('Orthopaedics', r['ortho']), ('Rehabilitation', r['physio'])):
                    if name != TBA:
                        add(name, d, bounds(r['time'])[0], 1, [f'Battle ({team} Team)', d['date'], s['title'], block, 'Fastest Way to Return to Play! – battle', r['time']], bounds(r['time']))
            elif r['who'] and r['who'] != TBA:
                add(r['who'], d, bounds(r['time'])[0], 1, ['Lecture', d['date'], s['title'], block, r['title'], r['time']], bounds(r['time']))
for k in app: app[k].sort(key=lambda x: x[:3])

unknown = sorted(set(app) - set(people))
if unknown: raise SystemExit(f'on the programme but not in faculty-data.js: {unknown}')
clashes = []
for name, items in busy.items():
    items.sort()
    for x, y in zip(items, items[1:]):
        if x[0] == y[0] and y[1] < x[2]: clashes.append(f'{name}: {x[3]} and {y[3]}')
if clashes: raise SystemExit('two appearances at the same time:\n  ' + '\n  '.join(clashes))

rows, blocks = [], []
for name in people:
    mine = [x[3] for x in app.get(name, [])]
    if not mine: print('in faculty-data.js but not on the programme (no block):', name); continue
    first = len(rows) + 2
    for i, r in enumerate(mine): rows.append([name if i == 0 else '', r[0], r[1], r[2], r[3], r[4], r[5], ''])
    blocks.append([first, len(rows) + 1])
json.dump({'rows': rows, 'blocks': blocks}, open('speakers_new.json', 'w', encoding='utf-8'), ensure_ascii=False)
print(len(sessions), 'session rows written to sessions_new.json,', len(rows), 'speaker rows in', len(blocks), 'blocks to speakers_new.json')

if len(sys.argv) > 3:
    cur = [r + [''] * (8 - len(r)) for r in json.load(open(sys.argv[3], encoding='utf-8'))['values'][1:]]
    old_sizes = []
    for r in cur:
        if r[0]: old_sizes.append([r[0], 0])
        old_sizes[-1][1] += 1
    new_sizes = [[rows[a - 2][0], b - a + 1] for a, b in blocks]
    if old_sizes == new_sizes:
        changed = sum(1 for o, n in zip(cur, rows) if o[1:7] != n[1:7])
        print(f'speaker blocks unchanged ({len(blocks)}); rows with a changed cell: {changed} – columns B and D–G are enough')
    else:
        was, now = dict(map(tuple, old_sizes)), dict(map(tuple, new_sizes))
        print('speaker blocks changed – rebuild the tab (values, merges of column A, thick lines):')
        for n in list(dict.fromkeys(list(was) + list(now))):
            if was.get(n) != now.get(n): print(f'   {n}: {was.get(n, "–")} -> {now.get(n, "–")} rows')
