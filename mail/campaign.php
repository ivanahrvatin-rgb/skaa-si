<?php
/**
 * SKAA 2027 – scheduled promotional e-mails: the "tick"  (version 1.0, 21 December 2026)
 * ------------------------------------------------------------------
 * Called every 15 minutes by a cron job (cPanel → Cron Jobs):
 *     curl -fsS -m 120 "https://www.skaa.si/mail/campaign.php?tick=1" >/dev/null 2>&1
 * (or from the command line:  php mail/campaign.php)
 *
 * Every call does only what is due: the set-up e-mail, a preview 3 days before a date, the next batch of an
 * e-mail that is being sent, the report when it is finished. Calling it more often or by somebody else changes
 * nothing – what is sent and when is fixed by mail/campaigns/schedule.json and the organisers' links.
 * The answer is a short JSON status without addresses. Everything else: see mail/campaign-lib.php.
 */

declare(strict_types=1);

require __DIR__ . '/campaign-lib.php';

$CLI = PHP_SAPI === 'cli';

function tick_answer(array $a): void {
  global $CLI;
  if (!$CLI) {
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    header('X-Robots-Tag: noindex');
  }
  echo json_encode($a, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
  exit;
}

$cfg = cmp_load_config();
if (!$cfg) tick_answer(['ok' => true, 'campaign' => 'not configured (no campaign-config.php)']);
$set = cmp_settings($cfg);
if (!$set) tick_answer(['ok' => true, 'campaign' => 'not configured (no "campaign" section – see mail/campaign-config.example.php)']);
if (!$CLI && !isset($_GET['tick'])) tick_answer(['ok' => true, 'campaign' => 'SKAA 2027 scheduled e-mails', 'version' => CAMPAIGN_VERSION]);
if (!$set['enabled']) tick_answer(['ok' => true, 'campaign' => 'disabled in campaign-config.php']);

try {
  $dir = cmp_data_dir($cfg);
} catch (Throwable $e) {
  tick_answer(['ok' => false, 'error' => 'data folder']);
}
$lock = cmp_lock($dir);
if (!$lock) tick_answer(['ok' => true, 'did' => ['busy – another run is working']]);

// web calls: at most one run per 45 seconds
$mark = $dir . '/tick';
if (!$CLI && empty($set['fakeNow']) && is_file($mark) && time() - (int)filemtime($mark) < 45) tick_answer(['ok' => true, 'did' => ['too soon']]);
@touch($mark);
@set_time_limit(150);
ignore_user_abort(true);

try { cmp_sync_subscribed($cfg, $set, $dir); }           // sign-ups of the website → the Roundcube address book
catch (Throwable $e) { cmp_log($dir, 'sign-up sync failed: ' . $e->getMessage()); }

try {
  $did = campaign_tick($cfg, $set, $dir);
  tick_answer(['ok' => true, 'did' => $did]);
} catch (Throwable $e) {
  cmp_log($dir, 'tick failed: ' . $e->getMessage());
  tick_answer(['ok' => false, 'error' => 'see campaign.log']);
}

/* ------------------------------------------------------------ the run */

function campaign_tick(array $cfg, array $set, string $dir): array {
  $did = [];
  $secret = cmp_secret($dir);
  $state = cmp_state_load($dir);
  $now = cmp_now($set);

  if (is_file($dir . '/STOP')) return ['stopped by the organisers'];
  if (!$set['admins']) { cmp_log($dir, 'no organisers address (campaign → admins) – nothing is done'); return ['no admins in campaign-config.php']; }

  /* 1. set-up e-mail, until the organisers activate the sending */
  if (empty($state['activated'])) {
    $last = $state['setup']['last'] ? new DateTimeImmutable((string)$state['setup']['last']) : null;
    if ((int)$state['setup']['count'] < 5 && (!$last || $now->getTimestamp() - $last->getTimestamp() >= 86400)) {
      if (campaign_setup_mail($cfg, $set, $dir, $secret, $state, $now)) {
        $state['setup'] = ['count' => (int)$state['setup']['count'] + 1, 'last' => $now->format('c')];
        cmp_state_save($dir, $state);
        $did[] = 'set-up e-mail';
      } else {
        $did[] = 'set-up e-mail could not be sent – check the password of the mailbox in campaign-config.php (details: ~/skaa-mail/campaign/campaign.log)';
      }
    } else {
      $did[] = 'waiting for activation';
    }
    return $did;
  }

  /* 2. the schedule */
  $recips = null;
  $load = static function () use (&$recips, $cfg, $set, $dir) {
    if ($recips === null) $recips = cmp_recipients($cfg, $set, $dir);
    return $recips;
  };

  foreach (cmp_schedule() as $c) {
    $id = (string)$c['id'];
    $st = cmp_campaign_state($state, $id);
    if ($st['status'] === 'done' || $st['status'] === 'skipped') continue;

    $sendAt = cmp_due_time($c, $state);
    $previewAt = $sendAt->modify('-' . (int)$set['previewDays'] . ' days');
    if ($now < $previewAt) break;                                   // sorted by date: nothing later is due either
    $tooLate = $sendAt->modify('+' . (int)$set['maxDelayDays'] . ' days');

    /* 2a. preview */
    if (empty($st['previewAt'])) {
      if ($now > $tooLate) {                                        // found long after its date (e.g. sending was activated late)
        $st['status'] = 'skipped';
        $state['campaigns'][$id] = $st; cmp_state_save($dir, $state);
        cmp_log($dir, 'skipped ' . $id . ' – its date passed before a preview could be sent');
        $did[] = 'skipped:' . $id;
        continue;
      }
      $r = $load();
      $changed = cmp_changed_sources($c, $state);
      if (!campaign_preview_mail($cfg, $set, $dir, $secret, $c, $sendAt, $r, $changed)) { $did[] = 'preview failed:' . $id; return $did; }
      $st['previewAt'] = $now->format('c');
      if ($changed) { $st['hold'] = 'site'; $st['holdNote'] = implode('; ', array_column($changed, 'label')); }
      $state['campaigns'][$id] = $st; cmp_state_save($dir, $state);
      cmp_log($dir, 'preview ' . $id . ($changed ? ' – on hold, website changed: ' . $st['holdNote'] : ''));
      $did[] = 'preview:' . $id;
      continue;
    }

    /* 2b. not before its time, and not sooner than minPreviewHours after the preview –
           unless the organisers chose "Pošlji zdaj" (send now) in the preview or on the status page */
    $earliest = (new DateTimeImmutable((string)$st['previewAt']))->modify('+' . (int)$set['minPreviewHours'] . ' hours');
    if (empty($st['sendNow']) && ($now < $sendAt || $now < $earliest)) continue;

    /* 2c. on hold: waits for the organisers; after maxDelayDays it is closed for good */
    if (!empty($st['hold'])) {
      if ($now > $tooLate) $did[] = campaign_close($cfg, $set, $dir, $secret, $state, $c, $st, $sendAt, 'je bilo zadržano dlje kot ' . (int)$set['maxDelayDays'] . ' dni po predvidenem datumu');
      continue;
    }

    /* 2c'. messages leave only during the sending hours */
    $hm = $now->format('H:i');
    if ($hm < (string)$set['sendFrom'] || $hm >= (string)$set['sendUntil']) { $did[] = 'outside sending hours'; return $did; }

    /* 2c''. a sending that could not be finished in good time (stopped, no address book …) is not continued weeks later */
    if ($st['status'] === 'sending' && $now > $tooLate->modify('+3 days')) {
      $did[] = campaign_close($cfg, $set, $dir, $secret, $state, $c, $st, $sendAt, 'se ni moglo dokončati v ' . ((int)$set['maxDelayDays'] + 3) . ' dneh po predvidenem datumu');
      continue;
    }

    /* 2d. start */
    if ($st['status'] === 'pending') {
      if ($now > $tooLate) {
        $did[] = campaign_close($cfg, $set, $dir, $secret, $state, $c, $st, $sendAt, 'se v ' . (int)$set['maxDelayDays'] . ' dneh po predvidenem datumu ni moglo začeti pošiljati');
        continue;
      }
      $changed = cmp_changed_sources($c, $state);                   // the website may have changed since the preview
      if ($changed) {
        $st['hold'] = 'site'; $st['holdNote'] = implode('; ', array_column($changed, 'label'));
        $state['campaigns'][$id] = $st; cmp_state_save($dir, $state);
        campaign_simple_mail($cfg, $set, $dir, 'Sporočilo zadržano – spletna stran se je spremenila: ' . $c['subject'], campaign_changed_html($set, $secret, $c, $changed));
        cmp_log($dir, 'hold ' . $id . ' – website changed: ' . $st['holdNote']);
        $did[] = 'hold:' . $id;
        continue;
      }
      $st['status'] = 'sending';
      $st['startedAt'] = $now->format('c');
      $state['campaigns'][$id] = $st; cmp_state_save($dir, $state);
      cmp_log($dir, 'start ' . $id);
    }

    /* 2e. send the next batch; only one e-mail is sent at a time */
    $did[] = campaign_batch($cfg, $set, $dir, $secret, $state, $c, $now, $load());
    return $did;
  }
  return $did ?: ['nothing due'];
}

/* ------------------------------------------------------------ an e-mail that is given up */

/** Closes an e-mail that will not be sent (any more) and tells the organisers. Not started → "skipped"; partly sent → "done", marked partial. */
function campaign_close(array $cfg, array $set, string $dir, string $secret, array &$state, array $c, array $st, DateTimeImmutable $sendAt, string $why): string {
  $id = (string)$c['id'];
  $partial = $st['status'] === 'sending' && (int)$st['sent'] > 0;
  $st['status'] = $partial ? 'done' : 'skipped';
  if ($partial) { $st['partial'] = true; $st['doneAt'] = cmp_now($set)->format('c'); }
  $st['hold'] = null;
  $state['campaigns'][$id] = $st;
  cmp_state_save($dir, $state);
  campaign_simple_mail($cfg, $set, $dir, ($partial ? 'Pošiljanje prekinjeno: ' : 'Sporočilo ni bilo poslano: ') . $c['subject'],
    '<p>Sporočilo <b>' . cmp_h((string)$c['subject']) . '</b> (' . cmp_h(cmp_sl_date($sendAt)) . ') ' . cmp_h($why) . ', zato '
    . ($partial ? 'se pošiljanje ne bo nadaljevalo. Prejelo ga je ' . (int)$st['sent'] . ' naslovnikov.' : 'je preskočeno in ne bo poslano.') . '</p>'
    . '<p>' . cmp_button(cmp_admin_url($set, $secret, 'status'), 'Stanje in razpored') . '</p>');
  cmp_log($dir, ($partial ? 'closed (partly sent) ' : 'skipped ') . $id . ' – ' . $why);
  return ($partial ? 'closed:' : 'skipped:') . $id;
}

/* ------------------------------------------------------------ one batch */

function campaign_batch(array $cfg, array $set, string $dir, string $secret, array &$state, array $c, DateTimeImmutable $now, array $r): string {
  $id = (string)$c['id'];
  $st = cmp_campaign_state($state, $id);

  if ($r['error'] !== null) { campaign_error_mail($cfg, $set, $dir, $state, $now, $r['error']); return 'address book error'; }
  if (!$r['list'])          { campaign_error_mail($cfg, $set, $dir, $state, $now, 'Adresar je prazen (' . $r['source'] . ').'); return 'address book empty'; }

  $hm = $now->format('H:i');
  if ($hm < (string)$set['sendFrom'] || $hm >= (string)$set['sendUntil']) return 'outside sending hours';

  $unsub = cmp_unsubscribed($dir);
  $sentFile = $dir . '/sent-' . $id . '.txt';
  $failFile = $dir . '/failed-' . $id . '.txt';
  $sent = cmp_address_file($sentFile);
  $failed = cmp_address_file($failFile);
  $todo = [];
  foreach ($r['list'] as $email => $name) {
    if (isset($unsub[$email]) || isset($sent[$email]) || ($failed[$email] ?? 0) >= 2) continue;
    $todo[] = $email;
  }

  if ($todo) {
    $ts = $now->getTimestamp();
    $state['recent'] = array_values(array_filter((array)$state['recent'], static fn($t) => $t > $ts - 3600 && $t <= $ts));
    $allowed = min((int)$set['perRun'], (int)$set['perHour'] - count($state['recent']));
    if ($allowed <= 0) return 'hourly limit reached';

    try {
      $m = cmp_mailer($cfg, $set);
      $acc = cmp_account($cfg, $set);
      $html = cmp_campaign_html($c);
      $text = cmp_campaign_text($c);
    } catch (Throwable $e) {
      campaign_error_mail($cfg, $set, $dir, $state, $now, $e->getMessage());
      return 'cannot send (see campaign.log)';
    }

    $start = microtime(true);
    $n = 0; $bad = 0;
    foreach (array_slice($todo, 0, $allowed) as $email) {
      if (microtime(true) - $start > 25) break;                     // a web call must end in good time
      $url = cmp_unsubscribe_url($set, $secret, $email);
      try {
        cmp_send($m, $acc, $email, (string)$c['subject'],
          str_replace('{{UNSUBSCRIBE_URL}}', cmp_h($url), $html),
          str_replace('{{UNSUBSCRIBE_URL}}', $url, $text),
          ['List-Unsubscribe' => '<' . $url . '>, <mailto:' . $set['unsubscribeMail'] . '?subject=unsubscribe>',
           'List-Unsubscribe-Post' => 'List-Unsubscribe=One-Click',
           'Precedence' => 'bulk',
           'X-Auto-Response-Suppress' => 'All',
           'X-SKAA-Campaign' => $id]);
        file_put_contents($sentFile, $email . "\t" . $now->format('c') . "\n", FILE_APPEND | LOCK_EX);
        $st['sent']++; $n++; $bad = 0;
        $state['recent'][] = $ts;
      } catch (Throwable $e) {
        file_put_contents($failFile, $email . "\t" . $now->format('c') . "\t" . preg_replace('~\s+~', ' ', $e->getMessage()) . "\n", FILE_APPEND | LOCK_EX);
        $st['failed']++; $bad++;
        cmp_log($dir, 'failed ' . $id . ' → ' . $email . ': ' . $e->getMessage());
        if ($bad >= 5) { cmp_log($dir, 'batch of ' . $id . ' stopped after 5 failures in a row'); break; }
        try { $m->smtpClose(); $m = cmp_mailer($cfg, $set); } catch (Throwable $e2) { break; }   // the server may have closed the connection
      }
      if ($n % 5 === 0) { $state['campaigns'][$id] = $st; cmp_state_save($dir, $state); }
    }
    try { $m->smtpClose(); } catch (Throwable $e) {}
    $state['campaigns'][$id] = $st;
    cmp_state_save($dir, $state);
    cmp_log($dir, 'batch ' . $id . ': ' . $n . ' sent');

    // anything left?
    $sent = cmp_address_file($sentFile);
    $failed = cmp_address_file($failFile);
    $left = 0;
    foreach ($r['list'] as $email => $name) {
      if (isset($unsub[$email]) || isset($sent[$email]) || ($failed[$email] ?? 0) >= 2) continue;
      $left++;
    }
    if ($left > 0) return 'sent:' . $n . ' left:' . $left;
  }

  /* finished */
  $st['status'] = 'done';
  $st['doneAt'] = $now->format('c');
  $state['campaigns'][$id] = $st;
  cmp_state_save($dir, $state);

  $failedTwice = array_keys(array_filter($failed, static fn($k) => $k >= 2));
  $skipped = 0;
  foreach ($r['list'] as $email => $name) if (isset($unsub[$email])) $skipped++;
  $body = '<p>Sporočilo <b>' . cmp_h((string)$c['subject']) . '</b> je poslano.</p>'
    . '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="font-size:15px;margin:6px 0 12px">'
    . '<tr><td style="padding:3px 14px 3px 0">Poslano</td><td><b>' . count($sent) . '</b></td></tr>'
    . '<tr><td style="padding:3px 14px 3px 0">Preskočeni, ker so se odjavili</td><td><b>' . $skipped . '</b></td></tr>'
    . '<tr><td style="padding:3px 14px 3px 0">Neuspešno</td><td><b>' . count($failedTwice) . '</b></td></tr></table>';
  if ($failedTwice) {
    $body .= '<p>Naslovi, na katere sporočila ni bilo mogoče poslati (preverite jih v adresarju):<br>' . cmp_h(implode(', ', array_slice($failedTwice, 0, 60))) . (count($failedTwice) > 60 ? ' …' : '') . '</p>';
  }
  $body .= '<p>Zavrnjena sporočila (neobstoječi naslovi, polni predali) se vračajo v predal ' . cmp_h((string)$set['addressBook']) . ' – preglejte ga in take naslove odstranite iz adresarja.</p>'
    . '<p>' . cmp_button(cmp_admin_url($set, $secret, 'status'), 'Stanje in razpored') . '</p>';
  campaign_simple_mail($cfg, $set, $dir, 'Poslano: ' . $c['subject'], $body);
  cmp_log($dir, 'done ' . $id . ': ' . count($sent) . ' sent, ' . count($failedTwice) . ' failed, ' . $skipped . ' unsubscribed');
  return 'done:' . $id;
}

/* ------------------------------------------------------------ e-mails to the organisers */

function campaign_simple_mail(array $cfg, array $set, string $dir, string $title, string $bodyHtml): bool {
  return cmp_notify($cfg, $set, $dir, '[SKAA pošta] ' . $title, cmp_admin_html($title, $bodyHtml)) > 0;
}

/** Problems (address book, mail server) – at most one e-mail in 24 hours. */
function campaign_error_mail(array $cfg, array $set, string $dir, array &$state, DateTimeImmutable $now, string $text): void {
  cmp_log($dir, 'problem: ' . $text);
  $last = !empty($state['errors']['last']) ? new DateTimeImmutable((string)$state['errors']['last']) : null;
  if ($last && $now->getTimestamp() - $last->getTimestamp() < 86400) return;
  $state['errors'] = ['last' => $now->format('c'), 'text' => $text];
  cmp_state_save($dir, $state);
  $secret = cmp_secret($dir);
  campaign_simple_mail($cfg, $set, $dir, 'Pošiljanje čaka – potrebna je vaša pomoč',
    '<p>Samodejno pošiljanje se je ustavilo zaradi težave:</p><p style="background:#fff8d6;border:1px solid #e2c84a;border-radius:8px;padding:10px 14px">' . cmp_h($text) . '</p>'
    . '<p>Ko bo težava odpravljena, se pošiljanje nadaljuje samo. To obvestilo pride največ enkrat na dan.</p>'
    . '<p>' . cmp_button(cmp_admin_url($set, $secret, 'status'), 'Stanje in razpored') . '</p>');
}

function campaign_changed_html(array $set, string $secret, array $c, array $changed): string {
  return '<p>Sporočilo <b>' . cmp_h((string)$c['subject']) . '</b> je <b>zadržano</b>, ker se je spletna stran od priprave tega sporočila spremenila:</p>'
    . '<ul>' . implode('', array_map(static fn($x) => '<li>' . cmp_h($x['label']) . '</li>', $changed)) . '</ul>'
    . '<p>Sporočilo je treba uskladiti s stranjo (v pogovoru s Claudom: »posodobi promocijska sporočila«) in spremembo objaviti. '
    . 'Če sprememba na vsebino sporočila ne vpliva, ga lahko pošljete takšnega, kot je.</p>'
    . '<p>' . cmp_button(cmp_admin_url($set, $secret, 'release', (string)$c['id']), 'Pošlji vseeno') . cmp_button(cmp_admin_url($set, $secret, 'status'), 'Stanje in razpored', '#1f4a52') . '</p>';
}

function campaign_preview_mail(array $cfg, array $set, string $dir, string $secret, array $c, DateTimeImmutable $sendAt, array $r, array $changed): bool {
  try {
    $html = cmp_campaign_html($c);
  } catch (Throwable $e) {
    cmp_log($dir, 'preview of ' . $c['id'] . ' failed: ' . $e->getMessage());
    return false;
  }
  $unsub = cmp_unsubscribed($dir);
  $n = 0;
  foreach ($r['list'] as $email => $name) if (!isset($unsub[$email])) $n++;
  $soonest = cmp_now($set)->modify('+' . (int)$set['minPreviewHours'] . ' hours');      // an e-mail whose date is here already waits minPreviewHours
  $when = $sendAt > $soonest ? $sendAt : $soonest;
  $note = '<b>PREDOGLED.</b> To sporočilo bo v ' . cmp_h(cmp_sl_date($when)) . ' samodejno poslano '
    . ($r['error'] === null ? '<b>' . $n . '</b> prejemnikom (' . cmp_h($r['source']) . ').' : 'prejemnikom iz adresarja.')
    . ' Če je vse v redu, ni treba storiti ničesar.';
  if ($r['error'] !== null) $note .= '<br><b>Opozorilo:</b> ' . cmp_h($r['error']);
  if ($changed) {
    $note .= '<br><br><b>ZADRŽANO – spletna stran se je od priprave tega sporočila spremenila</b> (' . cmp_h(implode('; ', array_column($changed, 'label')))
      . '). Sporočilo ne bo poslano, dokler ni usklajeno s stranjo ali dokler ne izberete »Pošlji vseeno«.<br>'
      . cmp_button(cmp_admin_url($set, $secret, 'release', (string)$c['id']), 'Pošlji vseeno');
  } else {
    $note .= ' Če ga želite poslati prej, izberite »Pošlji zdaj«.<br>'
      . cmp_button(cmp_admin_url($set, $secret, 'now', (string)$c['id']), 'Pošlji zdaj')
      . cmp_button(cmp_admin_url($set, $secret, 'hold', (string)$c['id']), 'Ustavi to sporočilo', '#b3261e');
  }
  $note .= cmp_button(cmp_admin_url($set, $secret, 'status'), 'Stanje in razpored', '#1f4a52');
  $html = str_replace('{{UNSUBSCRIBE_URL}}', cmp_h($set['baseUrl'] . '/unsubscribe.php?preview=1'), cmp_preview_html($html, $note));
  return cmp_notify($cfg, $set, $dir, '[SKAA pošta] Predogled: ' . $c['subject'] . ' (' . $sendAt->format('j. n. Y') . ')', $html) > 0;
}

function campaign_setup_mail(array $cfg, array $set, string $dir, string $secret, array $state, DateTimeImmutable $now): bool {
  $r = cmp_recipients($cfg, $set, $dir);
  $unsub = cmp_unsubscribed($dir);
  $acc = $cfg['accounts'][$set['account']] ?? [];
  $rows = '';
  foreach (cmp_schedule() as $c) {
    $d = cmp_send_time($c);
    $rows .= '<tr><td style="padding:4px 12px 4px 0;white-space:nowrap;vertical-align:top">' . (!empty($c['fromActivation']) && $now > $d ? 'po aktivaciji' : $d->format('j. n. Y')) . '</td><td style="padding:4px 0">' . cmp_h((string)$c['subject']) . '</td></tr>';
  }
  $sample = [];
  foreach (array_slice(array_keys($r['list']), 0, 4) as $a) {
    [$l, $dmn] = explode('@', $a, 2);
    $sample[] = substr($l, 0, 2) . '…@' . $dmn;
  }
  $body = '<p>Program za samodejno pošiljanje promocijskih sporočil je nameščen. <b>Dokler ga ne aktivirate, ne pošlje ničesar.</b> Prosim, preverite:</p>'
    . '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="font-size:15px;margin:6px 0 12px">'
    . '<tr><td style="padding:4px 14px 4px 0;vertical-align:top">Pošiljatelj</td><td><b>' . cmp_h((string)($acc['name'] ?? '') . ' <' . (string)($acc['user'] ?? '') . '>') . '</b>, odgovori gredo na ' . cmp_h((string)($acc['replyTo'] ?? 'info@skaa.si')) . '</td></tr>'
    . '<tr><td style="padding:4px 14px 4px 0;vertical-align:top">Prejemniki</td><td>' . ($r['error'] === null
        ? '<b>' . count($r['list']) . '</b> naslovov – ' . cmp_h($r['source']) . ($sample ? '<br><span style="color:#527178">na primer: ' . cmp_h(implode(', ', $sample)) . '</span>' : '')
        : '<b style="color:#b3261e">' . cmp_h($r['error']) . '</b>') . '</td></tr>'
    . '<tr><td style="padding:4px 14px 4px 0;vertical-align:top">Odjavljeni</td><td>' . count($unsub) . '</td></tr>'
    . '<tr><td style="padding:4px 14px 4px 0;vertical-align:top">Hitrost</td><td>največ ' . (int)$set['perHour'] . ' sporočil na uro, med ' . cmp_h((string)$set['sendFrom']) . ' in ' . cmp_h((string)$set['sendUntil']) . '</td></tr>'
    . '</table>'
    . '<p><b>Razpored</b> (vsako sporočilo dobite ' . (int)$set['previewDays'] . ' dni prej v predogled, z gumbom za ustavitev):</p>'
    . '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="font-size:14px;margin:0 0 14px">' . $rows . '</table>'
    . '<p>Adresar se prebere vsakič znova: kogar dodate, bo naslednje sporočilo dobil; kogar izbrišete ali se odjavi, ga ne bo več.</p>'
    . '<p>' . cmp_button(cmp_admin_url($set, $secret, 'activate'), 'Aktiviraj samodejno pošiljanje') . cmp_button(cmp_admin_url($set, $secret, 'status'), 'Stanje in razpored', '#1f4a52') . '</p>'
    . '<p style="color:#527178;font-size:13px">To sporočilo pride največ petkrat, enkrat na dan, dokler pošiljanje ni aktivirano. Povezave v njem so namenjene samo organizatorjem – ne posredujte jih naprej.</p>';
  return campaign_simple_mail($cfg, $set, $dir, 'Nastavitev samodejnega pošiljanja', $body);
}
