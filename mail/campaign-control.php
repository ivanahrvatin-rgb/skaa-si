<?php
/**
 * SKAA 2027 – scheduled promotional e-mails: the organisers' links  (version 1.0, 21 December 2026)
 * ------------------------------------------------------------------
 * Opened from the e-mails the system sends to the organisers (set-up, previews, reports):
 *   a=status              the schedule and what has been sent
 *   a=activate            allow the system to send (once, after the set-up e-mail)
 *   a=hold&id=…           do not send this e-mail until it is released
 *   a=now&id=…            send this e-mail at the next run instead of waiting for its date (only after its preview)
 *   a=release&id=…        send it after all (also accepts the changed website pages it was held for)
 *   a=stop / a=resume     stop / continue everything
 *   a=test&id=…           send this e-mail to the organisers now, as a test
 * Every link is signed (t=…) with the key in ~/skaa-mail/campaign/secret.key. Links that change something
 * first show a page with a button, so that a mail scanner that only "opens" links cannot trigger them.
 */

declare(strict_types=1);

require __DIR__ . '/campaign-lib.php';

$cfg = cmp_load_config();
$set = $cfg ? cmp_settings($cfg) : null;
if (!$cfg || !$set) { http_response_code(404); cmp_page('Ni nastavljeno', '<p>Samodejno pošiljanje na tem strežniku še ni nastavljeno.</p>'); exit; }
try { $dir = cmp_data_dir($cfg); } catch (Throwable $e) { http_response_code(500); cmp_page('Napaka', '<p>Delovna mapa ni dostopna.</p>'); exit; }
$secret = cmp_secret($dir);

$a  = (string)($_REQUEST['a'] ?? '');
$id = (string)($_REQUEST['id'] ?? '');
$t  = (string)($_REQUEST['t'] ?? '');
$actions = ['status', 'activate', 'hold', 'release', 'now', 'stop', 'resume', 'test'];
if (!in_array($a, $actions, true) || !hash_equals(cmp_token($secret, 'admin', $a, $id), $t)) {
  usleep(300000);
  http_response_code(403);
  cmp_page('Povezava ni veljavna', '<p>Ta povezava ni veljavna. Uporabite povezavo iz zadnjega sporočila sistema SKAA pošta.</p>');
  exit;
}
$campaign = $id !== '' ? cmp_find_campaign($id) : null;
if (in_array($a, ['hold', 'release', 'now', 'test'], true) && !$campaign) { http_response_code(404); cmp_page('Sporočila ni v razporedu', '<p>Tega sporočila ni več v razporedu.</p>'); exit; }

$statusLink = '<p><a class="btn ghost" href="' . cmp_h(cmp_admin_url($set, $secret, 'status')) . '">Stanje in razpored</a></p>';

/* ------------------------------------------------------------ status */

if ($a === 'status') {
  $state = cmp_state_load($dir);
  $now = cmp_now($set);
  $r = cmp_recipients($cfg, $set, $dir);
  $unsub = cmp_unsubscribed($dir);
  $stopped = is_file($dir . '/STOP');
  $html = '';
  if ($stopped) $html .= '<div class="warn"><b>Vse pošiljanje je ustavljeno.</b> <a class="btn" href="' . cmp_h(cmp_admin_url($set, $secret, 'resume')) . '">Nadaljuj</a></div>';
  if (empty($state['activated'])) {
    $html .= '<div class="warn"><b>Pošiljanje še ni aktivirano</b> – sistem ne pošilja ničesar. <a class="btn" href="' . cmp_h(cmp_admin_url($set, $secret, 'activate')) . '">Aktiviraj</a></div>';
  } elseif (!$stopped) {
    $html .= '<div class="ok">Samodejno pošiljanje je vključeno (od ' . cmp_h((new DateTimeImmutable((string)$state['activated']))->format('j. n. Y')) . ').</div>';
  }
  $html .= '<p><b>Prejemniki:</b> ' . ($r['error'] === null ? count($r['list']) . ' naslovov – ' . cmp_h($r['source']) : '<b style="color:#b3261e">' . cmp_h($r['error']) . '</b>')
    . ' · <b>odjavljeni:</b> ' . count($unsub) . '<br><span class="muted">Največ ' . (int)$set['perHour'] . ' sporočil na uro, med ' . cmp_h((string)$set['sendFrom']) . ' in ' . cmp_h((string)$set['sendUntil'])
    . '. Predogled ' . (int)$set['previewDays'] . ' dni pred datumom. Ura na strežniku: ' . $now->format('j. n. Y H:i') . '.</span></p>';

  $html .= '<table><tr><th>Datum</th><th>Sporočilo</th><th>Stanje</th><th></th></tr>';
  foreach (cmp_schedule() as $c) {
    $cid = (string)$c['id'];
    $st = cmp_campaign_state($state, $cid);
    $d = cmp_due_time($c, $state);
    $label = ['pending' => 'čaka', 'sending' => 'pošiljanje poteka', 'done' => 'poslano', 'skipped' => 'preskočeno'][$st['status']] ?? $st['status'];
    if ($st['status'] === 'pending' && $st['previewAt']) $label = 'predogled poslan';
    if (!empty($st['partial'])) $label = 'poslano delno, nato prekinjeno';
    if ($st['status'] === 'sending' || $st['status'] === 'done') {
      $nSent = count(cmp_address_file($dir . '/sent-' . $cid . '.txt'));
      $nFail = count(array_filter(cmp_address_file($dir . '/failed-' . $cid . '.txt'), static fn($k) => $k >= 2));
      $label .= ' (' . $nSent . ($nFail ? ', neuspešno ' . $nFail : '') . ')';
    }
    if ($st['status'] === 'done' && $st['doneAt']) $label .= '<br><span class="muted">' . (new DateTimeImmutable((string)$st['doneAt']))->format('j. n. Y H:i') . '</span>';
    $open = $st['status'] === 'pending' || $st['status'] === 'sending';
    $links = '';
    if ($open) {
      if ($st['hold']) {
        $label .= '<br><b style="color:#b3261e">zadržano</b>' . ($st['hold'] === 'site' ? ' <span class="muted">– stran se je spremenila: ' . cmp_h((string)$st['holdNote']) . '</span>' : '');
        $links .= '<a href="' . cmp_h(cmp_admin_url($set, $secret, 'release', $cid)) . '">sprosti</a> · ';
      } else {
        $changed = cmp_changed_sources($c, $state);
        if ($changed) $label .= '<br><span style="color:#b3261e">stran se je spremenila: ' . cmp_h(implode('; ', array_column($changed, 'label'))) . '</span>';
        if ($st['status'] === 'pending' && $st['previewAt'] && empty($st['sendNow'])) $links .= '<a href="' . cmp_h(cmp_admin_url($set, $secret, 'now', $cid)) . '">pošlji zdaj</a> · ';
        $links .= '<a href="' . cmp_h(cmp_admin_url($set, $secret, 'hold', $cid)) . '">ustavi</a> · ';
      }
    }
    $links .= '<a href="' . cmp_h(cmp_admin_url($set, $secret, 'test', $cid)) . '">poskusno meni</a>';
    $html .= '<tr><td style="white-space:nowrap">' . $d->format('j. n. Y') . '<br><span class="muted">' . $d->format('H:i') . '</span></td><td>' . cmp_h((string)$c['subject']) . '</td><td>' . $label . '</td><td style="white-space:nowrap">' . $links . '</td></tr>';
  }
  $html .= '</table>';
  if ($unsub) $html .= '<p class="muted"><b>Odjavljeni naslovi</b> (ne prejemajo več sporočil; lahko jih odstranite iz adresarja): ' . cmp_h(implode(', ', array_slice(array_keys($unsub), 0, 300))) . '</p>';
  if (!$stopped) $html .= '<p><a class="btn red" href="' . cmp_h(cmp_admin_url($set, $secret, 'stop')) . '">Ustavi vse pošiljanje</a></p>';
  $html .= '<p class="muted">Ta stran je namenjena samo organizatorjem. Različica ' . CAMPAIGN_VERSION . '.</p>';
  cmp_page('Samodejna pošta – stanje in razpored', $html);
  exit;
}

/* ------------------------------------------------------------ actions: first a page with a button */

$subject = $campaign ? (string)$campaign['subject'] : '';
$titles = [
  'activate' => ['Aktiviraj samodejno pošiljanje', 'Sistem bo sporočila pošiljal po razporedu. Vsako dobite prej v predogled.', 'Aktiviraj'],
  'hold'     => ['Ustavi sporočilo', 'Sporočilo »' . $subject . '« ne bo poslano, dokler ga ne sprostite.', 'Ustavi to sporočilo'],
  'release'  => ['Pošlji vseeno', 'Sporočilo »' . $subject . '« bo poslano po razporedu oziroma ob naslednjem zagonu, če je datum že mimo. Spremembe spletne strani, zaradi katerih je bilo zadržano, s tem potrdite kot nepomembne za to sporočilo.', 'Pošlji vseeno'],
  'stop'     => ['Ustavi vse pošiljanje', 'Sistem ne bo poslal ničesar, dokler pošiljanja ne nadaljujete.', 'Ustavi vse'],
  'resume'   => ['Nadaljuj pošiljanje', 'Sistem bo spet pošiljal po razporedu.', 'Nadaljuj'],
  'now'      => ['Pošlji zdaj', 'Sporočilo »' . $subject . '« bo poslano vsem prejemnikom v adresarju ob naslednjem zagonu (v nekaj minutah), ne glede na predvideni datum.', 'Pošlji zdaj'],
  'test'     => ['Poskusno sporočilo', 'Sporočilo »' . $subject . '« bo zdaj poslano samo organizatorjem (' . implode(', ', $set['admins']) . ').', 'Pošlji poskusno'],
];

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
  [$title, $text, $button] = $titles[$a];
  cmp_page($title, '<p>' . cmp_h($text) . '</p><form method="post" action="campaign-control.php">'
    . '<input type="hidden" name="a" value="' . cmp_h($a) . '"><input type="hidden" name="id" value="' . cmp_h($id) . '"><input type="hidden" name="t" value="' . cmp_h($t) . '">'
    . '<button type="submit"' . (in_array($a, ['hold', 'stop'], true) ? ' class="red"' : '') . '>' . cmp_h($button) . '</button></form>' . $statusLink);
  exit;
}

/* ------------------------------------------------------------ actions: do it (POST) */

$lock = null;
for ($i = 0; $i < 40 && !$lock; $i++) { $lock = cmp_lock($dir); if (!$lock) usleep(500000); }   // a sending run may be working – wait up to 20 s
if (!$lock) { cmp_page('Poskusite znova', '<p>Sistem ravno pošilja. Poskusite znova čez minuto.</p>' . $statusLink); exit; }

$state = cmp_state_load($dir);
$now = cmp_now($set);
$done = '';

if ($a === 'activate') {
  if (empty($state['activated'])) { $state['activated'] = $now->format('c'); cmp_state_save($dir, $state); cmp_log($dir, 'activated'); }
  $next = null;
  foreach (cmp_schedule() as $c) { if (cmp_campaign_state($state, (string)$c['id'])['status'] === 'pending') { $next = $c; break; } }
  $done = '<div class="ok"><b>Samodejno pošiljanje je aktivirano.</b></div>'
    . ($next ? '<p>Naslednje sporočilo: <b>' . cmp_h((string)$next['subject']) . '</b>, ' . (cmp_due_time($next, $state) <= $now ? 'predogled dobite v nekaj minutah; v njem ga lahko z gumbom »Pošlji zdaj« takoj pošljete vsem.</p>' : cmp_h(cmp_sl_date(cmp_due_time($next, $state))) . '. Predogled dobite ' . (int)$set['previewDays'] . ' dni prej.</p>') : '');
} elseif ($a === 'hold') {
  $st = cmp_campaign_state($state, $id);
  if ($st['status'] === 'done' || $st['status'] === 'skipped') {
    $done = '<div class="warn">Sporočilo je že ' . ($st['status'] === 'done' ? 'poslano' : 'preskočeno') . '.</div>';
  } else {
    $st['hold'] = 'admin'; $st['holdNote'] = '';
    $state['campaigns'][$id] = $st; cmp_state_save($dir, $state); cmp_log($dir, 'hold ' . $id . ' by the organisers');
    $done = '<div class="ok"><b>Sporočilo je ustavljeno</b> in ne bo poslano, dokler ga ne sprostite.</div>'
      . '<p><a class="btn" href="' . cmp_h(cmp_admin_url($set, $secret, 'release', $id)) . '">Sprosti</a></p>'
      . '<p class="muted">Če ostane ustavljeno dlje kot ' . (int)$set['maxDelayDays'] . ' dni po datumu, bo preskočeno.</p>';
  }
} elseif ($a === 'now') {
  $st = cmp_campaign_state($state, $id);
  if ($st['status'] === 'done' || $st['status'] === 'skipped') {
    $done = '<div class="warn">Sporočilo je že ' . ($st['status'] === 'done' ? 'poslano' : 'preskočeno') . '.</div>';
  } elseif ($st['status'] === 'sending') {
    $done = '<div class="ok">Sporočilo se že pošilja.</div>';
  } elseif (empty($st['previewAt'])) {
    $done = '<div class="warn">Predogled tega sporočila še ni bil poslan. Takoj ga je mogoče poslati šele po predogledu; do takrat uporabite »poskusno meni«.</div>';
  } else {
    $st['sendNow'] = true;
    $state['campaigns'][$id] = $st; cmp_state_save($dir, $state); cmp_log($dir, 'send now ' . $id . ' by the organisers');
    $done = '<div class="ok"><b>Pošiljanje se začne ob naslednjem zagonu</b> (v nekaj minutah; sporočila odhajajo med ' . cmp_h((string)$set['sendFrom']) . ' in ' . cmp_h((string)$set['sendUntil']) . ', največ ' . (int)$set['perHour'] . ' na uro).</div>'
      . ($st['hold'] ? '<div class="warn">Sporočilo je še zadržano – najprej ga sprostite.</div>' : '');
  }
} elseif ($a === 'release') {
  $st = cmp_campaign_state($state, $id);
  foreach (cmp_changed_sources($campaign, $state) as $x) $state['ack'][$x['key']] = $x['now'];   // accepted as they are now
  $st['hold'] = null; $st['holdNote'] = '';
  $state['campaigns'][$id] = $st; cmp_state_save($dir, $state); cmp_log($dir, 'release ' . $id . ' by the organisers');
  $done = '<div class="ok"><b>Sporočilo je sproščeno.</b> Poslano bo ' . ($now >= cmp_due_time($campaign, $state) ? 'ob naslednjem zagonu (v nekaj minutah).' : cmp_h(cmp_sl_date(cmp_due_time($campaign, $state))) . '.') . '</div>';
} elseif ($a === 'stop') {
  file_put_contents($dir . '/STOP', $now->format('c') . "\n"); cmp_log($dir, 'STOP by the organisers');
  $done = '<div class="warn"><b>Vse pošiljanje je ustavljeno.</b></div><p><a class="btn" href="' . cmp_h(cmp_admin_url($set, $secret, 'resume')) . '">Nadaljuj</a></p>';
} elseif ($a === 'resume') {
  @unlink($dir . '/STOP'); cmp_log($dir, 'resume by the organisers');
  $done = '<div class="ok"><b>Pošiljanje se nadaljuje po razporedu.</b></div>';
} elseif ($a === 'test') {
  try {
    $note = '<b>POSKUSNO SPOROČILO</b> – poslano samo organizatorjem. Po razporedu gre vsem v ' . cmp_h(cmp_sl_date(cmp_due_time($campaign, $state))) . '.';
    $html = str_replace('{{UNSUBSCRIBE_URL}}', cmp_h($set['baseUrl'] . '/unsubscribe.php?preview=1'), cmp_preview_html(cmp_campaign_html($campaign), $note));
    $n = cmp_notify($cfg, $set, $dir, '[SKAA pošta] Poskusno: ' . $campaign['subject'], $html);
    $done = $n ? '<div class="ok"><b>Poskusno sporočilo je poslano</b> na: ' . cmp_h(implode(', ', $set['admins'])) . '.</div>' : '<div class="warn">Pošiljanje ni uspelo – glejte campaign.log.</div>';
  } catch (Throwable $e) {
    $done = '<div class="warn">Pošiljanje ni uspelo: ' . cmp_h($e->getMessage()) . '</div>';
  }
}

cmp_page($titles[$a][0], $done . $statusLink);
