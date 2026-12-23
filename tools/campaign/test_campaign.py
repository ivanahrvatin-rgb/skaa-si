#!/usr/bin/env python3
"""End-to-end test of the scheduled e-mails (mail/campaign*.php, mail/unsubscribe.php, mail/subscribe.php) on a simulated server.

    python3 tools/campaign/test_campaign.py          (needs php with sqlite; run in the repository root)

It copies the site into a temporary "home" (public_html, skaa-mail/config.php, a Roundcube address book in
etc/skaa.si/skaa.rcube.db), starts PHP's built-in web server and a fake mail server that keeps every message,
and then walks through the whole schedule with a simulated clock: set-up e-mail, activation, previews, sending
in batches, unsubscribe, hold and release, a changed website page, stop and resume, a late e-mail that is skipped,
and the sign-up box of the home page (confirmation e-mail, button, limits).
Nothing leaves this machine.
"""
import asyncio
import base64
import email
import email.policy
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SMTP_PORT, WEB_PORT = 2525, 8088
ADMINS = ['organiser.one@example.org', 'organiser.two@example.org']
BASE = f'http://127.0.0.1:{WEB_PORT}/mail'

checks = 0


def ok(cond, what):
    global checks
    checks += 1
    if not cond:
        raise AssertionError(what)


# ------------------------------------------------------------------ fake mail server

class Mailbox:
    def __init__(self):
        self.messages = []          # (envelope_from, rcpt, email.message)
        self.reject = set()         # recipients answered with 550
        self.logins = []

    async def handle(self, reader, writer):
        async def send(line):
            writer.write((line + '\r\n').encode())
            await writer.drain()
        await send('220 fake.test ESMTP')
        mail_from, rcpts = '', []
        try:
            while True:
                raw = await reader.readline()
                if not raw:
                    break
                line = raw.decode('utf-8', 'replace').rstrip('\r\n')
                cmd = line.upper()
                if cmd.startswith('EHLO') or cmd.startswith('HELO'):
                    writer.write(b'250-fake.test\r\n250-AUTH LOGIN PLAIN\r\n250-8BITMIME\r\n250 SIZE 20000000\r\n')
                    await writer.drain()
                elif cmd.startswith('AUTH LOGIN'):
                    await send('334 VXNlcm5hbWU6')
                    user = base64.b64decode((await reader.readline()).strip()).decode()
                    await send('334 UGFzc3dvcmQ6')
                    pw = base64.b64decode((await reader.readline()).strip()).decode()
                    self.logins.append((user, pw))
                    await send('235 ok' if pw == 'test-password' else '535 bad credentials')
                elif cmd.startswith('AUTH PLAIN'):
                    self.logins.append(('plain', ''))
                    await send('235 ok')
                elif cmd.startswith('MAIL FROM:'):
                    mail_from, rcpts = re.search(r'<([^>]*)>', line).group(1), []
                    await send('250 ok')
                elif cmd.startswith('RCPT TO:'):
                    rcpt = re.search(r'<([^>]*)>', line).group(1)
                    if rcpt in self.reject:
                        await send('550 5.1.1 no such user')
                    else:
                        rcpts.append(rcpt)
                        await send('250 ok')
                elif cmd == 'DATA':
                    await send('354 go')
                    data = b''
                    while True:
                        l = await reader.readline()
                        if l == b'.\r\n':
                            break
                        data += l[1:] if l.startswith(b'..') else l
                    msg = email.message_from_bytes(data, policy=email.policy.default)
                    for r in rcpts:
                        self.messages.append((mail_from, r, msg))
                    await send('250 queued')
                elif cmd == 'RSET':
                    mail_from, rcpts = '', []
                    await send('250 ok')
                elif cmd == 'NOOP':
                    await send('250 ok')
                elif cmd == 'QUIT':
                    await send('221 bye')
                    break
                else:
                    await send('500 unknown')
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    def start(self):
        loop = asyncio.new_event_loop()

        def run():
            asyncio.set_event_loop(loop)
            loop.run_until_complete(asyncio.start_server(self.handle, '127.0.0.1', SMTP_PORT))
            loop.run_forever()
        threading.Thread(target=run, daemon=True).start()

    def take(self):
        m, self.messages = self.messages, []
        return m


def body_html(msg):
    part = msg.get_body(preferencelist=('html',))
    return part.get_content() if part else ''


def body_text(msg):
    part = msg.get_body(preferencelist=('plain',))
    return part.get_content() if part else ''


# ------------------------------------------------------------------ the simulated server

class Sim:
    def __init__(self):
        self.home = tempfile.mkdtemp(prefix='skaa-sim-')
        self.pub = os.path.join(self.home, 'public_html')
        self.data = os.path.join(self.home, 'skaa-mail', 'campaign')
        shutil.copytree(ROOT, self.pub, ignore=shutil.ignore_patterns('.git', 'tools', 'apps-script', 'node_modules'))
        os.makedirs(os.path.join(self.home, 'skaa-mail'))
        os.makedirs(os.path.join(self.home, 'etc', 'skaa.si'))
        self.db = os.path.join(self.home, 'etc', 'skaa.si', 'skaa.rcube.db')
        self.campaign = {'admins': ADMINS, 'perRun': 20, 'perHour': 60, 'baseUrl': BASE}
        self.with_campaign = True
        self.now = None
        self.mail = Mailbox()
        self.mail.start()
        self.log = open(os.path.join(self.home, 'php.log'), 'w')
        env = dict(os.environ, HOME=self.home)
        self.php = subprocess.Popen(['php', '-d', 'display_errors=0', '-d', 'log_errors=1', '-d', 'error_reporting=E_ALL', '-S', f'127.0.0.1:{WEB_PORT}', '-t', self.pub],
                                    env=env, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(50):
            try:
                urllib.request.urlopen(f'{BASE}/send.php', timeout=1).read()
                break
            except Exception:
                time.sleep(0.1)

    def close(self):
        self.php.terminate()
        self.log.close()

    def php_problems(self):
        text = open(os.path.join(self.home, 'php.log'), encoding='utf-8', errors='replace').read()
        return [l for l in text.splitlines() if re.search(r'PHP (Warning|Notice|Deprecated|Fatal|Parse)|Uncaught', l)]

    def write_config(self):
        """The relay's config.php (mail server only, as on the real server) and the campaign's own campaign-config.php."""
        c = dict(self.campaign)
        if self.now:
            c['fakeNow'] = self.now
        with open(os.path.join(self.home, 'skaa-mail', 'config.php'), 'w') as f:
            f.write("<?php\nreturn [\n 'token' => 'x',\n"
                    " 'smtp' => ['host' => '127.0.0.1', 'port' => %d, 'secure' => '', 'verify' => false, 'candidates' => []],\n"
                    " 'accounts' => ['registration' => ['user' => 'registration@skaa.si', 'password' => 'other']],\n];\n" % SMTP_PORT)
        extra = os.path.join(self.home, 'skaa-mail', 'campaign-config.php')
        if not self.with_campaign:
            if os.path.exists(extra):
                os.remove(extra)
            return
        with open(extra, 'w') as f:
            f.write("<?php\nreturn [\n"
                    " 'accounts' => ['skaa' => ['user' => 'skaa@skaa.si', 'password' => 'test-password', 'name' => 'SKAA 2027', 'replyTo' => 'info@skaa.si', 'replyToName' => 'SKAA 2027 secretariat']],\n"
                    " 'campaign' => json_decode(%s, true),\n];\n" % repr(json.dumps(c)))

    def at(self, when):
        self.now = when
        self.write_config()

    def tick(self, when=None):
        if when:
            self.at(when)
        r = json.loads(urllib.request.urlopen(f'{BASE}/campaign.php?tick=1', timeout=160).read())
        ok(r.get('ok') is True, f'tick failed: {r}')
        return r.get('did', [r.get('campaign')])

    def state(self):
        with open(os.path.join(self.data, 'state.json'), encoding='utf-8') as f:
            return json.load(f)

    def get(self, url, expect=200):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                code, text = r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            code, text = e.code, e.read().decode()
        ok(code == expect, f'GET {url}: {code}, expected {expect}')
        return text

    def post(self, url, fields, expect=200):
        data = urllib.parse.urlencode(fields).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=60) as r:
                code, text = r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            code, text = e.code, e.read().decode()
        ok(code == expect, f'POST {url}: {code}, expected {expect}')
        return text

    def click(self, url):
        """An organisers' link: the page with the button, then the button."""
        page = self.get(url)
        ok('<form method="post"' in page, 'a link that changes something must first show a button')
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        return self.post(url.split('?')[0], q)

    def make_address_book(self, n):
        con = sqlite3.connect(self.db)
        con.executescript("""
            CREATE TABLE contacts (contact_id integer NOT NULL PRIMARY KEY, changed datetime, del tinyint NOT NULL default '0', name varchar(128) NOT NULL default '',
              email text NOT NULL default '', firstname varchar(128) NOT NULL default '', surname varchar(128) NOT NULL default '', vcard text, words text, user_id integer NOT NULL);
            CREATE TABLE contactgroups (contactgroup_id integer NOT NULL PRIMARY KEY, user_id integer NOT NULL default '0', changed datetime, del tinyint NOT NULL default '0', name varchar(128) NOT NULL default '');
            CREATE TABLE contactgroupmembers (contactgroup_id integer NOT NULL, contact_id integer NOT NULL default '0', created datetime, PRIMARY KEY (contactgroup_id, contact_id));
        """)
        rows = [(f'Person {i}', f'person{i:02d}@example.com', 0) for i in range(1, n + 1)]
        rows += [('Two Addresses', 'two.first@example.com, two.second@example.com', 0),      # only the first address is used
                 ('Duplicate', 'PERSON01@example.com', 0),                                    # same as person01
                 ('Deleted', 'deleted@example.com', 1),
                 ('No Address', 'not an address', 0),
                 ('Sender itself', 'skaa@skaa.si', 0),
                 ('Bounce', 'bounce@example.com', 0)]
        con.executemany('INSERT INTO contacts (name, email, del, user_id) VALUES (?, ?, ?, 1)', rows)
        con.execute("INSERT INTO contactgroups (contactgroup_id, user_id, name) VALUES (1, 1, 'Promo')")
        con.executemany('INSERT INTO contactgroupmembers (contactgroup_id, contact_id) VALUES (1, ?)', [(1,), (2,), (3,)])
        con.commit()
        con.close()

    def sql(self, statement, args=()):
        con = sqlite3.connect(self.db)
        con.execute(statement, args)
        con.commit()
        con.close()


def links(html_text):
    return dict((urllib.parse.parse_qs(urllib.parse.urlsplit(u).query).get('a', [''])[0], u)
                for u in (h.replace('&amp;', '&') for h in re.findall(r'href="([^"]*campaign-control\.php[^"]*)"', html_text)))


def run_until_done(sim, cid, start, max_ticks=40):
    """Ticks every 15 minutes from `start` until the e-mail is reported done; returns the recipients' messages and the report."""
    t = datetime.datetime.fromisoformat(start)
    got, per_tick = [], []
    for _ in range(max_ticks):
        did = sim.tick(t.strftime('%Y-%m-%d %H:%M'))
        msgs = sim.mail.take()
        got += msgs
        per_tick.append((t, len([m for m in msgs if m[1] not in ADMINS])))
        if any(d == f'done:{cid}' for d in did):
            return got, per_tick
        t += datetime.timedelta(minutes=15)
    raise AssertionError(f'{cid} was not finished after {max_ticks} ticks: {did}')


def main():
    schedule = json.load(open(os.path.join(ROOT, 'mail', 'campaigns', 'schedule.json'), encoding='utf-8'))['campaigns']
    ann, schedule = schedule[0], schedule[1:]                                 # the one-off announcement, then the twenty regular e-mails
    assert ann['id'] == '00-announcement' and ann['date'] == '2026-12-23', ann
    sim = Sim()
    try:
        # --- not configured: nothing happens, pages say so
        sim.with_campaign = False
        sim.write_config()
        ok('not configured' in str(sim.tick()), 'without a campaign section the tick must do nothing')
        sim.get(f'{BASE}/campaign-control.php?a=status&t=x', expect=404)
        ok('not available' in sim.post(f'{BASE}/subscribe.php', {'email': 'early@example.org', 'consent': 'yes'}, expect=503),
           'no sign-up before the campaign is configured')
        ok(json.loads(sim.get(f'{BASE}/subscribe.php?ready=1')) == {'ready': False}, 'the home page keeps the sign-up box hidden before the campaign is configured')
        ok(not os.path.exists(sim.data), 'no working folder before the campaign is configured')
        sim.with_campaign = True

        # --- set-up e-mail, once a day, nothing else before activation
        sim.make_address_book(57)
        did = sim.tick('2026-12-22 10:00')
        ok(did == ['set-up e-mail'], f'first tick: {did}')
        msgs = sim.mail.take()
        ok(sorted(m[1] for m in msgs) == sorted(ADMINS), 'the set-up e-mail goes to the organisers only')
        setup = body_html(msgs[0][2])
        ok('<b>59</b> naslovov' in setup, 'set-up e-mail: 57 persons + first of two addresses + bounce = 59 recipients')
        ok(all(c['subject'] in setup.replace('&amp;', '&') for c in [ann] + schedule), 'set-up e-mail lists the whole schedule')
        ok('23. 12. 2026' in setup and 'po aktivaciji' not in setup, 'set-up e-mail on 22 December: the announcement with its date')
        ok(msgs[0][0] == 'skaa@skaa.si' and 'skaa@skaa.si' in msgs[0][2]['From'] and 'info@skaa.si' in msgs[0][2]['Reply-To'], 'sender and Reply-To')
        ok(sim.tick('2026-12-22 18:00') == ['waiting for activation'] and not sim.mail.take(), 'no second set-up e-mail on the same day')
        ok(sim.tick('2026-12-23 10:01') == ['set-up e-mail'], 'set-up e-mail again the next day')
        again = sim.mail.take()
        ok(len(again) == 2 and 'po aktivaciji' in body_html(again[0][2]), 'after its date the announcement is listed as due after the activation')
        sim.tick('2027-01-08 10:00')                                          # a date of the schedule has passed, but nothing is activated
        ok(all(m[1] in ADMINS for m in sim.mail.take()), 'nothing is sent to recipients before activation')

        # --- links: wrong signature refused; activation needs the button
        L = links(setup)
        ok(set(L) == {'activate', 'status'}, f'links in the set-up e-mail: {set(L)}')
        sim.get(L['activate'][:-1] + ('0' if L['activate'][-1] != '0' else '1'), expect=403)
        sim.get(L['activate'].replace('a=activate', 'a=stop'), expect=403)
        sim.at('2026-12-30 09:00')                                            # a week after the date of the announcement
        sim.get(L['activate'])
        ok(sim.state()['activated'] is None, 'opening the activation link alone must not activate')
        act = sim.click(L['activate'])
        ok('aktivirano' in act and 'Pošlji zdaj' in act and ann['subject'] in act.replace('&amp;', '&'), 'activation; the page announces the preview of the announcement')
        ok(sim.state()['activated'] is not None, 'activated')
        status = sim.get(L['status'])
        ok('59 naslovov' in status and 'vključeno' in status, 'status page')

        # --- the announcement is dated before the activation: preview at once; sent when the organisers choose "Pošlji zdaj"
        ok(sim.tick('2026-12-30 09:05') == [f'preview:{ann["id"]}'], 'preview of the announcement right after the activation, although its date passed a week ago')
        pa = body_html(sim.mail.take()[0][2])
        ok('Pošlji zdaj' in pa and 'We are pleased to invite you' in pa and 'četrtek, 31. 12. 2026 ob 09:05' in pa, 'the preview says when it would go by itself and offers to send now')
        ok(sim.tick('2026-12-30 09:20') == ['nothing due'] and not sim.mail.take(), 'by itself not sooner than 24 hours after the preview')
        sim.get(links(pa)['now'])
        ok(sim.tick('2026-12-30 09:25') == ['nothing due'] and not sim.mail.take(), 'opening the link alone sends nothing')
        ok('ob naslednjem zagonu' in sim.click(links(pa)['now']), 'send now')
        got, _ = run_until_done(sim, ann['id'], '2026-12-30 09:35')
        ok(sorted(x[1] for x in got if x[1] not in ADMINS) == sorted([f'person{i:02d}@example.com' for i in range(1, 58)] + ['two.first@example.com', 'bounce@example.com']), 'the announcement goes to everybody in the address book')
        ok([x for x in got if x[1] not in ADMINS][0][2]['Subject'] == ann['subject'], 'subject of the announcement')

        # --- e-mail 1: preview 3 days before, then batches of 20, at most 60 an hour
        c1 = schedule[0]
        ok(sim.tick('2027-01-04 09:55') == ['nothing due'] and not sim.mail.take(), 'nothing before the preview time')
        ok(sim.tick('2027-01-04 10:00') == [f'preview:{c1["id"]}'], 'preview three days before')
        prev = sim.mail.take()
        ok(sorted(m[1] for m in prev) == sorted(ADMINS) and prev[0][2]['Subject'].startswith('[SKAA pošta] Predogled: '), 'preview to the organisers')
        ph = body_html(prev[0][2])
        ok('PREDOGLED' in ph and '<b>59</b> prejemnikom' in ph and 'ZADRŽANO' not in ph, 'preview note; the freshly built e-mail matches the website (PHP and Python fingerprints agree)')
        ok('{{UNSUBSCRIBE_URL}}' not in ph and 'unsubscribe.php?preview=1' in ph, 'preview: unsubscribe placeholder replaced')
        PL = links(ph)
        ok({'hold', 'status'} <= set(PL), 'preview has the hold link')
        ok(sim.tick('2027-01-07 09:59') == ['nothing due'] and not sim.mail.take(), 'not before 10:00')
        sim.mail.reject = {'bounce@example.com'}
        sim.sql("INSERT INTO contacts (name, email, del, user_id) VALUES ('Added later', 'added.later@example.com', 0, 1)")   # the address book is read at every run
        sim.campaign['perHour'] = 45
        got, per_tick = run_until_done(sim, c1['id'], '2027-01-07 10:00')
        sim.campaign['perHour'] = 60
        to_people = [m for m in got if m[1] not in ADMINS]
        addrs = sorted(m[1] for m in to_people)
        expected = sorted([f'person{i:02d}@example.com' for i in range(1, 58)] + ['two.first@example.com', 'added.later@example.com'])
        ok(addrs == expected, f'every recipient exactly once, nobody else: {len(addrs)} vs {len(expected)}')
        ok(max(n for _, n in per_tick) <= 20, 'at most perRun messages per tick')
        first_hour = sum(n for t, n in per_tick if t < datetime.datetime(2027, 1, 7, 11, 0))
        ok(first_hour == 45, f'at most perHour messages in an hour: {first_hour}')
        m = to_people[0]
        ok(m[2]['Subject'] == c1['subject'] and m[2]['To'] == m[1] and m[0] == 'skaa@skaa.si', 'subject, To and envelope sender')
        ok('SKAA 2027' in m[2]['From'] and 'skaa@skaa.si' in m[2]['From'] and 'info@skaa.si' in m[2]['Reply-To'], 'From and Reply-To')
        ok(m[2]['List-Unsubscribe-Post'] == 'List-Unsubscribe=One-Click' and m[2]['Precedence'] == 'bulk', 'bulk headers')
        h, t = body_html(m[2]), body_text(m[2])
        ok('{{' not in h and '{{' not in t and 'PREDOGLED' not in h, 'no placeholders, no organisers note in the real e-mail')
        url = re.search(r'href="([^"]*unsubscribe\.php\?e=[^"]*)"', h).group(1).replace('&amp;', '&')
        ok(url in t and f'<{url}>' in m[2]['List-Unsubscribe'].replace('\n', '').replace(' ', ''), 'the same personal unsubscribe link in HTML, text and header')
        ok(base64.urlsafe_b64decode(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)['e'][0] + '==').decode() == m[1], 'the link carries the recipient address')
        urls = {re.search(r'unsubscribe\.php\?e=[^"]*', body_html(x[2])).group(0) for x in to_people}
        ok(len(urls) == len(to_people), 'every recipient has their own unsubscribe link')
        report = [x for x in got if x[1] == ADMINS[0] and x[2]['Subject'].startswith('[SKAA pošta] Poslano: ')]
        ok(len(report) == 1, 'one report to the organisers')
        rh = body_html(report[0][2])
        ok(re.search(r'Poslano</td><td><b>59</b>', rh) and 'bounce@example.com' in rh and re.search(r'Neuspešno</td><td><b>1</b>', rh), 'report: 59 sent, the refused address listed')
        ok(sim.state()['campaigns'][c1['id']]['status'] == 'done', 'state: done')
        ok(sim.tick('2027-01-07 16:00') == ['nothing due'] and not sim.mail.take(), 'a finished e-mail is never sent again')

        # --- unsubscribe: page with a button, POST, again; one-click POST from a mail program
        page = sim.get(url)
        ok('<form method="post"' in page and m[1] in page, 'unsubscribe page')
        ok(not os.path.exists(os.path.join(sim.data, 'unsubscribed.txt')), 'opening the link alone unsubscribes nobody')
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        ok('You have been unsubscribed' in sim.post(url.split('?')[0], q), 'unsubscribed')
        ok(m[1] in open(os.path.join(sim.data, 'unsubscribed.txt')).read(), 'address stored')
        ok('Subscribed again' in sim.post(url.split('?')[0], dict(q, action='again')), 'subscribed again')
        ok(m[1] not in open(os.path.join(sim.data, 'unsubscribed.txt')).read(), 'address removed from the list')
        sim.post(url, {'List-Unsubscribe': 'One-Click'})                      # RFC 8058: POST to the link itself
        ok(m[1] in open(os.path.join(sim.data, 'unsubscribed.txt')).read(), 'one-click unsubscribe')
        gone = m[1]
        sim.get(url.replace('t=', 't=0'), expect=400)
        sim.get(f'{BASE}/unsubscribe.php?preview=1')

        # --- e-mail 2: put on hold by the organisers, released after its date → sent at the next run
        c2 = schedule[1]
        ok(sim.tick('2027-01-18 10:00') == [f'preview:{c2["id"]}'], 'preview of the second e-mail')
        P2 = links(body_html(sim.mail.take()[0][2]))
        ok('ustavljeno' in sim.click(P2['hold']), 'hold')
        ok(sim.tick('2027-01-21 10:00') == ['nothing due'] and not sim.mail.take(), 'an e-mail on hold is not sent')
        st = sim.get(L['status'])
        ok('zadržano' in st, 'status shows the hold')
        release = [u for u in (x.replace('&amp;', '&') for x in re.findall(r'href="([^"]*a=release[^"]*)"', st))][0]
        sim.at('2027-01-22 09:00')
        ok('sproščeno' in sim.click(release), 'release')
        sim.mail.reject = set()                                               # the refused address works again
        got, _ = run_until_done(sim, c2['id'], '2027-01-22 09:15')
        addrs = sorted(x[1] for x in got if x[1] not in ADMINS)
        ok(gone not in addrs and len(addrs) == 59 and 'bounce@example.com' in addrs, f'second e-mail: unsubscribed person skipped ({len(addrs)})')
        ok('Guido Marra' in body_html([x for x in got if x[1] not in ADMINS][0][2]), 'the battle e-mail has the programme data')

        # --- the website changes: the e-mail written from that page is held, others are not
        c3, c4 = schedule[2], schedule[3]
        prog = os.path.join(sim.pub, 'programme.html')
        page = open(prog, encoding='utf-8').read()
        ok('Latarjet procedure' in page, 'test needs the Latarjet row')
        open(prog, 'w', encoding='utf-8').write(page.replace('Latarjet procedure', 'Open Latarjet procedure'))     # a change in the Shoulder Instability re-live block
        ok(sim.tick('2027-02-01 10:00') == [f'preview:{c3["id"]}'], 'preview of the third e-mail')
        p3 = body_html(sim.mail.take()[0][2])
        ok('ZADRŽANO' in p3 and 'programme.html' in p3, 'preview warns that the website changed')
        ok(sim.state()['campaigns'][c3['id']]['hold'] == 'site', 'held because of the website')
        ok(sim.tick('2027-02-04 10:00') == ['nothing due'] and not sim.mail.take(), 'not sent while the page differs')
        ok('stran se je spremenila' in sim.get(L['status']), 'status explains the hold')
        ok('sproščeno' in sim.click(links(p3)['release']), 'organisers accept the change')
        got, _ = run_until_done(sim, c3['id'], '2027-02-04 10:15')
        ok(len([x for x in got if x[1] not in ADMINS]) == 59, 'third e-mail sent after the release')
        ok(sim.tick('2027-02-15 10:00') == [f'preview:{c4["id"]}'], 'preview of the fourth e-mail')
        ok('ZADRŽANO' not in body_html(sim.mail.take()[0][2]), 'the Frozen Shoulder e-mail does not depend on the changed block')
        got, _ = run_until_done(sim, c4['id'], '2027-02-18 10:00')
        ok(len([x for x in got if x[1] not in ADMINS]) == 59, 'fourth e-mail sent')

        # --- the page changes after the preview: held at the start, with a notice
        c5 = schedule[4]
        ok(sim.tick('2027-03-01 10:00') == [f'preview:{c5["id"]}'] and 'ZADRŽANO' not in body_html(sim.mail.take()[0][2]), 'preview of the fifth e-mail')
        venue = os.path.join(sim.pub, 'venue.html')
        vt = open(venue, encoding='utf-8').read()
        open(venue, 'w', encoding='utf-8').write(vt.replace('about 120 km', 'about 125 km'))
        ok(sim.tick('2027-03-04 10:00') == [f'hold:{c5["id"]}'], 'held at the start')
        note = sim.mail.take()
        ok(len(note) == 2 and 'zadržano' in note[0][2]['Subject'].lower() and 'venue.html' in body_html(note[0][2]), 'hold notice names the page')
        open(venue, 'w', encoding='utf-8').write(vt)                          # the page is put back (or the e-mail rebuilt): fingerprints match again
        ok('sproščeno' in sim.click(links(body_html(note[0][2]))['release']), 'release')
        got, _ = run_until_done(sim, c5['id'], '2027-03-04 10:15')
        ok(len([x for x in got if x[1] not in ADMINS]) == 59, 'fifth e-mail sent')

        # --- stop everything / resume; sending hours; hold for too long → skipped
        c6 = schedule[5]
        ok(sim.tick('2027-03-15 10:00') == [f'preview:{c6["id"]}'], 'preview of the sixth e-mail')
        P6 = links(body_html(sim.mail.take()[0][2]))
        stop = re.findall(r'href="([^"]*a=stop[^"]*)"', sim.get(L['status']))[0].replace('&amp;', '&')
        ok('ustavljeno' in sim.click(stop), 'stop all')
        ok(sim.tick('2027-03-18 10:00') == ['stopped by the organisers'] and not sim.mail.take(), 'nothing while stopped')
        resume = re.findall(r'href="([^"]*a=resume[^"]*)"', sim.get(L['status']))[0].replace('&amp;', '&')
        ok('nadaljuje' in sim.click(resume), 'resume')
        ok(sim.tick('2027-03-18 21:00') == ['outside sending hours'] and not sim.mail.take(), 'no sending at night')
        sim.click(P6['hold'])
        ok(sim.tick('2027-03-24 10:00') == [f'skipped:{c6["id"]}'], 'an e-mail held for more than 5 days after its date is skipped')
        skipped = sim.mail.take()
        ok(len(skipped) == 2 and 'ni bilo poslano' in skipped[0][2]['Subject'], 'the organisers are told')

        # --- test e-mail from the status page goes to the organisers only
        test = re.findall(r'href="([^"]*a=test[^"]*)"', sim.get(L['status']))[6].replace('&amp;', '&')
        ok('Poskusno sporočilo je poslano' in sim.click(test), 'test e-mail')
        tm = sim.mail.take()
        ok(sorted(x[1] for x in tm) == sorted(ADMINS) and 'POSKUSNO' in body_html(tm[0][2]), 'test goes to the organisers')

        # --- address book problems: one notice a day, sending continues when it is back; a Roundcube group; the file fallback
        c7 = schedule[6]
        ok(sim.tick('2027-03-29 10:00') == [f'preview:{c7["id"]}'], 'preview of the seventh e-mail')
        sim.mail.take()
        os.rename(sim.db, sim.db + '.away')
        ok(sim.tick('2027-04-01 10:00') == ['address book error'], 'no address book')
        err = sim.mail.take()
        ok(len(err) == 2 and 'Adresar ni najden' in body_html(err[0][2]), 'the organisers are told why')
        ok(sim.tick('2027-04-01 10:15') == ['address book error'] and not sim.mail.take(), 'only one notice a day')
        with open(os.path.join(sim.data, 'recipients.vcf'), 'w') as f:
            f.write('BEGIN:VCARD\nFN:File One\nEMAIL;TYPE=INTERNET:file.one@example.com\nEND:VCARD\nBEGIN:VCARD\nEMAIL:file.two@example.com\nEND:VCARD\n')
        ok('2 naslovov – datoteka recipients.vcf' in sim.get(L['status']), 'exported address book as a fallback')
        os.remove(os.path.join(sim.data, 'recipients.vcf'))
        os.rename(sim.db + '.away', sim.db)
        sim.campaign['group'] = 'Promo'
        sim.write_config()
        ok('3 naslovov' in sim.get(L['status']) and 'skupina »Promo«' in sim.get(L['status']), 'only a Roundcube group')
        del sim.campaign['group']
        got, _ = run_until_done(sim, c7['id'], '2027-04-01 10:30')
        ok(len([x for x in got if x[1] not in ADMINS]) == 59, 'seventh e-mail sent once the address book is back')

        # --- the rest of the schedule runs through; the e-mails written from the changed programme page were accepted once and are not held again
        total = 0
        for c in schedule[7:]:
            d = datetime.date.fromisoformat(c['date'])
            did = sim.tick((d - datetime.timedelta(days=3)).isoformat() + ' 10:00')
            ok(did == [f'preview:{c["id"]}'], f'preview of {c["id"]}: {did}')
            pv = body_html(sim.mail.take()[0][2])
            held = 'ZADRŽANO' in pv
            # 02-battle-1 style e-mails of the changed block would be held; in the rest of the schedule only pages accepted above are involved
            ok(not held, f'{c["id"]} must not be held (programme.html was accepted at the third e-mail)')
            got, _ = run_until_done(sim, c['id'], c['date'] + ' 10:00')
            n = len([x for x in got if x[1] not in ADMINS])
            ok(n == 59, f'{c["id"]}: {n} recipients')
            total += n
        st = sim.state()
        ok(all(st['campaigns'][c['id']]['status'] in ('done', 'skipped') for c in schedule), 'the whole schedule is finished')
        ok([c['id'] for c in schedule if st['campaigns'][c['id']]['status'] == 'skipped'] == [c6['id']], 'only the e-mail held too long was skipped')
        ok(sim.tick('2027-11-10 10:00') == ['nothing due'] and not sim.mail.take(), 'nothing after the last e-mail')
        ok(all(u == 'skaa@skaa.si' and p == 'test-password' for u, p in sim.mail.logins), 'always logged in as skaa@skaa.si')

        # --- the sign-up box of the home page: confirmation e-mail, button, then the address is a recipient
        SUB = f'{BASE}/subscribe.php'
        subscribed_file = os.path.join(sim.data, 'subscribed.txt')

        def subscribed():
            if not os.path.exists(subscribed_file):
                return []
            with open(subscribed_file, encoding='utf-8') as f:
                return [l.split('\t')[0] for l in f.read().splitlines()]

        def recipients():
            return int(re.search(r'(\d+) naslovov', sim.get(L['status'])).group(1))

        def book(address):
            """Number of contacts of the Roundcube address book with this address (deleted ones not counted)."""
            con = sqlite3.connect(sim.db)
            n = con.execute('SELECT COUNT(*) FROM contacts WHERE del <> 1 AND lower(email) = ?', (address,)).fetchone()[0]
            con.close()
            return n

        def in_group(address, group):
            con = sqlite3.connect(sim.db)
            n = con.execute('SELECT COUNT(*) FROM contactgroupmembers m JOIN contactgroups g ON g.contactgroup_id = m.contactgroup_id'
                            ' JOIN contacts c ON c.contact_id = m.contact_id WHERE g.del <> 1 AND g.name = ? AND c.del <> 1 AND lower(c.email) = ?',
                            (group, address)).fetchone()[0]
            con.close()
            return n == 1

        def confirm_link(msg):
            url = re.findall(r'href="([^"]*subscribe\.php[^"]*)"', body_html(msg))[0].replace('&amp;', '&')
            ok(url in body_text(msg), 'the confirmation link is in the plain-text part too')
            return url, dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))

        home = sim.get(f'http://127.0.0.1:{WEB_PORT}/index.html')
        ok('id="updates" hidden' in home and 'action="mail/subscribe.php"' in home and 'name="consent"' in home, 'the home page has the sign-up box, hidden until it works')
        ok("fetch('mail/subscribe.php?ready=1'" in home and json.loads(sim.get(SUB + '?ready=1')) == {'ready': True}, 'the box is shown once signing up works')
        ok('id="updates"' in sim.get(SUB), 'a plain visit of subscribe.php goes to the box on the home page')

        sim.at('2027-11-11 09:00')
        before = recipients()
        page = sim.post(SUB, {'email': 'New.Person@Example.org', 'consent': 'yes', 'website': ''})
        ok('check your inbox' in page and 'new.person@example.org' in page, 'the form answers with the next step')
        got = sim.mail.take()
        ok([m[1] for m in got] == ['new.person@example.org'], 'one confirmation e-mail, to the address itself')
        ok('confirm' in got[0][2]['Subject'].lower() and got[0][2]['Auto-Submitted'] == 'auto-generated', 'confirmation e-mail: subject and headers')
        link, q = confirm_link(got[0][2])
        ok(not subscribed() and recipients() == before, 'nothing is stored before the confirmation')
        ok('<form method="post"' in sim.get(link) and not subscribed(), 'opening the link only shows the button')
        ok('You are subscribed' in sim.post(SUB, dict(q, action='confirm')), 'the button subscribes')
        sim.post(SUB, dict(q, action='confirm'))
        ok(subscribed() == ['new.person@example.org'], f'stored once, in lower case: {subscribed()}')
        ok(book('new.person@example.org') == 1 and in_group('new.person@example.org', 'Prijave na spletni strani'),
           'the sign-up is written into the Roundcube address book straight away, into its own group')
        with open(subscribed_file, encoding='utf-8') as f:
            ok(f.read().splitlines()[0].endswith('\tbook'), 'subscribed.txt remembers that the contact is in the address book')
        st = sim.get(L['status'])
        ok(recipients() == before + 1 and 'prijavljenih' not in st, 'the sign-up is a recipient of the following e-mails, as a contact of the address book')

        sim.post(SUB, {'email': 'new.person@example.org', 'consent': 'yes'})
        ok(not sim.mail.take(), 'a second request for the same address within the hour sends nothing')
        ok('check your inbox' in sim.post(SUB, {'email': 'robot@example.org', 'consent': 'yes', 'website': 'http://spam.example'}) and not sim.mail.take(),
           'the hidden field stops robots')
        sim.post(SUB, {'email': 'not an address', 'consent': 'yes'}, expect=400)
        sim.post(SUB, {'email': 'no.consent@example.org'}, expect=400)
        ok(not sim.mail.take(), 'nothing is sent for a bad address or without the tick')
        forged = dict(q, t='0' * 32)
        sim.get(SUB + '?' + urllib.parse.urlencode(forged), expect=400)
        sim.post(SUB, dict(forged, action='confirm'), expect=400)
        other = dict(q, e=base64.urlsafe_b64encode(b'somebody.else@example.org').decode().rstrip('='))
        sim.post(SUB, dict(other, action='confirm'), expect=400)
        ok(subscribed() == ['new.person@example.org'], 'a forged link, or a link moved to another address, subscribes nobody')

        sim.at('2027-11-11 09:10')
        sim.post(SUB, {'email': 'person05@example.com', 'consent': 'yes'})
        _, q5 = confirm_link(sim.mail.take()[0][2])
        sim.post(SUB, dict(q5, action='confirm'))
        ok('person05@example.com' in subscribed() and recipients() == before + 1 and book('person05@example.com') == 1
           and in_group('person05@example.com', 'Prijave na spletni strani'), 'an address of the address book gets no second contact, only the group')

        with open(os.path.join(sim.data, 'unsubscribed.txt'), 'a', encoding='utf-8') as f:
            f.write('former.reader@example.org\t2027-06-01T10:00:00+02:00\n')
        sim.post(SUB, {'email': 'former.reader@example.org', 'consent': 'yes'})
        _, qf = confirm_link(sim.mail.take()[0][2])
        sim.post(SUB, dict(qf, action='confirm'))
        with open(os.path.join(sim.data, 'unsubscribed.txt'), encoding='utf-8') as f:
            ok('former.reader@example.org' not in f.read() and 'former.reader@example.org' in subscribed(), 'a person who had unsubscribed can sign up again')

        ok(book('former.reader@example.org') == 1 and recipients() == before + 2, 'two sign-ups are new contacts of the address book')
        sim.sql("UPDATE contacts SET del = 1 WHERE lower(email) = 'new.person@example.org'")
        ok(recipients() == before + 1, 'a sign-up that the organisers delete from the address book receives nothing more')
        sim.at('2027-11-11 10:30')
        sim.post(SUB, {'email': 'new.person@example.org', 'consent': 'yes'})
        _, qn = confirm_link(sim.mail.take()[0][2])
        sim.post(SUB, dict(qn, action='confirm'))
        ok(book('new.person@example.org') == 1 and recipients() == before + 2, 'signing up again writes the contact into the address book again')

        os.rename(sim.db, sim.db + '.away')                # no address book file: the sign-up waits in subscribed.txt and is a recipient all the same
        with open(os.path.join(sim.data, 'recipients.vcf'), 'w') as f:
            f.write('BEGIN:VCARD\nEMAIL:file.one@example.com\nEND:VCARD\nBEGIN:VCARD\nEMAIL:file.two@example.com\nEND:VCARD\n')
        sim.post(SUB, {'email': 'no.book@example.org', 'consent': 'yes'})
        _, qb = confirm_link(sim.mail.take()[0][2])
        ok('You are subscribed' in sim.post(SUB, dict(qb, action='confirm')), 'signing up works without the address book file')
        st = sim.get(L['status'])
        ok('3 naslovov' in st and '+ 1 prijavljenih na spletni strani, ki še niso v adresarju' in st, 'a sign-up that is not in the address book yet is a recipient from subscribed.txt')
        os.remove(os.path.join(sim.data, 'recipients.vcf'))
        os.rename(sim.db + '.away', sim.db)
        ok(book('no.book@example.org') == 0, 'not in the address book before the next tick')
        ok(sim.tick('2027-11-11 10:45') == ['nothing due'] and not sim.mail.take(), 'the tick that writes the waiting sign-ups sends nothing')
        ok(book('no.book@example.org') == 1 and in_group('no.book@example.org', 'Prijave na spletni strani') and 'prijavljenih' not in sim.get(L['status']),
           'the next tick writes the waiting sign-up into the address book')

        sim.campaign['group'] = 'Promo'                    # only a Roundcube group receives the e-mails: the sign-up joins it
        sim.write_config()
        sim.post(SUB, {'email': 'promo.fan@example.org', 'consent': 'yes'})
        _, qp = confirm_link(sim.mail.take()[0][2])
        sim.post(SUB, dict(qp, action='confirm'))
        ok(in_group('promo.fan@example.org', 'Promo') and in_group('promo.fan@example.org', 'Prijave na spletni strani') and '4 naslovov' in sim.get(L['status']),
           'with a Roundcube group set, the sign-up joins that group too and is a recipient')
        del sim.campaign['group']
        sim.write_config()

        sim.post(SUB, {'email': 'late.person@example.org', 'consent': 'yes'})
        late, ql = confirm_link(sim.mail.take()[0][2])
        sim.at('2027-11-27 09:10')
        sim.get(late, expect=400)
        ok('has expired' in sim.post(SUB, dict(ql, action='confirm'), expect=400) and 'late.person@example.org' not in subscribed(), 'the link expires after 14 days')

        sim.at('2027-12-01 09:00')
        for i in range(6):
            sim.post(SUB, {'email': f'crowd{i}@example.org', 'consent': 'yes'})
        ok(len(sim.mail.take()) == 6, 'six sign-ups from one visitor in an hour')
        sim.post(SUB, {'email': 'crowd6@example.org', 'consent': 'yes'}, expect=429)
        ok(not sim.mail.take(), 'the seventh sign-up from the same visitor within the hour sends nothing')
        sim.at('2027-12-01 10:01')
        sim.post(SUB, {'email': 'crowd6@example.org', 'consent': 'yes'})
        ok(len(sim.mail.take()) == 1, 'an hour later the visitor can sign up again')
        with open(os.path.join(sim.data, 'sign-up-limit.txt'), encoding='utf-8') as f:
            ok('@' not in f.read(), 'the limiter keeps no addresses')
        ok(all(u == 'skaa@skaa.si' for u, p in sim.mail.logins), 'the confirmation e-mails are sent from skaa@skaa.si too')

        problems = sim.php_problems()
        ok(not problems, 'PHP warnings:\n' + '\n'.join(problems[:10]))
        print(f'all {checks} checks passed · {len(schedule)} e-mails · simulated server in {sim.home}')
    finally:
        sim.close()


if __name__ == '__main__':
    main()
