const assert = require('node:assert/strict');
const { exportConfiguration, importConfiguration, exportBundle, importBundle } = require('../web/static/configuration.js');

function control(name, value, type = 'text', options = []) {
  return {
    name, value, type, checked: type === 'checkbox', maxLength: -1,
    tagName: type === 'select-one' ? 'SELECT' : 'INPUT',
    options: options.map(value => ({ value })), events: [],
    checkValidity() { return this.value !== 'invalid'; },
    cloneNode() { return { ...this }; },
    dispatchEvent(event) { this.events.push(event.type); this.onChange?.(event); },
  };
}
function fixture() {
  const style = control('render_style', 'professional', 'select-one', ['classic', 'professional']);
  const size = control('body_font_size', '13');
  const checked = control('admonitions_enabled', '1', 'checkbox');
  checked.checked = false;
  const quoteNumbers = control('quote_inline_number_footnotes', '1', 'checkbox');
  quoteNumbers.checked = false;
  const fallback = control('admonitions_enabled', '0', 'hidden');
  const source = control('source', 'uploaded.md', 'file');
  const markdown = control('markdown', 'Original document');
  const form = { elements: [style, size, fallback, checked, quoteNumbers, source, markdown] };
  style.onChange = () => { size.value = '12'; };
  return { form, style, size, checked, quoteNumbers, source, markdown };
}

{
  const fields = fixture();
  const config = JSON.parse(JSON.stringify(exportConfiguration(fields.form)));
  assert.deepEqual(config.settings, {
    render_style: 'professional', body_font_size: '13', admonitions_enabled: false,
    quote_inline_number_footnotes: false,
  });
  fields.style.value = 'classic';
  fields.size.value = '11';
  fields.checked.checked = true;
  fields.quoteNumbers.checked = true;
  importConfiguration(fields.form, config);
  assert.equal(fields.style.value, 'professional');
  assert.equal(fields.size.value, '13', 'Saved overrides must survive style reset');
  assert.equal(fields.checked.checked, false, 'Unchecked settings must round-trip');
  assert.equal(fields.quoteNumbers.checked, false, 'Opt-in quotation syntax must remain disabled');
  assert.equal(fields.source.value, 'uploaded.md');
  assert.equal(fields.markdown.value, 'Original document');
  assert.deepEqual(fields.style.events, ['change']);
  assert.deepEqual(fields.size.events, ['input', 'change']);
}

for (const [setting, value] of [
  ['render_style', 'unknown'], ['body_font_size', 'invalid'],
  ['admonitions_enabled', 'false'], ['quote_inline_number_footnotes', 'true'],
  ['source', 'overwrite.md'],
  ['markdown', 'overwrite document'], ['unknown', 'value'],
]) {
  const fields = fixture();
  const before = exportConfiguration(fields.form);
  const config = { ...before, settings: { body_font_size: '14', [setting]: value } };
  assert.throws(() => importConfiguration(fields.form, config));
  assert.deepEqual(exportConfiguration(fields.form), before, 'Invalid import must be atomic');
  assert.equal(fields.size.events.length, 0);
}

for (const config of [null, {}, {format:'pdf-compiler-config',version:2,settings:{}},
  {format:'pdf-compiler-config',version:1,settings:[]}]) {
  assert.throws(() => importConfiguration(fixture().form, config));
}
console.log('Configuration round-trip, preset overrides, validation, and document preservation passed.');

// Signature spacing is independent and round-trips as ordinary numeric controls.
{
  const fields = fixture();
  const block = control('signature_block_spacing', '24', 'number');
  const line = control('signature_line_spacing', '36.5', 'number');
  fields.form.elements.push(block, line);
  const saved = exportConfiguration(fields.form);
  block.value = line.value = '0';
  importConfiguration(fields.form, saved);
  assert.equal(block.value, '24');
  assert.equal(line.value, '36.5');
}

// The PR #37 editor stores its layout separately from ordinary visible controls.
{
  const { validateLetterheadConfiguration } = require('../web/static/letterheadLayout.js');
  const fields = fixture();
  const layout = control('letterhead_layout', '', 'hidden');
  const enabled = control('letterhead_layout_enabled', '1', 'checkbox');
  fields.form.elements.push(layout, enabled);
  let serialized = JSON.stringify({fields:[{
    kind:'custom', id:'custom-7', label:'Tracking', text:'REF-123',
    x:20, y:30, width:40, align:'right', visible:true,
  }]});
  fields.form.letterheadLayout = {
    serialize: () => serialized,
    validate: validateLetterheadConfiguration,
    restore(raw, state) {
      validateLetterheadConfiguration(raw);
      serialized=raw; layout.value=state?raw:''; enabled.checked=state;
    },
  };
  const saved=exportConfiguration(fields.form);
  serialized=JSON.stringify({fields:[]});
  importConfiguration(fields.form,saved);
  assert.deepEqual(exportConfiguration(fields.form),saved);
  enabled.checked=false;
  const disabled=exportConfiguration(fields.form);
  serialized=JSON.stringify({fields:[]});
  importConfiguration(fields.form,disabled);
  assert.deepEqual(exportConfiguration(fields.form),disabled);
  assert.equal(layout.value,'');
  const bad=JSON.parse(JSON.stringify(saved));
  bad.settings.letterhead_layout=JSON.stringify({fields:[{kind:'unexpected'}]});
  assert.throws(()=>importConfiguration(fields.form,bad));
  assert.deepEqual(exportConfiguration(fields.form),disabled);
}

{
  const { inheritedMetadataValues, updateMetadataHints } = require('../web/static/metadataInheritance.js');
  const fields = new Map(Object.entries({
    document_title: { value: 'Comment letter' },
    wordmark: { value: 'BlockTransfer' },
    title: { value: '', placeholder: 'PDF title', dataset: {} },
    author: { value: 'Custom author', placeholder: 'Author', dataset: {} },
    subject: { value: '', placeholder: 'Subject', dataset: {} },
  }));
  const form = { elements: { namedItem: name => fields.get(name) } };
  const hints = new Map(['title', 'author', 'subject'].map(name =>
    ['metadata-' + name + '-hint', { textContent: '' }]));
  const root = { getElementById: id => hints.get(id) };
  assert.deepEqual(inheritedMetadataValues(form), {
    title: 'Comment letter', author: 'BlockTransfer', subject: 'Comment letter',
  });
  updateMetadataHints(form, root);
  assert.equal(fields.get('title').placeholder, 'Comment letter');
  assert.equal(fields.get('subject').placeholder, 'Comment letter');
  assert.equal(fields.get('author').value, 'Custom author', 'Explicit metadata must remain intact');
  fields.get('document_title').value = 'Updated filing';
  updateMetadataHints(form, root);
  assert.equal(fields.get('title').placeholder, 'Updated filing');
  assert.equal(fields.get('title').value, '', 'Inherited placeholders do not become overrides');
  fields.get('document_title').value = '';
  updateMetadataHints(form, root);
  assert.equal(fields.get('title').placeholder, 'PDF title');
  assert.match(hints.get('metadata-title-hint').textContent, /previous PDF/);
}
console.log('Letterhead metadata inheritance previews passed.');

{
  const fs = require('node:fs');
  const path = require('node:path');
  const { createImageAttachments } = require('../web/static/imageAttachments.js');
  const images = createImageAttachments();
  const first = { name: 'statement.png', content: 'first' };
  const second = { name: 'transcript.png', content: 'second' };
  const replacement = { name: 'STATEMENT.png', content: 'updated' };
  images.add([first]);
  images.add([second]);
  assert.deepEqual(images.all().map(entry => entry.file), [first, second]);
  assert.deepEqual(images.selected().map(entry => entry.file), [second]);
  images.add([]);
  assert.deepEqual(images.selected().map(entry => entry.file), [second]);
  images.add([replacement]);
  assert.deepEqual(images.all(), [
    { name: 'statement.png', file: replacement },
    { name: 'transcript.png', file: second },
  ]);
  assert.deepEqual(images.selected(), [{ name: 'statement.png', file: replacement }]);
  const calls = [];
  images.appendTo({ delete: name => calls.push(['delete', name]),
    append: (name, file, filename) => calls.push(['append', name, file, filename]) });
  assert.deepEqual(calls, [
    ['delete', 'inline_images'],
    ['append', 'inline_images', replacement, 'statement.png'],
    ['append', 'inline_images', second, 'transcript.png'],
  ]);
  images.remove('statement.png');
  assert.deepEqual(images.selected(), []);
  assert.deepEqual(images.all(), [{ name: 'transcript.png', file: second }]);
  images.add([first, second, replacement]);
  assert.equal(images.all().length, 2);
  assert.equal(images.selected().length, 2);
  const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
  assert.match(html, /<script src="\/static\/imageAttachments\.js"><\/script>/);
  assert.match(html, /imageAttachments\.add\(inlineImages\.files\)/);
  assert.match(html, /const images = imageAttachments\.selected\(\)/);
  assert.match(html, /imageAttachments\.appendTo\(data\)/);
}
console.log('Incremental image attachments, replacements, removal, and request serialization passed.');

{
  const fs = require('node:fs');
  const path = require('node:path');
  const { selectFolderMarkdown, folderUploadFiles } = require('../web/static/documentFolder.js');
  const file = (name, relative) => ({ name, webkitRelativePath: relative });
  const main = file('ReadMe.md', 'packet/ReadMe.md');
  const nested = file('README.md', 'packet/docs/README.md');
  const notes = file('notes.markdown', 'packet/notes.markdown');
  const image = file('photo.png', 'packet/images/photo.png');
  const pdf = file('form.PDF', 'packet/form.PDF');
  const hidden = file('README.md', 'packet/.cache/README.md');
  assert.equal(selectFolderMarkdown([notes, image, pdf]), notes);
  assert.equal(selectFolderMarkdown([nested, notes, main, hidden, pdf]), main);
  assert.equal(selectFolderMarkdown([notes, nested, hidden]), nested);
  assert.equal(selectFolderMarkdown([image, pdf]), null);
  assert.throws(() => selectFolderMarkdown([notes, file('other.md', 'packet/other.md')]), /README/);
  assert.throws(() => selectFolderMarkdown([nested, file('README.md', 'packet/other/README.md')]), /README/);
  assert.deepEqual(folderUploadFiles([notes, image, pdf, main]), [notes, image, main]);
  const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
  assert.match(html, /<script src="\/static\/documentFolder\.js"><\/script>/);
  assert.match(html, /PdfDocumentFolder\.selectFolderMarkdown\(documentFolder\.files\)/);
  assert.match(html, /PdfDocumentFolder\.folderUploadFiles\(documentFolder\.files\)/);
}
console.log('Document folder README selection and PDF exclusion passed.');

async function testPortableBundle() {
  const { File } = require('node:buffer');
  global.File = File;
  global.DataTransfer = class {
    constructor() {
      this.files = [];
      this.items = { add: file => this.files.push(file) };
    }
  };
  const fields = fixture();
  const values = {
    first_page_header: 'Private filing', document_title: 'In re File No. 123',
    quote_number: 'REF-42', date_value: '2026-12-09', date_format: 'custom',
    custom_date_format: '%B %d, %Y', submission_subtitle: 'Via email',
    addressee: 'Secretary\n100 F Street NE', wordmark: 'Example',
    title: 'PDF metadata title', author: 'Example author', subject: 'Subject',
    keywords: 'one, two', letterhead_preset: 'blocktransfer',
    output_name: 'custom-filename.pdf', output_format: 'pdf',
  };
  const controls = Object.entries(values).map(([name, value]) => control(name, value));
  const options = ['show_date', 'ignore_fenced_frontmatter', 'download_formatted_markdown']
    .map(name => control(name, '1', 'checkbox'));
  const outputFormat = controls.find(c => c.name === 'output_format');
  outputFormat.onChange = () => { controls.find(c => c.name === 'output_name').value = 'overwritten.pdf'; };
  const attachment = (name, filename, type, data) => {
    const c = control(name, '', 'file');
    c.files = filename ? [new File([data], filename, { type, lastModified: 123 })] : [];
    return c;
  };
  const files = [
    attachment('logo', 'logo.png', 'image/png', Uint8Array.of(0, 128, 255)),
    attachment('signature', 'signature.png', 'image/png', 'signature'),
    attachment('emoji_pack', 'emoji.zip', 'application/zip', 'emoji'),
    attachment('previous_pdf', 'previous.pdf', 'application/pdf', 'pdf'),
  ];
  fields.form.elements.push(...controls, ...options, ...files);
  let images = [new File(['image'], 'image.png', {type:'image/png',lastModified:456})];
  fields.form.configImageAttachments = {
    all: () => images.map(file => ({ name: file.name, file })),
    restore: restored => { images = restored; },
  };
  const saved = JSON.parse(JSON.stringify(await exportBundle(fields.form)));
  assert.equal(saved.version, 2);
  assert.equal(saved.assets.logo[0].data, 'AID/');
  for (const c of controls) c.value = '';
  for (const c of options) c.checked = false;
  for (const c of files) c.files = [];
  images = [];
  importBundle(fields.form, saved);
  for (const c of controls) assert.equal(c.value, values[c.name], c.name);
  for (const c of options) assert.equal(c.checked, true, c.name);
  assert.deepEqual(await exportBundle(fields.form), saved);
  assert.equal(fields.markdown.value, 'Original document');
  assert.equal(fields.source.value, 'uploaded.md');
  for (const c of files) assert.deepEqual(c.events, ['input', 'change']);
  const invalid = JSON.parse(JSON.stringify(saved));
  invalid.assets.logo[0].data = '!!!!';
  invalid.settings.document_title = 'Must not apply';
  assert.throws(() => importBundle(fields.form, invalid));
  assert.deepEqual(await exportBundle(fields.form), saved);
  importBundle(fields.form, {format: saved.format, version: 1, settings: { document_title: 'Legacy title' }});
  assert.equal(files[0].files[0].name, 'logo.png');
  const empty = {...saved, assets: Object.fromEntries(Object.keys(saved.assets).map(name => [name, []]))};
  importBundle(fields.form, empty);
  assert.ok(files.every(c => c.files.length === 0));
  assert.equal(images.length, 0);
}
testPortableBundle().then(() => console.log('Portable assets and every letterhead text field round-trip.'))
  .catch(error => { console.error(error); process.exitCode = 1; });
