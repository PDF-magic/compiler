(() => {
  const FORMAT = 'pdf-compiler-config';
  const VERSION = 1;
  const BUNDLE_VERSION = 2;
  const MAX_ASSET_BYTES = 20 * 1024 * 1024;
  const MAX_CONFIG_BYTES = 30 * 1024 * 1024;
  const FILE_FIELDS = ['logo', 'signature', 'emoji_pack', 'previous_pdf'];
  const ASSET_FIELDS = [...FILE_FIELDS, 'inline_images'];
  const MAX_ASSET_COUNT = 200;

  function settingsControls(form) {
    return new Map(Array.from(form.elements)
      .filter(control => control.name && control.name !== 'markdown'
        && ['INPUT', 'SELECT', 'TEXTAREA'].includes(control.tagName)
        && (control.name === 'letterhead_layout' || !['file', 'hidden', 'submit', 'button'].includes(control.type)))
      .map(control => [control.name, control]));
  }

  function exportConfiguration(form) {
    const settings = Object.fromEntries(Array.from(settingsControls(form), ([name, control]) =>
      [name, control.type === 'checkbox' ? control.checked : control.value]));
    if (form.letterheadLayout) settings.letterhead_layout = form.letterheadLayout.serialize();
    return { format: FORMAT, version: VERSION, settings };
  }

  function importConfiguration(form, config) {
    if (!config || config.format !== FORMAT || config.version !== VERSION
      || !config.settings || typeof config.settings !== 'object' || Array.isArray(config.settings)) {
      throw new Error('Choose a PDF Compiler configuration exported by this app (version 1).');
    }
    const controls = settingsControls(form);
    const entries = Object.entries(config.settings);
    // Validate the entire configuration before changing any current setting.
    for (const [name, value] of entries) {
      const control = controls.get(name);
      if (!control) throw new Error(`Unknown setting: ${name}.`);
      if (name === 'letterhead_layout') {
        if (!form.letterheadLayout) throw new Error('Letterhead editor is unavailable.');
        form.letterheadLayout.validate(value);
        continue;
      }
      if (control.type === 'checkbox') {
        if (typeof value !== 'boolean') throw new Error(`Invalid checkbox setting: ${name}.`);
        continue;
      }
      if (typeof value !== 'string' || value.length > 10000
        || (control.maxLength >= 0 && value.length > control.maxLength)) {
        throw new Error(`Invalid setting: ${name}.`);
      }
      if (control.tagName === 'SELECT'
        && !Array.from(control.options).some(option => option.value === value)) {
        throw new Error(`Invalid selection: ${name}.`);
      }
      const candidate = control.cloneNode(true);
      candidate.value = value;
      if (candidate.value !== value || !candidate.checkValidity()) {
        throw new Error(`Invalid value for ${name}.`);
      }
    }
    // Style selection resets preset fields. Restore saved overrides afterward.
    const style = entries.find(([name]) => name === 'render_style');
    if (style) {
      const control = controls.get('render_style');
      control.value = style[1];
      control.dispatchEvent(new Event('change', { bubbles: true }));
    }
    for (const [name, value] of entries) {
      const control = controls.get(name);
      if (control.type === 'checkbox') control.checked = value;
      else control.value = value;
    }
    for (const [name] of entries) {
      if (['render_style', 'letterhead_layout', 'letterhead_layout_enabled'].includes(name)) continue;
      const control = controls.get(name);
      control.dispatchEvent(new Event('input', { bubbles: true }));
      control.dispatchEvent(new Event('change', { bubbles: true }));
    }
    // Changing the output format updates the filename; preserve the saved override.
    if (Object.hasOwn(config.settings, 'output_name')) {
      controls.get('output_name').value = config.settings.output_name;
    }
    if (Object.hasOwn(config.settings, 'letterhead_layout')) {
      form.letterheadLayout.restore(config.settings.letterhead_layout,
        controls.get('letterhead_layout_enabled')?.checked || false);
    } else if (Object.hasOwn(config.settings, 'letterhead_layout_enabled')) {
      controls.get('letterhead_layout_enabled').dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  function fileControl(form, name) {
    return Array.from(form.elements).find(control => control.type === 'file' && control.name === name);
  }

  function bytesToBase64(bytes) {
    let binary = '';
    for (let offset = 0; offset < bytes.length; offset += 8192) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
    }
    return btoa(binary);
  }

  async function exportBundle(form) {
    const config = exportConfiguration(form);
    const assets = Object.fromEntries(FILE_FIELDS.map(name => [
      name, Array.from(fileControl(form, name)?.files || [], file => ({ name: file.name, file })),
    ]));
    assets.inline_images = form.configImageAttachments?.all() || [];
    const entries = Object.values(assets).flat();
    if (entries.length > MAX_ASSET_COUNT
      || entries.reduce((total, entry) => total + entry.file.size, 0) > MAX_ASSET_BYTES) {
      throw new Error('Configuration attachments must total at most 20 MB and 200 files.');
    }
    const encoded = {};
    for (const [field, files] of Object.entries(assets)) {
      encoded[field] = [];
      for (const { name, file } of files) {
        encoded[field].push({
          name, type: file.type, lastModified: file.lastModified,
          data: bytesToBase64(new Uint8Array(await file.arrayBuffer())),
        });
      }
    }
    return { ...config, version: BUNDLE_VERSION, assets: encoded };
  }

  function prepareAssets(form, assets) {
    if (!assets || typeof assets !== 'object' || Array.isArray(assets)
      || Object.keys(assets).length !== ASSET_FIELDS.length
      || ASSET_FIELDS.some(name => !Object.hasOwn(assets, name))) {
      throw new Error('Invalid configuration attachments.');
    }
    let count = 0, bytes = 0;
    const restored = {};
    for (const field of ASSET_FIELDS) {
      const entries = assets[field];
      if (!Array.isArray(entries) || (field !== 'inline_images' && entries.length > 1)) {
        throw new Error('Invalid attachment list: ' + field);
      }
      const seen = new Set();
      restored[field] = entries.map(entry => {
        if (!entry || typeof entry.name !== 'string' || !entry.name || entry.name.length > 255
          || /[\\/\\\\\x00-\x1f\x7f]/.test(entry.name) || entry.name === '.' || entry.name === '..'
          || typeof entry.type !== 'string' || !/^[\x20-\x7e]{0,255}$/.test(entry.type)
          || !Number.isSafeInteger(entry.lastModified) || entry.lastModified < 0
          || typeof entry.data !== 'string' || entry.data.length > Math.ceil(MAX_ASSET_BYTES / 3) * 4
          || entry.data.length % 4 !== 0 || !/^[A-Za-z0-9+/]*={0,2}$/.test(entry.data)
          || seen.has(entry.name.toLowerCase())) {
          throw new Error('Invalid attachment: ' + field);
        }
        seen.add(entry.name.toLowerCase());
        const image = /\.(png|jpe?g|gif|webp|bmp|tiff?)$/i.test(entry.name);
        if ((field === 'inline_images' && !image)
          || (['logo', 'signature'].includes(field) && !image && !/\.svg$/i.test(entry.name))
          || (field === 'emoji_pack' && !/\.zip$/i.test(entry.name))
          || (field === 'previous_pdf' && !/\.pdf$/i.test(entry.name))) {
          throw new Error('Unsupported attachment type: ' + field);
        }
        const length = entry.data.length / 4 * 3 - (entry.data.endsWith('==') ? 2 : entry.data.endsWith('=') ? 1 : 0);
        if (++count > MAX_ASSET_COUNT || (bytes += length) > MAX_ASSET_BYTES) {
          throw new Error('Configuration attachments exceed the size or count limit.');
        }
        const binary = atob(entry.data);
        const buffer = Uint8Array.from(binary, char => char.charCodeAt(0));
        return new File([buffer], entry.name, { type: entry.type, lastModified: entry.lastModified });
      });
    }
    // Stage FileLists before modifying any controls; legacy exports leave files alone.
    const transfers = FILE_FIELDS.map(name => {
      const control = fileControl(form, name);
      if (!control) throw new Error('Attachment control unavailable: ' + name);
      const transfer = new DataTransfer();
      for (const file of restored[name]) transfer.items.add(file);
      return { control, files: transfer.files };
    });
    if (!form.configImageAttachments) throw new Error('Image attachment controls unavailable.');
    return { transfers, images: restored.inline_images };
  }

  function importBundle(form, config) {
    if (config?.version !== BUNDLE_VERSION) return importConfiguration(form, config);
    if (config.format !== FORMAT) throw new Error('Choose a PDF Compiler configuration.');
    const staged = prepareAssets(form, config.assets);
    importConfiguration(form, { ...config, version: VERSION });
    for (const { control, files } of staged.transfers) {
      control.files = files;
    }
    form.configImageAttachments.restore(staged.images);
    for (const { control } of staged.transfers) {
      control.dispatchEvent(new Event('input', { bubbles: true }));
      control.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { exportConfiguration, importConfiguration, exportBundle, importBundle };
  }
  if (typeof document === 'undefined') return;
  const form = document.getElementById('compiler-form');
  const exportButton = document.getElementById('export-config');
  const importButton = document.getElementById('import-config');
  const fileInput = document.getElementById('config-file');
  const status = document.getElementById('config-status');
  if (!form || !exportButton || !importButton || !fileInput || !status) return;

  exportButton.addEventListener('click', async () => {
    exportButton.disabled = true;
    try {
      const payload = JSON.stringify(await exportBundle(form), null, 2) + '\n';
      if (new Blob([payload]).size > MAX_CONFIG_BYTES) throw new Error('Configuration exceeds 30 MB.');
      const url = URL.createObjectURL(new Blob([payload], { type: 'application/json' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'pdf-compiler-config.json';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      status.textContent = 'Configuration exported with uploaded assets. Markdown and document folders are separate.';
    } catch (error) {
      status.textContent = 'Export failed: ' + error.message;
    } finally {
      exportButton.disabled = false;
    }
  });
  importButton.addEventListener('click', () => fileInput.click());
  fileInput.addEventListener('change', async () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    importButton.disabled = true;
    try {
      if (file.size > MAX_CONFIG_BYTES) throw new Error('Configuration files must be smaller than 30 MB.');
      const text = await file.text();
      let config;
      try { config = JSON.parse(text); }
      catch { throw new Error('This file is not valid JSON. Choose an exported configuration.'); }
      importBundle(form, config);
      status.textContent = config.version === BUNDLE_VERSION
        ? 'Configuration and uploaded assets restored. Your current Markdown and document folder are preserved.'
        : 'Legacy configuration imported. Your current Markdown and uploaded files are preserved.';
    } catch (error) {
      status.textContent = `Import failed: ${error.message}`;
    } finally {
      fileInput.value = '';
      importButton.disabled = false;
    }
  });
})();
