<?php
/**
 * SKAA 2027 – scheduled promotional e-mails: settings  (template)
 * ------------------------------------------------------------------
 * Copy this file to   ~/skaa-mail/campaign-config.php   on the skaa.si hosting (cPanel → File Manager → the
 * folder "skaa-mail" in your HOME folder, next to config.php of the mail relay) and fill in the password of
 * the mailbox skaa@skaa.si and the organisers' address. The file must NOT be inside public_html and must
 * never be put into GitHub. The relay's config.php stays as it is.
 *
 * Then add the cron job (cPanel → Cron Jobs, every 15 minutes):
 *     curl -fsS -m 120 "https://www.skaa.si/mail/campaign.php?tick=1" >/dev/null 2>&1
 * Within 15 minutes the organisers get the set-up e-mail; nothing is sent to anybody else before they
 * open its "activate" link. How it works: mail/campaign-lib.php.
 */
return [

  // the mailbox the promotional e-mails are sent from (a no-reply address: replies go to the secretariat)
  'accounts' => [
    'skaa' => [
      'user'        => 'skaa@skaa.si',
      'password'    => 'PASSWORD-OF-skaa@skaa.si',
      'name'        => 'SKAA 2027',                 // sender name shown to the recipients
      'replyTo'     => 'info@skaa.si',
      'replyToName' => 'SKAA 2027 secretariat',
    ],
  ],

  'campaign' => [
    // who gets the set-up e-mail, the preview 3 days before every e-mail and the report after it
    'admins' => ['organiser@example.org'],

    // the recipients are the Roundcube address book of this mailbox, read again at every run
    'addressBook' => 'skaa@skaa.si',
    // 'group' => 'Promo',                          // only the contacts of this Roundcube group (default: all contacts)

    // speed: the hosting limits the number of messages per hour – stay well below its limit
    'perHour' => 60,
    'perRun'  => 20,

    // 'previewDays' => 3, 'sendFrom' => '08:00', 'sendUntil' => '20:00', 'maxDelayDays' => 5,   // defaults
    // 'enabled' => false,                          // switches everything off
  ],
];
