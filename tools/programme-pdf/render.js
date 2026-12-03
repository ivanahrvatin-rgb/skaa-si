// Renders pages.html (faculty + day pages) to pages.pdf with Chromium (Playwright), A4, no browser margins.
const { chromium } = require('playwright'); const path = require('path');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + path.join(__dirname, 'pages.html')); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(200);
  await p.pdf({ path: path.join(__dirname, 'pages.pdf'), width: '210mm', height: '297mm', printBackground: true, margin: { top: 0, right: 0, bottom: 0, left: 0 }, preferCSSPageSize: true });
  await b.close(); console.log('pages.pdf written');
})();
