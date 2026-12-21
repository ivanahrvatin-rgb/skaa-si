<?php
/**
 * SKAA 2027 – sign-up for the e-mail updates  (version 1.0, 21 December 2026)
 * ------------------------------------------------------------------
 * The box "SKAA updates by e-mail" on the home page (index.html, section #updates) posts here.
 *   POST  email, consent=yes          sends ONE e-mail with a confirmation link to that address; nothing is stored yet
 *   GET   e, d, t  (the link)         shows a page with one button (a scanner that only opens links confirms nobody)
 *   POST  e, d, t, action=confirm     adds the address to ~/skaa-mail/campaign/subscribed.txt and writes the contact
 *                                     into the Roundcube address book (group "Prijave na spletni strani")
 *   GET   ready=1                     {"ready": true|false} – the home page shows the box only when signing up works
 * The promotional e-mails (mail/campaign.php) go to the Roundcube address book, so the new contact receives the
 * following e-mails; when the address book cannot be written, the address is a recipient from subscribed.txt until
 * the tick has written it. Every e-mail carries the personal unsubscribe link (mail/unsubscribe.php).
 * The link is signed and valid for 14 days. At most one confirmation e-mail an hour to an address, six an hour
 * from one visitor and thirty an hour in all (cmp_signup_limit), so that the box cannot be used to flood a mailbox.
 */

declare(strict_types=1);

require __DIR__ . '/campaign-lib.php';

const SIGNUP_LINK_DAYS = 14;
const SIGNUP_LIMITS = ['address' => 1, 'visitor' => 6, 'total' => 30];   // confirmation e-mails per hour

$contact = 'the symposium secretariat at <a href="mailto:info@skaa.si">info@skaa.si</a>';

$cfg = cmp_load_config();
$set = $cfg ? cmp_settings($cfg) : null;
$dir = null;
if ($cfg && $set && !empty($set['enabled'])) { try { $dir = cmp_data_dir($cfg); } catch (Throwable $e) { $dir = null; } }

if (isset($_GET['ready'])) {                         // asked by the home page: the box is shown only when signing up works
  $ready = false;
  if ($dir) { try { cmp_account($cfg, $set); $ready = true; } catch (Throwable $e) { $ready = false; } }
  header('Content-Type: application/json; charset=utf-8');
  header('Cache-Control: no-store');
  echo json_encode(['ready' => $ready]);
  exit;
}

$site = preg_replace('~/mail$~', '', (string)($set['baseUrl'] ?? 'https://www.skaa.si/mail')) . '/';
$back = '<p><a class="btn ghost" href="' . cmp_h($site) . '">Back to the SKAA website</a></p>';

if (!$dir) {
  http_response_code(503);
  cmp_page('SKAA updates by e-mail', '<p>Signing up is not available at the moment. Please write to ' . $contact . ' and we will add your address.</p>' . $back, 'en');
  exit;
}

$secret = cmp_secret($dir);
$now = cmp_now($set);

/* ------------------------------------------------------------ the confirmation link of the e-mail */

if (isset($_REQUEST['t'])) {
  $email = strtolower(trim(cmp_unb64((string)($_REQUEST['e'] ?? ''))));
  $day = (string)($_REQUEST['d'] ?? '');
  $t = (string)$_REQUEST['t'];
  $asked = preg_match('~^\d{8}$~', $day) ? DateTimeImmutable::createFromFormat('!Ymd', $day, new DateTimeZone(CAMPAIGN_TZ)) : false;
  if ($email === '' || !filter_var($email, FILTER_VALIDATE_EMAIL) || !$asked || !hash_equals(cmp_token($secret, 'sub', $email, $day), $t)) {
    usleep(300000);
    http_response_code(400);
    cmp_page('SKAA updates by e-mail', '<p>This confirmation link is not valid. Please sign up again on the website, or write to ' . $contact . '.</p>' . $back, 'en');
    exit;
  }
  $age = (int)floor(($now->getTimestamp() - $asked->getTimestamp()) / 86400);
  if ($age > SIGNUP_LINK_DAYS || $age < -1) {
    http_response_code(400);
    cmp_page('SKAA updates by e-mail', '<p>This confirmation link has expired. Please sign up again on the website – it only takes a moment.</p>' . $back, 'en');
    exit;
  }
  if ($_SERVER['REQUEST_METHOD'] === 'POST' && (string)($_POST['action'] ?? '') === 'confirm') {
    cmp_subscribe($dir, $email);
    try { cmp_sync_subscribed($cfg, $set, $dir); } catch (Throwable $e) { /* stays in subscribed.txt; tried again at the next tick */ }
    cmp_page('You are subscribed', '<p><b>' . cmp_h($email) . '</b> will receive e-mail updates about the SKAA symposium.</p>'
      . '<p class="muted">You can unsubscribe at any time with the link at the bottom of every e-mail.</p>' . $back, 'en');
    exit;
  }
  cmp_page('Confirm your subscription', '<p>Send e-mail updates about the SKAA symposium to <b>' . cmp_h($email) . '</b>?</p>'
    . '<form method="post" action="subscribe.php"><input type="hidden" name="e" value="' . cmp_h((string)$_REQUEST['e']) . '">'
    . '<input type="hidden" name="d" value="' . cmp_h($day) . '"><input type="hidden" name="t" value="' . cmp_h($t) . '">'
    . '<input type="hidden" name="action" value="confirm"><button type="submit">Confirm subscription</button></form>'
    . '<p class="muted">Not you? Close this page – nothing will be sent to this address.</p>', 'en');
  exit;
}

/* ------------------------------------------------------------ the form on the home page */

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
  header('Location: ' . $site . '#updates', true, 303);
  exit;
}

$email = strtolower(trim(substr((string)($_POST['email'] ?? ''), 0, 300)));

$done = static function (string $email) use ($contact, $back): void {
  cmp_page('Almost done – please check your inbox', '<p>We have sent an e-mail to <b>' . cmp_h($email) . '</b>. Open it and press <b>Confirm subscription</b> – '
    . 'only then will you receive the SKAA updates.</p><p class="muted">Nothing in your inbox within a few minutes? Look into the spam folder, or write to '
    . $contact . '.</p>' . $back, 'en');
};

if ((string)($_POST['website'] ?? '') !== '') {        // the hidden field: only robots fill it in – same page, no e-mail
  $done($email);
  exit;
}
if ($email === '' || strlen($email) > 254 || !filter_var($email, FILTER_VALIDATE_EMAIL)) {
  http_response_code(400);
  cmp_page('SKAA updates by e-mail', '<p>Please go back and enter a valid e-mail address.</p>' . $back, 'en');
  exit;
}
if ((string)($_POST['consent'] ?? '') !== 'yes') {
  http_response_code(400);
  cmp_page('SKAA updates by e-mail', '<p>Please go back and tick the box to say that you would like to receive the updates.</p>' . $back, 'en');
  exit;
}

$over = cmp_signup_limit($dir, $now->getTimestamp(), [
  'address' => cmp_token($secret, 'limit', $email),
  'visitor' => cmp_token($secret, 'limit', (string)($_SERVER['REMOTE_ADDR'] ?? '')),
], SIGNUP_LIMITS);
if ($over === 'address') {                               // asked for already within the hour: same page, no second e-mail
  $done($email);
  exit;
}
if ($over !== '') {
  http_response_code(429);
  cmp_page('SKAA updates by e-mail', '<p>There are too many sign-ups at the moment. Please try again in an hour, or write to ' . $contact . ' and we will add your address.</p>' . $back, 'en');
  exit;
}

$url = cmp_subscribe_url($set, $secret, $email, $now->format('Ymd'));
$html = '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head><body style="margin:0;padding:0;background:#f3fafb">'
  . '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f3fafb"><tr><td align="center" style="padding:20px 12px">'
  . '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;background:#ffffff;border:1px solid #b9dde3;border-radius:12px">'
  . '<tr><td style="padding:24px 26px;font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1b3338">'
  . '<div style="font-size:11px;font-weight:bold;letter-spacing:1.5px;text-transform:uppercase;color:#2a8a99">SKAA 2027 · Shoulder Knee Arthroscopy to Arthroplasty Symposium</div>'
  . '<div style="font-size:21px;font-weight:bold;color:#1f4a52;margin:4px 0 12px">Please confirm your subscription</div>'
  . '<p style="margin:0 0 12px">Somebody – we hope it was you – asked on www.skaa.si to receive e-mail updates about the SKAA symposium at this address: '
  . 'programme news, deadlines and future editions.</p>'
  . '<p style="margin:0 0 12px">' . cmp_button($url, 'Confirm subscription') . '</p>'
  . '<p style="margin:0 0 12px;font-size:13px;color:#527178">If it was not you, simply ignore this message: without the confirmation nothing more will be sent to you. '
  . 'The link is valid for ' . SIGNUP_LINK_DAYS . ' days. You can unsubscribe at any time with the link at the bottom of every update.</p>'
  . '<p style="margin:0;font-size:13px;color:#527178">Please do not reply to this message – it was sent from an address that is not monitored. '
  . 'For any questions, contact the symposium secretariat at <a href="mailto:info@skaa.si" style="color:#527178">info@skaa.si</a>.<br>'
  . 'Organised by Orthopaedic Hospital Valdoltra, Arbor Mea Medical and SSASST</p>'
  . '</td></tr></table></td></tr></table></body></html>';
$text = "Please confirm your subscription\n\n"
  . "Somebody – we hope it was you – asked on www.skaa.si to receive e-mail updates about the SKAA symposium at this address: programme news, deadlines and future editions.\n\n"
  . "To confirm, open this link:\n" . $url . "\n\n"
  . "If it was not you, simply ignore this message: without the confirmation nothing more will be sent to you. The link is valid for " . SIGNUP_LINK_DAYS . " days. "
  . "You can unsubscribe at any time with the link at the bottom of every update.\n\n"
  . "Please do not reply to this message – it was sent from an address that is not monitored. For any questions, contact the symposium secretariat at info@skaa.si.\n"
  . "Organised by Orthopaedic Hospital Valdoltra, Arbor Mea Medical and SSASST\n";

try {
  $m = cmp_mailer($cfg, $set);
  cmp_send($m, cmp_account($cfg, $set), $email, 'Please confirm your subscription to SKAA updates', $html, $text,
    ['X-SKAA-Campaign' => 'sign-up', 'Auto-Submitted' => 'auto-generated']);
  $m->smtpClose();
  cmp_log($dir, 'sign-up: confirmation sent to ' . $email);
} catch (Throwable $e) {
  cmp_log($dir, 'sign-up: confirmation to ' . $email . ' failed: ' . $e->getMessage());
  http_response_code(503);
  cmp_page('SKAA updates by e-mail', '<p>We could not send the confirmation e-mail just now. Please try again later, or write to ' . $contact . ' and we will add your address.</p>' . $back, 'en');
  exit;
}

$done($email);
