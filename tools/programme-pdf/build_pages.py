#!/usr/bin/env python3
"""SKAA 2027 – builds the Faculty / Day 1 / Day 2 pages of the programme PDF from the website sources.

Reads  ../../programme.html  (the two day sections) and  ../../faculty-data.js  (the two teams),
writes  pages.html  (three A4 pages) – render it with  node render.js  and merge with  python3 merge.py.
The static pages (cover, welcome, call for abstracts, venue, registration) come from base.pdf.
"""
import html, json, pathlib, re, sys
from bs4 import BeautifulSoup

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TOTAL_PAGES = 8
PAGE_NO = {'faculty': 3, 'day-1': 4, 'day-2': 5}

def esc(s): return html.escape(s, quote=False)

def sortkey(s):
    t = s.lower()
    for a, b in (('č', 'c~'), ('ć', 'c~'), ('š', 's~'), ('ž', 'z~'), ('à', 'a'), ('á', 'a'), ('é', 'e'), ('ñ', 'n')): t = t.replace(a, b)
    return t

# ---------------------------------------------------------------- faculty
def faculty():
    js = (ROOT / 'faculty-data.js').read_text(encoding='utf-8')
    m = re.search(r'window\.SKAA_FACULTY\s*=\s*(\[.*?\]);\s*\n', js, re.S)
    arr = m.group(1)
    # the array is plain JS object literals – turn it into JSON
    arr = re.sub(r'(\{|,)\s*([a-zA-Z_]+)\s*:', r'\1"\2":', arr)
    people = json.loads(arr)
    teams = []
    for key, label in (('ortho', 'Orthopaedics team'), ('physio', 'Rehabilitation team')):
        members = [p for p in people if p['team'] == key]
        captain = next((p for p in members if p.get('captain')), None)
        others = [p for p in members if not p.get('captain')]
        others.sort(key=lambda p: (sortkey(p['name'].split()[-1]), sortkey(p['name'])))  # by surname (Slovenian order)
        teams.append((label, captain, others))
    return teams

def faculty_page():
    teams = faculty()
    cards = []
    for label, captain, others in teams:
        names = ''.join(f'<li>{esc(p["name"])}</li>' for p in others)
        cards.append(f'''<div class="team"><h3>{esc(label)}</h3>
  <div class="captain"><b>{esc(captain["name"])}</b><span>Team captain</span></div>
  <ul class="names">{names}</ul></div>''')
    return f'''<section class="page" id="faculty">
{header()}
<h2>Faculty</h2>
<p class="lead">The faculty of SKAA 2027 forms two teams that meet in the Orthopaedics vs Rehabilitation battles, present the re-live surgery and rehabilitation sessions and sit on the expert juries. Biographies and photos are published on the website.</p>
<div class="teams">{''.join(cards)}</div>
<p class="note">Faculty according to the preliminary programme; further speakers will be announced on www.skaa.si.</p>
<h2>How the symposium works</h2>
<div class="boxes">
  <div class="box"><h4>State-of-the-art lectures</h4><p>Five of the eight topics – shoulder instability, frozen shoulder, shoulder arthroplasty, ACL injury and patellar instability – open with a 10-minute lecture on the current concepts in 2027; rotator cuff lesion opens with a re-live ultrasound assessment, meniscus tear and knee arthrosis go straight into the battle. The battles on rotator cuff lesion and knee arthrosis are followed by short re-live contributions.</p></div>
  <div class="box"><h4>Orthopaedics vs Rehabilitation battles</h4><p>“Fastest Way to Return to Play!” – one orthopaedic surgeon and one rehabilitation specialist argue the best way back to play for the same patient. An expert jury and the audience decide the winner; every battle counts for the running scoreboard.</p></div>
  <div class="box"><h4>Re-live surgery and rehabilitation</h4><p>Short presentations of the operative techniques of each topic, paired with the matching post-operative rehabilitation and a joint discussion with the expert jury.</p></div>
  <div class="box"><h4>Poster Battles and awards</h4><p>Six posters at the end of each day – four from orthopaedics and two from rehabilitation – 5 minutes each, followed by discussion and voting. The Best Poster Awards and SKAA fellowships are presented at the closing on 5 November 2027.</p></div>
</div>
<h2>Scientific programme</h2>
<p class="lead">Two days, two joints, one question at every table: what is the best way back to play? Each topic opens with a state-of-the-art lecture or goes straight into a head-to-head battle between orthopaedic surgery and rehabilitation, and closes with a re-live surgery block paired with the matching rehabilitation. Each day ends with a poster battle. We want everyone in the room to take part, so come ready to vote for your winners.</p>
<p class="small"><b>Scoreboard</b> – the running Orthopaedics vs Rehabilitation score is shown throughout both days; the overall winner is announced at the closing. <b>Side events</b> take place during the breaks (times on site).</p>
{footer(PAGE_NO['faculty'])}
</section>'''

# ---------------------------------------------------------------- programme days
def header():
    return '''<div class="hdr"><span>SKAA 2027 · Shoulder &amp; Knee Arthroscopy to Arthroplasty Symposium</span><span>Scientific programme and general information</span></div>'''

def footer(n):
    return f'''<div class="ftr"><span>4–5 November 2027 · Grand Hotel Bernardin, Portorož, Slovenia · www.skaa.si · info@skaa.si</span><span>Page {n} / {TOTAL_PAGES}</span></div>'''

def text(el):
    return re.sub(r'\s+', ' ', el.get_text(' ', strip=True)) if el else ''

def day_page(section):
    sid = section['id']
    title = text(section.select_one('.day-head h3'))
    date = text(section.select_one('.day-head .date'))
    rows = []
    for el in section.select_one('.sessions').children:
        if getattr(el, 'name', None) is None: continue
        if el.name == 'div' and 'pause' in el.get('class', []):
            rows.append(f'<tr class="pause"><td class="time">{esc(text(el.select_one(".time")))}</td><td colspan="2">{esc(text(el.select_one(".t")))}</td></tr>')
            continue
        if el.name != 'article': continue
        head = el.select_one('.s-head')
        if head:
            kind = next((c for c in head.get('class', []) if c.startswith('k-')), 'k-topic')
            jury = head.select_one('.panel')
            jury_html = ''
            if jury:
                b = jury.select_one('b')
                jury_html = f'<div class="jury"><b>{esc(text(b))}</b> {esc(text(jury).replace(text(b), "", 1).strip())}</div>'
            rows.append(f'<tr class="shead {kind}"><td colspan="3"><h4><span>{esc(text(head.select_one("h4")))}</span></h4>{jury_html}</td></tr>')
        for row in el.select('.row'):
            t = esc(text(row.select_one('.time')))
            if 'battle' in row.get('class', []):
                sides = row.select('.vs-card .side')
                def side(s):
                    small = s.select_one('small'); label = text(small); name = text(s).replace(label, '', 1).strip()
                    return esc(label), esc(name)
                (l1, n1), (l2, n2) = side(sides[0]), side(sides[1])
                rows.append(f'''<tr class="battle"><td class="time">{t}</td><td colspan="2"><div class="vs"><span class="badge">{esc(text(row.select_one(".eyebrow")))}</span><span class="side"><small>{l1}</small>{n1}</span><span class="pill">VS</span><span class="side right"><small>{l2}</small>{n2}</span></div></td></tr>''')
                continue
            cls = 'close' if 'close' in row.get('class', []) else ''
            what = esc(text(row.select_one('.t'))); who = esc(text(row.select_one('.w')))
            rows.append(f'<tr class="{cls}"><td class="time">{t}</td><td class="what">{what}</td><td class="who">{who}</td></tr>')
    return f'''<section class="page" id="{sid}">
{header()}
<div class="dayhead"><h2>{esc(title)}</h2><span class="date">{esc(date)}</span></div>
<table class="prog">{''.join(rows)}</table>
<p class="note">Preliminary programme – timings and speakers are subject to change.</p>
{footer(PAGE_NO[sid])}
</section>'''

def main():
    soup = BeautifulSoup((ROOT / 'programme.html').read_text(encoding='utf-8'), 'html.parser')
    days = [day_page(s) for s in soup.select('section.day')]
    css = (HERE / 'pages.css').read_text(encoding='utf-8')
    doc = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>SKAA 2027 – programme pages</title><style>{css}</style></head><body>
{faculty_page()}
{''.join(days)}
</body></html>'''
    (HERE / 'pages.html').write_text(doc, encoding='utf-8')
    print('pages.html written:', len(days), 'day pages + faculty')

if __name__ == '__main__':
    main()
