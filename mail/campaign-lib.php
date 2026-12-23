<?php
/**
 * SKAA 2027 – scheduled promotional e-mails: shared functions  (version 1.3, 23 December 2026)
 * ------------------------------------------------------------------
 * Used by  mail/campaign.php          the "tick" that cron calls every 15 minutes
 *          mail/campaign-control.php  the links in the organisers' e-mails (status, hold, release, stop, test)
 *          mail/unsubscribe.php       the unsubscribe link in every promotional e-mail
 *          mail/subscribe.php         the sign-up box on the home page ("SKAA updates by e-mail")
 *
 * What the system does
 *   - mail/campaigns/schedule.json lists the e-mails (date, time, subject, file) – written by tools/campaign/build_campaigns.py
 *   - recipients = the Roundcube address book of skaa@skaa.si, read fresh at every run
 *     (cPanel keeps it in ~/etc/skaa.si/skaa.rcube.db), minus the people who unsubscribed; the people who
 *     sign up on the website and confirm their address are written into that address book straight away
 *     (group "Prijave na spletni strani") – until that has worked they are recipients from subscribed.txt
 *   - 3 days before the date the organisers get the e-mail as a preview with a "hold" link
 *   - on the date it is sent, one message per recipient, slowly (perRun / perHour), from skaa@skaa.si (no-reply,
 *     Reply-To info@skaa.si), with a personal unsubscribe link
 *   - every e-mail remembers a fingerprint of the website pages it was written from; when such a page has
 *     changed on the website, the e-mail is put on hold until it is rebuilt or released by the organisers
 *   - nothing is sent before the organisers have opened the "activate" link of the set-up e-mail
 *
 * Settings: ~/skaa-mail/campaign-config.php (outside public_html, never in GitHub) – the mailbox "skaa" and the section
 * "campaign", see mail/campaign-config.example.php; the mail server comes from the relay's ~/skaa-mail/config.php.
 * Working files: ~/skaa-mail/campaign/ (state, lists of sent addresses, log, secret key). Needs PHP 7.4 or newer.
 */

declare(strict_types=1);

use PHPMailer\PHPMailer\PHPMailer;

const CAMPAIGN_VERSION = '1.3';
const CAMPAIGN_SIGNUP_GROUP = 'Prijave na spletni strani';   // Roundcube group of the people who signed up on the website
const CAMPAIGN_TZ = 'Europe/Ljubljana';

/* ------------------------------------------------------------ config */

function cmp_config_candidates(): array {
  $c = [];
  $home = getenv('HOME');
  if (!$home && !empty($_SERVER['HOME'])) $home = $_SERVER['HOME'];
  if ($home) $c[] = rtrim((string)$home, '/') . '/skaa-mail/config.php';
  $c[] = dirname(__DIR__, 2) . '/skaa-mail/config.php';     // public_html/mail/ → $HOME/skaa-mail/config.php
  $c[] = __DIR__ . '/config.php';                            // fallback: protected by mail/.htaccess
  return array_values(array_unique($c));
}

/**
 * The settings: the mail server from ~/skaa-mail/config.php (the relay's file, read only) plus
 * ~/skaa-mail/campaign-config.php, which holds the mailbox "skaa" and the section "campaign"
 * (template: mail/campaign-config.example.php). Kept in its own file so that the relay's config.php,
 * which the registration and abstract e-mails depend on, never has to be edited for the campaign.
 */
function cmp_load_config(): ?array {
  $cfg = null;
  foreach (cmp_config_candidates() as $f) {
    if (is_file($f)) { $c = include $f; if (is_array($c)) { $cfg = $c + ['_file' => $f]; } break; }
  }
  foreach (cmp_config_candidates() as $f) {
    $g = dirname($f) . '/campaign-config.php';
    if (!is_file($g)) continue;
    $extra = include $g;
    if (!is_array($extra)) break;
    $cfg = $cfg ?? [];
    $cfg['accounts'] = (array)($extra['accounts'] ?? []) + (array)($cfg['accounts'] ?? []);
    if (isset($extra['campaign'])) $cfg['campaign'] = $extra['campaign'];
    if (isset($extra['smtp'])) $cfg['smtp'] = $extra['smtp'];
    $cfg['_file'] = $g;
    break;
  }
  return $cfg;
}

/** The "campaign" section of config.php with its defaults; null when the section is missing. */
function cmp_settings(array $cfg): ?array {
  if (!isset($cfg['campaign']) || !is_array($cfg['campaign'])) return null;
  $s = $cfg['campaign'] + [
    'enabled'         => true,
    'account'         => 'skaa',                 // key in config.php → accounts
    'admins'          => [],                     // who gets the previews, reports and the set-up e-mail
    'addressBook'     => 'skaa@skaa.si',         // the Roundcube address book that is read
    'addressBookFile' => '',                     // optional: full path of the .rcube.db file, when it is not in the usual place
    'group'           => '',                     // optional: only the contacts of this Roundcube group
    'perRun'          => 20,                     // messages per cron call
    'perHour'         => 60,                     // messages per hour (the hosting has its own limit – stay below it)
    'previewDays'     => 3,                      // the preview goes out this many days before the date
    'minPreviewHours' => 24,                     // nothing is sent sooner than this after its preview
    'maxDelayDays'    => 5,                      // an e-mail that could not start within this many days is skipped
    'sendFrom'        => '08:00',                // messages leave only between these hours (Europe/Ljubljana)
    'sendUntil'       => '20:00',
    'maxRecipients'   => 5000,                   // safety stop
    'baseUrl'         => 'https://www.skaa.si/mail',
    'unsubscribeMail' => 'info@skaa.si',
    'fakeNow'         => '',                     // tests only
  ];
  $s['admins'] = array_values(array_filter(array_map('trim', (array)$s['admins']), static fn($a) => (bool)filter_var($a, FILTER_VALIDATE_EMAIL)));
  $s['baseUrl'] = rtrim((string)$s['baseUrl'], '/');
  return $s;
}

function cmp_home(array $cfg): string {
  $f = (string)$cfg['_file'];
  if (basename(dirname($f)) === 'skaa-mail') return dirname($f, 2);
  $home = getenv('HOME');
  if (!$home && !empty($_SERVER['HOME'])) $home = $_SERVER['HOME'];
  return $home ? rtrim((string)$home, '/') : dirname(__DIR__, 2);
}

/** ~/skaa-mail/campaign/ – created on first use. */
function cmp_data_dir(array $cfg): string {
  $dir = dirname((string)$cfg['_file']) . '/campaign';
  if (!is_dir($dir)) {
    @mkdir($dir, 0700, true);
    @file_put_contents($dir . '/.htaccess', "Require all denied\n");   // only matters if config.php sits inside the web root
  }
  if (!is_dir($dir) || !is_writable($dir)) throw new RuntimeException('The folder ' . $dir . ' cannot be created or written.');
  return $dir;
}

/** The key that signs the links in the e-mails; made on first use, never leaves the server. */
function cmp_secret(string $dir): string {
  $f = $dir . '/secret.key';
  if (is_file($f)) { $s = trim((string)file_get_contents($f)); if (strlen($s) >= 32) return $s; }
  $s = bin2hex(random_bytes(32));
  file_put_contents($f, $s . "\n", LOCK_EX);
  @chmod($f, 0600);
  return $s;
}

function cmp_token(string $secret, string ...$parts): string {
  return substr(hash_hmac('sha256', implode('|', $parts), $secret), 0, 32);
}

function cmp_now(array $set): DateTimeImmutable {
  $tz = new DateTimeZone(CAMPAIGN_TZ);
  if (!empty($set['fakeNow'])) return new DateTimeImmutable((string)$set['fakeNow'], $tz);
  return new DateTimeImmutable('now', $tz);
}

function cmp_log(string $dir, string $line): void {
  @file_put_contents($dir . '/campaign.log', date('Y-m-d H:i:s') . '  ' . $line . "\n", FILE_APPEND | LOCK_EX);
}

/* ------------------------------------------------------------ state */

function cmp_state_load(string $dir): array {
  $f = $dir . '/state.json';
  $s = is_file($f) ? json_decode((string)file_get_contents($f), true) : null;
  if (!is_array($s)) $s = [];
  return $s + ['version' => 1, 'activated' => null, 'setup' => ['count' => 0, 'last' => null], 'ack' => [], 'recent' => [], 'campaigns' => [], 'errors' => ['last' => null, 'text' => '']];
}

function cmp_state_save(string $dir, array $state): void {
  $f = $dir . '/state.json';
  $tmp = $f . '.tmp';
  file_put_contents($tmp, json_encode($state, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES), LOCK_EX);
  rename($tmp, $f);
}

/** One process at a time. Returns the lock handle, or null when another run is still working. */
function cmp_lock(string $dir) {
  $fp = fopen($dir . '/lock', 'c');
  if (!$fp) return null;
  if (!flock($fp, LOCK_EX | LOCK_NB)) { fclose($fp); return null; }
  return $fp;
}

function cmp_campaign_state(array $state, string $id): array {
  return ($state['campaigns'][$id] ?? []) + ['status' => 'pending', 'previewAt' => null, 'hold' => null, 'holdNote' => '', 'startedAt' => null, 'doneAt' => null, 'sent' => 0, 'failed' => 0];
}

/* ------------------------------------------------------------ schedule and e-mail files */

function cmp_campaigns_dir(): string { return __DIR__ . '/campaigns'; }

/** The schedule, sorted by date. Each entry: id, date, time, subject, file, text, sources[]. */
function cmp_schedule(): array {
  $f = cmp_campaigns_dir() . '/schedule.json';
  if (!is_file($f)) return [];
  $j = json_decode((string)file_get_contents($f), true);
  $list = [];
  foreach ((array)($j['campaigns'] ?? []) as $c) {
    if (empty($c['id']) || empty($c['date']) || empty($c['file']) || empty($c['subject'])) continue;
    if (!preg_match('/^[a-z0-9][a-z0-9-]{0,60}$/', (string)$c['id'])) continue;
    $c += ['time' => '10:00', 'text' => '', 'sources' => []];
    $list[] = $c;
  }
  usort($list, static fn($a, $b) => strcmp($a['date'] . $a['time'], $b['date'] . $b['time']));
  return $list;
}

function cmp_find_campaign(string $id): ?array {
  foreach (cmp_schedule() as $c) if ($c['id'] === $id) return $c;
  return null;
}

function cmp_send_time(array $c): DateTimeImmutable {
  return new DateTimeImmutable($c['date'] . ' ' . $c['time'], new DateTimeZone(CAMPAIGN_TZ));
}

/* When an e-mail is due. An e-mail marked "fromActivation" (the general announcement) is due from its date or from the moment
   the sending was activated, whichever is later, so it is not skipped when the system is set up after its date. */
function cmp_due_time(array $c, array $state): DateTimeImmutable {
  $t = cmp_send_time($c);
  if (!empty($c['fromActivation']) && !empty($state['activated'])) {
    $a = (new DateTimeImmutable((string)$state['activated']))->setTimezone(new DateTimeZone(CAMPAIGN_TZ));
    if ($a > $t) $t = $a;
  }
  return $t;
}

function cmp_campaign_html(array $c): string {
  $f = cmp_campaigns_dir() . '/' . basename((string)$c['file']);
  if (!is_file($f)) throw new RuntimeException('E-mail file missing: ' . basename($f));
  return (string)file_get_contents($f);
}

function cmp_campaign_text(array $c): string {
  $f = cmp_campaigns_dir() . '/' . basename((string)($c['text'] ?: preg_replace('/\.html$/', '.txt', (string)$c['file'])));
  return is_file($f) ? (string)file_get_contents($f) : '';
}

/* ------------------------------------------------------------ website fingerprints
   The same rules as in tools/campaign/build_campaigns.py (fingerprint()) – byte for byte:
     part "content"        the page between </header> and the last <footer (the whole file when these are missing)
     part "session:Title"  the <article class="session"> of the Programme page whose text starts with "Title Expert jury:"
     part "names"          all  name:"…"  values (faculty-data.js)
     part "all"            the whole file
   then: scripts and styles out, tags out, runs of ASCII white space → one space, trim, SHA-256. */

function cmp_fp_text(string $html): string {
  $t = preg_replace('~<script\b.*?</script>|<style\b.*?</style>~is', ' ', $html);
  $t = preg_replace('~<[^>]*>~s', ' ', (string)$t);
  $t = preg_replace('~[ \t\r\n\f\v]+~', ' ', (string)$t);
  return trim((string)$t, ' ');
}

function cmp_fingerprint(string $siteRoot, string $file, string $part): string {
  $path = $siteRoot . '/' . ltrim($file, '/');
  if (strpos($file, '..') !== false || !is_file($path)) return 'missing-file';
  $raw = (string)file_get_contents($path);
  if ($part === 'all') return hash('sha256', cmp_fp_text($raw));
  if ($part === 'names') {
    preg_match_all('~name:"([^"]*)"~', $raw, $m);
    return hash('sha256', implode("\n", $m[1]));
  }
  if ($part === 'content') {
    $a = strpos($raw, '</header>');
    $b = strrpos($raw, '<footer');
    if ($a !== false && $b !== false && $b > $a) $raw = substr($raw, $a + 9, $b - $a - 9);
    return hash('sha256', cmp_fp_text($raw));
  }
  if (strncmp($part, 'session:', 8) === 0) {
    $title = substr($part, 8);
    preg_match_all('~<article class="session">(.*?)</article>~s', $raw, $m);
    foreach ($m[1] as $a) {
      $t = cmp_fp_text($a);
      if (strncmp($t, $title . ' Expert jury:', strlen($title) + 13) === 0) return hash('sha256', $t);
    }
    return 'missing-session';
  }
  return 'unknown-part';
}

/** The sources of an e-mail whose page on the website differs from the page it was written from (and was not accepted by the organisers). */
function cmp_changed_sources(array $c, array $state): array {
  $root = dirname(__DIR__);
  $changed = [];
  foreach ((array)$c['sources'] as $s) {
    if (empty($s['file']) || empty($s['sha'])) continue;
    $part = (string)($s['part'] ?? 'content');
    $now = cmp_fingerprint($root, (string)$s['file'], $part);
    if (hash_equals((string)$s['sha'], $now)) continue;
    $key = $s['file'] . '|' . $part;
    if (isset($state['ack'][$key]) && hash_equals((string)$state['ack'][$key], $now)) continue;
    $changed[] = ['key' => $key, 'file' => (string)$s['file'], 'part' => $part, 'now' => $now,
      'label' => $s['file'] . (strncmp($part, 'session:', 8) === 0 ? ' – ' . substr($part, 8) : '')];
  }
  return $changed;
}

/* ------------------------------------------------------------ recipients */

function cmp_first_address(string $field): string {
  foreach (preg_split('~[,;\s]+~', $field) ?: [] as $a) {
    $a = strtolower(trim($a, " \t\n\r\0\x0B<>\"'"));
    if ($a !== '' && filter_var($a, FILTER_VALIDATE_EMAIL)) return $a;
  }
  return '';
}

function cmp_address_book_file(array $cfg, array $set): string {
  if (!empty($set['addressBookFile'])) return (string)$set['addressBookFile'];
  $parts = explode('@', (string)$set['addressBook'], 2);
  if (count($parts) !== 2) return '';
  return cmp_home($cfg) . '/etc/' . $parts[1] . '/' . $parts[0] . '.rcube.db';
}

/** Reads the Roundcube contacts (SQLite). Returns rows of [email-field, name]. */
function cmp_read_roundcube(string $file, string $group): array {
  $sql = $group === ''
    ? 'SELECT c.email AS email, c.name AS name FROM contacts c WHERE c.del <> 1'
    : 'SELECT c.email AS email, c.name AS name FROM contacts c'
      . ' JOIN contactgroupmembers m ON m.contact_id = c.contact_id'
      . ' JOIN contactgroups g ON g.contactgroup_id = m.contactgroup_id'
      . ' WHERE c.del <> 1 AND g.del <> 1 AND g.name = :g';
  $rows = [];
  if (class_exists('PDO') && in_array('sqlite', PDO::getAvailableDrivers(), true)) {
    $opt = [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_TIMEOUT => 5];
    if (defined('PDO::SQLITE_ATTR_OPEN_FLAGS')) $opt[PDO::SQLITE_ATTR_OPEN_FLAGS] = PDO::SQLITE_OPEN_READONLY;
    $db = new PDO('sqlite:' . $file, null, null, $opt);
    $st = $db->prepare($sql);
    $st->execute($group === '' ? [] : [':g' => $group]);
    foreach ($st->fetchAll(PDO::FETCH_ASSOC) as $r) $rows[] = [(string)$r['email'], (string)$r['name']];
    return $rows;
  }
  if (class_exists('SQLite3')) {
    $db = new SQLite3($file, SQLITE3_OPEN_READONLY);
    $db->busyTimeout(5000);
    $st = $db->prepare($sql);
    if ($group !== '') $st->bindValue(':g', $group, SQLITE3_TEXT);
    $res = $st->execute();
    while ($r = $res->fetchArray(SQLITE3_ASSOC)) $rows[] = [(string)$r['email'], (string)$r['name']];
    $db->close();
    return $rows;
  }
  throw new RuntimeException('PHP on this server has no SQLite support (pdo_sqlite / sqlite3).');
}

/**
 * The recipients: [ 'list' => [email => name], 'source' => text, 'error' => text|null ].
 * 1. the Roundcube address book (SQLite file of the mailbox)
 * 2. else a file put by hand into ~/skaa-mail/campaign/: recipients.vcf (export from Roundcube), recipients.csv or recipients.txt
 * 3. plus, in both cases, the sign-ups of the website that are not yet in the address book (subscribed.txt);
 *    a sign-up that was written into the address book (cmp_sync_subscribed) is a contact like any other: deleted
 *    there, it receives nothing more
 */
function cmp_recipients(array $cfg, array $set, string $dir): array {
  $list = []; $source = ''; $error = null;
  $own = strtolower((string)($cfg['accounts'][$set['account']]['user'] ?? ''));
  $add = static function (string $field, string $name) use (&$list, $own): void {
    $a = cmp_first_address($field);
    if ($a === '' || $a === $own || isset($list[$a])) return;
    $list[$a] = trim($name);
  };
  $db = cmp_address_book_file($cfg, $set);
  if ($db !== '' && is_file($db)) {
    try {
      foreach (cmp_read_roundcube($db, (string)$set['group']) as [$email, $name]) $add($email, $name);
      $source = 'adresar Roundcube ' . $set['addressBook'] . ($set['group'] !== '' ? ', skupina »' . $set['group'] . '«' : '');
    } catch (Throwable $e) {
      $error = 'Adresarja ni mogoče prebrati (' . basename($db) . '): ' . $e->getMessage();
    }
  } else {
    foreach (['recipients.vcf', 'recipients.csv', 'recipients.txt'] as $name) {
      $f = $dir . '/' . $name;
      if (!is_file($f)) continue;
      foreach (preg_split('~\r?\n~', (string)file_get_contents($f)) ?: [] as $line) {
        if ($name === 'recipients.vcf' && stripos($line, 'EMAIL') !== 0) continue;
        if (preg_match('~[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}~i', $line, $m)) $add($m[0], '');
      }
      $source = 'datoteka ' . $name;
      break;
    }
    if ($source === '') {
      $error = 'Adresar ni najden: ni datoteke ' . $db . ' in v mapi skaa-mail/campaign ni datoteke recipients.vcf (izvoz iz Roundcuba).';
    }
  }
  if ($error === null) {
    $web = 0;
    foreach (cmp_subscribed_rows($dir) as $a => $row) {      // sign-ups not yet written into the address book
      if ($row['book'] || $a === $own || isset($list[$a]) || !filter_var($a, FILTER_VALIDATE_EMAIL)) continue;
      $list[$a] = '';
      $web++;
    }
    if ($web > 0) $source .= ' + ' . $web . ' prijavljenih na spletni strani, ki še niso v adresarju';
  }
  if ($error === null && count($list) > (int)$set['maxRecipients']) {
    $error = 'V adresarju je ' . count($list) . ' naslovov, več od varnostne meje ' . (int)$set['maxRecipients'] . ' (nastavitev maxRecipients).';
  }
  return ['list' => $list, 'source' => $source, 'error' => $error];
}

function cmp_unsubscribed(string $dir): array {
  $f = $dir . '/unsubscribed.txt';
  $set = [];
  if (is_file($f)) foreach (file($f, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [] as $l) {
    $a = strtolower(trim(explode("\t", $l)[0]));
    if ($a !== '') $set[$a] = true;
  }
  return $set;
}

function cmp_unsubscribe(string $dir, string $email): void {
  $email = strtolower(trim($email));
  if (isset(cmp_unsubscribed($dir)[$email])) return;
  file_put_contents($dir . '/unsubscribed.txt', $email . "\t" . date('c') . "\n", FILE_APPEND | LOCK_EX);
  cmp_log($dir, 'unsubscribed ' . $email);
}

function cmp_resubscribe(string $dir, string $email): void {
  $email = strtolower(trim($email));
  $f = $dir . '/unsubscribed.txt';
  if (!is_file($f)) return;
  $keep = [];
  foreach (file($f, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [] as $l) {
    if (strtolower(trim(explode("\t", $l)[0])) !== $email) $keep[] = $l;
  }
  file_put_contents($f, $keep ? implode("\n", $keep) . "\n" : '', LOCK_EX);
  cmp_log($dir, 'subscribed again ' . $email);
}

/* ------------------------------------------------------------ sign-up on the website (mail/subscribe.php) */

/**
 * The confirmed sign-ups of the website: [email => ['at' => date of the confirmation, 'book' => bool]].
 * subscribed.txt has one line per address: address, date and – once the contact has been written into the
 * Roundcube address book (cmp_sync_subscribed) – the word "book". It is the record of who signed up and when.
 */
function cmp_subscribed_rows(string $dir): array {
  $f = $dir . '/subscribed.txt';
  $rows = [];
  if (is_file($f)) foreach (file($f, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [] as $l) {
    $p = explode("\t", $l);
    $a = strtolower(trim($p[0]));
    if ($a !== '') $rows[$a] = ['at' => trim((string)($p[1] ?? '')), 'book' => trim((string)($p[2] ?? '')) === 'book'];
  }
  return $rows;
}

/** Addresses that signed up on the website and confirmed: [email => true]. */
function cmp_subscribed(string $dir): array {
  return array_fill_keys(array_keys(cmp_subscribed_rows($dir)), true);
}

/** Changes subscribed.txt under a lock: $change gets the rows and returns the new rows. */
function cmp_subscribed_update(string $dir, callable $change): void {
  $lock = fopen($dir . '/subscribed.lock', 'c');
  if ($lock) flock($lock, LOCK_EX);
  try {
    $rows = $change(cmp_subscribed_rows($dir));
    $out = '';
    foreach ($rows as $a => $r) $out .= $a . "\t" . $r['at'] . ($r['book'] ? "\tbook" : '') . "\n";
    file_put_contents($dir . '/subscribed.txt', $out, LOCK_EX);
  } finally {
    if ($lock) { flock($lock, LOCK_UN); fclose($lock); }
  }
}

/**
 * Adds a confirmed sign-up; a person who had unsubscribed receives the e-mails again. An address that signed up
 * before is looked up in the address book again at the next sync (the contact may have been deleted there since).
 */
function cmp_subscribe(string $dir, string $email): void {
  $email = strtolower(trim($email));
  if (isset(cmp_unsubscribed($dir)[$email])) cmp_resubscribe($dir, $email);
  $new = false;
  cmp_subscribed_update($dir, static function (array $rows) use ($email, &$new): array {
    if (!isset($rows[$email])) { $rows[$email] = ['at' => date('c'), 'book' => false]; $new = true; }
    else $rows[$email]['book'] = false;
    return $rows;
  });
  cmp_log($dir, ($new ? 'signed up ' : 'signed up again ') . $email);
}

/** The confirmation link of a sign-up; $day (Ymd) is the day it was asked for – the link expires. */
function cmp_subscribe_url(array $set, string $secret, string $email, string $day): string {
  return $set['baseUrl'] . '/subscribe.php?e=' . cmp_b64($email) . '&d=' . $day . '&t=' . cmp_token($secret, 'sub', strtolower($email), $day);
}

/**
 * Keeps the sign-up box from being used to flood somebody's mailbox with confirmation e-mails.
 * $keys: [kind => anonymous key], $max: [kind => allowed per hour, 'total' => allowed per hour in all].
 * Returns '' and counts the request when one more e-mail may be sent, else the kind that is over its limit.
 * The counts are kept for an hour in sign-up-limit.txt, as keys only – no address is written there.
 */
function cmp_signup_limit(string $dir, int $now, array $keys, array $max): string {
  $h = fopen($dir . '/sign-up-limit.txt', 'c+');
  if (!$h) return '';
  flock($h, LOCK_EX);
  $keep = []; $count = ['total' => 0];
  foreach (preg_split('~\r?\n~', (string)stream_get_contents($h)) ?: [] as $l) {
    $p = explode("\t", $l);
    if (count($p) !== 3 || (int)$p[0] <= $now - 3600 || (int)$p[0] > $now + 60) continue;
    $keep[] = $l;
    if ($p[1] === 'total') $count['total']++;
    elseif (isset($keys[$p[1]]) && hash_equals((string)$keys[$p[1]], $p[2])) $count[$p[1]] = ($count[$p[1]] ?? 0) + 1;
  }
  $over = '';
  foreach ($keys as $kind => $key) if (($count[$kind] ?? 0) >= (int)($max[$kind] ?? PHP_INT_MAX)) { $over = (string)$kind; break; }
  if ($over === '' && $count['total'] >= (int)($max['total'] ?? PHP_INT_MAX)) $over = 'total';
  if ($over === '') {
    foreach ($keys as $kind => $key) $keep[] = $now . "\t" . $kind . "\t" . $key;
    $keep[] = $now . "\ttotal\t-";
  }
  ftruncate($h, 0);
  rewind($h);
  fwrite($h, $keep ? implode("\n", $keep) . "\n" : '');
  fflush($h);
  flock($h, LOCK_UN);
  fclose($h);
  return $over;
}

/**
 * Writes people into the Roundcube address book (the SQLite file of the mailbox): a contact for every address that
 * is not there yet, and the membership of the given groups (made when missing). $people: [email => date of the
 * sign-up]. Returns the addresses that are in the address book afterwards. Throws when the file cannot be written
 * or does not look like a Roundcube address book – nothing is changed then.
 */
function cmp_roundcube_add(string $file, array $people, array $groups, string $mailbox): array {
  if (!class_exists('PDO') || !in_array('sqlite', PDO::getAvailableDrivers(), true)) throw new RuntimeException('PHP on this server has no pdo_sqlite.');
  if (!is_writable($file) || !is_writable(dirname($file))) throw new RuntimeException('the address book file ' . basename($file) . ' cannot be written');
  $db = new PDO('sqlite:' . $file, null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_TIMEOUT => 5]);
  $cols = [];
  foreach ($db->query('PRAGMA table_info(contacts)')->fetchAll(PDO::FETCH_ASSOC) as $c) $cols[strtolower((string)$c['name'])] = true;
  foreach (['contact_id', 'user_id', 'changed', 'del', 'name', 'email', 'firstname', 'surname', 'vcard', 'words'] as $need) {
    if (!isset($cols[$need])) throw new RuntimeException('unexpected Roundcube table "contacts" (no column ' . $need . ')');
  }
  $uid = null;                                           // the Roundcube user the address book belongs to
  try {
    $users = $db->query('SELECT user_id, username FROM users')->fetchAll(PDO::FETCH_ASSOC);
    foreach ($users as $u) if (strtolower((string)$u['username']) === strtolower($mailbox)) $uid = (int)$u['user_id'];
    if ($uid === null && count($users) === 1) $uid = (int)$users[0]['user_id'];
  } catch (Throwable $e) { $uid = null; }                // no table "users": taken from the contacts below
  if ($uid === null) {
    $r = $db->query('SELECT user_id FROM contacts GROUP BY user_id ORDER BY COUNT(*) DESC LIMIT 1')->fetchColumn();
    if ($r === false) $r = $db->query('SELECT user_id FROM contactgroups LIMIT 1')->fetchColumn();
    if ($r === false) throw new RuntimeException('the address book has no Roundcube user yet (open the webmail of ' . $mailbox . ' once)');
    $uid = (int)$r;
  }
  $done = [];
  $db->exec('BEGIN IMMEDIATE');
  try {
    $have = [];
    foreach ($db->query('SELECT contact_id, email FROM contacts WHERE del <> 1')->fetchAll(PDO::FETCH_ASSOC) as $r) {
      $a = cmp_first_address((string)$r['email']);
      if ($a !== '' && !isset($have[$a])) $have[$a] = (int)$r['contact_id'];
    }
    $nowSql = gmdate('Y-m-d H:i:s');
    $gids = [];
    $find = $db->prepare('SELECT contactgroup_id FROM contactgroups WHERE del <> 1 AND user_id = :u AND name = :n');
    foreach ($groups as $g) {
      $find->execute([':u' => $uid, ':n' => $g]);
      $id = $find->fetchColumn();
      $find->closeCursor();
      if ($id === false) {
        $db->prepare('INSERT INTO contactgroups (user_id, changed, del, name) VALUES (:u, :c, 0, :n)')->execute([':u' => $uid, ':c' => $nowSql, ':n' => $g]);
        $id = $db->lastInsertId();
      }
      $gids[] = (int)$id;
    }
    $ins = $db->prepare("INSERT INTO contacts (user_id, changed, del, name, email, firstname, surname, vcard, words) VALUES (:u, :c, 0, '', :e, '', '', :v, :w)");
    $mem = $db->prepare('INSERT OR IGNORE INTO contactgroupmembers (contactgroup_id, contact_id, created) VALUES (:g, :i, :c)');
    foreach ($people as $email => $at) {
      $email = strtolower(trim((string)$email));
      if (!filter_var($email, FILTER_VALIDATE_EMAIL)) continue;
      if (!isset($have[$email])) {
        $vcard = "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;;;;\r\nFN:" . $email . "\r\nEMAIL;TYPE=INTERNET:" . $email
          . "\r\nNOTE:Signed up on www.skaa.si and confirmed the address on " . substr((string)$at, 0, 10) . "\r\nEND:VCARD";
        $ins->execute([':u' => $uid, ':c' => $nowSql, ':e' => $email, ':v' => $vcard, ':w' => $email]);
        $have[$email] = (int)$db->lastInsertId();
      }
      foreach ($gids as $g) $mem->execute([':g' => $g, ':i' => $have[$email], ':c' => $nowSql]);
      $done[] = $email;
    }
    $db->exec('COMMIT');
  } catch (Throwable $e) {
    try { $db->exec('ROLLBACK'); } catch (Throwable $e2) { /* nothing was open */ }
    throw $e;
  }
  return $done;
}

/**
 * Keeps the address book up to date with the sign-ups of the website: every confirmed sign-up that is not yet in the
 * Roundcube address book is written into it, into the group CAMPAIGN_SIGNUP_GROUP (and the group of the setting
 * "group", when one is set) – so the address book is the one list the organisers see and edit. Called after every
 * confirmation (mail/subscribe.php) and at every tick (mail/campaign.php). When the address book cannot be written,
 * the sign-ups stay recipients from subscribed.txt and are tried again at the next tick.
 * Returns [number of sign-ups now in the address book, error text or null].
 */
function cmp_sync_subscribed(array $cfg, array $set, string $dir): array {
  $unsub = null;
  $todo = [];
  foreach (cmp_subscribed_rows($dir) as $a => $row) {
    if ($row['book']) continue;
    if ($unsub === null) $unsub = cmp_unsubscribed($dir);
    if (!isset($unsub[$a])) $todo[$a] = $row['at'];
  }
  if (!$todo) return [0, null];
  $mark = $dir . '/sign-up-sync.error';
  try {
    $db = cmp_address_book_file($cfg, $set);
    if ($db === '' || !is_file($db)) throw new RuntimeException('there is no address book file ' . $db);
    $groups = array_values(array_unique(array_filter([CAMPAIGN_SIGNUP_GROUP, (string)$set['group']], 'strlen')));
    $done = cmp_roundcube_add($db, $todo, $groups, (string)$set['addressBook']);
  } catch (Throwable $e) {
    $msg = $e->getMessage();                              // written to the log when it is new, and once a day after that
    if (!is_file($mark) || (string)file_get_contents($mark) !== $msg || time() - (int)filemtime($mark) > 86400) {
      file_put_contents($mark, $msg, LOCK_EX);
      cmp_log($dir, count($todo) . ' sign-up(s) are not in the address book yet (they receive the e-mails all the same): ' . $msg);
    }
    return [0, $msg];
  }
  @unlink($mark);
  if ($done) {
    cmp_subscribed_update($dir, static function (array $rows) use ($done): array {
      foreach ($done as $a) if (isset($rows[$a])) $rows[$a]['book'] = true;
      return $rows;
    });
    cmp_log($dir, 'address book: ' . count($done) . ' sign-up(s) written – ' . implode(', ', $done));
  }
  return [count($done), null];
}

/** Addresses in a "sent-<id>.txt" / "failed-<id>.txt" file: [email => number of lines]. */
function cmp_address_file(string $file): array {
  $set = [];
  if (is_file($file)) foreach (file($file, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [] as $l) {
    $a = strtolower(trim(explode("\t", $l)[0]));
    if ($a !== '') $set[$a] = ($set[$a] ?? 0) + 1;
  }
  return $set;
}

function cmp_b64(string $s): string { return rtrim(strtr(base64_encode($s), '+/', '-_'), '='); }
function cmp_unb64(string $s): string { return (string)base64_decode(strtr($s, '-_', '+/'), true); }

function cmp_unsubscribe_url(array $set, string $secret, string $email): string {
  return $set['baseUrl'] . '/unsubscribe.php?e=' . cmp_b64($email) . '&t=' . cmp_token($secret, 'unsub', strtolower($email));
}

function cmp_admin_url(array $set, string $secret, string $action, string $id = ''): string {
  return $set['baseUrl'] . '/campaign-control.php?a=' . $action . ($id !== '' ? '&id=' . rawurlencode($id) : '') . '&t=' . cmp_token($secret, 'admin', $action, $id);
}

/* ------------------------------------------------------------ SMTP (same way as mail/send.php) */

function cmp_smtp_candidates(array $cfg): array {
  $smtp = ($cfg['smtp'] ?? []) + ['host' => 'mail.skaa.si', 'port' => 465, 'secure' => 'ssl', 'verify' => true];
  $defaults = [
    ['host' => 'localhost', 'port' => 587, 'secure' => 'tls'],
    ['host' => 'localhost', 'port' => 465, 'secure' => 'ssl'],
    ['host' => 'localhost', 'port' => 25,  'secure' => 'tls'],
    ['host' => 'localhost', 'port' => 25,  'secure' => ''],
  ];
  $list = [$smtp];
  foreach ((array)($smtp['candidates'] ?? $defaults) as $d) {
    $d = $d + ['verify' => false];
    if ($d['host'] === $smtp['host'] && (int)$d['port'] === (int)$smtp['port']) continue;
    $list[] = $d;
  }
  return $list;
}

function cmp_describe(array $c): string { return $c['host'] . ':' . $c['port'] . ($c['secure'] ? ' ' . $c['secure'] : ' plain'); }

function cmp_account(array $cfg, array $set): array {
  $acc = $cfg['accounts'][$set['account']] ?? null;
  if (!is_array($acc) || empty($acc['user']) || !isset($acc['password'])) {
    throw new RuntimeException('V campaign-config.php manjka račun »' . $set['account'] . '« (accounts) z uporabnikom in geslom.');
  }
  if (stripos((string)$acc['password'], 'PASSWORD-OF') !== false || (string)$acc['password'] === '') {
    throw new RuntimeException('V campaign-config.php še ni vpisano geslo predala ' . $acc['user'] . '.');
  }
  return $acc + ['name' => 'SKAA 2027', 'replyTo' => 'info@skaa.si', 'replyToName' => 'SKAA 2027 secretariat'];
}

/** A mailer connected to the first SMTP candidate that accepts the login (the connection stays open for the whole run). */
function cmp_mailer(array $cfg, array $set): PHPMailer {
  require_once __DIR__ . '/PHPMailer/src/Exception.php';
  require_once __DIR__ . '/PHPMailer/src/PHPMailer.php';
  require_once __DIR__ . '/PHPMailer/src/SMTP.php';
  $acc = cmp_account($cfg, $set);
  $attempts = [];
  foreach (cmp_smtp_candidates($cfg) as $c) {
    try {
      $m = new PHPMailer(true);
      $m->isSMTP();
      $m->Host = (string)$c['host'];
      $m->Port = (int)$c['port'];
      $sec = strtolower((string)$c['secure']);
      $m->SMTPSecure = $sec === 'ssl' ? PHPMailer::ENCRYPTION_SMTPS : ($sec === 'tls' ? PHPMailer::ENCRYPTION_STARTTLS : '');
      $m->SMTPAutoTLS = $sec !== '';
      $m->SMTPAuth = true;
      $m->Username = (string)$acc['user'];
      $m->Password = (string)$acc['password'];
      $m->Timeout = 12;
      $m->SMTPKeepAlive = true;
      $m->CharSet = PHPMailer::CHARSET_UTF8;
      $m->Encoding = PHPMailer::ENCODING_QUOTED_PRINTABLE;
      if (empty($c['verify'])) {
        $m->SMTPOptions = ['ssl' => ['verify_peer' => false, 'verify_peer_name' => false, 'allow_self_signed' => true]];
      }
      if ($m->smtpConnect()) return $m;
      $attempts[] = cmp_describe($c) . ': ' . ($m->ErrorInfo ?: 'connection failed');
    } catch (Throwable $e) {
      $attempts[] = cmp_describe($c) . ': ' . $e->getMessage();
    }
  }
  throw new RuntimeException('Ni povezave s poštnim strežnikom – ' . implode(' | ', $attempts));
}

/** Sends one message through an open mailer. $headers: extra headers [name => value]. */
function cmp_send(PHPMailer $m, array $acc, string $to, string $subject, string $html, string $text, array $headers = []): void {
  $m->clearAllRecipients();
  $m->clearReplyTos();
  $m->clearCustomHeaders();
  $m->clearAttachments();
  $m->setFrom((string)($acc['address'] ?? $acc['user']), (string)$acc['name']);
  $m->Sender = (string)$acc['user'];                    // envelope sender – undeliverable mail returns to the mailbox
  if (!empty($acc['replyTo'])) $m->addReplyTo((string)$acc['replyTo'], (string)$acc['replyToName']);
  $m->addAddress($to);
  $m->Subject = $subject;
  $m->isHTML(true);
  $m->Body = $html;
  $m->AltBody = $text !== '' ? $text : trim(html_entity_decode(strip_tags(preg_replace('~<(style|head)\b.*?</\1>~is', '', $html)), ENT_QUOTES | ENT_HTML5, 'UTF-8'));
  foreach ($headers as $k => $v) $m->addCustomHeader($k, $v);
  $m->send();
}

/* ------------------------------------------------------------ e-mails to the organisers (Slovenian) */

function cmp_h(string $s): string { return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'); }

function cmp_sl_date(DateTimeImmutable $d, bool $time = true): string {
  $days = ['nedeljo', 'ponedeljek', 'torek', 'sredo', 'četrtek', 'petek', 'soboto'];
  return $days[(int)$d->format('w')] . ', ' . $d->format('j. n. Y') . ($time ? ' ob ' . $d->format('H:i') : '');
}

function cmp_button(string $url, string $label, string $bg = '#2a8a99'): string {
  return '<a href="' . cmp_h($url) . '" style="display:inline-block;background:' . $bg . ';color:#ffffff;font-family:Arial,Helvetica,sans-serif;font-size:14px;font-weight:bold;'
    . 'text-decoration:none;padding:10px 18px;border-radius:999px;margin:4px 8px 4px 0">' . cmp_h($label) . '</a>';
}

/** A plain organisers' e-mail: title, paragraphs (HTML), buttons. */
function cmp_admin_html(string $title, string $bodyHtml): string {
  return '<!DOCTYPE html><html lang="sl"><head><meta charset="utf-8"></head><body style="margin:0;padding:0;background:#f3fafb">'
    . '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f3fafb"><tr><td align="center" style="padding:20px 12px">'
    . '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:640px;background:#ffffff;border:1px solid #b9dde3;border-radius:12px">'
    . '<tr><td style="padding:22px 26px;font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1b3338">'
    . '<div style="font-size:11px;font-weight:bold;letter-spacing:1.5px;text-transform:uppercase;color:#2a8a99">SKAA 2027 · samodejna pošta</div>'
    . '<div style="font-size:21px;font-weight:bold;color:#1f4a52;margin:4px 0 12px">' . cmp_h($title) . '</div>'
    . $bodyHtml
    . '</td></tr></table></td></tr></table></body></html>';
}

/** Sends an e-mail to all organisers; returns the number sent. Errors are logged, not thrown. */
function cmp_notify(array $cfg, array $set, string $dir, string $subject, string $html, ?PHPMailer $m = null): int {
  $n = 0;
  try {
    $own = $m === null;
    if ($own) $m = cmp_mailer($cfg, $set);
    $acc = cmp_account($cfg, $set);
    foreach ($set['admins'] as $a) {
      try {
        cmp_send($m, $acc, $a, $subject, $html, '', ['X-SKAA-Campaign' => 'organisers', 'Auto-Submitted' => 'auto-generated']);
        $n++;
      } catch (Throwable $e) {
        cmp_log($dir, 'organisers mail to ' . $a . ' failed: ' . $e->getMessage());
      }
    }
    if ($own) $m->smtpClose();
  } catch (Throwable $e) {
    cmp_log($dir, 'organisers mail "' . $subject . '" failed: ' . $e->getMessage());
  }
  return $n;
}

/** The preview: the e-mail itself with a note for the organisers on top. */
function cmp_preview_html(string $html, string $noteHtml): string {
  $box = '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#fff8d6;border-bottom:2px solid #e2c84a">'
    . '<tr><td align="center" style="padding:14px 12px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px">'
    . '<tr><td style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#3a3200">' . $noteHtml . '</td></tr></table></td></tr></table>';
  $out = preg_replace('~(<body\b[^>]*>)~i', '$1' . str_replace('$', '\$', $box), $html, 1, $count);
  return $count ? (string)$out : $box . $html;
}

/** A small page for the links (control and unsubscribe). */
function cmp_page(string $title, string $bodyHtml, string $lang = 'sl'): void {
  header('Content-Type: text/html; charset=utf-8');
  header('Cache-Control: no-store');
  header('X-Robots-Tag: noindex, nofollow');
  header('Referrer-Policy: no-referrer');
  echo '<!DOCTYPE html><html lang="' . $lang . '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    . '<meta name="robots" content="noindex,nofollow"><title>' . cmp_h($title) . '</title>'
    . '<style>body{margin:0;background:#f3fafb;font-family:Arial,Helvetica,sans-serif;color:#1b3338;line-height:1.55}'
    . '.card{max-width:760px;margin:32px auto;background:#fff;border:1px solid #b9dde3;border-radius:12px;padding:26px 28px}'
    . 'h1{font-size:23px;color:#1f4a52;margin:4px 0 14px}.eyebrow{font-size:11px;font-weight:bold;letter-spacing:1.5px;text-transform:uppercase;color:#2a8a99}'
    . 'button,.btn{display:inline-block;background:#2a8a99;color:#fff;font-size:15px;font-weight:bold;border:0;border-radius:999px;padding:11px 22px;margin:4px 8px 4px 0;cursor:pointer;text-decoration:none}'
    . '.btn.ghost,button.ghost{background:#fff;color:#1f4a52;border:2px solid #1f4a52}.btn.red,button.red{background:#b3261e}'
    . 'table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid #b9dde3;padding:8px 6px;text-align:left;vertical-align:top}'
    . 'th{font-size:11px;letter-spacing:1px;text-transform:uppercase;color:#527178}.muted{color:#527178;font-size:13px}'
    . '.warn{background:#fff8d6;border:1px solid #e2c84a;border-radius:8px;padding:10px 14px;margin:12px 0}.ok{background:#e7f6ec;border:1px solid #9bd0ae;border-radius:8px;padding:10px 14px;margin:12px 0}'
    . 'form{display:inline}a{color:#2a8a99}</style></head><body><div class="card"><div class="eyebrow">SKAA 2027</div><h1>' . cmp_h($title) . '</h1>'
    . $bodyHtml . '</div></body></html>';
}
