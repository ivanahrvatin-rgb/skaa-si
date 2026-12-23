# SKAA 2027 – scheduled promotional e-mails

Twenty e-mails go out automatically from `skaa@skaa.si` (a no-reply address, Reply-To `info@skaa.si`) to the
Roundcube address book of that mailbox: the first and third Thursday of every month at 10:00, from 7 January
to 21 October 2027. Before them comes the general announcement (`00-announcement`, dated 23 December 2026): its
preview arrives as soon as the sending is activated, and it goes out when the organisers choose "Pošlji zdaj"
(send now) in that preview, or by itself 24 hours later. Three days before each one the organisers get it as a preview and can hold it.

## Files

| File | What it is |
| --- | --- |
| `tools/campaign/build_campaigns.py` | writes the e-mails and the schedule from the website pages |
| `tools/campaign/test_campaign.py` | end-to-end test on a simulated server (PHP built-in server, fake mail server, simulated clock) |
| `mail/campaigns/` | the e-mails (`.html`, `.txt`) and `schedule.json` – generated, do not edit by hand |
| `mail/campaign.php` | the tick that cron calls every 15 minutes |
| `mail/campaign-control.php` | the organisers' links: status, activate, hold, release, send now, stop, test |
| `mail/unsubscribe.php` | the unsubscribe link of every e-mail |
| `mail/subscribe.php` | the sign-up box "SKAA updates by e-mail" on the home page (`index.html`, section `#updates`) |
| `mail/campaign-lib.php` | shared code, with the description of how it all works |
| `mail/campaign-config.example.php` | template of `~/skaa-mail/campaign-config.php` (mailbox password, organisers' address) |

## The e-mails follow the website

* The programme e-mails (battles, re-live surgery, rehabilitation, programme at a glance, scoreboard, poster
  battle) take names, titles and times straight from `programme.html`; the faculty e-mail from `faculty-data.js`.
* The number of battles ("Battle 3 of 8", "eight live battles") is counted on `programme.html`. A battle whose
  team leaders still read "To be announced" – one of them is enough – has no e-mail of its own and appears in
  the lists of the others as "Teams to be announced" or "Name vs to be announced". The six battle e-mails go to
  the six battles with both leaders announced, in programme order; when a seventh is complete the build stops and
  asks for a line in `plan()` (state of 23 December 2026: Rotator Cuff Lesion and Meniscus Tear have both leaders but no date for their own e-mail yet – they are listed in `NO_MAIL_YET` until the organisers choose a Thursday).
* Fees, deadlines, abstract rules and the venue text are constants in `build_campaigns.py`. The build stops
  with a message when a page no longer says the same (`FACTS`).
* `schedule.json` stores a fingerprint of every page (or programme block) an e-mail was written from. On the
  server an e-mail whose page has changed is **put on hold** and the organisers are told; it goes out after it
  has been rebuilt and deployed, or after they choose "Pošlji vseeno" (send anyway).

**Rule: whenever a website page is changed, run the build again and commit the e-mails together with the page.**

```
python3 tools/campaign/build_campaigns.py     # rebuilds mail/campaigns/ (only e-mails not yet sent matter)
python3 tools/campaign/test_campaign.py       # all checks must pass before the PHP files are changed or deployed
```

A new e-mail: add a `mail_…()` function and a line in `plan()` (dates must be Thursdays; an id that was
already sent must keep its id). News published on the website belongs into the next e-mail that is not yet
sent – as a block in its `mail_…()` function.

## On the server (once)

1. Deploy as usual (cPanel → Git Version Control → Update from Remote → Deploy HEAD Commit).
2. Upload `campaign-config.php` into `~/skaa-mail/` (File Manager) and put in the password of `skaa@skaa.si`.
3. cPanel → Cron Jobs, every 15 minutes:
   `curl -fsS -m 120 "https://www.skaa.si/mail/campaign.php?tick=1" >/dev/null 2>&1`
4. The set-up e-mail arrives within 15 minutes; check the number of recipients and open "Aktiviraj".

Working files are in `~/skaa-mail/campaign/` (state, `sent-<id>.txt`, `unsubscribed.txt`, `subscribed.txt`,
`campaign.log`, `secret.key`). If the address book cannot be read from `~/etc/skaa.si/skaa.rcube.db`, export it from Roundcube
as vCard and put it there as `recipients.vcf`.

## Sign-up box on the website

The home page has the box "SKAA updates by e-mail". A visitor enters an address and ticks the consent box;
`mail/subscribe.php` sends one e-mail with a signed confirmation link (valid 14 days), and only after the
visitor has pressed "Confirm subscription" is the address written to `~/skaa-mail/campaign/subscribed.txt`
(the record of who signed up and when) **and, straight away, into the Roundcube address book** of
`skaa@skaa.si` as a new contact in the group "Prijave na spletni strani" (and in the group of the setting
`group`, when one is set). From then on it is a contact like any other: it receives every following e-mail,
the organisers see and edit it in the webmail, and deleting it there stops the e-mails. An address that is
already in the address book gets no second contact, only the group. When the address book cannot be written
(no SQLite file on the server, no Roundcube user yet), the sign-up is a recipient from `subscribed.txt` – the
status page shows "+ N prijavljenih na spletni strani, ki še niso v adresarju" – and every tick tries again.
People who signed up unsubscribe with the same link as everybody else.
The box is hidden until the campaign is configured on the server (`campaign-config.php` with the mailbox
password): the page asks `mail/subscribe.php?ready=1` and shows the box by itself once signing up works. Limits against misuse: one
confirmation e-mail an hour to an address, six an hour from one visitor, thirty an hour in all.
