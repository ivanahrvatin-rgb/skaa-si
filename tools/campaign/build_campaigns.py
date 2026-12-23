#!/usr/bin/env python3
"""SKAA 2027 – builds the scheduled promotional e-mails from the website's own pages.

    python3 tools/campaign/build_campaigns.py            (run in the repository root)

Reads   programme.html, faculty-data.js, registration.html, abstracts.html, venue.html
Writes  mail/campaigns/<id>.html   the e-mail (inline styles, 600 px, the look of skaa.si)
        mail/campaigns/<id>.txt    its plain-text alternative
        mail/campaigns/schedule.json   dates, subjects and the fingerprints of the pages each e-mail was written from

The e-mails are sent by mail/campaign.php (see mail/campaign-lib.php). When a website page changes, run this
script again and commit the result together with the page: programme data (battles, re-live surgery, times,
names) is taken from programme.html, so those e-mails follow the programme by themselves; fees, deadlines and
the venue text are constants below and the script stops when the website no longer says the same.
An e-mail whose fingerprints do not match the deployed website is put on hold by the server until it is
rebuilt or released by the organisers.
"""
import datetime
import hashlib
import html
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
OUT = os.path.join(ROOT, 'mail', 'campaigns')
SITE = 'https://www.skaa.si'
SEND_TIME = '10:00'

D = "font-family:'Montserrat',Arial,Helvetica,sans-serif"
B = "font-family:'Source Sans 3','Segoe UI',Arial,Helvetica,sans-serif"


def read(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return f.read()


def e(text):
    return html.escape(text, quote=False)


def clean(fragment):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', fragment))).strip()


# ------------------------------------------------------------------ fingerprints (same rules as cmp_fingerprint() in mail/campaign-lib.php)

def fp_text(raw: bytes) -> bytes:
    t = re.sub(rb'<script\b.*?</script>|<style\b.*?</style>', b' ', raw, flags=re.S | re.I)
    t = re.sub(rb'<[^>]*>', b' ', t, flags=re.S)
    t = re.sub(rb'[ \t\r\n\f\v]+', b' ', t)
    return t.strip(b' ')


def fingerprint(file, part):
    with open(os.path.join(ROOT, file), 'rb') as f:
        raw = f.read()
    if part == 'all':
        return hashlib.sha256(fp_text(raw)).hexdigest()
    if part == 'names':
        return hashlib.sha256(b'\n'.join(re.findall(rb'name:"([^"]*)"', raw))).hexdigest()
    if part == 'content':
        a, b = raw.find(b'</header>'), raw.rfind(b'<footer')
        if a != -1 and b != -1 and b > a:
            raw = raw[a + 9:b]
        return hashlib.sha256(fp_text(raw)).hexdigest()
    if part.startswith('session:'):
        title = part[8:].encode('utf-8')
        for a in re.findall(rb'<article class="session">(.*?)</article>', raw, flags=re.S):
            t = fp_text(a)
            if t.startswith(title + b' Expert jury:'):
                return hashlib.sha256(t).hexdigest()
        raise SystemExit(f'fingerprint: no session "{part[8:]}" in {file}')
    raise SystemExit(f'fingerprint: unknown part {part}')


def src(file, part='content'):
    return {'file': file, 'part': part, 'sha': fingerprint(file, part)}


# ------------------------------------------------------------------ the programme, read from programme.html

class Row:
    def __init__(self, time, title='', who='', battle=False, ortho='', physio=''):
        self.time, self.title, self.who, self.battle, self.ortho, self.physio = time, title, who, battle, ortho, physio


class Session:
    def __init__(self, day, kind, title, jury, rows):
        self.day, self.kind, self.title, self.jury, self.rows = day, kind, title, jury, rows

    @property
    def span(self):
        first = self.rows[0].time.split('–')[0].strip()
        last = self.rows[-1].time.split('–')[-1].strip()
        return f'{first} – {last}'

    @property
    def battle(self):
        return next((r for r in self.rows if r.battle), None)


class Day:
    def __init__(self, n, label, date, sessions):
        self.n, self.label, self.date, self.sessions = n, label, date, sessions      # "Day 1 · Shoulder", "Thursday, 4 November 2027"

    @property
    def short(self):
        return self.date.split(', ', 1)[1]                                           # "4 November 2027"


def parse_programme():
    s = read('programme.html')
    days = []
    for m in re.finditer(r'<section class="day" id="day-(\d)">(.*?)</section>', s, re.S):
        sec = m.group(2)
        head = re.search(r'<h3>(.*?)</h3><span class="date">(.*?)</span>', sec, re.S)
        day = Day(int(m.group(1)), clean(head.group(1)), clean(head.group(2)), [])
        for a in re.findall(r'<article class="session">(.*?)</article>', sec, re.S):
            kind = re.search(r'class="s-head k-([a-z]+)"', a)
            title = re.search(r'<h4>(.*?)</h4>', a, re.S)
            jury = re.search(r'<b>Expert jury:</b>\s*(.*?)</p>', a, re.S)
            rows = []
            for part in re.split(r'(?=<div class="row)', a):
                if not part.startswith('<div class="row'):
                    continue
                time = clean(re.search(r'class="time">(.*?)</div>', part, re.S).group(1))
                if part.startswith('<div class="row battle"'):
                    sides = dict((clean(k), clean(v)) for k, v in re.findall(r'<span class="side"><small>(.*?)</small>(.*?)</span>', part, re.S))
                    rows.append(Row(time, battle=True, ortho=sides['Orthopaedics team'], physio=sides['Rehabilitation team']))
                else:
                    t = re.search(r'class="t(?: [^"]*)?">(.*?)</div>', part, re.S)
                    w = re.search(r'class="w(?: [^"]*)?">(.*?)</div>', part, re.S)
                    if not t:
                        raise SystemExit('programme.html: a programme row without a title: ' + clean(part)[:80])
                    rows.append(Row(time, clean(t.group(1)), clean(w.group(1)) if w else ''))
            day.sessions.append(Session(day, kind.group(1) if kind else '', clean(title.group(1)) if title else '', clean(jury.group(1)) if jury else '', rows))
        days.append(day)
    if len(days) != 2:
        raise SystemExit('programme.html: expected two days')
    return days


TBA = 'To be announced'                      # the placeholder programme.html uses until team leaders or a jury are known


class Battle:
    def __init__(self, n, topic, relive):
        self.n, self.topic, self.relive = n, topic, relive
        self.day = topic.day
        self.row = topic.battle

    @property
    def announced(self):
        return TBA not in (self.row.ortho, self.row.physio)


def battles(days):
    out = []
    for day in days:
        for i, sess in enumerate(day.sessions):
            if sess.kind == 'topic' and sess.battle:
                nxt = day.sessions[i + 1] if i + 1 < len(day.sessions) else None
                out.append(Battle(len(out) + 1, sess, nxt if nxt and nxt.kind == 'relive' else None))
    return out


COUNT = {'battles': 0}                       # set in main() from programme.html
WORDS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve']
ORDINALS = ['', 'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth', 'eleventh', 'twelfth']


def nb():
    """The number of live battles on the programme, as a word: 'eight'."""
    return WORDS[COUNT['battles']]


def teams(row):
    """The two team leaders of a battle; a side that is not announced yet reads "to be announced"."""
    if row.ortho == TBA and row.physio == TBA:
        return 'Teams to be announced'
    return ' vs '.join('to be announced' if n == TBA else n for n in (row.ortho, row.physio))


def sentence(title):
    words = title.split(' ')
    return ' '.join([words[0]] + [w if w.isupper() else w.lower() for w in words[1:]])


def lower(title):
    return ' '.join(w if w.isupper() else w.lower() for w in title.split(' '))


def faculty():
    s = read('faculty-data.js')
    people = []
    for m in re.finditer(r'\{name:"([^"]*)",\s*team:"(ortho|physio)"(,\s*captain:true)?', s):
        people.append({'name': m.group(1), 'team': m.group(2), 'captain': bool(m.group(3))})
    if len(people) < 20:
        raise SystemExit('faculty-data.js: could not read the faculty list')
    return people


# ------------------------------------------------------------------ facts that are written out in the e-mails; the build stops when the website says otherwise

FACTS = {
    'registration.html': ['220 EUR', 'Until 31 May 2027, 23:59 CET', '260 EUR', '1 June – 30 September 2027', '300 EUR', '1 – 31 October 2027',
                          'include VAT', 'registration at the venue will not be possible', 'until all places are taken', 'first come, first served',
                          'Coffee breaks and lunches on both days', 'Conference dinner on Thursday, 4 November 2027, at 19.30',
                          'Electronic certificate of attendance', 'Payment is due within 3 working days of registration',
                          'Registration deadline for presenting authors of accepted poster abstracts', '22 October 2027',
                          'The official language of the symposium is English'],
    'abstracts.html': ['30 September 2027', '23:59 CET', '15 October 2027', '22 October 2027', '500 words', '20 words', 'COBISS',
                       'two-week fellowship', 'four highest-scoring abstracts', '5-minute presentation', 'e-posters', 'up to three abstracts as presenting author', 'up to 8 authors',
                       'Shoulder orthopaedics', 'Knee orthopaedics', 'Rehabilitation', 'abstracts@skaa.si'],
    'about.html': ['no translation will be provided'],
    'venue.html': ['Grand Hotel Bernardin', 'Obala 2, 6320 Portorož, Slovenia', 'about 120 km', 'about 36 km', 'e-vignette',
                   'Trieste (TRS, about 75 km)', 'Ljubljana (LJU, about 140 km)', 'Venice Marco Polo (VCE, about 190 km)', 'Venice Treviso (TSF, about 180 km)',
                   'Pula (about 90 km)', 'Zagreb (about 260 km)', 'about 1.5 km', 'Koper and Trieste', 'Hotel Histrion and Hotel Vile Park',
                   'Outdoor parking and a garage', 'single conference hall'],
}


def check_facts():
    missing = []
    for file, facts in FACTS.items():
        text = clean(read(file))
        for f in facts:
            if f not in text:
                missing.append(f'{file}: the page no longer says "{f}"')
    for f in ['assets/og-image.png', 'assets/venue_hall.jpg', 'assets/SKAA2027_Programme_and_information.pdf', 'assets/SKAA2027_Instructions_for_authors.pdf',
              'registration.html', 'programme.html', 'abstracts.html', 'submission.html', 'venue.html', 'faculty.html']:
        if not os.path.exists(os.path.join(ROOT, f)):
            missing.append(f'linked file missing: {f}')
    if missing:
        raise SystemExit('The e-mails must be updated – the website changed:\n  ' + '\n  '.join(missing))


def fee_line(date):
    if date <= datetime.date(2027, 5, 31):
        s = 'Early bird fee 220 EUR (VAT included) until 31 May 2027.'
    elif date <= datetime.date(2027, 9, 30):
        s = 'Regular fee 260 EUR (VAT included) until 30 September 2027.'
    else:
        s = 'Late fee 300 EUR (VAT included). Online registration closes on 31 October 2027.'
    return s + ' Registration at the venue will not be possible.'


# ------------------------------------------------------------------ building blocks (tables and inline styles only – for mail clients)

def p(inner, margin='0 0 16px'):
    return f'<p style="margin:{margin}">{inner}</p>'


def small(inner, margin='6px 0 0'):
    return f'<p style="margin:{margin};font-size:14px;line-height:1.5;color:#527178">{inner}</p>'


def link(href, label, color='#2a8a99'):
    return f'<a href="{href}" style="color:{color};font-weight:600">{e(label)}</a>'


def eyebrow(text, color='#2a8a99'):
    return f'<div style="{D};font-weight:800;font-size:11px;line-height:1.4;letter-spacing:1.3px;text-transform:uppercase;color:{color}">{e(text)}</div>'


def title_block(eye, headline, line1, line2):
    return (eyebrow(eye)
            + f'<div class="motto" style="{D};font-weight:900;font-size:30px;line-height:1.08;letter-spacing:.5px;text-transform:uppercase;color:#2a8a99;margin:6px 0 10px">{e(headline)}</div>'
            + f'<div style="{D};font-weight:900;font-size:19px;line-height:1.25;color:#1f4a52">{e(line1)}</div>'
            + f'<div style="{D};font-weight:600;font-size:15px;line-height:1.35;color:#1b3338;margin:2px 0 18px">{e(line2)}</div>')


def h2(text, top=30):
    return (f'<div style="{D};font-weight:800;font-size:18px;line-height:1.2;letter-spacing:.4px;text-transform:uppercase;'
            f'color:#1f4a52;margin:{top}px 0 12px">{e(text)}</div>')


def button(href, label, primary=True):
    if primary:
        td = 'align="center" bgcolor="#2a8a99" style="background:#2a8a99;border-radius:999px"'
        a = 'padding:13px 26px;border:3px solid #2a8a99;color:#ffffff'
    else:
        td = 'align="center" style="border-radius:999px"'
        a = 'padding:13px 24px;border:3px solid #1f4a52;color:#1f4a52'
    return (f'<div style="display:inline-block;vertical-align:top;margin:0 10px 10px 0">'
            f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td {td}>'
            f'<a href="{href}" style="display:inline-block;{a};border-radius:999px;{D};font-weight:800;font-size:14px;line-height:1.2;'
            f'letter-spacing:.6px;text-transform:uppercase;text-decoration:none">{e(label)}</a></td></tr></table></div>')


def buttons(*items, top=22):
    return f'<div style="margin:{top}px 0 0;font-size:0;line-height:0">' + ''.join(button(h, l, i == 0) for i, (h, l) in enumerate(items)) + '</div>'


def flyer(title, text, center=False):
    align = ' align="center"' if center else ''
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td style="padding:0 4px 14px 0">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border:3px solid #1f4a52;border-radius:12px;background:#ffffff;box-shadow:4px 4px 0 #7fd6e0">'
            f'<tr><td{align} style="padding:12px 16px"><div style="{D};font-weight:800;font-size:16px;line-height:1.2;color:#1f4a52">{e(title)}</div>'
            f'<div style="{B};font-size:14px;line-height:1.4;color:#527178;padding-top:4px">{text}</div></td></tr></table></td></tr></table>')


def note(eye, inner, tone='light', top=18):
    styles = {'light': ('background:#f3fafb;border:1px solid #b9dde3', '#2a8a99', '#1b3338'),
              'aqua': ('background:#d9f1f4', '#1f4a52', '#1b3338')}
    box, eye_color, color = styles[tone]
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:{top}px;{box};border-radius:10px">'
            f'<tr><td style="padding:13px 16px;{B};font-size:15px;line-height:1.45;color:{color}">'
            f'<div style="padding-bottom:3px">{eyebrow(eye, eye_color)}</div>{inner}</td></tr></table>')


def dark(eye, headline, inner, top=28):
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:{top}px;background:#1f4a52;border-radius:12px">'
            f'<tr><td bgcolor="#1f4a52" style="background:#1f4a52;border-radius:12px;padding:20px 20px 22px;{B};font-size:16px;line-height:1.5;color:#e6f3f5">'
            f'{eyebrow(eye, "#dbe98f")}'
            f'<div class="award" style="{D};font-weight:800;font-size:22px;line-height:1.2;color:#ffffff;margin:6px 0 8px">{e(headline)}</div>{inner}</td></tr></table>')


def table(header, rows, highlight=None, first_width='42%', top=0):
    """rows: (left, right) – left is the bold label (date, name), right may contain HTML."""
    out = [f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:{top}px;border:1px solid #b9dde3;border-radius:10px;{B};font-size:15px;line-height:1.35;color:#1b3338">',
           f'<tr><td colspan="2" style="padding:10px 14px;background:#2a8a99;color:#ffffff;border-radius:9px 9px 0 0;{D};font-weight:800;font-size:12px;letter-spacing:1px;text-transform:uppercase">{e(header)}</td></tr>']
    for i, (left, right) in enumerate(rows):
        hl = 'background:#dbe98f;' if highlight == i else ''
        top_border = '' if i == 0 else 'border-top:1px solid #b9dde3;'
        last = i == len(rows) - 1
        r1 = 'border-radius:0 0 0 9px;' if last else ''
        r2 = 'border-radius:0 0 9px 0;' if last else ''
        out.append(f'<tr><td width="{first_width}" valign="top" style="{top_border}{hl}{r1}padding:10px 6px 10px 14px;{D};font-weight:800;font-size:14px;color:#1f4a52">{e(left)}</td>'
                   f'<td valign="top" style="{top_border}{hl}{r2}padding:10px 14px 10px 6px">{right}</td></tr>')
    out.append('</table>')
    return ''.join(out)


def card(title, sub, rows, accent='#2a8a99', top=0):
    """A session card as on the Programme page. rows: (time, bold line, grey line, highlighted)."""
    out = [f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:{top}px;border:1px solid #b9dde3;border-radius:12px;{B};font-size:15px;line-height:1.4;color:#1b3338">',
           f'<tr><td colspan="2" style="padding:13px 14px 11px;border-left:6px solid {accent};border-bottom:2px solid #b9dde3;border-radius:11px 11px 0 0">'
           f'<div style="{D};font-weight:800;font-size:18px;line-height:1.2;color:#1f4a52">{e(title)}</div>'
           + (f'<div style="font-size:13.5px;line-height:1.4;color:#527178;padding-top:4px">{sub}</div>' if sub else '') + '</td></tr>']
    for i, (time, strong, grey, hl) in enumerate(rows):
        top_border = '' if i == 0 else 'border-top:1px solid #b9dde3;'
        bg = 'background:#d9f1f4;' if hl else ''
        last = i == len(rows) - 1
        r1 = 'border-radius:0 0 0 11px;' if last else ''
        r2 = 'border-radius:0 0 11px 0;' if last else ''
        what = strong if strong.startswith('<') else f'<div style="font-weight:600">{e(strong)}</div>'
        if grey:
            what += f'<div style="font-size:14px;color:#527178">{e(grey)}</div>'
        out.append(f'<tr><td width="96" valign="top" style="{top_border}{bg}{r1}padding:10px 4px 10px 14px;{D};font-weight:800;font-size:13.5px;line-height:1.5;color:#1f4a52;white-space:nowrap">{e(time)}</td>'
                   f'<td valign="top" style="{top_border}{bg}{r2}padding:10px 14px 10px 8px">{what}</td></tr>')
    out.append('</table>')
    return ''.join(out)


def battle_cell(row):
    return (f'<div style="{D};font-weight:800;font-size:10.5px;line-height:1.4;letter-spacing:1.3px;text-transform:uppercase;color:#2a8a99">Battle · Fastest Way to Return to Play!</div>'
            f'<div style="font-weight:600;color:#1f4a52">{e(teams(row))}</div>'
            f'<div style="font-size:14px;color:#527178">Orthopaedics team vs Rehabilitation team</div>')


def session_rows(sess):
    return [(r.time, battle_cell(r), '', True) if r.battle else (r.time, r.title, r.who, False) for r in sess.rows]


def vs_card(ortho, physio):
    side = (f'<div style="{D};font-weight:800;font-size:11px;line-height:1.3;letter-spacing:1.5px;text-transform:uppercase;color:#2a8a99">%s</div>'
            f'<div style="{D};font-weight:800;font-size:23px;line-height:1.15;color:#1f4a52;padding-top:2px">%s</div>')
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#d9f1f4;border-radius:12px">'
            f'<tr><td align="center" style="padding:16px 16px 20px">'
            f'<div style="padding-bottom:10px">{eyebrow("Fastest Way to Return to Play!", "#1f4a52")}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:3px solid #1f4a52;border-radius:12px;box-shadow:4px 4px 0 #7fd6e0">'
            f'<tr><td align="center" style="padding:16px 14px 18px">'
            + side % ('Orthopaedics team', e(ortho))
            + f'<div style="padding:11px 0 10px;font-size:0;line-height:0"><span style="display:inline-block;background:#2a8a99;color:#ffffff;border-radius:999px;padding:6px 15px;{D};font-weight:900;font-size:13px;line-height:1.2;letter-spacing:.8px">VS</span></div>'
            + side % ('Rehabilitation team', e(physio))
            + '</td></tr></table></td></tr></table>')


def chips(items, current=None):
    out = '<div style="font-size:0;line-height:0;margin:0 0 6px">'
    for i, text in enumerate(items):
        bg, bd = ('#dbe98f', '#c9d87a') if i == current else ('#d9f1f4', '#d9f1f4')
        out += (f'<span style="display:inline-block;background:{bg};border:1px solid {bd};color:#1f4a52;border-radius:999px;padding:5px 12px;'
                f'margin:0 6px 8px 0;{D};font-weight:800;font-size:12px;line-height:1.2">{e(text)}</span>')
    return out + '</div>'


def bullets(items, margin='0 0 16px'):
    return (f'<ul style="margin:{margin};padding:0 0 0 20px">'
            + ''.join(f'<li style="margin:0 0 6px">{i}</li>' for i in items) + '</ul>')


def boxes2x2(items):
    def cell(title, text, pad):
        return (f'<td class="col" width="50%" valign="top" style="padding:{pad}">'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border:3px solid #1f4a52;border-radius:12px;background:#ffffff;box-shadow:4px 4px 0 #7fd6e0">'
                f'<tr><td class="boxcell" height="86" align="center" valign="middle" style="padding:12px 10px">'
                f'<div style="{D};font-weight:800;font-size:16px;line-height:1.2;color:#1f4a52">{e(title)}</div>'
                f'<div style="{B};font-size:13.5px;line-height:1.35;color:#527178;padding-top:4px">{text}</div></td></tr></table></td>')
    rows = ''
    for i in range(0, len(items), 2):
        rows += '<tr>' + cell(*items[i], '0 8px 14px 0') + cell(*items[i + 1], '0 4px 14px 4px') + '</tr>'
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{rows}</table>'


FEE_ROWS = [('Early bird', 'until 31 May 2027', '220 EUR'), ('Regular', 'until 30 September 2027', '260 EUR'), ('Late', 'until 31 October 2027', '300 EUR')]


def fee_table(highlight):
    out = [f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border:1px solid #b9dde3;border-radius:10px;{B};font-size:15px;line-height:1.35;color:#1b3338">',
           f'<tr><td colspan="3" style="padding:10px 14px;background:#2a8a99;color:#ffffff;border-radius:9px 9px 0 0;{D};font-weight:800;font-size:12px;letter-spacing:1px;text-transform:uppercase">Registration fees · VAT included</td></tr>']
    for i, (name, when, fee) in enumerate(FEE_ROWS):
        tb = '' if i == 0 else 'border-top:1px solid #b9dde3;'
        hl = 'background:#dbe98f;' if i == highlight else ''
        last = i == len(FEE_ROWS) - 1
        r1 = 'border-radius:0 0 0 9px;' if last else ''
        r2 = 'border-radius:0 0 9px 0;' if last else ''
        out.append(f'<tr><td style="{tb}{hl}{r1}padding:10px 6px 10px 14px;{D};font-weight:800;color:#1f4a52;white-space:nowrap">{name}</td>'
                   f'<td style="{tb}{hl}padding:10px 6px;color:#527178">{when}</td>'
                   f'<td align="right" style="{tb}{hl}{r2}padding:10px 14px 10px 6px;{D};font-weight:800;color:#1f4a52;white-space:nowrap">{fee}</td></tr>')
    out.append('</table>')
    return ''.join(out)


def why(team='Rehabilitation team'):
    """The four reasons to come. `team`: the announcement of 23 December 2026 went out with the former name of the
    Rehabilitation team ("Physiotherapy team") and is kept as it was sent."""
    return [('Single track', 'Case-based programme in one room – Day&nbsp;1 shoulder, Day&nbsp;2 knee'),
            (f'{COUNT["battles"]} live battles', f'Orthopaedics team vs {team}, with the audience voting'),
            ('Re-live surgery', 'Paired with the matching rehabilitation'),
            ('Poster battles', 'Best Poster Awards: a two-week fellowship with the SKAA faculty')]

INCLUDED = ['All scientific sessions on both days – lectures, Orthopaedics vs Rehabilitation battles, re-live surgery and the Poster Battles',
            'Exhibition and networking area',
            'Programme and electronic abstract book',
            'Coffee breaks and lunches on both days',
            'Conference dinner on Thursday, 4 November 2027, at 19.30',
            'Electronic certificate of attendance']

ABSTRACT_BRIEF = ['Posters only, presented in electronic form (e-posters)',
                  'Abstract and poster in English',
                  'Structured text of up to 500 words, title of up to 20 words, up to 8 authors',
                  'Up to three abstracts as presenting author',
                  'Submission only through the online form on the symposium website']

ABSTRACT_DATES = [('30 September 2027', '<strong>Abstract submission deadline</strong> (23:59 CET)'),
                  ('by 15 October 2027', 'Notification of acceptance and selection for the Poster Battle'),
                  ('22 October 2027', 'Registration deadline for presenting authors'),
                  ('4–5 November 2027', 'SKAA 2027, Grand Hotel Bernardin, Portorož')]

AWARD = ('The winner of each category receives a <strong style="color:#ffffff">two-week fellowship with the SKAA faculty</strong> '
         'to deepen their knowledge in their field.')

VOTE = ('Every battle counts. The running <strong>Orthopaedics vs Rehabilitation</strong> score is shown throughout both days, '
        'and the overall winner is announced at the closing.')

PRELIM = 'Preliminary programme – timings and speakers are subject to change.'


def registration_note(date):
    return note('Registration', f'{e(fee_line(date))} ' + link(f'{SITE}/registration.html', 'Register now', '#1f4a52'), 'aqua', top=28)


def abstract_nudge(topic_lower, category):
    return note('Call for poster abstracts',
                f'Working on {e(topic_lower)} yourself? Submit a poster abstract in the {e(category)} or Rehabilitation category by 30 September 2027. '
                + link(f'{SITE}/abstracts.html', 'Submission guidelines', '#1f4a52'), 'aqua', top=16)


# ------------------------------------------------------------------ the page around the content

STYLE = """<style>
  body{margin:0;padding:0;background:#f3fafb}
  img{border:0;outline:none;text-decoration:none}
  table{border-collapse:separate}
  @media (max-width:520px){
    .outer{padding:10px 6px!important}
    .pad{padding-left:18px!important;padding-right:18px!important}
    .col{display:block!important;width:100%!important;padding:0 4px 12px 0!important}
    .boxcell{height:auto!important}
    .motto{font-size:25px!important}
    .award{font-size:19px!important}
  }
</style>"""

HERO_ALT = 'SKAA 2027 – Shoulder Knee Arthroscopy to Arthroplasty Symposium · 4–5 November 2027 · Hotel Bernardin, Portorož, Slovenia'


def page(subject, preheader, strip, body, closing, prelim=False, audience='a past participant, faculty member or contact'):
    tail = (p(closing, '26px 0 12px') + p('Kind regards,<br><strong>SKAA 2027 Organising Committee</strong>', '0 0 14px' if prelim else '0 0 22px')
            + (f'<p style="margin:0 0 22px;font-size:13px;line-height:1.5;color:#527178">{PRELIM}</p>' if prelim else ''))
    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only">
<meta name="supported-color-schemes" content="light only">
<title>{e(subject)}</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@600;800;900&amp;family=Source+Sans+3:wght@400;600&amp;display=swap" rel="stylesheet">
{STYLE}
</head>
<body style="margin:0;padding:0;background:#f3fafb">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:#f3fafb;font-size:1px;line-height:1px">{e(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f3fafb">
<tr><td class="outer" align="center" style="padding:24px 12px">
<!--[if mso]><table role="presentation" width="600" align="center" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;margin:0 auto;background:#ffffff;border:1px solid #b9dde3;border-radius:12px">
<tr><td style="padding:0;line-height:0;font-size:0">
<a href="{SITE}" style="text-decoration:none"><img src="{SITE}/assets/og-image.png" width="600" alt="{HERO_ALT}" style="display:block;width:100%;max-width:600px;height:auto;border:0;border-radius:11px 11px 0 0;background:#d9f1f4;color:#1f4a52;font-family:Arial,Helvetica,sans-serif;font-size:18px;line-height:1.4;font-weight:bold"></a>
</td></tr>
<tr><td align="center" style="background:#dbe98f;border-top:1px solid #c9d87a;border-bottom:1px solid #c9d87a;padding:9px 14px;{D};font-weight:800;font-size:11px;line-height:1.4;letter-spacing:1.2px;text-transform:uppercase;color:#1f4a52">
{strip}
</td></tr>
<tr><td class="pad" style="padding:26px 28px 6px;{B};font-size:16px;line-height:1.55;color:#1b3338">
<p style="margin:0 0 12px">Dear colleague,</p>
{body}
{tail}
</td></tr>
<tr><td class="pad" style="background:#1f4a52;border-radius:0 0 11px 11px;padding:20px 28px 22px;{B};font-size:14px;line-height:1.55;color:#e6f3f5">
<div style="{D};font-weight:800;font-size:11px;line-height:1.4;letter-spacing:1.5px;text-transform:uppercase;color:#ffffff;padding-bottom:4px">Symposium secretariat</div>
Teja Kučina &nbsp;·&nbsp; <a href="mailto:info@skaa.si" style="color:#aee7ee">info@skaa.si</a> &nbsp;·&nbsp; <a href="tel:+38631290660" style="color:#aee7ee;text-decoration:none;white-space:nowrap">+386&nbsp;31&nbsp;290&nbsp;660</a><br>
<span style="color:#b9dde3">Organised by Orthopaedic Hospital Valdoltra, Arbor Mea Medical and SSASST</span>
</td></tr>
</table>
<!--[if mso]></td></tr></table><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;margin:0 auto">
<tr><td align="center" style="padding:14px 18px 0;{B};font-size:12px;line-height:1.5;color:#527178">
You are receiving this message as {audience} of the SKAA symposium. Please do not reply to it – it was sent from an address that is not monitored. For any questions, contact the symposium secretariat at <a href="mailto:info@skaa.si" style="color:#527178">info@skaa.si</a>. If you no longer wish to receive our updates, <a href="{{{{UNSUBSCRIBE_URL}}}}" style="color:#527178">unsubscribe here</a>.
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


def to_text(doc):
    """Plain-text alternative of an e-mail."""
    b = re.search(r'<body[^>]*>(.*)</body>', doc, re.S).group(1)
    b = re.sub(r'<!--.*?-->', '', b, flags=re.S)
    b = re.sub(r'<div style="display:none.*?</div>', '', b, count=1, flags=re.S)                 # the preheader
    b = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>\s*<img[^>]*>\s*</a>', 'SKAA 2027 – Shoulder & Knee Arthroscopy to Arthroplasty Symposium\n', b, flags=re.S)

    def a(m):
        href, label = m.group(1), clean(m.group(2))
        if href.startswith('mailto:') or href.startswith('tel:') or label.replace('www.', 'https://www.') == href:
            return label
        return f'{label}: {href}'
    b = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', a, b, flags=re.S)
    b = re.sub(r'<li[^>]*>', '\n- ', b)
    b = re.sub(r'</(p|div|tr|table|ul|li|h\d)>|<br\s*/?>', '\n', b)
    b = re.sub(r'</td>\s*<td[^>]*>', ' | ', b)
    b = html.unescape(re.sub(r'<[^>]+>', '', b)).replace('\xa0', ' ')
    lines = [re.sub(r'[ \t]+', ' ', l).strip(' |') for l in b.split('\n')]
    out = []
    for l in lines:
        if l or (out and out[-1]):
            out.append(l)
    return '\n'.join(out).strip() + '\n'


# ------------------------------------------------------------------ the e-mails

def mail_announcement(people, date):
    """The general invitation – the first e-mail of the series."""
    if len(people) <= 30:
        raise SystemExit('faculty-data.js: the announcement says "30+ speakers"')
    what = why('Physiotherapy team')[:3] + [('30+ speakers', 'International faculty of surgeons, sports medicine physicians and physiotherapists')]
    body = (p('We are pleased to invite you to <strong>SKAA 2027</strong>. Preparations for the symposium are well under way and registration is now open.', '0 0 22px')
            + title_block('Shoulder & Knee Arthroscopy to Arthroplasty Symposium', 'From Injury to Play!', '4–5 November 2027', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + p('We will follow the patient through the whole journey – from injury and diagnosis, through surgery and rehabilitation, to the return to sport.', '0 0 26px')
            + h2('What to expect', top=0) + boxes2x2(what)
            + h2('Registration', top=14) + fee_table(0)
            + p('The fee covers the scientific sessions on both days, lunches and coffee breaks, and the conference dinner on 4 November. '
                '<strong>Registration at the venue will not be possible.</strong>', '14px 0 16px')
            + buttons((f'{SITE}/registration.html', 'Register now'), top=0)
            + h2('Call for poster abstracts')
            + p('Submission deadline: <strong>30 September 2027</strong>. Three categories:', '0 0 10px')
            + chips(['Shoulder orthopaedics', 'Knee orthopaedics', 'Rehabilitation'])
            + note('Best Poster Awards', 'The author of the best poster in each category receives a <strong>two-week fellowship with the SKAA faculty</strong>.', top=0)
            + '<div style="margin:16px 0 0;font-size:0;line-height:0">' + button(f'{SITE}/abstracts.html', 'Guidelines and submission', False) + '</div>'
            + p('The official language of the symposium is English (no translation). The programme and all updates are available at '
                + link(SITE, 'www.skaa.si') + '.', '28px 0 0'))
    return dict(subject='SKAA 2027 – From Injury to Play! · 4–5 November 2027, Portorož',
                preheader='Registration is open – early bird fee until 31 May 2027. Poster abstracts until 30 September 2027.',
                strip='Registration is now open &nbsp;·&nbsp; Early bird until 31 May 2027',
                body=body, closing='We look forward to seeing you in Portorož.',
                audience='a contact',       # the organisers asked that this e-mail does not refer to attendance at an earlier symposium
                sources=[src('registration.html'), src('abstracts.html'), src('faculty-data.js', 'names')])


def mail_battle(b, all_battles, date):
    t = b.topic
    both = 'the Orthopaedics team and the Rehabilitation team each argue for their fastest way back to play – and everyone in the room votes.'
    ordinal = ORDINALS[b.n]
    intros = {
        'Shoulder Instability': f'Day 1 of SKAA 2027 opens with shoulder instability. In the {ordinal} of {nb()} live battles, {both}',
        'Shoulder Arthroplasty': f'The afternoon of Day 1 belongs to shoulder arthroplasty. In the {ordinal} live battle of SKAA 2027, {both}',
        'ACL Injury': f'Day 2 of SKAA 2027 opens with the ACL. In the {ordinal} live battle, {both}',
    }
    if b is all_battles[-1]:
        intro = (f'The {ordinal} and final live battle of SKAA 2027 is {lower(t.title)} – the last points on the Orthopaedics vs Rehabilitation scoreboard before the overall winner '
                 'is announced at the closing. Both teams argue for their fastest way back to play, and everyone in the room votes.')
    else:
        intro = intros.get(t.title, f'The {ordinal} live battle of SKAA 2027 takes on {lower(t.title)}. {both[0].upper()}{both[1:]}')
    jury = lambda s: f'<strong style="color:#1b3338;font-weight:600">Expert jury:</strong> {e(s.jury)}' if s.jury else ''
    body = (p(intro, '0 0 22px')
            + title_block(f'SKAA 2027 · Live battle {b.n} of {COUNT["battles"]}', t.title, f'{b.day.date} · {b.row.time}', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + vs_card(b.row.ortho, b.row.physio)
            + h2('How the session unfolds')
            + card(t.title, jury(t), session_rows(t))
            + (card(b.relive.title, jury(b.relive), session_rows(b.relive), '#1f4a52', top=14) if b.relive else '')
            + note('You vote', VOTE)
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme'))
            + small(e(fee_line(date)))
            + h2(f'All {nb()} battles'))
    for day in sorted({x.day for x in all_battles}, key=lambda d: d.n):
        mine = [x for x in all_battles if x.day is day]
        body += f'<div style="padding:0 0 6px">{eyebrow(f"{day.label} · {day.short}")}</div>'
        body += chips([f'{x.n} · {x.topic.title}' for x in mine], next((i for i, x in enumerate(mine) if x is b), None))
    if date <= datetime.date(2027, 9, 30):
        body += abstract_nudge(lower(t.title), 'Shoulder orthopaedics' if b.day.n == 1 else 'Knee orthopaedics')
    sources = [src('programme.html', f'session:{t.title}'), src('registration.html'), src('abstracts.html')]
    if b.relive:
        sources.insert(1, src('programme.html', f'session:{b.relive.title}'))
    return dict(subject=f'SKAA 2027 · Battle {b.n} of {COUNT["battles"]}: {sentence(t.title)} – Orthopaedics vs Rehabilitation',
                preheader=f'{b.row.ortho} (Orthopaedics) vs {b.row.physio} (Rehabilitation) · {b.day.date}, {b.row.time} · Everyone in the room votes.',
                strip=f'Battle {b.n} of {COUNT["battles"]} &nbsp;·&nbsp; {e(b.day.label)} &nbsp;·&nbsp; {e(b.day.short)}',
                body=body, closing='We look forward to seeing you in Portorož.', prelim=True, sources=sources)


def abstracts_core(date, with_categories=True):
    out = dark('Best Poster Awards · SKAA Fellowship', 'Three categories, three winners, three fellowships', AWARD)
    if with_categories:
        out += (h2('Three categories')
                + flyer('Shoulder orthopaedics', 'Instability, rotator cuff, frozen shoulder, arthroplasty, sports injuries of the shoulder')
                + flyer('Knee orthopaedics', 'ACL and other ligaments, meniscus, cartilage, patellofemoral instability, arthroplasty')
                + flyer('Rehabilitation', 'Physiotherapy, kinesiology and sports medicine after shoulder and knee injury or surgery, testing, return to play')
                + h2('The Poster Battle', top=16)
                + p('All abstracts are reviewed blind by the Scientific Committee. The <strong>four highest-scoring abstracts in each category</strong> are selected for the Poster Battle: '
                    'a 5-minute presentation, followed by a discussion and voting by the audience and an expert jury. The winners are announced at the closing of the symposium on 5 November 2027.', '0 0 18px'))
        out += table('Key dates', ABSTRACT_DATES, highlight=0)
    else:
        out += table('Key dates', ABSTRACT_DATES, highlight=0, top=28)
    out += (h2('In brief') + bullets(ABSTRACT_BRIEF)
            + note('Publication', 'Accepted abstracts are published in the electronic <strong>SKAA 2027 Abstract Book</strong>, which is catalogued in COBISS, the Slovenian national bibliographic system.', top=0)
            + buttons((f'{SITE}/submission.html', 'Submit an abstract'), (f'{SITE}/abstracts.html', 'Submission guidelines'), top=20)
            + small('Full details are in the ' + link(f'{SITE}/assets/SKAA2027_Instructions_for_authors.pdf', 'Instructions for authors (PDF)') + '.')
            + note('Registration', f'{e(fee_line(date))} Presenting authors of accepted abstracts register by 22 October 2027. '
                   + link(f'{SITE}/registration.html', 'Register now', '#1f4a52'), 'aqua', top=28))
    return out


def programme_news(all_battles):
    """News of 23 December 2026 for the next e-mail of the series that is not sent yet (01-abstracts-call): two battles were added.
    Returns the block and its sources; move it to a later e-mail or delete it once it has gone out."""
    new = [b for b in all_battles if b.topic.title in ('Rotator Cuff Lesion', 'Meniscus Tear')]
    if len(new) != 2:
        raise SystemExit('programme.html: Rotator Cuff Lesion and Meniscus Tear, named in the news block of 01-abstracts-call, are no longer both on the programme')
    block = note('New on the programme', 'Two more live battles have joined the programme: <strong>rotator cuff lesion</strong> on the shoulder day and <strong>meniscus tear</strong> '
                 f'on the knee day. SKAA 2027 now has {nb()} Orthopaedics vs Rehabilitation battles. ' + link(f'{SITE}/programme.html', 'See the programme'), top=14)
    return block, [src('programme.html', f'session:{b.topic.title}') for b in new]


def mail_abstracts_call(date, all_battles):
    news, news_sources = programme_news(all_battles)
    body = (p('Abstract submission for SKAA 2027 is open, and we would be glad to see your work in Portorož.', '0 0 22px')
            + title_block('SKAA 2027 · From Injury to Play!', 'Call for poster abstracts', 'Deadline: 30 September 2027', '23:59 CET · no extensions')
            + p('We invite poster abstracts on shoulder and knee orthopaedics, sports traumatology and rehabilitation – original research, systematic reviews, '
                'case reports and technical notes on the whole path from injury to play.', '0 0 18px')
            + buttons((f'{SITE}/submission.html', 'Submit an abstract'), top=0)
            + abstracts_core(date)
            + news)
    return dict(subject='SKAA 2027 · Call for poster abstracts – deadline 30 September 2027',
                preheader='Submit your poster abstract by 30 September 2027. The best poster in each category wins a two-week fellowship with the SKAA faculty.',
                strip='Abstract submission is open &nbsp;·&nbsp; Deadline 30 September 2027',
                body=body, closing='Questions about abstracts? Write to <a href="mailto:abstracts@skaa.si" style="color:#2a8a99;font-weight:600">abstracts@skaa.si</a>. We look forward to your work – and to seeing you in Portorož.',
                sources=[src('abstracts.html'), src('registration.html')] + news_sources)


def mail_abstracts_reminder(date):
    body = (p('The deadline for poster abstracts for SKAA 2027 is 30 September 2027 at 23:59 CET. There will be no extension.', '0 0 22px')
            + title_block('SKAA 2027 · Call for poster abstracts', 'Abstract deadline: 30 September', '23:59 CET · no extensions', 'Shoulder orthopaedics · Knee orthopaedics · Rehabilitation')
            + buttons((f'{SITE}/submission.html', 'Submit an abstract'), top=0)
            + abstracts_core(date, with_categories=False))
    return dict(subject='SKAA 2027 · Poster abstracts: deadline 30 September',
                preheader='Poster abstracts for SKAA 2027 are due on 30 September 2027, 23:59 CET. No extensions.',
                strip='Abstract deadline &nbsp;·&nbsp; 30 September 2027',
                body=body, closing='Questions about abstracts? Write to <a href="mailto:abstracts@skaa.si" style="color:#2a8a99;font-weight:600">abstracts@skaa.si</a>. We look forward to your work.',
                sources=[src('abstracts.html'), src('registration.html')])


def mail_two_deadlines(date):
    body = (p('Two deadlines for SKAA 2027 fall on 30 September 2027: the submission of poster abstracts and the regular registration fee.', '0 0 22px')
            + title_block('SKAA 2027 · From Injury to Play!', 'Two deadlines on 30 September', '30 September 2027', 'Poster abstracts · Regular registration fee')
            + flyer('Poster abstracts', 'Submission closes on 30 September 2027 at 23:59 CET – no extensions. The winner of each category receives a two-week fellowship with the SKAA faculty.')
            + buttons((f'{SITE}/submission.html', 'Submit an abstract'), (f'{SITE}/abstracts.html', 'Submission guidelines'), top=2)
            + '<div style="height:18px;line-height:18px;font-size:0">&nbsp;</div>'
            + flyer('Regular fee: 260 EUR', 'VAT included, until 30 September 2027. From 1 October the late fee of 300 EUR applies. The fee is determined by the date of registration, provided that it is paid within 3 working days.')
            + buttons((f'{SITE}/registration.html', 'Register now'), top=2)
            + table('Key dates', ABSTRACT_DATES, highlight=0, top=26)
            + small('Registration at the venue will not be possible.', '12px 0 0'))
    return dict(subject='SKAA 2027 · Two deadlines on 30 September',
                preheader='30 September 2027: poster abstracts close and the regular registration fee ends.',
                strip='30 September 2027 &nbsp;·&nbsp; Abstracts and regular fee',
                body=body, closing='We look forward to seeing you in Portorož.',
                sources=[src('abstracts.html'), src('registration.html')])


def mail_programme(days, date):
    def day_card(day, accent):
        rows = []
        for s in day.sessions:
            if s.kind == 'topic':
                rows.append((s.span, s.title, 'Battle: ' + (teams(s.battle) if TBA not in (s.battle.ortho, s.battle.physio) else teams(s.battle).replace('Teams', 'teams')), True))
            elif s.kind == 'relive':
                rows.append((s.span, s.title, ' · '.join(re.sub(r'^Re-live(?: surgery)? · ', '', r.title) for r in s.rows if r.title != 'Discussion'), False))
            elif s.kind == 'poster':
                rows.append((s.span, s.title, 'Six posters, discussion and voting', False))
            else:
                for r in s.rows:
                    if r.title.startswith('Conference dinner'):
                        rows.append((r.time, 'Conference dinner', 'Included in the registration fee', False))
                    elif r.title.startswith('Closing'):
                        rows.append((r.time, r.title, 'Final Orthopaedics vs Rehabilitation score', False))
        return card(day.label, e(day.date), rows, accent)
    body = (p('SKAA 2027 is a single-track, case-based symposium: everyone is in the same room for two days. The main topics follow the same path – a short state-of-the-art lecture, '
              'a live battle between the Orthopaedics team and the Rehabilitation team, and re-live surgery paired with the matching rehabilitation.', '0 0 22px')
            + title_block('SKAA 2027 · From Injury to Play!', 'The programme at a glance', '4–5 November 2027', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + day_card(days[0], '#2a8a99') + day_card(days[1], '#1f4a52').replace('margin-top:0px', 'margin-top:14px', 1)
            + note('You vote', VOTE)
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme'))
            + small(link(f'{SITE}/assets/SKAA2027_Programme_and_information.pdf', 'Download the programme (PDF)') + ' · ' + e(fee_line(date))))
    return dict(subject='SKAA 2027 · Two days, one room: the programme at a glance',
                preheader=f'Day 1 shoulder, Day 2 knee: {nb()} live battles, re-live surgery and two poster battles in a single track.',
                strip='Programme &nbsp;·&nbsp; 4–5 November 2027 &nbsp;·&nbsp; Portorož',
                body=body, closing='We look forward to seeing you in Portorož.', prelim=True,
                sources=[src('programme.html'), src('registration.html')])


def mail_venue(date):
    photo = (f'<img src="{SITE}/assets/venue_hall.jpg" width="544" alt="The conference hall at the Grand Hotel Bernardin" '
             f'style="display:block;width:100%;max-width:544px;height:auto;border:0;border-radius:12px;margin:0 0 18px;background:#d9f1f4;color:#1f4a52;font-family:Arial,Helvetica,sans-serif;font-size:14px">')
    body = (p('SKAA 2027 takes place at the Grand Hotel Bernardin, on the seafront between Portorož and Piran. The whole symposium – lectures, battles, re-live surgery '
              'and the poster battles – runs in a single conference hall, with the exhibition, coffee breaks and lunch right next to it.', '0 0 22px')
            + title_block('SKAA 2027 · Venue', 'Grand Hotel Bernardin', '4–5 November 2027', 'Obala 2, 6320 Portorož, Slovenia')
            + photo
            + table('Getting there', [
                ('By car', 'A1 motorway from Ljubljana (about 120 km) or H5 expressway from Trieste (about 36 km). An e-vignette is required on Slovenian motorways.'),
                ('By air', 'Trieste (about 75 km), Pula (about 90 km), Ljubljana (about 140 km), Venice Treviso (about 180 km), Venice Marco Polo (about 190 km), Zagreb (about 260 km).'),
                ('By bus', 'Regular coaches from Ljubljana, Koper, Trieste and Venice. The bus station is about 1.5 km from the hotel.'),
                ('By train', 'The nearest railway stations are Koper and Trieste.'),
                ('Parking', 'Outdoor parking and a garage at the resort; the garage is subject to a surcharge.')], first_width='26%')
            + note('Accommodation', 'Participants can stay at the Grand Hotel Bernardin itself or at the neighbouring Hotel Histrion and Hotel Vile Park within the same resort. '
                   'Further hotels and apartments are available in Portorož and Piran.')
            + note('Conference dinner', 'Thursday, 4 November 2027, at 19.30 – included in the registration fee.', 'aqua', top=14)
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/venue.html', 'Venue details'))
            + small(e(fee_line(date))))
    return dict(subject='SKAA 2027 · Portorož in November: the venue and how to get there',
                preheader='Grand Hotel Bernardin on the seafront between Portorož and Piran: one hall, the exhibition next door, the sea a few steps away.',
                strip='Venue &nbsp;·&nbsp; Grand Hotel Bernardin, Portorož',
                body=body, closing='We look forward to seeing you in Portorož.',
                sources=[src('venue.html'), src('registration.html')])


def mail_faculty(people, date):
    def team(key, label):
        names = [x for x in people if x['team'] == key]
        names.sort(key=lambda x: not x['captain'])
        captain = next((x['name'] for x in names if x['captain']), '')
        text = ' · '.join(e(x['name']) for x in names)
        return flyer(label + (f' – captain {captain}' if captain else ''), text)
    body = (p('The SKAA 2027 faculty comes in two teams – the Orthopaedics team and the Rehabilitation team. They share one stage for two days: as speakers, '
              f'as opponents in the {nb()} live battles and as the expert jury.', '0 0 22px')
            + title_block('SKAA 2027 · Faculty', 'Two teams, one stage', '4–5 November 2027', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + team('ortho', 'Orthopaedics team') + team('physio', 'Rehabilitation team')
            + note('You vote', VOTE, top=4)
            + buttons((f'{SITE}/faculty.html', 'Meet the faculty'), (f'{SITE}/registration.html', 'Register now'))
            + small(e(fee_line(date))))
    return dict(subject='SKAA 2027 · Meet the faculty: Orthopaedics team vs Rehabilitation team',
                preheader=f'Two teams on one stage: speakers, opponents in {nb()} live battles and the expert jury.',
                strip='Faculty &nbsp;·&nbsp; Two teams &nbsp;·&nbsp; One scoreboard',
                body=body, closing='We look forward to seeing you in Portorož.', prelim=True,
                sources=[src('faculty-data.js', 'names'), src('registration.html')])


def mail_early_bird(date):
    body = (p('The early bird fee for SKAA 2027 is available until 31 May 2027. Registration is processed on a first come, first served basis.', '0 0 22px')
            + title_block('SKAA 2027 · Registration', 'Early bird until 31 May', '220 EUR · VAT included', '4–5 November 2027 · Grand Hotel Bernardin, Portorož')
            + fee_table(0)
            + h2('The fee includes') + bullets(INCLUDED)
            + small('Payment by bank transfer is due within 3 working days of registration. Registration at the venue will not be possible.', '0 0 0')
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme')))
    return dict(subject='SKAA 2027 · Early bird fee until 31 May',
                preheader='220 EUR including VAT until 31 May 2027: two days of lectures, battles and re-live surgery, lunches and the conference dinner.',
                strip='Early bird &nbsp;·&nbsp; 220 EUR until 31 May 2027',
                body=body, closing='We look forward to seeing you in Portorož.',
                sources=[src('registration.html')])


def mail_early_bird_last(date):
    body = (p('The early bird fee of 220 EUR for SKAA 2027 ends on 31 May 2027 at 23:59 CET. From 1 June the regular fee of 260 EUR applies.', '0 0 22px')
            + title_block('SKAA 2027 · Registration', 'Last days of the early bird', 'Until 31 May 2027, 23:59 CET', '4–5 November 2027 · Grand Hotel Bernardin, Portorož')
            + fee_table(0)
            + small('The fee is determined by the date of registration, provided that it is paid within 3 working days. Registration at the venue will not be possible.', '12px 0 0')
            + buttons((f'{SITE}/registration.html', 'Register now'))
            + h2('What to expect') + boxes2x2(why())
            + small(link(f'{SITE}/programme.html', 'See the full programme'), '0 0 0'))
    return dict(subject='SKAA 2027 · Last days of the early bird fee',
                preheader='The early bird fee of 220 EUR ends on 31 May 2027. From 1 June the regular fee of 260 EUR applies.',
                strip='Early bird ends on 31 May 2027',
                body=body, closing='We look forward to seeing you in Portorož.',
                sources=[src('registration.html')])


def mail_poster_battle(days, date):
    posters = [(d, s) for d in days for s in d.sessions if s.kind == 'poster']
    body = (p('At SKAA 2027 the best posters are presented on stage. The highest-scoring abstracts go to the Poster Battle, and the winners take home a fellowship.', '0 0 22px')
            + title_block('SKAA 2027 · Poster Battle', 'Your poster on stage', 'Abstract deadline: 30 September 2027', 'Shoulder orthopaedics · Knee orthopaedics · Rehabilitation')
            + table('From abstract to award', [
                ('1 · Submit', 'Send your abstract through the online form by 30 September 2027, 23:59 CET.'),
                ('2 · Review', 'All abstracts are reviewed blind by the Scientific Committee. You are notified by 15 October 2027.'),
                ('3 · Battle', 'The four highest-scoring abstracts in each category get a 5-minute presentation, followed by a discussion and voting by the audience and an expert jury.'),
                ('4 · Award', 'The winners are announced at the closing of the symposium on 5 November 2027.')], first_width='30%')
            + dark('Best Poster Awards · SKAA Fellowship', 'Three categories, three winners, three fellowships', AWARD, top=18)
            + h2('On the programme')
            + ''.join(flyer(s.title, f'{e(d.date)} · {e(s.span)}') for d, s in posters)
            + note('Publication', 'Accepted abstracts are published in the electronic <strong>SKAA 2027 Abstract Book</strong>, which is catalogued in COBISS, the Slovenian national bibliographic system.', top=4)
            + buttons((f'{SITE}/submission.html', 'Submit an abstract'), (f'{SITE}/abstracts.html', 'Submission guidelines'))
            + registration_note(date))
    return dict(subject='SKAA 2027 · Your poster in the Poster Battle',
                preheader='The four best abstracts in each category are presented on stage; the winners receive a two-week fellowship with the SKAA faculty.',
                strip='Poster Battle &nbsp;·&nbsp; Best Poster Awards &nbsp;·&nbsp; SKAA Fellowship',
                body=body, closing='We look forward to your work – and to seeing you in Portorož.', prelim=True,
                sources=[src('abstracts.html'), src('programme.html'), src('registration.html')])


def mail_relive(days, date):
    cards = ''
    first = True
    for d in days:
        for s in d.sessions:
            rows = None
            if s.kind == 'relive':
                title, rows = s.title, [(r.time, r.title, r.who, False) for r in s.rows]
            elif s.kind == 'topic' and any(r.title.startswith('Re-live') for r in s.rows):
                title, rows = f'Re-live · {s.title}', [(r.time, r.title, r.who, False) for r in s.rows if r.title.startswith('Re-live')]
            if rows:
                cards += card(title, e(d.date), rows, '#1f4a52', top=0 if first else 14)
                first = False
    body = (p('After the battles come the operations. In the re-live surgery sessions the faculty take you through recorded procedures, each block paired with the matching rehabilitation.', '0 0 22px')
            + title_block('SKAA 2027 · Re-live surgery', 'The operations behind the battles', '4–5 November 2027', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + cards
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme'))
            + small(e(fee_line(date))))
    return dict(subject='SKAA 2027 · Re-live surgery: the operations behind the battles',
                preheader='Latarjet, Bankart, shoulder arthroplasty, ACL reconstruction, partial knee arthroplasty, patellar stabilisation – each paired with rehabilitation.',
                strip='Re-live surgery &nbsp;·&nbsp; Shoulder and knee',
                body=body, closing='We look forward to seeing you in Portorož.', prelim=True,
                sources=[src('programme.html'), src('registration.html')])


def mail_rehabilitation(days, all_battles, date):
    rehab = []
    for d in days:
        for s in d.sessions:
            for r in s.rows:
                if not r.battle and re.search(r'rehabilitation|testing|tissue healing|prolotherapy', r.title, re.I):
                    rehab.append((d, r))
    if len(rehab) < 4:
        raise SystemExit('programme.html: the rehabilitation lectures could not be found')
    body = (p(f'SKAA 2027 gives rehabilitation the same stage as surgery. The Rehabilitation team argues its case in all {nb()} live battles, and the re-live surgery blocks are paired with the matching rehabilitation.', '0 0 22px')
            + title_block('SKAA 2027 · Rehabilitation', 'From surgery back to play', '4–5 November 2027', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + card('The Rehabilitation team in the battles', 'Fastest Way to Return to Play!',
                   [(b.row.time, b.topic.title, f'{b.row.physio} · {b.day.label.split(" · ")[0]}', False) for b in all_battles])
            + card('Rehabilitation on the programme', '', [(r.time, r.title, f'{r.who} · {d.label.split(" · ")[0]}', False) for d, r in rehab], '#1f4a52', top=14)
            + note('Who should attend', 'Physiotherapists, kinesiologists, sports medicine physicians, fitness coaches and orthopaedic surgeons; residents and sport science students are welcome.')
            + (note('Call for poster abstracts', 'Rehabilitation is one of the three poster categories. Submit your abstract by 30 September 2027. '
                    + link(f'{SITE}/abstracts.html', 'Submission guidelines', '#1f4a52'), 'aqua', top=14) if date <= datetime.date(2027, 9, 30) else '')
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme'))
            + small(e(fee_line(date))))
    return dict(subject='SKAA 2027 · Rehabilitation on the main stage: from surgery back to play',
                preheader=f'The Rehabilitation team in {nb()} live battles, and rehabilitation lectures paired with every re-live surgery block.',
                strip=f'Rehabilitation team &nbsp;·&nbsp; {COUNT["battles"]} live battles',
                body=body, closing='We look forward to seeing you in Portorož.', prelim=True,
                sources=[src('programme.html'), src('abstracts.html'), src('registration.html')])


def mail_scoreboard(days, all_battles, date):
    cards = ''
    for i, d in enumerate(days):
        mine = [b for b in all_battles if b.day is d]
        cards += card(d.label, e(d.date), [(b.row.time, b.topic.title, teams(b.row), False) for b in mine], '#2a8a99' if i == 0 else '#1f4a52', top=0 if i == 0 else 14)
    body = (p(f'{nb().capitalize()} times in two days the Orthopaedics team and the Rehabilitation team argue for their fastest way back to play. Every battle counts: '
              'the running score is shown throughout both days, and the overall winner is announced at the closing.', '0 0 22px')
            + title_block('SKAA 2027 · Orthopaedics vs Rehabilitation', f'{nb().capitalize()} battles, one scoreboard', '4–5 November 2027', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + cards
            + note('You vote', 'Everyone in the room takes part: come ready to vote for your winners.')
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme'))
            + small(e(fee_line(date))))
    return dict(subject=f'SKAA 2027 · {nb().capitalize()} battles, one scoreboard',
                preheader=f'Orthopaedics team vs Rehabilitation team, {nb()} live battles in two days – and the audience votes.',
                strip=f'Orthopaedics vs Rehabilitation &nbsp;·&nbsp; {COUNT["battles"]} live battles',
                body=body, closing='We look forward to seeing you in Portorož.', prelim=True,
                sources=[src('programme.html'), src('registration.html')])


PRACTICAL = [('Dates', 'Thursday, 4 and Friday, 5 November 2027'),
             ('Venue', 'Grand Hotel Bernardin, Obala 2, 6320 Portorož, Slovenia'),
             ('Language', 'English – no translation'),
             ('Dinner', 'Conference dinner on Thursday, 4 November 2027, at 19.30 – included in the fee')]


def mail_four_weeks(date):
    body = (p('SKAA 2027 starts in four weeks. Registration is open until 31 October 2027 or until all places are taken, and registration at the venue will not be possible.', '0 0 22px')
            + title_block('SKAA 2027 · From Injury to Play!', 'Four weeks to go', '4–5 November 2027', 'Grand Hotel Bernardin, Portorož, Slovenia')
            + boxes2x2(why())
            + fee_table(2)
            + small('Payment by bank transfer is due within 3 working days of registration.', '12px 0 0')
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme'))
            + h2('Practical')
            + table('SKAA 2027', PRACTICAL, first_width='26%')
            + small(link(f'{SITE}/venue.html', 'Venue and how to get there'), '12px 0 0'))
    return dict(subject='SKAA 2027 · Four weeks to go: registration closes on 31 October',
                preheader='Registration is open until 31 October 2027 or until all places are taken. Registration at the venue will not be possible.',
                strip='Registration open until 31 October 2027',
                body=body, closing='We look forward to seeing you in Portorož.', prelim=True,
                sources=[src('registration.html'), src('programme.html'), src('venue.html')])


def mail_last_call(date):
    body = (p('Online registration for SKAA 2027 closes on 31 October 2027, or earlier if all places are taken. Registration at the venue will not be possible.', '0 0 22px')
            + title_block('SKAA 2027 · From Injury to Play!', 'Last call', 'Registration closes on 31 October 2027', '4–5 November 2027 · Grand Hotel Bernardin, Portorož')
            + fee_table(2)
            + small('Payment by bank transfer is due within 3 working days of registration. Presenting authors of accepted poster abstracts register by 22 October 2027.', '12px 0 0')
            + buttons((f'{SITE}/registration.html', 'Register now'), (f'{SITE}/programme.html', 'Full programme'))
            + h2('Practical')
            + table('SKAA 2027', PRACTICAL, first_width='26%')
            + small(link(f'{SITE}/venue.html', 'Venue and how to get there'), '12px 0 0'))
    return dict(subject='SKAA 2027 · Last call: registration closes on 31 October',
                preheader='Online registration closes on 31 October 2027 or when all places are taken. There is no registration at the venue.',
                strip='Last call &nbsp;·&nbsp; Registration closes on 31 October 2027',
                body=body, closing='See you in Portorož.', prelim=True,
                sources=[src('registration.html'), src('venue.html')])


# ------------------------------------------------------------------ the schedule: the general announcement (23 December 2026), then the first and
#                                                                    third Thursday of the month, 7 January – 21 October 2027

NO_MAIL_YET = {'Rotator Cuff Lesion', 'Meniscus Tear'}


def plan(days, all_battles, people):
    # one e-mail for every battle whose team leaders are announced, in the order of the programme; a battle that still
    # says "To be announced" appears in the lists of the other e-mails only. When that changes the build stops here:
    # give the battle its own e-mail (a new line with a free Thursday) or drop a line.
    # NO_MAIL_YET: battles whose team leaders are announced but that have no date for an e-mail of their own yet – the
    # organisers choose the Thursday (state of 23 December 2026: both leaders of these two were named that evening).
    announced = [b for b in all_battles if b.announced and b.topic.title not in NO_MAIL_YET]
    if len(announced) != 6:
        waiting = ', '.join(b.topic.title for b in all_battles if not b.announced) or 'none'
        raise SystemExit(f'programme.html: the plan has six battle e-mails, the programme has {len(announced)} battles with announced team leaders '
                         f'that should get one (of {len(all_battles)}; to be announced: {waiting}; without a date: {", ".join(sorted(NO_MAIL_YET))}) '
                         '– add or remove battle e-mails in plan() or change NO_MAIL_YET')
    B = dict(enumerate(announced, 1))
    d = datetime.date
    return [
        ('00-announcement',          d(2026, 12, 23), lambda dt: mail_announcement(people, dt)),   # one-off, sent as soon as the organisers choose "Pošlji zdaj" in its preview
        ('01-abstracts-call',        d(2027, 1, 7),   lambda dt: mail_abstracts_call(dt, all_battles)),
        ('02-battle-1',              d(2027, 1, 21),  lambda dt: mail_battle(B[1], all_battles, dt)),
        ('03-programme',             d(2027, 2, 4),   lambda dt: mail_programme(days, dt)),
        ('04-battle-2',              d(2027, 2, 18),  lambda dt: mail_battle(B[2], all_battles, dt)),
        ('05-venue',                 d(2027, 3, 4),   lambda dt: mail_venue(dt)),
        ('06-battle-3',              d(2027, 3, 18),  lambda dt: mail_battle(B[3], all_battles, dt)),
        ('07-faculty',               d(2027, 4, 1),   lambda dt: mail_faculty(people, dt)),
        ('08-battle-4',              d(2027, 4, 15),  lambda dt: mail_battle(B[4], all_battles, dt)),
        ('09-early-bird',            d(2027, 5, 6),   lambda dt: mail_early_bird(dt)),
        ('10-early-bird-last-days',  d(2027, 5, 20),  lambda dt: mail_early_bird_last(dt)),
        ('11-battle-5',              d(2027, 6, 3),   lambda dt: mail_battle(B[5], all_battles, dt)),
        ('12-poster-battle',         d(2027, 6, 17),  lambda dt: mail_poster_battle(days, dt)),
        ('13-battle-6',              d(2027, 7, 1),   lambda dt: mail_battle(B[6], all_battles, dt)),
        ('14-relive-surgery',        d(2027, 7, 15),  lambda dt: mail_relive(days, dt)),
        ('15-rehabilitation',        d(2027, 8, 5),   lambda dt: mail_rehabilitation(days, all_battles, dt)),
        ('16-scoreboard',            d(2027, 8, 19),  lambda dt: mail_scoreboard(days, all_battles, dt)),
        ('17-abstracts-reminder',    d(2027, 9, 2),   lambda dt: mail_abstracts_reminder(dt)),
        ('18-two-deadlines',         d(2027, 9, 16),  lambda dt: mail_two_deadlines(dt)),
        ('19-four-weeks',            d(2027, 10, 7),  lambda dt: mail_four_weeks(dt)),
        ('20-last-call',             d(2027, 10, 21), lambda dt: mail_last_call(dt)),
    ]


def main():
    check_facts()
    days = parse_programme()
    all_battles = battles(days)
    COUNT['battles'] = len(all_battles)
    people = faculty()
    os.makedirs(OUT, exist_ok=True)
    schedule = []
    for cid, date, make in plan(days, all_battles, people):
        if date.weekday() != 3 and not cid.startswith('00-'):
            raise SystemExit(f'{cid}: {date} is not a Thursday')
        m = make(date)
        doc = page(m['subject'], m['preheader'], m['strip'], m['body'], m['closing'], m.get('prelim', False), **({'audience': m['audience']} if 'audience' in m else {}))
        if doc.count('{{UNSUBSCRIBE_URL}}') != 1:
            raise SystemExit(f'{cid}: the unsubscribe link is missing')
        with open(os.path.join(OUT, cid + '.html'), 'w', encoding='utf-8') as f:
            f.write(doc)
        with open(os.path.join(OUT, cid + '.txt'), 'w', encoding='utf-8') as f:
            f.write(to_text(doc))
        entry = {'id': cid, 'date': date.isoformat(), 'time': SEND_TIME, 'subject': m['subject'], 'file': cid + '.html', 'text': cid + '.txt', 'sources': m['sources']}
        if cid.startswith('00-'):
            entry['fromActivation'] = True      # due from its date or from the activation of the sending, whichever is later – never skipped for being set up late
        schedule.append(entry)
        print(f'{date:%a %d %b %Y}  {cid:26s} {m["subject"]}')
    # e-mails that are no longer in the plan
    keep = {c['file'] for c in schedule} | {c['text'] for c in schedule} | {'schedule.json', '.htaccess'}
    for name in os.listdir(OUT):
        if name not in keep:
            os.remove(os.path.join(OUT, name))
            print('removed', name)
    with open(os.path.join(OUT, 'schedule.json'), 'w', encoding='utf-8') as f:
        json.dump({'note': 'Written by tools/campaign/build_campaigns.py – do not edit by hand.', 'timezone': 'Europe/Ljubljana', 'campaigns': schedule}, f, ensure_ascii=False, indent=1)
        f.write('\n')
    with open(os.path.join(OUT, '.htaccess'), 'w', encoding='utf-8') as f:
        f.write('# the e-mail files are read by mail/campaign.php only\nRequire all denied\n')
    print(len(schedule), 'e-mails written to mail/campaigns/')


if __name__ == '__main__':
    sys.exit(main())
