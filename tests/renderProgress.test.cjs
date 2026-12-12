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
assert.match(html, /window\.open\(preparedPdf, '_blank', 'popup=0,split,splitposition=right'\)/);
assert.match(html, /id="open-completed-pdf"[^>]*target="_blank"[^>]*windowfeatures="split,splitposition=right"/);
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

// Exercise the actual preview function with supported and blocked opening.
const vm = require('node:vm');
const openStart = html.indexOf('  function openCompletedPdf() {');
const openEnd = html.indexOf('\n  let submitting = false;', openStart);
assert.ok(openStart >= 0 && openEnd > openStart);
const calls = [];
const preview = { closed: false, opener: {} };
let result = preview;
const context = vm.createContext({
  preparedPdf: 'blob:completed-pdf',
  openPdfLink: { hidden: true },
  compileStatus: { textContent: '' },
  window: { open(...args) { calls.push(args); return result; } },
});
vm.runInContext(html.slice(openStart, openEnd), context);
assert.equal(vm.runInContext('openCompletedPdf()', context), true);
assert.deepEqual(calls[0], ['blob:completed-pdf', '_blank', 'popup=0,split,splitposition=right']);
assert.equal(preview.opener, null);
assert.equal(context.openPdfLink.hidden, true);
assert.equal(context.compileStatus.textContent, 'PDF generated and opened.');
result = null;
assert.equal(vm.runInContext('openCompletedPdf()', context), false);
assert.equal(context.openPdfLink.hidden, false);
assert.equal(context.openPdfLink.href, 'blob:completed-pdf');
assert.match(context.compileStatus.textContent, /blocked/);

console.log('Main-page PDF progress, delayed split-view request, normal-tab fallback, and reduced-motion coverage passed.');
