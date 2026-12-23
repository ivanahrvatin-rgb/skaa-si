// Renders overlay.html (written by patch_invitation.py) to overlay.pdf (A4, transparent background) and prints the right
// edge of every text in pt, in document order.
const { chromium } = require('playwright'); const path = require('path');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + path.join(__dirname, 'overlay.html')); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(200);
  const rights = await p.evaluate(() => [...document.querySelectorAll('.t')].map(e => +(e.getBoundingClientRect().right * 0.75).toFixed(2)));
  await p.pdf({ path: path.join(__dirname, 'overlay.pdf'), width: '210mm', height: '297mm', printBackground: true, omitBackground: true, margin: { top: 0, right: 0, bottom: 0, left: 0 }, preferCSSPageSize: true });
  await b.close();
  console.log(JSON.stringify(rights));
})();
