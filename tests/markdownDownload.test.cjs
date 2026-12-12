const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { filenameFromDisposition, downloadFormattedMarkdown } = require('../web/static/markdownDownload.js');

async function run() {
  assert.equal(filenameFromDisposition('attachment; filename="my-report-formatted.md"'), 'my-report-formatted.md');
  assert.equal(filenameFromDisposition('attachment; filename=report-formatted.markdown'), 'report-formatted.markdown');
  assert.equal(filenameFromDisposition(null), 'document-formatted.md');

  const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
  assert.match(html, /<input[^>]*id="download-formatted-markdown"[^>]*type="checkbox"/);
  assert.doesNotMatch(html, /id="download-formatted-markdown"[^>]*\bchecked\b/);
  assert.match(html, /if \(formattedMarkdownOption.checked\) \{/);
  assert.match(html, /openCompletedPdf\(\);[\s\S]*if \(formattedMarkdownOption.checked\)/);
  assert.doesNotMatch(html, /window\.open\('about:blank'/);
  assert.match(html, /if \(wordExport\) \{[\s\S]*downloadWord\(preparedPdf\);[\s\S]*return;[\s\S]*if \(formattedMarkdownOption.checked\)/);
  assert.doesNotMatch(html, /formaction="\/format"/);

  const calls = [];
  const body = { append(link) { calls.push(['append', link.download]); } };
  const link = { click() { calls.push(['click', this.download]); }, remove() { calls.push(['remove']); } };
  const formData = { sample: true };
  const dependencies = {
    documentRoot: { body, createElement(type) { assert.equal(type, 'a'); return link; } },
    createUrl(blob) { calls.push(['createUrl', blob]); return 'blob:formatted'; },
    revokeUrl(url) { calls.push(['revokeUrl', url]); },
    defer(callback, delay) { assert.equal(delay, 1000); callback(); },
    fetchRequest: async (url, options) => {
      calls.push(['fetch', url]);
      assert.deepEqual(options, { method: 'POST', body: formData });
      return {
        ok: true,
        headers: { get(name) {
          if (name === 'content-type') return 'text/markdown; charset=utf-8';
          if (name === 'content-disposition') return 'attachment; filename="original-formatted.md"';
          return null;
        } },
        blob: async () => 'FORMATTED',
      };
    },
  };
  const filename = await downloadFormattedMarkdown(formData, dependencies);
  assert.equal(filename, 'original-formatted.md');
  assert.equal(link.href, 'blob:formatted');
  assert.deepEqual(calls, [
    ['fetch', '/format'],
    ['createUrl', 'FORMATTED'],
    ['append', 'original-formatted.md'],
    ['click', 'original-formatted.md'],
    ['remove'],
    ['revokeUrl', 'blob:formatted'],
  ]);

  const errorDependencies = {
    fetchRequest: async () => ({
      ok: false,
      json: async () => ({ error: 'No source uploaded' }),
    }),
  };
  await assert.rejects(downloadFormattedMarkdown(formData, errorDependencies), /No source uploaded/);
  const wrongTypeDependencies = {
    fetchRequest: async () => ({
      ok: true,
      headers: { get: () => 'application/pdf' },
    }),
  };
  await assert.rejects(downloadFormattedMarkdown(formData, wrongTypeDependencies), /did not return a Markdown file/);
  console.log('Optional Markdown download, separate filename, and completed-PDF sequencing passed.');
}
async function testCompileErrorNotification() {
  const vm = require('node:vm');
  const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
  assert.match(html, /id="compile-error" class="compile-error" hidden/);
  assert.match(html, /role="alert" aria-atomic="true"/);
  assert.match(html, /id="dismiss-compile-error" type="button" aria-label="Dismiss compilation error"/);
  assert.match(html, /\.compile-error\s*\{[\s\S]*?position: fixed;[\s\S]*?bottom: 16px;/);
  const start = html.indexOf('  function clearCompileError()');
  const end = html.indexOf("  outputFormat.addEventListener('change'", start);
  assert.ok(start >= 0 && end > start);
  const compileError = { hidden: true };
  const compileErrorMessage = { textContent: '' };
  const compileStatus = { textContent: '' };
  const callbacks = {};
  const renderButton = { disabled: false, textContent: 'Compile PDF', classList: { add() {}, remove() {} } };
  const compileProgress = { hidden: true };
  const compileProgressLabel = { textContent: '' };
  const openPdfLink = { hidden: true, href: '', removeAttribute(name) {
    if (name === 'href') this.href = '';
  } };
  const form = { elements: [], attributes: {}, addEventListener(type, handler, capture) {
    assert.equal(capture, true);
    callbacks[type] = handler;
  }, setAttribute(name, value) {
    this.attributes[name] = value;
  }, removeAttribute(name) {
    delete this.attributes[name];
  } };
  const revoked = [];
  const context = vm.createContext({
    compileError, compileErrorMessage, compileStatus, renderButton, form,
    compileProgress, compileProgressLabel, openPdfLink,
    compileVersion: 0, preparedPdf: null, previewPdfUrl: null, compileRequest: undefined,
    AbortController, hasDocument: () => true, isWord: () => false,
    documentFormData: () => ({}),
    document: { getElementById: id => {
      assert.equal(id, 'dismiss-compile-error');
      return { addEventListener: (type, handler) => { callbacks[type] = handler; } };
    } },
    URL: { createObjectURL: () => 'blob:pdf', revokeObjectURL(url) { revoked.push(url); } },
  });
  vm.runInContext(html.slice(start, end), context);
  const runCompile = () => vm.runInContext('prepareCompilation()', context);
  context.fetch = async () => ({ ok: false, json: async () => ({ error: '<server error>' }) });
  await runCompile();
  assert.equal(compileError.hidden, false);
  assert.equal(compileErrorMessage.textContent, '<server error>');
  assert.equal(compileStatus.textContent, '<server error>');
  assert.equal(compileProgress.hidden, true);
  assert.equal(form.attributes['aria-busy'], undefined);
  assert.equal(renderButton.disabled, false);
  callbacks.click();
  assert.equal(compileError.hidden, true);
  assert.equal(compileErrorMessage.textContent, '');
  context.fetch = async () => { throw new Error('Network unavailable'); };
  await runCompile();
  assert.equal(compileErrorMessage.textContent, 'Network unavailable');
  const invalid = { willValidate: true, validity: { valid: false }, name: 'commit',
    closest: () => null, getAttribute: () => null };
  form.elements.push(invalid);
  callbacks.invalid({ target: invalid });
  assert.equal(compileErrorMessage.textContent, 'Check commit before compiling.');
  await runCompile();
  assert.equal(compileError.hidden, false);
  form.elements.length = 0;
  context.fetch = async () => ({ ok: true, headers: { get: () => 'text/html' } });
  await runCompile();
  assert.match(compileErrorMessage.textContent, /did not return the selected format/);
  context.fetch = async () => ({ ok: true, headers: { get: () => 'application/pdf' }, blob: async () => 'pdf' });
  await runCompile();
  assert.equal(compileError.hidden, true);
  assert.equal(context.preparedPdf, 'blob:pdf');
  assert.equal(compileProgress.hidden, true);
  assert.equal(openPdfLink.hidden, true);
  vm.runInContext('invalidateCompilation()', context);
  assert.equal(compileError.hidden, true);
  assert.equal(context.preparedPdf, null);
  assert.deepEqual(revoked, ['blob:pdf']);
  // Editing settings must not revoke a PDF still displayed in an open pane.
  context.preparedPdf = 'blob:displayed';
  context.previewPdfUrl = 'blob:displayed';
  vm.runInContext('invalidateCompilation()', context);
  assert.equal(context.preparedPdf, null);
  assert.deepEqual(revoked, ['blob:pdf']);
  // Failed regeneration must leave the displayed URL intact.
  context.fetch = async () => ({ ok: false, json: async () => ({ error: 'Render failed' }) });
  await runCompile();
  assert.equal(context.previewPdfUrl, 'blob:displayed');
  assert.deepEqual(revoked, ['blob:pdf']);
  // A stale, aborted request must not resurrect a dismissed error.
  let reject;
  context.fetch = () => new Promise((resolve, rejectRequest) => { reject = rejectRequest; });
  const pending = runCompile();
  vm.runInContext('invalidateCompilation()', context);
  reject(new Error('Aborted'));
  await pending;
  assert.equal(compileError.hidden, true);
  console.log('Compilation error notification, dismissal, validation, retries, and cancellation passed.');
}

run().then(testCompileErrorNotification).catch(error => { console.error(error); process.exitCode = 1; });
