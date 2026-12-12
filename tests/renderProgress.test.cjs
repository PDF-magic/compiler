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
const openStart = html.indexOf('  function rememberPdfPreview(preview) {');
const openEnd = html.indexOf('\n  let submitting = false;', openStart);
assert.ok(openStart >= 0 && openEnd > openStart);
const calls = [];
const navigations = [];
const revoked = [];
const preview = { closed: false, opener: {}, location: {
  replace(url) { navigations.push(url); },
} };
let result = preview;
let manualClick;
const context = vm.createContext({
  preparedPdf: 'blob:completed-pdf',
  pdfPreview: null,
  previewPdfUrl: null,
  isWord: () => false,
  openPdfLink: { hidden: true, addEventListener(type, handler) {
    assert.equal(type, 'click');
    manualClick = handler;
  } },
  compileStatus: { textContent: '' },
  window: { open(...args) { calls.push(args); return result; } },
  URL: { revokeObjectURL(url) { revoked.push(url); } },
});
vm.runInContext(html.slice(openStart, openEnd), context);
const open = () => vm.runInContext('openCompletedPdf()', context);
assert.equal(open(), true);
assert.deepEqual(calls[0], ['blob:completed-pdf', '_blank', 'popup=0,split,splitposition=right']);
assert.equal(preview.opener, null);
assert.equal(context.openPdfLink.hidden, true);
assert.equal(context.compileStatus.textContent, 'PDF generated and opened.');
context.preparedPdf = 'blob:regenerated-pdf';
assert.equal(open(), true);
assert.deepEqual(navigations, ['blob:regenerated-pdf']);
assert.equal(calls.length, 1, 'Regeneration must reuse the original pane.');
assert.deepEqual(revoked, ['blob:completed-pdf']);
assert.equal(context.previewPdfUrl, 'blob:regenerated-pdf');
assert.equal(open(), true);
assert.equal(navigations.length, 1, 'A cached PDF does not need to navigate again.');
// If the existing PDF viewer cannot be navigated, retain the prior URL when the new tab is blocked.
preview.location.replace = () => { throw new Error('Navigation blocked'); };
context.preparedPdf = 'blob:third-pdf';
result = null;
assert.equal(open(), false);
assert.equal(context.openPdfLink.hidden, false);
assert.equal(context.openPdfLink.href, 'blob:third-pdf');
assert.match(context.compileStatus.textContent, /blocked/);
assert.deepEqual(revoked, ['blob:completed-pdf']);
// Closed panes and manual retries open and track a fresh pane.
preview.closed = true;
const replacement = { closed: false, opener: {}, location: {
  replace(url) { navigations.push(url); },
} };
result = replacement;
let prevented = false;
manualClick({ button: 0, preventDefault() { prevented = true; } });
assert.equal(prevented, true);
assert.equal(context.pdfPreview, replacement);
assert.deepEqual(revoked, ['blob:completed-pdf', 'blob:regenerated-pdf']);
context.preparedPdf = 'blob:fourth-pdf';
assert.equal(open(), true);
assert.equal(navigations.at(-1), 'blob:fourth-pdf');
assert.equal(calls.length, 3);
assert.equal(context.openPdfLink.hidden, true);

console.log('Main-page PDF progress, delayed split-view request, normal-tab fallback, and reduced-motion coverage passed.');
