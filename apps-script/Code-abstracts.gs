/**
 * SKAA 2027 – poster abstract database in Google Sheets  (version 2.1, 26 November 2026 – e-mails are sent through
 * the mail relay on skaa.si from the mailbox abstracts@skaa.si, a copy is kept in its Sent folder; version 2 of
 * 30 October 2026: Word files, yes/no marks)
 * =====================================================================
 * The Google Sheet "SKAA 2027 – Abstracts" collects every abstract sent from
 * submission.html. This script (Extensions → Apps Script of that sheet)
 *
 *   1. doPost(e)          receives the form, writes the abstract as a Word file
 *                         (.docx, in the layout of the abstract book) and a
 *                         blinded copy (without names) into Google Drive, saves
 *                         the author's photo, appends a row to the tab
 *                         "Abstracts" and e-mails "abstract received" with the
 *                         Word file attached
 *   2. tab "Abstracts"    the working view: abstract no., date, presenting
 *                         author, e-mail, title, link to the Word file,
 *                         category, study type, Poster Battle wish,
 *                         declarations, the scores from the review (formulas),
 *                         "Abstract book" (yes/no), the decision and the
 *                         decision e-mail
 *   3. tab "Review (blinded)"  abstract no., category, study type, title and
 *                         the link to the blinded Word file – the three
 *                         reviewers enter their scores (columns G–I), comments
 *                         (J) and "Abstract book" yes/no (K)
 *   4. tab "Form data"    hidden: everything the form sent (institution,
 *                         authors, affiliations, abstract text, keywords, file
 *                         ids) – the source for the Word files, the receipt and
 *                         the export for the abstract book. Not for daily work.
 *   5. onSheetEdit(e)     installable onEdit trigger:
 *                         – "Abstract book" = yes (Review tab K or Abstracts tab
 *                           P) moves the Word file into the Drive folder
 *                           "Abstract book (Word)"; "no" moves it back
 *                         – "Send decision" = yes (Abstracts tab R) sends the
 *                           decision e-mail and stamps "Decision sent"
 *   6. SKAA menu          send decision / re-send receipt / rebuild the Word
 *                         files for the selected row, export for the abstract
 *                         book, check the sender address
 *
 * Drive folder "SKAA 2027 – Abstracts" with the sub-folders
 *   Submitted (Word) · Blinded for review (Word) · Abstract book (Word) · Author photos
 *
 * E-mails are sent by the mail relay mail/send.php on the skaa.si hosting from the
 * mailbox abstracts@skaa.si (every e-mail is also saved in its Sent folder – the
 * committee's copy). The relay needs a secret token (SKAA menu → Mail relay – show
 * token) that is also written into ~/skaa-mail/config.php on the server. If the relay
 * is not reachable, the e-mail goes out through the Gmail account that deploys the
 * script (Reply-To abstracts@skaa.si, BCC abstracts@skaa.si) and a note is written
 * into column T. See SETUP.txt.
 *
 * submission.html sends the photo as a base64 data URL in the field
 * "photo_base64" (Apps Script cannot receive file uploads directly).
 */

const CONFIG = {
  sheetName: 'Abstracts',
  reviewSheetName: 'Review (blinded)',
  dataSheetName: 'Form data',
  folderName: 'SKAA 2027 – Abstracts',
  subfolders: { submitted: 'Submitted (Word)', blinded: 'Blinded for review (Word)', book: 'Abstract book (Word)', photos: 'Author photos' },
  legacyPhotoFolder: 'SKAA 2027 – Author photos',   // created by version 1 – moved into the parent folder by setup()
  fromName: 'SKAA 2027 Abstracts',     // sender name (the relay takes the address from its config.php: abstracts@skaa.si)
  fromAddress: 'abstracts@skaa.si',    // only used in texts and in the Gmail fallback
  replyTo: 'abstracts@skaa.si',
  committeeCopy: '',                   // BCC on every e-mail – not needed any more: the relay keeps a copy in the Sent folder of abstracts@skaa.si
  relayUrl: 'https://www.skaa.si/mail/send.php', // mail relay on the skaa.si hosting (see SETUP.txt)
  relayAccount: 'abstracts',           // account key in the relay's config.php
  siteUrl: 'https://skaa.si',
  instructionsUrl: 'https://skaa.si/assets/SKAA2027_Instructions_for_authors.pdf',
  posterInstructionsUrl: '',            // link to the poster design instructions (sent with acceptances) – fill in when ready
  timezone: 'Europe/Ljubljana',
  deadline: '2027-10-01T00:00:00+02:00', // submissions close 30 September 2027, 23:59 – keep in sync with abstracts.html
  notificationBy: '15 October 2027',
  registrationDeadline: '22 October 2027',
  maxWords: 500,
  maxPhotoBytes: 5 * 1024 * 1024,
  categories: ['Shoulder orthopaedics', 'Knee orthopaedics', 'Rehabilitation'],
  decisions: ['Accepted – Poster Battle', 'Accepted – poster', 'Rejected'],
  yesNo: ['yes', 'no']
};
const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

// Tab "Abstracts" (1-based columns). A–J are written by the form, K–O are formulas
// (scores from the Review tab), P–T belong to the reviewers / the committee.
const COLS = {
  id: 1, submitted: 2, name: 3, email: 4, title: 5, docx: 6, category: 7, studyType: 8, posterBattle: 9, declarations: 10,
  score1: 11, score2: 12, score3: 13, average: 14, rank: 15,
  inBook: 16, decision: 17, sendDecision: 18, decisionSent: 19, notes: 20
};
const HEADERS = [
  'Abstract no.', 'Submitted', 'Presenting author', 'E-mail', 'Title', 'Abstract (Word)', 'Category', 'Study type', 'Poster Battle wish', 'Declarations',
  'Score reviewer 1', 'Score reviewer 2', 'Score reviewer 3', 'Average', 'Rank in category',
  'Abstract book (yes/no)', 'Decision (committee)', 'Send decision (yes/no)', 'Decision sent', 'Notes'
];
// Tab "Form data" (hidden): everything the form sent plus the Drive file ids.
const DCOLS = {
  id: 1, submitted: 2, name: 3, email: 4, institution: 5, photoUrl: 6, title: 7, authors: 8, affiliations: 9, category: 10,
  studyType: 11, abstract: 12, words: 13, keywords: 14, posterBattle: 15, declarations: 16,
  docxId: 17, blindId: 18, photoId: 19, docxUrl: 20, blindUrl: 21
};
const DATA_HEADERS = [
  'Abstract no.', 'Submitted', 'Presenting author', 'E-mail', 'Institution', 'Photo (Drive)', 'Title', 'Authors', 'Affiliations', 'Category',
  'Study type', 'Abstract', 'Words', 'Keywords', 'Poster Battle wish', 'Declarations',
  'Word file id', 'Blinded file id', 'Photo file id', 'Abstract (Word)', 'Abstract (Word, blinded)'
];
// Tab "Review (blinded)": A–F come from the QUERY (abstract no., category, study type, title, blinded file, Poster Battle wish)
const RCOLS = { id: 1, score1: 7, score2: 8, score3: 9, comments: 10, inBook: 11 };
const REVIEW_HEADERS = ['Score reviewer 1 (1–10)', 'Score reviewer 2 (1–10)', 'Score reviewer 3 (1–10)', 'Reviewer comments', 'Abstract book (yes/no)'];
const CRITERIA = 'Scoring criteria (Instructions for authors, section 6): clearly stated aim · sound methodology and statistics · adequate sample size · clear and complete results · conclusions supported by the results · originality and clinical relevance · relevance to the theme From injury to play.';

/* ------------------------------------------------------------------ setup */

/** Run once from the editor: creates the three tabs, headers, validation, the Drive folders and the trigger. Safe to run again. */
function setup() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const yesNo = SpreadsheetApp.newDataValidation().requireValueInList(CONFIG.yesNo, true).setAllowInvalid(false).build();

  // hidden tab with the complete form data
  let dt = ss.getSheetByName(CONFIG.dataSheetName);
  if (!dt) dt = ss.insertSheet(CONFIG.dataSheetName);
  dt.getRange(1, 1, 1, DATA_HEADERS.length).setValues([DATA_HEADERS]).setFontWeight('bold').setBackground('#e8eef0');
  dt.setFrozenRows(1);
  dt.getRange(2, DCOLS.submitted, 2000, 1).setNumberFormat('dd.mm.yyyy hh:mm');

  // working tab
  let sh = ss.getSheetByName(CONFIG.sheetName);
  if (!sh) sh = ss.insertSheet(CONFIG.sheetName, 0);
  sh.getProtections(SpreadsheetApp.ProtectionType.RANGE).forEach(p => p.remove());
  if (sh.getLastRow() <= 1) clearSheet_(sh);
  sh.getRange(1, 1, 1, HEADERS.length).setValues([HEADERS]).setFontWeight('bold').setBackground('#d9f1f4');
  sh.setFrozenRows(1); sh.setFrozenColumns(3);
  sh.getRange(2, COLS.submitted, 2000, 1).setNumberFormat('dd.mm.yyyy hh:mm');
  sh.getRange(2, COLS.decisionSent, 2000, 1).setNumberFormat('dd.mm.yyyy hh:mm');
  sh.getRange(2, COLS.average, 2000, 1).setNumberFormat('0.00');
  sh.setColumnWidth(COLS.title, 300); sh.setColumnWidth(COLS.docx, 130); sh.setColumnWidth(COLS.notes, 260);
  sh.getRange(2, COLS.inBook, 2000, 1).setDataValidation(yesNo);
  sh.getRange(2, COLS.sendDecision, 2000, 1).setDataValidation(yesNo);
  sh.getRange(2, COLS.decision, 2000, 1).setDataValidation(
    SpreadsheetApp.newDataValidation().requireValueInList(CONFIG.decisions, true).setAllowInvalid(false).build());
  sh.getRange(1, COLS.score1, 1, 5).setBackground('#e6f2d8');               // formula columns (scores from the Review tab)
  sh.getRange(1, COLS.inBook, 1, 1).setBackground('#ffe9a8');               // reviewers / committee
  sh.getRange(1, COLS.decision, 1, 4).setBackground('#ffe9a8');
  sh.getRange(1, COLS.inBook).setNote('yes = the Word file is moved to the Drive folder "Abstract book (Word)" automatically; no = moved back to "Submitted (Word)". The same mark in the tab "Review (blinded)" (column K) does the same.');
  sh.getRange(1, COLS.sendDecision).setNote('Choose the Decision in column Q first, then set yes – the decision e-mail is sent and column S is stamped.');
  const prot = sh.getRange(2, 1, 2000, COLS.rank).protect().setDescription('Filled in by the website form / formulas');
  prot.setWarningOnly(true);

  // blinded review tab
  let rv = ss.getSheetByName(CONFIG.reviewSheetName);
  if (!rv) rv = ss.insertSheet(CONFIG.reviewSheetName, 1);
  if (rv.getLastRow() <= 1) clearSheet_(rv);
  rv.getRange('A1').setFormula("=QUERY('" + CONFIG.dataSheetName + "'!A:U, \"select A, J, K, G, U, O where A is not null\", 1)");
  rv.getRange(1, 1, 1, 6).setFontWeight('bold').setBackground('#d9f1f4');
  rv.getRange(1, RCOLS.score1, 1, REVIEW_HEADERS.length).setValues([REVIEW_HEADERS]).setFontWeight('bold').setBackground('#ffe9a8');
  rv.getRange(1, RCOLS.score1, 1, 3).setNote(CRITERIA);
  rv.getRange(1, RCOLS.inBook).setNote('yes = the abstract goes into the abstract book: its Word file is moved to the Drive folder "Abstract book (Word)" automatically. no = moved back.');
  rv.getRange(2, RCOLS.score1, 2000, 3).setDataValidation(SpreadsheetApp.newDataValidation().requireNumberBetween(1, 10).setAllowInvalid(false).build());
  rv.getRange(2, RCOLS.inBook, 2000, 1).setDataValidation(yesNo);
  rv.setColumnWidth(4, 320); rv.setColumnWidth(5, 240); rv.setColumnWidth(RCOLS.comments, 260);
  rv.setFrozenRows(1); rv.setFrozenColumns(1);

  // order of the tabs, hidden data tab
  ss.setActiveSheet(sh); ss.moveActiveSheet(1);
  ss.setActiveSheet(rv); ss.moveActiveSheet(2);
  ss.setActiveSheet(sh);
  if (!dt.isSheetHidden()) dt.hideSheet();

  folders();                                                                 // creates the Drive folders
  ScriptApp.getProjectTriggers().forEach(t => { if (['onDecisionEdit', 'onSheetEdit'].indexOf(t.getHandlerFunction()) !== -1) ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('onSheetEdit').forSpreadsheet(ss).onEdit().create();
  const msg = 'SKAA 2027 abstracts sheet is ready (tabs "Abstracts", "Review (blinded)" and the hidden "Form data"; Drive folder "' + CONFIG.folderName + '"). Deploy the script as a web app (Deploy → New deployment → Web app, execute as Me, access: Anyone) and paste its URL into submission.html as ENDPOINT.';
  try { SpreadsheetApp.getUi().alert(msg); } catch (err) { Logger.log(msg); }
}

/** Empties a tab completely (values, formats, validation, notes) – only used while the tab holds no abstracts. */
function clearSheet_(sh) {
  sh.clear();
  sh.getRange(1, 1, sh.getMaxRows(), sh.getMaxColumns()).clearDataValidations().clearNote();
}

function onOpen() {
  SpreadsheetApp.getUi().createMenu('SKAA')
    .addItem('Send decision for selected row', 'menuSendDecision')
    .addItem('Re-send receipt (with Word file) for selected row', 'menuResendReceipt')
    .addItem('Rebuild Word files for selected row', 'menuRebuildWord')
    .addSeparator()
    .addItem('Export for the abstract book (ZIP)', 'menuExportBook')
    .addSeparator()
    .addItem('Mail relay – check connection', 'checkMailRelay')
    .addItem('Mail relay – show token', 'showMailToken')
    .addItem('Mail relay – set token', 'setMailToken')
    .addToUi();
}

/* --------------------------------------------------------------- folders */

let FOLDERS_ = null;
function firstFolder_(it) { return it.hasNext() ? it.next() : null; }
/** The Drive folders (created when missing). The photo folder of version 1 is moved into the parent folder. */
function folders() {
  if (FOLDERS_) return FOLDERS_;
  const parent = firstFolder_(DriveApp.getFoldersByName(CONFIG.folderName)) || DriveApp.createFolder(CONFIG.folderName);
  const F = { parent: parent };
  Object.keys(CONFIG.subfolders).forEach(k => {
    const name = CONFIG.subfolders[k];
    let f = firstFolder_(parent.getFoldersByName(name));
    if (!f && k === 'photos') {
      const legacy = firstFolder_(DriveApp.getFoldersByName(CONFIG.legacyPhotoFolder));
      if (legacy) { legacy.moveTo(parent); legacy.setName(name); f = legacy; }
    }
    if (!f) f = parent.createFolder(name);
    F[k] = f;
  });
  FOLDERS_ = F;
  return F;
}

/* ------------------------------------------------------------- web app */

/** Receives the abstract form (multipart POST; the photo as base64 in photo_base64). */
function doPost(e) {
  const lock = LockService.getScriptLock(); lock.waitLock(30000);
  try {
    const p = e.parameter || {}, ps = e.parameters || {};
    const get = (k, max) => String(p[k] || '').trim().slice(0, max || 300);
    const now = new Date();
    if (now >= new Date(CONFIG.deadline)) return json({ ok: false, error: 'The abstract submission deadline has passed.' });
    for (const k of ['name', 'email', 'institution', 'title', 'category', 'study_type', 'abstract', 'keywords']) {
      if (!get(k, 6000)) return json({ ok: false, error: 'Missing field: ' + k });
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(get('email'))) return json({ ok: false, error: 'Invalid e-mail address.' });
    if (CONFIG.categories.indexOf(get('category')) === -1) return json({ ok: false, error: 'Invalid category.' });
    if (!p.original || !p.will_register || !p.gdpr) return json({ ok: false, error: 'Please confirm the declarations.' });
    const abstract = get('abstract', 6000);
    const words = abstract.split(/\s+/).filter(Boolean).length;
    if (words > CONFIG.maxWords) return json({ ok: false, error: 'The abstract exceeds ' + CONFIG.maxWords + ' words.' });
    const authors = (ps['authors[]'] || []).map(s => String(s).trim().slice(0, 120)).filter(Boolean);
    const affils = (ps['affiliations[]'] || []).map(s => String(s).trim().slice(0, 200));
    if (authors.length < 1 || authors.length > 8) return json({ ok: false, error: 'Please list between 1 and 8 authors.' });

    // photo: data URL (image/jpeg or image/png)
    const b64 = String(p.photo_base64 || '');
    if (!b64) return json({ ok: false, error: 'Please upload a photo of the presenting author.' });
    const m = b64.match(/^data:(image\/(?:jpeg|png));base64,(.+)$/);
    if (!m) return json({ ok: false, error: 'The photo must be a JPG or PNG file.' });
    const bytes = Utilities.base64Decode(m[2]);
    if (bytes.length > CONFIG.maxPhotoBytes) return json({ ok: false, error: 'The photo is larger than 5 MB.' });
    const png = m[1] === 'image/png';

    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sh = ss.getSheetByName(CONFIG.sheetName), dt = ss.getSheetByName(CONFIG.dataSheetName);
    const F = folders();
    const id = 'SKAA27-A-' + Utilities.formatDate(now, CONFIG.timezone, 'yyMMdd') + '-' + String(dt.getLastRow()).padStart(3, '0');
    const name = get('name', 120);
    const a = { id: id, title: get('title', 400), authors: authors, affils: affils, category: get('category'), studyType: get('study_type'), body: abstract, keywords: get('keywords') };

    // files in Drive: photo, Word file, blinded Word file
    const photoFile = F.photos.createFile(Utilities.newBlob(bytes, m[1], id + ' – ' + name + (png ? '.png' : '.jpg')));
    const files = writeWordFiles(a, { bytes: bytes, png: png }, name, F.submitted, F.blinded);

    // hidden data row (source of the Review tab and of the export)
    const d = [];
    d[DCOLS.id - 1] = id; d[DCOLS.submitted - 1] = now; d[DCOLS.name - 1] = name; d[DCOLS.email - 1] = get('email', 120);
    d[DCOLS.institution - 1] = get('institution', 200); d[DCOLS.photoUrl - 1] = photoFile.getUrl(); d[DCOLS.title - 1] = a.title;
    d[DCOLS.authors - 1] = authors.join('; '); d[DCOLS.affiliations - 1] = affils.map((x, i) => (i + 1) + '. ' + x).join('; ');
    d[DCOLS.category - 1] = a.category; d[DCOLS.studyType - 1] = a.studyType; d[DCOLS.abstract - 1] = abstract; d[DCOLS.words - 1] = words;
    d[DCOLS.keywords - 1] = a.keywords; d[DCOLS.posterBattle - 1] = get('poster_battle') === 'yes' ? 'yes' : 'no';
    d[DCOLS.declarations - 1] = 'original ✔ · will register ✔ · GDPR ✔';
    d[DCOLS.docxId - 1] = files.docx.getId(); d[DCOLS.blindId - 1] = files.blind.getId(); d[DCOLS.photoId - 1] = photoFile.getId();
    d[DCOLS.docxUrl - 1] = files.docx.getUrl(); d[DCOLS.blindUrl - 1] = files.blind.getUrl();
    dt.appendRow(d);

    // working row
    const row = [];
    row[COLS.id - 1] = id; row[COLS.submitted - 1] = now; row[COLS.name - 1] = name; row[COLS.email - 1] = get('email', 120);
    row[COLS.title - 1] = a.title; row[COLS.docx - 1] = ''; row[COLS.category - 1] = a.category; row[COLS.studyType - 1] = a.studyType;
    row[COLS.posterBattle - 1] = d[DCOLS.posterBattle - 1]; row[COLS.declarations - 1] = d[DCOLS.declarations - 1];
    for (let c = COLS.score1; c <= COLS.notes; c++) row[c - 1] = '';
    row[COLS.inBook - 1] = 'no'; row[COLS.sendDecision - 1] = 'no';
    sh.appendRow(row);
    const r = sh.getLastRow();
    sh.getRange(r, COLS.docx).setFormula('=HYPERLINK("' + files.docx.getUrl() + '","Open (Word)")');
    setRowFormulas(sh, r);

    sendReceivedMail(rowObject(sh, r), dataObject(id), files.docx.getBlob());
    return json({ ok: true, id: id, mail: true });
  } catch (err) {
    return json({ ok: false, error: String(err) });
  } finally {
    lock.releaseLock();
  }
}

/** Scores are typed into the Review tab (G–I) and looked up here by abstract no.; average and rank within the category. */
function setRowFormulas(sh, r) {
  const rv = "'" + CONFIG.reviewSheetName + "'!C1:C11";
  [RCOLS.score1, RCOLS.score2, RCOLS.score3].forEach((col, i) => {
    const vl = 'VLOOKUP(RC1,' + rv + ',' + col + ',FALSE)';
    sh.getRange(r, COLS.score1 + i).setFormulaR1C1('=IFERROR(IF(' + vl + '="","",' + vl + '),"")');
  });
  sh.getRange(r, COLS.average).setFormulaR1C1('=IF(COUNT(RC[-3]:RC[-1])=0,"",AVERAGE(RC[-3]:RC[-1]))');
  sh.getRange(r, COLS.rank).setFormulaR1C1('=IF(RC[-1]="","",COUNTIFS(C' + COLS.category + ',RC' + COLS.category + ',C' + COLS.average + ',">"&RC[-1])+1)');
}

function doGet() { return ContentService.createTextOutput('SKAA 2027 abstract endpoint').setMimeType(ContentService.MimeType.TEXT); }
function json(obj) { return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON); }

/* ------------------------------------------------------------ Word files */

/** Builds the Word file and its blinded copy for one abstract and saves them in the given folders. */
function writeWordFiles(a, photo, name, folderFull, folderBlind) {
  const toBlob = (parts, fileName) => {
    const blobs = parts.map(p => p.text != null ? Utilities.newBlob(p.text, p.mime, p.name) : Utilities.newBlob(p.bytes, p.mime, p.name));
    return Utilities.zip(blobs, fileName).setContentType(DOCX_MIME).setName(fileName);
  };
  const docx = folderFull.createFile(toBlob(docxParts(a, photo, false), a.id + ' – ' + name + '.docx'));
  const blind = folderBlind.createFile(toBlob(docxParts(a, null, true), a.id + ' – blinded.docx'));
  return { docx: docx, blind: blind };
}

/** Menu: rebuilds both Word files of the selected row from the tab "Form data" (after corrections typed there). */
function menuRebuildWord() {
  const sh = SpreadsheetApp.getActiveSheet(); const r = sh.getActiveRange().getRow();
  if (sh.getName() !== CONFIG.sheetName || r < 2) return SpreadsheetApp.getUi().alert('Select a row in the tab "Abstracts" first.');
  const id = String(sh.getRange(r, COLS.id).getValue()).trim();
  const d = dataObject(id);
  if (!d) return SpreadsheetApp.getUi().alert('No form data found for ' + id + '.');
  const files = rebuildWordFiles(d);
  sh.getRange(r, COLS.docx).setFormula('=HYPERLINK("' + files.docx.getUrl() + '","Open (Word)")');
  addNote(sh, r, 'Word files rebuilt ' + fmtDateTime(new Date()));
  SpreadsheetApp.getUi().alert('Word files rebuilt for ' + id + ':\n' + files.docx.getUrl() + '\n' + files.blind.getUrl());
}

function rebuildWordFiles(d) {
  const F = folders();
  const a = { id: d.id, title: d.title, authors: String(d.authors).split('; ').filter(Boolean), affils: String(d.affiliations).split('; ').map(s => s.replace(/^\d+\.\s*/, '')),
    category: d.category, studyType: d.studyType, body: d.abstract, keywords: d.keywords };
  let photo = null;
  try { const pf = DriveApp.getFileById(d.photoId); const bl = pf.getBlob(); photo = { bytes: bl.getBytes(), png: /png/i.test(bl.getContentType()) }; } catch (err) { photo = null; }
  // keep the folder of the current file (Submitted or Abstract book), trash the old files
  let folderFull = F.submitted, folderBlind = F.blinded;
  try { const old = DriveApp.getFileById(d.docxId); const par = old.getParents(); if (par.hasNext()) folderFull = par.next(); old.setTrashed(true); } catch (err) {}
  try { DriveApp.getFileById(d.blindId).setTrashed(true); } catch (err) {}
  const files = writeWordFiles(a, photo, d.name, folderFull, folderBlind);
  const dt = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.dataSheetName);
  dt.getRange(d.row, DCOLS.docxId).setValue(files.docx.getId()); dt.getRange(d.row, DCOLS.blindId).setValue(files.blind.getId());
  dt.getRange(d.row, DCOLS.docxUrl).setValue(files.docx.getUrl()); dt.getRange(d.row, DCOLS.blindUrl).setValue(files.blind.getUrl());
  return files;
}

/* -------------------------------------------------------- edit trigger */

/** Installable onEdit: "Abstract book" yes/no (both tabs) moves the Word file; "Send decision" yes sends the decision. */
function onSheetEdit(e) {
  const sh = e.range.getSheet(), name = sh.getName(), col = e.range.getColumn(), r = e.range.getRow();
  if (r < 2 || e.range.getNumRows() !== 1 || e.range.getNumColumns() !== 1) return;
  const val = String(e.range.getValue()).trim().toLowerCase();
  if (name === CONFIG.reviewSheetName && col === RCOLS.inBook) {
    const id = String(sh.getRange(r, RCOLS.id).getValue()).trim();
    if (id && (val === 'yes' || val === 'no')) setInBook(id, val === 'yes');
  } else if (name === CONFIG.sheetName && col === COLS.inBook) {
    const id = String(sh.getRange(r, COLS.id).getValue()).trim();
    if (id && (val === 'yes' || val === 'no')) setInBook(id, val === 'yes');
  } else if (name === CONFIG.sheetName && col === COLS.sendDecision) {
    if (val !== 'yes') return;
    const a = rowObject(sh, r);
    if (!a.decision) {
      addNote(sh, r, 'Choose a Decision in column Q first, then set "Send decision" to yes again.');
      e.range.setValue('no');
      return;
    }
    if (a.decisionSent) return;                                // already sent – use the menu to re-send
    sendDecisionMail(a);
    sh.getRange(r, COLS.decisionSent).setValue(new Date());
  }
}

/** Moves the Word file of an abstract into (or out of) the folder "Abstract book (Word)" and mirrors the mark in both tabs. */
function setInBook(id, inBook) {
  const ss = SpreadsheetApp.getActiveSpreadsheet(), F = folders();
  const d = dataObject(id);
  if (!d) return;
  let moved = false;
  if (d.docxId) {
    try { DriveApp.getFileById(d.docxId).moveTo(inBook ? F.book : F.submitted); moved = true; } catch (err) { moved = false; }
  }
  const mark = inBook ? 'yes' : 'no';
  const sh = ss.getSheetByName(CONFIG.sheetName), r = findRow(sh, COLS.id, id);
  if (r) {
    if (String(sh.getRange(r, COLS.inBook).getValue()).toLowerCase() !== mark) sh.getRange(r, COLS.inBook).setValue(mark);
    addNote(sh, r, moved
      ? (inBook ? 'Word file moved to "' + CONFIG.subfolders.book + '" ' : 'Word file moved back to "' + CONFIG.subfolders.submitted + '" ') + fmtDateTime(new Date())
      : 'Word file not found – could not be moved (' + fmtDateTime(new Date()) + ')');
  }
  const rv = ss.getSheetByName(CONFIG.reviewSheetName), rr = findRow(rv, RCOLS.id, id);
  if (rr && String(rv.getRange(rr, RCOLS.inBook).getValue()).toLowerCase() !== mark) rv.getRange(rr, RCOLS.inBook).setValue(mark);
}

function menuSendDecision() {
  const sh = SpreadsheetApp.getActiveSheet(); const r = sh.getActiveRange().getRow();
  if (sh.getName() !== CONFIG.sheetName || r < 2) return SpreadsheetApp.getUi().alert('Select a row in the tab "Abstracts" first.');
  const a = rowObject(sh, r);
  if (!a.decision) return SpreadsheetApp.getUi().alert('Choose a Decision in column Q first.');
  sendDecisionMail(a); sh.getRange(r, COLS.decisionSent).setValue(new Date()); sh.getRange(r, COLS.sendDecision).setValue('yes');
  SpreadsheetApp.getUi().alert('Decision "' + a.decision + '" sent to ' + a.email);
}

function menuResendReceipt() {
  const sh = SpreadsheetApp.getActiveSheet(); const r = sh.getActiveRange().getRow();
  if (sh.getName() !== CONFIG.sheetName || r < 2) return SpreadsheetApp.getUi().alert('Select a row in the tab "Abstracts" first.');
  const a = rowObject(sh, r), d = dataObject(a.id);
  let blob = null;
  try { blob = DriveApp.getFileById(d.docxId).getBlob(); } catch (err) { blob = null; }
  sendReceivedMail(a, d, blob);
  SpreadsheetApp.getUi().alert('Receipt re-sent to ' + a.email + (blob ? ' (with the Word file).' : ' (Word file not found – sent without attachment).'));
}

/** Saves a ZIP (Abstracts.csv, the photos and the Word files of the abstracts marked for the book) in Drive – input for book/make_abstract_book.js. */
function menuExportBook() {
  const ss = SpreadsheetApp.getActiveSpreadsheet(), F = folders();
  const sh = ss.getSheetByName(CONFIG.sheetName), dt = ss.getSheetByName(CONFIG.dataSheetName);
  const work = {};
  sh.getDataRange().getValues().slice(1).forEach(v => { if (v[COLS.id - 1]) work[String(v[COLS.id - 1])] = v; });
  const header = DATA_HEADERS.slice(0, DCOLS.declarations).concat(['Decision (committee)', 'Rank in category', 'Abstract book', 'Average']);
  const rows = [], ids = [];
  dt.getDataRange().getValues().slice(1).forEach(v => {
    const id = String(v[DCOLS.id - 1] || ''); if (!id) return;
    const w = work[id] || [];
    const decision = String(w[COLS.decision - 1] || ''), inBook = String(w[COLS.inBook - 1] || '').toLowerCase() === 'yes';
    if (!(inBook || /^Accepted/i.test(decision))) return;
    ids.push(id);
    rows.push(v.slice(0, DCOLS.declarations).concat([decision, w[COLS.rank - 1], inBook ? 'yes' : 'no', w[COLS.average - 1]]));
  });
  const csvCell = v => { const s = v instanceof Date ? Utilities.formatDate(v, CONFIG.timezone, 'yyyy-MM-dd HH:mm') : String(v == null ? '' : v); return '"' + s.replace(/"/g, '""') + '"'; };
  const csv = [header].concat(rows).map(r => r.map(csvCell).join(',')).join('\r\n');
  const blobs = [Utilities.newBlob('﻿' + csv, 'text/csv', 'Abstracts.csv')];
  let nPhotos = 0, nWord = 0;
  const starts = f => ids.some(id => f.getName().indexOf(id) === 0);
  let it = F.photos.getFiles();
  while (it.hasNext()) { const f = it.next(); if (starts(f)) { blobs.push(f.getBlob().setName('photos/' + f.getName())); nPhotos++; } }
  [F.book, F.submitted].forEach(folder => {
    const files = folder.getFiles();
    while (files.hasNext()) { const f = files.next(); if (starts(f)) { blobs.push(f.getBlob().setName('word/' + f.getName())); nWord++; } }
  });
  const zip = F.parent.createFile(Utilities.zip(blobs, 'SKAA2027_abstract_book_export_' + Utilities.formatDate(new Date(), CONFIG.timezone, 'yyyyMMdd') + '.zip'));
  SpreadsheetApp.getUi().alert('Export saved in Google Drive (folder "' + CONFIG.folderName + '"): ' + zip.getName() + '\n' + zip.getUrl() + '\n\n' + rows.length + ' abstracts, ' + nPhotos + ' photos, ' + nWord + ' Word files. Unzip it and run:\n node make_abstract_book.js --csv Abstracts.csv --photos photos');
}

/* ---------------------------------------------------------------- mails */

function sendReceivedMail(a, d, docxBlob) {
  const subject = 'SKAA 2027 – abstract received (' + a.id + ')';
  const body = `<p>Dear ${esc(a.name)},</p>
<p>thank you for submitting a poster abstract to <strong>SKAA 2027 – From injury to play!</strong> (4–5 November 2027, Grand Hotel Bernardin, Portorož). This e-mail confirms that we have received it. Your abstract is attached as a Word file in the layout of the abstract book – please check it and keep it for your records.</p>
<p>The Scientific Committee will review all abstracts after the submission deadline (30 September 2027). You will be notified of the decision by e-mail <strong>by ${CONFIG.notificationBy}</strong>, together with the poster design instructions and, if your abstract is selected, the details of the Poster Battle.</p>`
    + box('Submission details', [
      ['Abstract no.', '<b>' + esc(a.id) + '</b>'],
      ['Presenting author', esc(a.name) + (d && d.institution ? ', ' + esc(d.institution) : '')],
      ['Title', esc(a.title)],
      ['Category', esc(a.category)],
      ['Study type', esc(a.studyType)],
      ['Poster Battle', a.posterBattle === 'yes' ? 'Yes – I would like to take part' : 'No – poster only'],
      ['Submitted', fmtDateTime(a.submitted)]
    ])
    + `<p><strong>Good to know</strong></p><ul>
<li>Corrections are possible until 30 September 2027 – reply to this e-mail with the corrected text and the abstract number in the subject line.</li>
<li>The presenting author must register for the symposium by ${CONFIG.registrationDeadline} (<a href="${CONFIG.siteUrl}/registration.html" style="color:#2a8a99">registration</a>).</li>
<li>The four highest-scoring abstracts in each category are invited to the Poster Battle; the winner of each category receives a two-week fellowship with the SKAA faculty.</li>
<li>Full details: <a href="${CONFIG.instructionsUrl}" style="color:#2a8a99">Instructions for authors (PDF)</a>.</li></ul>`
    + signature();
  mail(a, subject, body, docxBlob ? [docxBlob] : null);
}

function sendDecisionMail(a) {
  const reg = `<a href="${CONFIG.siteUrl}/registration.html" style="color:#2a8a99">registration</a>`;
  const poster = CONFIG.posterInstructionsUrl
    ? ` The poster design instructions are available <a href="${CONFIG.posterInstructionsUrl}" style="color:#2a8a99">here</a>.`
    : ' The poster design instructions will follow in a separate e-mail.';
  let subject, body;
  if (a.decision === 'Accepted – Poster Battle') {
    subject = 'SKAA 2027 – abstract accepted for the Poster Battle (' + a.id + ')';
    body = `<p>Dear ${esc(a.name)},</p>
<p>congratulations! The Scientific Committee has <strong>accepted</strong> your abstract <em>“${esc(a.title)}”</em> (${esc(a.id)}) for poster presentation at SKAA 2027 and has selected it as one of the <strong>four highest-scoring abstracts in the category ${esc(a.category)}</strong>. You are therefore invited to present it in the <strong>Poster Battle</strong>.</p>
<p>In the Poster Battle you present your poster in <strong>5 minutes</strong>, followed by a joint discussion and voting by the audience and the expert jury. The winner of each category receives a <strong>two-week fellowship with the SKAA faculty</strong>; the winners are announced at the closing of the symposium on 5 November 2027. The exact session (4 or 5 November 2027) will be confirmed with the final programme.</p>
<p>Please <strong>register for the symposium by ${CONFIG.registrationDeadline}</strong> (${reg}) and confirm your participation in the Poster Battle by replying to this e-mail.${poster}</p>`;
  } else if (a.decision === 'Accepted – poster') {
    subject = 'SKAA 2027 – abstract accepted (' + a.id + ')';
    body = `<p>Dear ${esc(a.name)},</p>
<p>we are pleased to inform you that the Scientific Committee has <strong>accepted</strong> your abstract <em>“${esc(a.title)}”</em> (${esc(a.id)}) for poster presentation at SKAA 2027, category ${esc(a.category)}.</p>
<p>Please <strong>register for the symposium by ${CONFIG.registrationDeadline}</strong> (${reg}). Abstracts without a registered presenting author are withdrawn from the programme and the abstract book.${poster}</p>`;
  } else {
    subject = 'SKAA 2027 – decision on your abstract (' + a.id + ')';
    body = `<p>Dear ${esc(a.name)},</p>
<p>thank you for submitting your abstract <em>“${esc(a.title)}”</em> (${esc(a.id)}) to SKAA 2027. After careful review, the Scientific Committee regrets to inform you that it could not be accepted for presentation. The decision of the Committee is final.</p>
<p>We would nevertheless be delighted to welcome you as a participant at SKAA 2027 in Portorož (${reg}).</p>`;
  }
  mail(a, subject, body + signature(), null);
}

/** a = the row object of the abstract (email, name, row). */
function mail(a, subject, bodyInner, attachments) {
  const html = wrap(bodyInner), text = stripTags(bodyInner);
  const msg = { to: a.email, toName: String(a.name || ''), subject: subject, html: html, text: text, replyTo: CONFIG.replyTo, replyToName: 'SKAA 2027 Scientific Committee' };
  if (attachments && attachments.length) msg.attachments = attachments.map(blobForRelay);
  if (CONFIG.committeeCopy) msg.bcc = [CONFIG.committeeCopy];
  try {
    relayPost(msg);
  } catch (err) {
    // fallback: Gmail of the deploying account (with a copy to abstracts@skaa.si), so that the author still receives the e-mail
    const opts = { htmlBody: html, name: CONFIG.fromName, replyTo: CONFIG.replyTo, bcc: CONFIG.committeeCopy || CONFIG.fromAddress };
    if (attachments && attachments.length) opts.attachments = attachments;
    GmailApp.sendEmail(a.email, subject, text, opts);
    noteFallback(a, subject, err);
  }
}

/** Writes into column T that an e-mail went through Gmail because the relay failed. */
function noteFallback(a, subject, err) {
  const note = 'E-mail "' + subject + '" sent through Gmail on ' + fmtDateTime(new Date()) + ' – mail relay failed: ' + (err && err.message ? err.message : err);
  Logger.log(note);
  try {
    const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.sheetName);
    const r = a.row || findRow(sh, COLS.id, a.id);
    if (r) addNote(sh, r, note);
  } catch (e2) { Logger.log(String(e2)); }
}

/* ------------------------------------------------- mail relay (skaa.si) */
/*
 * Since version 2.1 the e-mails are sent by the relay script mail/send.php on the
 * skaa.si hosting from the real mailbox abstracts@skaa.si (SMTP of the hosting; a copy
 * of every e-mail is saved in the "Sent" folder of that mailbox). Gmail's "Send mail as"
 * for non-Google addresses is discontinued in January 2027, and Apps Script can only send
 * through Gmail – hence the relay. It is protected by a secret token stored here in the
 * Script Properties (SKAA menu → "Mail relay – show token") and on the server in
 * ~/skaa-mail/config.php (see SETUP.txt). If the relay cannot be reached, the e-mail is
 * sent through Gmail instead (from the Gmail address, Reply-To abstracts@skaa.si) and a note is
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
/** The hidden form-data row of an abstract (by abstract no.) as an object, or null. */
function dataObject(id) {
  const dt = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.dataSheetName);
  const r = findRow(dt, DCOLS.id, id);
  if (!r) return null;
  const v = dt.getRange(r, 1, 1, DATA_HEADERS.length).getValues()[0];
  const o = {};
  Object.keys(DCOLS).forEach(k => { o[k] = v[DCOLS[k] - 1]; });
  o.row = r;
  return o;
}
function findRow(sh, col, id) {
  const n = sh.getLastRow(); if (n < 2) return 0;
  const vals = sh.getRange(2, col, n - 1, 1).getValues();
  for (let i = 0; i < vals.length; i++) if (String(vals[i][0]).trim() === String(id).trim()) return i + 2;
  return 0;
}
function addNote(sh, r, text) {
  const cell = sh.getRange(r, COLS.notes); const old = String(cell.getValue() || '');
  cell.setValue((old ? old + ' | ' : '') + text);
}
function fmtDateTime(d) { return d instanceof Date ? Utilities.formatDate(d, CONFIG.timezone, 'd MMMM yyyy, HH:mm') : String(d || ''); }
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
/** HTML body → plain-text alternative. */
function stripTags(h) {
  return h.replace(/<\/(p|tr|li|h\d|div)>/g, '\n').replace(/<br\s*\/?>/g, '\n').replace(/<\/td>/g, '  ').replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
    .replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}
function box(title, rows) {
  return `<table cellpadding="0" cellspacing="0" style="width:100%;border:1px solid #b9dde3;border-radius:10px;font-size:14px;margin:12px 0">
<tr><td colspan="2" style="padding:10px 14px;background:#d9f1f4;color:#1f4a52;font-weight:bold;text-transform:uppercase;letter-spacing:1px;font-size:12px">${title}</td></tr>` +
    rows.map(([k, v]) => `<tr><td style="padding:7px 14px;color:#527178;width:38%">${k}</td><td style="padding:7px 14px">${v}</td></tr>`).join('') + '</table>';
}
function signature() {
  return `<p style="margin-top:16px">Kind regards,<br><strong>The SKAA 2027 Scientific Committee</strong><br>Ivana Hrvatin · Benjamin Marjanovič</p>
<p style="font-size:12px;color:#527178;border-top:1px solid #b9dde3;padding-top:10px">Abstracts: abstracts@skaa.si · Conference secretariat: Teja Kučina · info@skaa.si · +386 31 290 660<br>Organised by Ortopedska bolnišnica Valdoltra, Arbor Mea Medical and SSASST · Under the patronage of ESSKA and SECEC-ESSSE</p>`;
}
function wrap(inner) {
  return `<div style="background:#f3fafb;padding:24px 12px;font-family:Arial,Helvetica,sans-serif;color:#1b3338">
<div style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #b9dde3;border-radius:12px;overflow:hidden">
<div style="background:#1f4a52;padding:22px 28px"><div style="font-size:30px;font-weight:900;letter-spacing:-1px;color:#7fd6e0;line-height:1">S<span style="color:#fff">K</span>AA <span style="color:#fff;font-size:18px;letter-spacing:0">2027</span></div>
<div style="margin-top:6px;font-size:12px;letter-spacing:2px;text-transform:uppercase;color:#d9f1f4">Shoulder Knee Arthroscopy to Arthroplasty Symposium · 4–5 November 2027 · Portorož</div></div>
<div style="padding:24px 28px;font-size:15px;line-height:1.55">${inner}</div></div></div>`;
}

/* ------------------------------------------------------------- test */

/** Run from the editor: writes two sample Word files (full + blinded) into the Drive folders – no row, no e-mail. Delete them afterwards. */
function testBuild() {
  const F = folders();
  const a = { id: 'TEST-000', title: 'Test abstract – return to play after arthroscopic Bankart repair', authors: ['Ana Novak', 'Marko Kralj'],
    affils: ['Ortopedska bolnišnica Valdoltra, Ankaran, Slovenia', 'Faculty of Health Sciences, University of Ljubljana, Slovenia'],
    category: 'Shoulder orthopaedics', studyType: 'Original research',
    body: 'Background and aim: A test of the Word file.\nMethods: Built by the Apps Script of the sheet.\nResults: Header, title, author band, body and keywords.\nConclusion: Delete this file after checking it.',
    keywords: 'test, Word file, abstract book' };
  const files = writeWordFiles(a, null, 'Test', F.submitted, F.blinded);
  Logger.log(files.docx.getUrl() + '\n' + files.blind.getUrl());
}

/* ------------------------------------------------- Word (.docx) abstract files
 * Builds one abstract as a Word file in the layout of the abstract book
 * (book/make_abstract_book.js: same styles, colours, fonts and author band), so
 * the files in the Drive folder "Abstract book (Word)" can be dropped into the
 * book one to one. Pure functions – no Google services – shared with the local
 * test (node).
 *
 *   docxParts(a, photo, blinded) → [{ name, mime, text | bytes }]
 *     a      { id, title, authors[], affils[], category, studyType, body, keywords }
 *     photo  { bytes: number[] (signed or unsigned), png: boolean } or null
 *     blinded true → review copy without the author band (no names, no photo)
 */
var DOCX = {
  C: { teal: '2A8A99', deep: '1F4A52', aqua: '7FD6E0', soft: 'D9F1F4', line: 'B9DDE3', muted: '527178', fg: '1B3338' },
  display: 'Arial', body: 'Calibri',
  CW: 9638,                                   // text width in twips (A4, 2 cm margins)
  PHOTO: { w: 1080000, h: 1350000 },          // photo box 3.0 × 3.75 cm in EMU
  NS: 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'
};
var LABEL_RE = /^(Background and aims?|Background and objectives?|Background|Introduction|Aims?|Objectives?|Purpose|Materials? and methods|Patients and methods|Methods|Case (?:presentation|report|description)|Results|Discussion|Conclusions?)\s*[:.–-]\s*/i;

function xmlEsc(s) {
  return String(s == null ? '' : s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
function xRun(text, o) {
  o = o || {};
  var r = '';
  if (o.font) r += '<w:rFonts w:ascii="' + o.font + '" w:hAnsi="' + o.font + '" w:cs="' + o.font + '"/>';
  if (o.bold) r += '<w:b/><w:bCs/>';
  if (o.italic) r += '<w:i/><w:iCs/>';
  if (o.color) r += '<w:color w:val="' + o.color + '"/>';
  if (o.spacing) r += '<w:spacing w:val="' + o.spacing + '"/>';
  if (o.size) r += '<w:sz w:val="' + o.size + '"/><w:szCs w:val="' + o.size + '"/>';
  if (o.sup) r += '<w:vertAlign w:val="superscript"/>';
  return '<w:r>' + (r ? '<w:rPr>' + r + '</w:rPr>' : '') + '<w:t xml:space="preserve">' + xmlEsc(text) + '</w:t></w:r>';
}
function xPara(runs, o) {
  o = o || {};
  var p = '';
  if (o.style) p += '<w:pStyle w:val="' + o.style + '"/>';
  if (o.keepNext) p += '<w:keepNext/>';
  if (o.border) p += '<w:pBdr>' + o.border + '</w:pBdr>';
  if (o.tabs) p += '<w:tabs>' + o.tabs + '</w:tabs>';
  if (o.before != null || o.after != null || o.line) {
    p += '<w:spacing' + (o.before != null ? ' w:before="' + o.before + '"' : '') + (o.after != null ? ' w:after="' + o.after + '"' : '') + (o.line ? ' w:line="' + o.line + '" w:lineRule="auto"' : '') + '/>';
  }
  if (o.align) p += '<w:jc w:val="' + o.align + '"/>';
  return '<w:p>' + (p ? '<w:pPr>' + p + '</w:pPr>' : '') + (runs instanceof Array ? runs.join('') : (runs || '')) + '</w:p>';
}
/** size of a JPEG or PNG from its bytes (Apps Script gives signed bytes – masked) */
function imageSize(bytes) {
  var b = function (i) { return bytes[i] & 0xff; };
  if (b(0) === 0x89 && b(1) === 0x50) return { w: ((b(16) << 24) | (b(17) << 16) | (b(18) << 8) | b(19)) >>> 0, h: ((b(20) << 24) | (b(21) << 16) | (b(22) << 8) | b(23)) >>> 0 };
  var i = 2;
  while (i + 9 < bytes.length) {
    if (b(i) !== 0xff) { i++; continue; }
    var m = b(i + 1);
    if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc) return { h: (b(i + 5) << 8) | b(i + 6), w: (b(i + 7) << 8) | b(i + 8) };
    i += 2 + ((b(i + 2) << 8) | b(i + 3));
  }
  return { w: 4, h: 5 };
}
function fitPhoto(size) {
  var k = Math.min(DOCX.PHOTO.w / size.w, DOCX.PHOTO.h / size.h);
  return { cx: Math.max(1, Math.round(size.w * k)), cy: Math.max(1, Math.round(size.h * k)) };
}
function xDrawing(rId, d) {
  return '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="' + d.cx + '" cy="' + d.cy + '"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="1" name="Photo of the presenting author"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="photo"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="' + rId + '"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="' + d.cx + '" cy="' + d.cy + '"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>';
}
/** authors + affiliations as in the book: numbered unique affiliations, superscripts only when there are several */
function organiseAuthors(a) {
  var uniq = [], sup = [];
  a.authors.forEach(function (_, j) {
    var aff = String(a.affils[j] || '').trim();
    if (!aff) { sup.push(''); return; }
    var k = -1;
    for (var i = 0; i < uniq.length; i++) if (uniq[i].toLowerCase() === aff.toLowerCase()) { k = i; break; }
    if (k < 0) { uniq.push(aff); k = uniq.length - 1; }
    sup.push(String(k + 1));
  });
  if (uniq.length < 2) sup = sup.map(function () { return ''; });
  return { uniqueAffils: uniq, sup: sup };
}
function xAuthorTable(a, photoRel, dims) {
  var C = DOCX.C, CW = DOCX.CW, PW = 2300, org = organiseAuthors(a);
  var runs = [];
  a.authors.forEach(function (name, i) {
    if (i) runs.push(xRun(', '));
    runs.push(xRun(name, { bold: i === 0 }));
    if (org.sup[i]) runs.push(xRun(org.sup[i], { sup: true }));
  });
  var info = [xPara(runs, { style: 'SKAAAuthors' })];
  org.uniqueAffils.forEach(function (aff, i) {
    var r = org.uniqueAffils.length > 1 ? [xRun(String(i + 1), { sup: true }), xRun(' ')] : [];
    info.push(xPara(r.concat([xRun(aff)]), { style: 'SKAAAffiliations' }));
  });
  var nil = '<w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/>';
  var shd = '<w:shd w:val="clear" w:color="auto" w:fill="' + C.soft + '"/>';
  var mar = function (t, l, b, r) { return '<w:tcMar><w:top w:w="' + t + '" w:type="dxa"/><w:left w:w="' + l + '" w:type="dxa"/><w:bottom w:w="' + b + '" w:type="dxa"/><w:right w:w="' + r + '" w:type="dxa"/></w:tcMar>'; };
  return '<w:tbl><w:tblPr><w:tblW w:w="' + CW + '" w:type="dxa"/><w:tblBorders>' + nil + '<w:insideH w:val="nil"/><w:insideV w:val="nil"/></w:tblBorders><w:tblLayout w:type="fixed"/><w:tblLook w:val="0000" w:firstRow="0" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="0"/></w:tblPr>'
    + '<w:tblGrid><w:gridCol w:w="' + PW + '"/><w:gridCol w:w="' + (CW - PW) + '"/></w:tblGrid><w:tr>'
    + '<w:tc><w:tcPr><w:tcW w:w="' + PW + '" w:type="dxa"/><w:tcBorders><w:top w:val="nil"/><w:left w:val="single" w:sz="36" w:space="0" w:color="' + C.teal + '"/><w:bottom w:val="nil"/><w:right w:val="nil"/></w:tcBorders>' + shd + mar(160, 200, 160, 160) + '<w:vAlign w:val="top"/></w:tcPr>'
    + xPara(photoRel ? [xDrawing(photoRel, dims)] : [], { after: 0 }) + '</w:tc>'
    + '<w:tc><w:tcPr><w:tcW w:w="' + (CW - PW) + '" w:type="dxa"/><w:tcBorders>' + nil + '</w:tcBorders>' + shd + mar(160, 0, 160, 200) + '<w:vAlign w:val="center"/></w:tcPr>' + info.join('') + '</w:tc>'
    + '</w:tr></w:tbl>';
}
function xBodyParagraphs(text) {
  var C = DOCX.C, out = [];
  String(text == null ? '' : text).split(/\r?\n+/).forEach(function (line) {
    line = line.trim(); if (!line) return;
    var m = line.match(LABEL_RE);
    var runs = m ? [xRun(m[1].replace(/\s+/g, ' ') + ': ', { bold: true, color: C.deep }), xRun(line.slice(m[0].length))] : [xRun(line)];
    out.push(xPara(runs, { style: 'SKAABody' }));
  });
  return out;
}
function xStyles() {
  var C = DOCX.C, D = DOCX.display, B = DOCX.body;
  var font = function (f) { return '<w:rFonts w:ascii="' + f + '" w:hAnsi="' + f + '" w:cs="' + f + '" w:eastAsia="' + f + '"/>'; };
  var sz = function (n) { return '<w:sz w:val="' + n + '"/><w:szCs w:val="' + n + '"/>'; };
  var style = function (id, name, pPr, rPr, extra) {
    return '<w:style w:type="paragraph" w:styleId="' + id + '"><w:name w:val="' + name + '"/><w:basedOn w:val="Normal"/>' + (extra || '') + '<w:qFormat/>' + (pPr ? '<w:pPr>' + pPr + '</w:pPr>' : '') + (rPr ? '<w:rPr>' + rPr + '</w:rPr>' : '') + '</w:style>';
  };
  return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:styles ' + DOCX.NS + '>'
    + '<w:docDefaults><w:rPrDefault><w:rPr>' + font(B) + '<w:color w:val="' + C.fg + '"/>' + sz(21) + '<w:lang w:val="en-GB"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="80" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    + '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
    + style('Heading2', 'heading 2', '<w:keepNext/><w:spacing w:before="0" w:after="200" w:line="264" w:lineRule="auto"/><w:outlineLvl w:val="1"/>', font(D) + '<w:b/><w:bCs/><w:color w:val="' + C.deep + '"/>' + sz(30), '<w:next w:val="Normal"/>')
    + style('SKAAMeta', 'SKAA Meta', '<w:keepNext/><w:spacing w:before="0" w:after="140"/>', font(D) + '<w:b/><w:bCs/><w:color w:val="' + C.teal + '"/>' + sz(15), '<w:next w:val="Heading2"/>')
    + style('SKAAAuthors', 'SKAA Authors', '<w:spacing w:after="60" w:line="264" w:lineRule="auto"/>', sz(22), '<w:next w:val="SKAAAffiliations"/>')
    + style('SKAAAffiliations', 'SKAA Affiliations', '<w:spacing w:after="20" w:line="252" w:lineRule="auto"/>', '<w:color w:val="' + C.muted + '"/>' + sz(18))
    + style('SKAABody', 'SKAA Body', '<w:spacing w:after="100" w:line="276" w:lineRule="auto"/><w:jc w:val="both"/>', sz(21))
    + style('SKAAKeywords', 'SKAA Keywords', '<w:pBdr><w:top w:val="single" w:sz="6" w:space="6" w:color="' + C.line + '"/></w:pBdr><w:spacing w:before="160" w:after="0"/>', '<w:color w:val="' + C.muted + '"/>' + sz(19))
    + style('Header', 'header', '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/>', sz(16))
    + '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
    + '</w:styles>';
}
function xHeader(a, blinded) {
  var C = DOCX.C, D = DOCX.display;
  var right = ('Abstract ' + a.id + (blinded ? '  ·  blinded review copy' : '')).toUpperCase();
  return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:hdr ' + DOCX.NS + '>'
    + xPara([xRun('SKAA', { font: D, size: 20, bold: true, color: C.teal }), xRun(' 2027  ·  Poster abstracts', { font: D, size: 16, bold: true, color: C.muted }),
      '<w:r><w:tab/></w:r>', xRun(right, { font: D, size: 14, bold: true, color: C.teal, spacing: 20 })],
      { style: 'Header', border: '<w:bottom w:val="single" w:sz="6" w:space="4" w:color="' + C.line + '"/>', tabs: '<w:tab w:val="right" w:pos="' + DOCX.CW + '"/>', after: 0 })
    + '</w:hdr>';
}
function docxParts(a, photo, blinded) {
  var C = DOCX.C;
  var withPhoto = !blinded && photo && photo.bytes && photo.bytes.length > 16;
  var ext = withPhoto ? (photo.png ? 'png' : 'jpeg') : '';
  var body = [];
  body.push(xPara([xRun((String(a.category || '') + '   ·   ' + String(a.studyType || '')).toUpperCase(), { spacing: 30 })], { style: 'SKAAMeta' }));
  body.push(xPara([xRun(a.title)], { style: 'Heading2' }));
  if (!blinded) {
    body.push(xAuthorTable(a, withPhoto ? 'rId3' : null, withPhoto ? fitPhoto(imageSize(photo.bytes)) : null));
    body.push(xPara([], { after: 100, line: 120 }));
  }
  body = body.concat(xBodyParagraphs(a.body));
  body.push(xPara([xRun('Keywords: ', { bold: true }), xRun(a.keywords)], { style: 'SKAAKeywords' }));
  var sect = '<w:sectPr><w:headerReference w:type="default" r:id="rId2"/><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/><w:cols w:space="708"/></w:sectPr>';
  var document = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document ' + DOCX.NS + '><w:body>' + body.join('') + sect + '</w:body></w:document>';
  var rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    + '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
    + (withPhoto ? '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/photo.' + ext + '"/>' : '')
    + '</Relationships>';
  var types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    + '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
    + '<Default Extension="jpeg" ContentType="image/jpeg"/><Default Extension="png" ContentType="image/png"/>'
    + '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    + '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    + '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
    + '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    + '</Types>';
  var root = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    + '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    + '</Relationships>';
  var core = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
    + '<dc:title>' + xmlEsc(a.title) + '</dc:title><dc:creator>SKAA 2027</dc:creator><dc:description>' + xmlEsc('Poster abstract ' + a.id + (blinded ? ' – blinded review copy' : '')) + '</dc:description></cp:coreProperties>';
  var parts = [
    { name: '[Content_Types].xml', mime: 'application/xml', text: types },
    { name: '_rels/.rels', mime: 'application/xml', text: root },
    { name: 'docProps/core.xml', mime: 'application/xml', text: core },
    { name: 'word/document.xml', mime: 'application/xml', text: document },
    { name: 'word/styles.xml', mime: 'application/xml', text: xStyles() },
    { name: 'word/_rels/document.xml.rels', mime: 'application/xml', text: rels },
    { name: 'word/header1.xml', mime: 'application/xml', text: xHeader(a, blinded) }
  ];
  if (withPhoto) parts.push({ name: 'word/media/photo.' + ext, mime: photo.png ? 'image/png' : 'image/jpeg', bytes: photo.bytes });
  return parts;
}
