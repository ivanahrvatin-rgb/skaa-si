<?php
/**
 * SKAA 2027 – scheduled promotional e-mails: unsubscribe  (version 1.0, 21 December 2026)
 * ------------------------------------------------------------------
 * The link at the bottom of every promotional e-mail:  unsubscribe.php?e=<address, base64url>&t=<signature>
 *   GET   shows a page with one button (a scanner that only opens links unsubscribes nobody)
 *   POST  unsubscribes – also the "one-click" POST that mail programs send (List-Unsubscribe-Post, RFC 8058)
 *   POST  with action=again subscribes the address again
 * Unsubscribed addresses are kept in ~/skaa-mail/campaign/unsubscribed.txt and are skipped by mail/campaign.php.
 */

declare(strict_types=1);

require __DIR__ . '/campaign-lib.php';

$contact = 'the symposium secretariat at <a href="mailto:info@skaa.si">info@skaa.si</a>';

if (isset($_GET['preview'])) {
  cmp_page('Unsubscribe', '<p>This is the preview of an e-mail. In the e-mails sent to the recipients this link unsubscribes them from further SKAA updates.</p>', 'en');
  exit;
}

$cfg = cmp_load_config();
$set = $cfg ? cmp_settings($cfg) : null;
$dir = null;
if ($cfg && $set) { try { $dir = cmp_data_dir($cfg); } catch (Throwable $e) { $dir = null; } }
if (!$dir) {
  http_response_code(503);
  cmp_page('Unsubscribe', '<p>Unsubscribing is not available at the moment. Please write to ' . $contact . ' and we will remove your address.</p>', 'en');
  exit;
}

$email = strtolower(trim(cmp_unb64((string)($_REQUEST['e'] ?? ''))));
$t = (string)($_REQUEST['t'] ?? '');
if ($email === '' || !filter_var($email, FILTER_VALIDATE_EMAIL) || !hash_equals(cmp_token(cmp_secret($dir), 'unsub', $email), $t)) {
  usleep(300000);
  http_response_code(400);
  cmp_page('Unsubscribe', '<p>This unsubscribe link is not valid. Please write to ' . $contact . ' and we will remove your address.</p>', 'en');
  exit;
}

$hidden = '<input type="hidden" name="e" value="' . cmp_h((string)$_REQUEST['e']) . '"><input type="hidden" name="t" value="' . cmp_h($t) . '">';

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
  if ((string)($_POST['action'] ?? '') === 'again') {
    cmp_resubscribe($dir, $email);
    cmp_page('Subscribed again', '<p><b>' . cmp_h($email) . '</b> will receive SKAA updates again.</p>', 'en');
    exit;
  }
  cmp_unsubscribe($dir, $email);
  cmp_page('You have been unsubscribed', '<p><b>' . cmp_h($email) . '</b> will no longer receive updates about the SKAA symposium.</p>'
    . '<p class="muted">Unsubscribed by mistake?</p><form method="post" action="unsubscribe.php">' . $hidden
    . '<input type="hidden" name="action" value="again"><button type="submit" class="ghost">Subscribe again</button></form>', 'en');
  exit;
}

cmp_page('Unsubscribe from SKAA updates', '<p>Stop sending updates about the SKAA symposium to <b>' . cmp_h($email) . '</b>?</p>'
  . '<form method="post" action="unsubscribe.php">' . $hidden . '<button type="submit">Unsubscribe</button></form>'
  . '<p class="muted">Questions: ' . $contact . '.</p>', 'en');
