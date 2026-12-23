// Renders overlay.html (written by patch_base.py) to overlay.pdf: A4, transparent background.
// Prints the number of lines of each "Main topics" paragraph as JSON on the last line.
const { chromium } = require('playwright'); const path = require('path');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + path.join(__dirname, 'overlay.html')); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(200);
  const lines = await p.evaluate(() => [...document.querySelectorAll('.p')].map(el => {
    const r = document.createRange(); r.selectNodeContents(el);
    return new Set([...r.getClientRects()].map(c => Math.round(c.top))).size;
  }));
  await p.pdf({ path: path.join(__dirname, 'overlay.pdf'), width: '210mm', height: '297mm', printBackground: true, omitBackground: true, margin: { top: 0, right: 0, bottom: 0, left: 0 }, preferCSSPageSize: true });
  await b.close(); console.log(JSON.stringify(lines));
})();
