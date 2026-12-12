const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
const formTag = html.match(/<form id="compiler-form"[^>]*>/)?.[0];
assert.ok(formTag, 'The compiler form should be present.');
assert.doesNotMatch(formTag, /\btarget=/, 'The form must not navigate to a blank target while rendering.');

assert.match(html, /id="compile-progress" class="compile-progress" hidden/);
assert.match(html, /id="compile-progress-label"/);
assert.match(html, /role="progressbar" aria-label="Document generation progress" aria-valuetext="In progress"/);
assert.match(html, /@media \(prefers-reduced-motion: reduce\)/);
assert.match(html, /form\.setAttribute\('aria-busy', 'true'\)/);
assert.match(html, /form\.removeAttribute\('aria-busy'\)/);
assert.match(html, /setCompileProgress\('Preparing document…'\)/);
assert.match(html, /setCompileProgress\(renderingLabel\)/);
assert.match(html, /setCompileProgress\('Finalizing document…'\)/);

assert.match(html, /function openCompletedPdf\(\)/);
assert.match(html, /window\.open\(preparedPdf, '_blank'\)/);
assert.match(html, /openPdfLink\.href = preparedPdf/);
assert.match(html, /openPdfLink\.hidden = false/);
assert.match(html, /Open completed PDF/);
assert.match(html, /browser blocked the new tab/);
assert.doesNotMatch(html, /window\.open\('about:blank'/);

const submitStart = html.indexOf("form.addEventListener('submit', async event =>");
const submitEnd = html.indexOf('\n  });', submitStart);
assert.ok(submitStart >= 0 && submitEnd > submitStart, 'The submit handler should be present.');
const submitHandler = html.slice(submitStart, submitEnd);
const compileIndex = submitHandler.indexOf('await prepareCompilation()');
const openIndex = submitHandler.indexOf('openCompletedPdf()');
assert.ok(compileIndex >= 0 && openIndex > compileIndex,
  'The completed PDF must open only after document generation finishes.');

console.log('Main-page PDF progress, delayed tab opening, popup fallback, and reduced-motion coverage passed.');
