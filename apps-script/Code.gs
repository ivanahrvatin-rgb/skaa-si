/**
 * SKAA 2027 – registration database in Google Sheets  (version 3.2, 26 November 2026 – e-mails are sent through the
 * mail relay on skaa.si from the mailbox registration@skaa.si, a copy is kept in its Sent folder; version 3.1:
 * registration@skaa.si is a no-reply sender, replies and all questions go to info@skaa.si; version 3: new form
 * layout – participant with title and profession, separate payer's details; columns A–M from the form, N–T accounting)
 * =====================================================================
 * One Google Sheet ("SKAA 2027 – Registrations") collects every registration
 * sent from register.html. This script (Extensions → Apps Script of that sheet)
 *
 *   1. doPost(e)            receives the form, appends a row and immediately
 *                           e-mails "registration received + payment details"
 *                           to the participant (the only automatic e-mail –
 *                           no copy to the secretariat, everything is in the sheet)
 *   2. onPaymentEdit(e)     installable onEdit trigger: when the accounting
 *                           has filled in the invoice number and sets "Payment
 *                           received" to yes, it e-mails "registration confirmed
 *                           and paid" to the participant and stamps "Confirmation
 *                           sent" (CONFIG.autoPaidMail = true)
 *   3. Send reminder        when the sheet administrator sets "Send reminder"
 *                           (column R) to yes, the payment reminder is e-mailed
 *                           to the participant, "Reminder sent" (S) is stamped and
 *                           the mark goes back to no (set yes again for another)
 *   4. SKAA menu            "Send paid confirmation for selected row" (manual
 *                           re-send) and "Send payment reminder"
 *
 * E-mails are sent by the mail relay mail/send.php on the skaa.si hosting from the
 * mailbox registration@skaa.si (From: registration@skaa.si, Reply-To: info@skaa.si –
 * registration@ is a no-reply address, nobody reads it; every e-mail is also saved in
 * the Sent folder of registration@skaa.si). The relay needs a secret token (SKAA menu →
 * Mail relay – show token) that is also written into ~/skaa-mail/config.php on the
 * server. If the relay is not reachable, the e-mail goes out through the Gmail account
 * that deploys the script (Reply-To info@skaa.si) and a note is written into column T.
 * See SETUP.txt.
 */

const CONFIG = {
  sheetName: 'Registrations',
  fromName: 'SKAA 2027 Registration',  // sender name (the relay takes the address from its config.php: registration@skaa.si)
  fromAddress: 'registration@skaa.si', // no-reply sender – only used in texts and in the Gmail fallback
  replyTo: 'info@skaa.si',             // replies and questions go to the conference secretariat
  relayUrl: 'https://www.skaa.si/mail/send.php', // mail relay on the skaa.si hosting (see SETUP.txt)
  relayAccount: 'registration',        // account key in the relay's config.php
  secretariatCopy: '',                 // BCC copy of every e-mail; '' = none (the sheet is the record)
  autoPaidMail: true,                  // e-mail "registration confirmed" automatically when the invoice no. is filled in and Payment received = yes
  siteUrl: 'https://skaa.si',
  timezone: 'Europe/Ljubljana',
  // fee periods – keep in sync with registration.html / register.html
  periods: [
    { name: 'Early bird', amount: 220, until: '2027-06-01T00:00:00+02:00' },
    { name: 'Regular',    amount: 260, until: '2027-10-01T00:00:00+02:00' },
    { name: 'Late',       amount: 300, until: '2027-11-01T00:00:00+01:00' }
  ],
  payment: {
    beneficiary: 'Zveza društev – Slovensko zdravniško društvo',
    address: 'Dunajska cesta 162, 1000 Ljubljana, Slovenia',
    vat: 'SI21976562',
    iban: 'SI56 0222 2001 9518 588',
    bank: 'NLB d.d. / LJBASI2X'
  }
};

// Column layout of the sheet (1-based). Columns A–M are written by the form,
// N–T by the accounting / the script.
const COLS = {
  submitted: 1, firstName: 2, lastName: 3, title: 4, profession: 5, country: 6, email: 7,
  payerName: 8, payerAddress: 9, payerVat: 10,
  fee: 11, amount: 12, paymentDue: 13,
  invoiceNo: 14, paymentReceived: 15, paymentDate: 16, confirmationSent: 17, sendReminder: 18, reminderSent: 19, notes: 20
};
const HEADERS = [
  'Submitted', 'Name', 'Surname', 'Title', 'Profession', 'Country', 'E-mail',
  'Payer', 'Payer\'s address', 'Payer\'s VAT no.',
  'Fee', 'Amount (EUR)', 'Payment due',
  'Invoice no. (accounting)', 'Payment received (yes/no) (accounting)', 'Payment date (accounting)', 'Confirmation sent', 'Send reminder (yes/no)', 'Reminder sent', 'Notes'
];

/* ------------------------------------------------------------------ setup */

/** Run once from the editor: creates the sheet, headers, the yes/no list, protections and the trigger. Safe to run again. */
function setup() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(CONFIG.sheetName);
  if (!sh) sh = ss.insertSheet(CONFIG.sheetName);
  sh.getProtections(SpreadsheetApp.ProtectionType.RANGE).forEach(p => p.remove());
  if (sh.getLastRow() <= 1) { sh.clear(); sh.getRange(1, 1, sh.getMaxRows(), sh.getMaxColumns()).clearDataValidations().clearNote(); }
  sh.getRange(1, 1, 1, HEADERS.length).setValues([HEADERS]).setFontWeight('bold').setBackground('#d9f1f4');
  sh.setFrozenRows(1);
  // column O: the accounting chooses yes / no from a list (every row shows the list, no checkbox needed)
  sh.getRange(2, COLS.paymentReceived, 2000, 1).setDataValidation(
    SpreadsheetApp.newDataValidation().requireValueInList(['yes', 'no'], true).setAllowInvalid(false).build());
  sh.getRange(1, COLS.paymentReceived).setNote('Enter the invoice number in column N, then set yes here – the "registration confirmed" e-mail is sent to the participant automatically, the payment date (P) and the time of the confirmation (Q) are filled in.');
  // column R: yes = send the payment reminder now (the mark goes back to no after sending, S shows when)
  sh.getRange(2, COLS.sendReminder, 2000, 1).setDataValidation(
    SpreadsheetApp.newDataValidation().requireValueInList(['yes', 'no'], true).setAllowInvalid(false).build());
  sh.getRange(1, COLS.sendReminder).setNote('Set yes to e-mail the payment reminder to the participant now. After sending, the mark goes back to no and column S shows when the reminder was sent; set yes again for a further reminder.');
  sh.getRange(2, COLS.reminderSent, 2000, 1).setNumberFormat('dd.mm.yyyy hh:mm');
  sh.getRange(2, COLS.paymentDate, 2000, 1).setNumberFormat('dd.mm.yyyy');
  sh.getRange(2, COLS.submitted, 2000, 1).setNumberFormat('dd.mm.yyyy hh:mm');
  sh.getRange(2, COLS.paymentDue, 2000, 1).setNumberFormat('dd.mm.yyyy');
  sh.getRange(1, COLS.invoiceNo, 1, 3).setBackground('#ffe9a8');          // accounting columns highlighted
  sh.getRange(1, COLS.sendReminder).setBackground('#ffe9a8');
  sh.autoResizeColumns(1, HEADERS.length);
  // protect the form columns from accidental edits (accounting edits only N–T)
  const prot = sh.getRange(2, 1, 2000, COLS.paymentDue).protect().setDescription('Filled in by the website form');
  prot.setWarningOnly(true);
  // installable trigger for the payment checkbox
  ScriptApp.getProjectTriggers().forEach(t => { if (t.getHandlerFunction() === 'onPaymentEdit') ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('onPaymentEdit').forSpreadsheet(ss).onEdit().create();
  const msg = 'SKAA 2027 registration sheet is ready. Now deploy the script as a web app (Deploy → New deployment → Web app, execute as Me, access: Anyone) and paste its URL into register.html as ENDPOINT.';
  try { SpreadsheetApp.getUi().alert(msg); } catch (err) { Logger.log(msg); }
}

function onOpen() {
  SpreadsheetApp.getUi().createMenu('SKAA')
    .addItem('Send paid confirmation for selected row', 'menuSendPaid')
    .addItem('Send payment reminder for selected row', 'menuSendReminder')
    .addSeparator()
    .addItem('Mail relay – check connection', 'checkMailRelay')
    .addItem('Mail relay – show token', 'showMailToken')
    .addItem('Mail relay – set token', 'setMailToken')
    .addToUi();
}

/* ------------------------------------------------------------- web app */

/** Receives the registration form (multipart or url-encoded POST). */
function doPost(e) {
  const lock = LockService.getScriptLock(); lock.waitLock(20000);
  try {
    const p = e.parameter || {};
    const get = k => String(p[k] || '').trim().slice(0, 300);
    const required = ['first_name', 'last_name', 'profession', 'country', 'email', 'payer_name', 'payer_street', 'payer_number', 'payer_postal_code', 'payer_city', 'payer_country'];
    for (const k of required) if (!get(k)) return json({ ok: false, error: 'Missing field: ' + k });
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(get('email'))) return json({ ok: false, error: 'Invalid e-mail address.' });
    if (!p.fee_confirmed || !p.gdpr) return json({ ok: false, error: 'Please confirm the fee and the data processing.' });

    const now = new Date();
    const period = CONFIG.periods.find(x => now < new Date(x.until));
    if (!period) return json({ ok: false, error: 'Online registration is closed.' });

    const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.sheetName);
    const due = addWorkingDays(now, 3);
    const row = [];
    row[COLS.submitted - 1] = now;
    row[COLS.firstName - 1] = get('first_name');
    row[COLS.lastName - 1] = get('last_name');
    row[COLS.title - 1] = get('title');
    row[COLS.profession - 1] = get('profession');
    row[COLS.country - 1] = get('country');
    row[COLS.email - 1] = get('email');
    row[COLS.payerName - 1] = get('payer_name');
    // street, number, post code, city and country are combined into one address column
    row[COLS.payerAddress - 1] = [(get('payer_street') + ' ' + get('payer_number')).trim(), (get('payer_postal_code') + ' ' + get('payer_city')).trim(), get('payer_country')].filter(Boolean).join(', ');
    row[COLS.payerVat - 1] = get('payer_vat');
    row[COLS.fee - 1] = period.name;
    row[COLS.amount - 1] = period.amount;
    row[COLS.paymentDue - 1] = due;
    row[COLS.invoiceNo - 1] = ''; row[COLS.paymentReceived - 1] = 'no'; row[COLS.paymentDate - 1] = ''; row[COLS.confirmationSent - 1] = '';
    row[COLS.sendReminder - 1] = 'no'; row[COLS.reminderSent - 1] = ''; row[COLS.notes - 1] = '';
    sh.appendRow(row);
    const r = sh.getLastRow();

    sendReceivedMail(rowObject(sh, r));
    return json({ ok: true, mail: true });
  } catch (err) {
    return json({ ok: false, error: String(err) });
  } finally {
    lock.releaseLock();
  }
}

function doGet() { return ContentService.createTextOutput('SKAA 2027 registration endpoint').setMimeType(ContentService.MimeType.TEXT); }

function json(obj) { return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON); }

/* ------------------------------------------------------- payment trigger */

/** Installable onEdit: fires when the accounting sets "Payment received" (O) or "Send reminder" (R) to yes. */
function onPaymentEdit(e) {
  const sh = e.range.getSheet();
  if (sh.getName() !== CONFIG.sheetName) return;
  const col = e.range.getColumn();
  if ((col !== COLS.paymentReceived && col !== COLS.sendReminder) || e.range.getRow() < 2) return;
  if (String(e.range.getValue()).trim().toLowerCase() !== 'yes') return;
  const r = e.range.getRow();
  const reg = rowObject(sh, r);
  if (col === COLS.sendReminder) {                        // payment reminder on request of the sheet administrator
    if (String(reg.paymentReceived).toLowerCase() === 'yes') {
      sh.getRange(r, COLS.notes).setValue(('Reminder not sent ' + fmtDate(new Date()) + ' – payment is already marked as received. ' + (reg.notes || '')).trim());
      e.range.setValue('no');
      return;
    }
    sendReminderMail(reg);
    sh.getRange(r, COLS.reminderSent).setValue(new Date());
    sh.getRange(r, COLS.notes).setValue(('Reminder sent ' + fmtDate(new Date()) + '. ' + (reg.notes || '')).trim());
    e.range.setValue('no');
    return;
  }
  if (!reg.invoiceNo) {
    sh.getRange(r, COLS.notes).setValue('Payment set to yes but invoice no. is empty – confirmation not sent. Fill in the invoice no. and set yes again.');
    e.range.setValue('no');
    return;
  }
  if (!reg.paymentDate) sh.getRange(r, COLS.paymentDate).setValue(new Date());
  if (!CONFIG.autoPaidMail) return;                       // (false = payment is only recorded; e-mails from the SKAA menu)
  if (reg.confirmationSent) return;                       // already confirmed
  sendPaidMail(rowObject(sh, r));
  sh.getRange(r, COLS.confirmationSent).setValue(new Date());
}

function menuSendPaid() {
  const sh = SpreadsheetApp.getActiveSheet(); const r = sh.getActiveRange().getRow();
  if (sh.getName() !== CONFIG.sheetName || r < 2) return SpreadsheetApp.getUi().alert('Select a registration row first.');
  const reg = rowObject(sh, r);
  if (!reg.invoiceNo) return SpreadsheetApp.getUi().alert('Fill in the invoice number first.');
  sendPaidMail(reg); sh.getRange(r, COLS.confirmationSent).setValue(new Date()); sh.getRange(r, COLS.paymentReceived).setValue('yes');
  SpreadsheetApp.getUi().alert('Paid confirmation sent to ' + reg.email);
}

function menuSendReminder() {
  const sh = SpreadsheetApp.getActiveSheet(); const r = sh.getActiveRange().getRow();
  if (sh.getName() !== CONFIG.sheetName || r < 2) return SpreadsheetApp.getUi().alert('Select a registration row first.');
  const reg = rowObject(sh, r);
  sendReminderMail(reg); sh.getRange(r, COLS.reminderSent).setValue(new Date());
  sh.getRange(r, COLS.notes).setValue(('Reminder sent ' + fmtDate(new Date()) + '. ' + (reg.notes || '')).trim());
  SpreadsheetApp.getUi().alert('Payment reminder sent to ' + reg.email);
}

/* ---------------------------------------------------------------- mails */

function sendReceivedMail(reg) {
  const subject = 'SKAA 2027 – registration received – ' + reg.firstName + ' ' + reg.lastName;
  const intro = `<p>Dear ${esc(reg.firstName)},</p>
<p>thank you for registering for <strong>SKAA 2027 – From injury to play!</strong>, 4–5 November 2027, Grand Hotel Bernardin, Portorož. We have received your registration; your place is reserved until the payment due date below.</p>
<p>Please pay the registration fee by bank transfer <strong>within 3 working days</strong>. As soon as your payment is received, we will send you the confirmation of your registration and the invoice – within 7 days of your registration at the latest.</p>`;
  const body = intro + registrationTable(reg) + paymentTable(reg) + goodToKnow() + signature('The SKAA 2027 Organising Committee');
  mail(reg, subject, body);
}

function sendPaidMail(reg) {
  const subject = 'SKAA 2027 – registration confirmed – ' + reg.firstName + ' ' + reg.lastName;
  const intro = `<p>Dear ${esc(reg.firstName)},</p>
<p>we have received your payment – thank you. Your registration for <strong>SKAA 2027 – From injury to play!</strong> (4–5 November 2027, Grand Hotel Bernardin, Portorož) is now <strong>confirmed</strong>.</p>
<p>The invoice no. <strong>${esc(reg.invoiceNo)}</strong> has been issued by Zveza društev – Slovensko zdravniško društvo to the payer named in your registration (${esc(reg.payerName)}) and is sent separately by e-mail.</p>`;
  const body = intro + registrationTable(reg) +
    `<p>We look forward to welcoming you in Portorož!</p>` + signature('The SKAA 2027 Organising Committee');
  mail(reg, subject, body);
}

function sendReminderMail(reg) {
  const subject = 'SKAA 2027 – payment reminder – ' + reg.firstName + ' ' + reg.lastName;
  const intro = `<p>Dear ${esc(reg.firstName)},</p>
<p>according to our records the registration fee for SKAA 2027 (registration of ${esc(reg.firstName + ' ' + reg.lastName)}, submitted ${fmtDateTime(reg.submitted)}) has not been received yet. The payment was due on <strong>${fmtDate(reg.paymentDue)}</strong>. Please transfer the fee within the next 3 working days, otherwise your place will be released. If you have already paid, please ignore this e-mail or send the payment confirmation to info@skaa.si.</p>`;
  mail(reg, subject, intro + paymentTable(reg) + signature('The SKAA 2027 Organising Committee'));
}

function mail(reg, subject, bodyInner) {
  const html = wrap(bodyInner), text = stripTags(bodyInner);
  const msg = { to: reg.email, toName: ((reg.firstName || '') + ' ' + (reg.lastName || '')).trim(), subject: subject, html: html, text: text,
    replyTo: CONFIG.replyTo, replyToName: 'SKAA 2027 secretariat',
    inlineImages: [{ cid: 'skaaHeader', name: 'skaa-header.png', type: 'image/png', base64: HEADER_PNG_BASE64 }] };
  if (CONFIG.secretariatCopy) msg.bcc = [CONFIG.secretariatCopy];
  try {
    relayPost(msg);
  } catch (err) {
    // fallback: Gmail of the deploying account, so that the participant still receives the e-mail
    const opts = { htmlBody: html, name: CONFIG.fromName, replyTo: CONFIG.replyTo, inlineImages: { skaaHeader: headerImage() } };
    if (CONFIG.secretariatCopy) opts.bcc = CONFIG.secretariatCopy;
    GmailApp.sendEmail(reg.email, subject, text, opts);
    noteFallback(reg, subject, err);
  }
}

/** Writes into column T that an e-mail went through Gmail because the relay failed. */
function noteFallback(reg, subject, err) {
  const note = 'E-mail "' + subject + '" sent through Gmail on ' + fmtDateTime(new Date()) + ' – mail relay failed: ' + (err && err.message ? err.message : err);
  Logger.log(note);
  if (!reg.row) return;
  try {
    const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.sheetName);
    const cell = sh.getRange(reg.row, COLS.notes), old = String(cell.getValue() || '');
    cell.setValue((old ? old + ' | ' : '') + note);
  } catch (e2) { Logger.log(String(e2)); }
}

/* ------------------------------------------------- mail relay (skaa.si) */
/*
 * Since version 3.2 the e-mails are sent by the relay script mail/send.php on the
 * skaa.si hosting from the real mailbox registration@skaa.si (SMTP of the hosting; a copy
 * of every e-mail is saved in the "Sent" folder of that mailbox). Gmail's "Send mail as"
 * for non-Google addresses is discontinued in January 2027, and Apps Script can only send
 * through Gmail – hence the relay. It is protected by a secret token stored here in the
 * Script Properties (SKAA menu → "Mail relay – show token") and on the server in
 * ~/skaa-mail/config.php (see SETUP.txt). If the relay cannot be reached, the e-mail is
 * sent through Gmail instead (from the Gmail address, Reply-To info@skaa.si) and a note is
 * written into the Notes column of the row.
 */

function relayToken() { return PropertiesService.getScriptProperties().getProperty('MAIL_RELAY_TOKEN') || ''; }

/** POST to the relay; returns the parsed answer, throws on any error (with keepErrors: only when the answer is not JSON). */
function relayPost(payload, keepErrors) {
  payload.token = relayToken();
  payload.account = CONFIG.relayAccount;
  if (!payload.token) throw new Error('mail relay token is not set (SKAA menu → Mail relay – show token)');
  const res = UrlFetchApp.fetch(CONFIG.relayUrl, { method: 'post', contentType: 'application/json', payload: JSON.stringify(payload), muteHttpExceptions: true });
  let data = null;
  try { data = JSON.parse(res.getContentText()); } catch (err) { data = null; }
  if (!data || typeof data.ok === 'undefined') throw new Error('mail relay answered HTTP ' + res.getResponseCode() + ': ' + res.getContentText().replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 160));
  if (!data.ok && !keepErrors) throw new Error('mail relay: ' + (data.error || 'HTTP ' + res.getResponseCode()));
  return data;
}

/** Blob → { name, type, base64 } for the relay. */
function blobForRelay(b) { return { name: b.getName(), type: b.getContentType(), base64: Utilities.base64Encode(b.getBytes()) }; }

/** SKAA menu: tests the connection of the relay to the mail server (SMTP login + Sent folder). */
function checkMailRelay() {
  let msg;
  try {
    const d = relayPost({ action: 'check' }, true);
    if (d.error) throw new Error(d.error);
    msg = (d.ok ? 'OK – e-mails are sent as ' + d.from : 'PROBLEM – see below') + '\n\nSMTP: ' + d.smtp + '\nSent folder: ' + d.imap + '\nLog on the server: ' + d.log + '\nRelay ' + d.relay + ', PHP ' + d.php;
  } catch (err) {
    msg = 'The mail relay cannot be used: ' + err.message + '\n\nUntil it works, e-mails are sent through Gmail from ' + Session.getActiveUser().getEmail() + ' (Reply-To ' + CONFIG.replyTo + ').';
  }
  try { SpreadsheetApp.getUi().alert(msg); } catch (err) { Logger.log(msg); }
}

/** SKAA menu: shows the token (creates one the first time) – paste it into ~/skaa-mail/config.php on the server. */
function showMailToken() {
  let t = relayToken();
  if (!t) { t = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, ''); PropertiesService.getScriptProperties().setProperty('MAIL_RELAY_TOKEN', t); }
  const msg = 'Mail relay token of this sheet:\n\n' + t + '\n\nPut the same token into ~/skaa-mail/config.php on the skaa.si hosting (\'token\' => \'...\'). Both sheets (registrations and abstracts) must use the same token.';
  try { SpreadsheetApp.getUi().alert(msg); } catch (err) { Logger.log(msg); }
}

/** SKAA menu: sets the token to the one already used on the server / in the other sheet. */
function setMailToken() {
  const ui = SpreadsheetApp.getUi();
  const r = ui.prompt('Mail relay token', 'Paste the token from ~/skaa-mail/config.php (or from the other SKAA sheet):', ui.ButtonSet.OK_CANCEL);
  if (r.getSelectedButton() !== ui.Button.OK) return;
  const t = r.getResponseText().trim();
  if (t.length < 16) return ui.alert('The token must have at least 16 characters – nothing changed.');
  PropertiesService.getScriptProperties().setProperty('MAIL_RELAY_TOKEN', t);
  ui.alert('Token saved. Use SKAA → Mail relay – check connection to test it.');
}

/* ------------------------------------------------------------- helpers */

function rowObject(sh, r) {
  const v = sh.getRange(r, 1, 1, HEADERS.length).getValues()[0];
  const o = {};
  Object.keys(COLS).forEach(k => { o[k] = v[COLS[k] - 1]; });
  o.row = r;
  return o;
}

function addWorkingDays(d, n) {
  const x = new Date(d); let added = 0;
  while (added < n) { x.setDate(x.getDate() + 1); const wd = x.getDay(); if (wd !== 0 && wd !== 6) added++; }
  return x;
}

function fmtDate(d) { return d instanceof Date ? Utilities.formatDate(d, CONFIG.timezone, 'd MMMM yyyy') : String(d || ''); }
function fmtDateTime(d) { return d instanceof Date ? Utilities.formatDate(d, CONFIG.timezone, 'd MMMM yyyy, HH:mm') : String(d || ''); }
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
/** HTML body → plain-text alternative. */
function stripTags(h) {
  return h.replace(/<\/(p|tr|li|h\d|div)>/g, '\n').replace(/<br\s*\/?>/g, '\n').replace(/<\/td>/g, '  ').replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
    .replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

function registrationTable(reg) {
  return box('Your registration', [
    ['Participant', '<b>' + esc(reg.firstName + ' ' + reg.lastName + (reg.title ? ', ' + reg.title : '')) + '</b>'], ['Profession', esc(reg.profession)],
    ['Country', esc(reg.country)], ['E-mail', esc(reg.email)], ['Registration fee', '<b>' + esc(reg.fee) + ' – ' + esc(reg.amount) + ' EUR (incl. VAT)</b>'],
    ['Submitted', fmtDateTime(reg.submitted)]
  ]) + payerTable(reg);
}

/** Payer's details as entered in the registration form (the invoice is issued to this payer). */
function payerTable(reg) {
  const rows = [['Payer', '<b>' + esc(reg.payerName) + '</b>'], ['Address', esc(reg.payerAddress)]];
  if (reg.payerVat) rows.push(['VAT no.', esc(reg.payerVat)]);
  return box('Payer\'s details', rows);
}

function paymentTable(reg) {
  const P = CONFIG.payment;
  return box('Payment details – bank transfer', [
    ['Amount', '<b>' + esc(reg.amount) + ',00 EUR</b>'], ['Payment due', '<b>' + fmtDate(reg.paymentDue) + '</b>'],
    ['Beneficiary', esc(P.beneficiary) + '<br>' + esc(P.address)], ['VAT ID', esc(P.vat)], ['IBAN', '<b>' + esc(P.iban) + '</b>'], ['Bank / BIC', esc(P.bank)],
    ['Reference', '<b>SKAA 2027 – ' + esc(reg.lastName + ' ' + reg.firstName) + '</b>']
  ], '#2a8a99') + '<p style="font-size:13px;color:#527178">All bank charges are covered by the payer. Unpaid registrations are released after the payment due date.</p>';
}

function goodToKnow() {
  return `<p><strong>Good to know</strong></p><ul>
<li>The programme, venue information and news are at <a href="${CONFIG.siteUrl}" style="color:#2a8a99">skaa.si</a>.</li>
<li>The conference dinner on Thursday, 4 November 2027, at 19.30 is included in your registration fee.</li>
<li>Cancellations must be made in writing to info@skaa.si; cancellations received by 30 September 2027 are refunded minus a 50 EUR administrative fee. Name substitutions are free of charge until 31 October 2027.</li>
<li>Your electronic certificate of attendance will be sent by e-mail after the symposium.</li></ul>`;
}

function signature(who) {
  return `<p style="margin-top:16px"><strong>${who}</strong></p>
<p style="font-size:12px;color:#527178;border-top:1px solid #b9dde3;padding-top:10px"><strong>This is an automatic message from registration@skaa.si – please do not reply to it.</strong> For any questions about your registration, payment or invoice, contact the conference secretariat: Teja Kučina · <a href="mailto:info@skaa.si" style="color:#2a8a99">info@skaa.si</a> · +386 31 290 660<br>Organised by Ortopedska bolnišnica Valdoltra, Arbor Mea Medical and SSASST<br>Invoices are issued by Zveza društev – Slovensko zdravniško društvo, Dunajska cesta 162, 1000 Ljubljana, VAT ID SI21976562.</p>`;
}

function box(title, rows, color) {
  const head = color ? `background:${color};color:#fff` : 'background:#d9f1f4;color:#1f4a52';
  return `<table cellpadding="0" cellspacing="0" style="width:100%;border:1px solid #b9dde3;border-radius:10px;font-size:14px;margin:12px 0">
<tr><td colspan="2" style="padding:10px 14px;${head};font-weight:bold;text-transform:uppercase;letter-spacing:1px;font-size:12px">${title}</td></tr>` +
    rows.map(([k, v]) => `<tr><td style="padding:7px 14px;color:#527178;width:38%">${k}</td><td style="padding:7px 14px">${v}</td></tr>`).join('') + '</table>';
}

function wrap(inner) {
  // masthead of the PDF documents (SKAA 2027 wordmark, dots, symposium name, slogan) as an inline image – see headerImage()
  return `<div style="background:#f3fafb;padding:24px 12px;font-family:Arial,Helvetica,sans-serif;color:#1b3338">
<div style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #b9dde3;border-radius:12px;overflow:hidden">
<img src="cid:skaaHeader" width="600" alt="SKAA 2027 – Shoulder Knee Arthroscopy to Arthroplasty Symposium 2027 – From injury to play!" style="display:block;width:100%;max-width:600px;height:auto;border:0">
<div style="margin:0 28px;padding:8px 0 10px;border-top:2px solid #b9dde3;font-size:11px;letter-spacing:1.5px;text-transform:uppercase;color:#527178">4–5 November 2027 · Grand Hotel Bernardin, Portorož, Slovenia</div>
<div style="padding:16px 28px 24px;font-size:15px;line-height:1.55">${inner}</div></div></div>`;
}

/** The e-mail header image: the masthead of the PDF documents, 1200 × 216 px (shown at 600 px), embedded as base64. */
const HEADER_PNG_BASE64 = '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';
function headerImage() { return Utilities.newBlob(Utilities.base64Decode(HEADER_PNG_BASE64), 'image/png', 'skaa-header.png'); }
