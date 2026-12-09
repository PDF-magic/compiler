/* Keep individual image attachments across successive file picker selections. */
(() => {
  function createImageAttachments() {
    const attached = new Map();
    let selectedKeys = [];
    return {
      add(files) {
        const keys = new Set();
        for (const file of files) {
          const key = file.name.toLowerCase();
          // Keep the original reference spelling, even if the replacement differs in case.
          attached.set(key, { name: attached.get(key)?.name || file.name, file });
          keys.add(key);
        }
        if (keys.size) selectedKeys = [...keys];
      },
      all() {
        return [...attached.values()];
      },
      selected() {
        return selectedKeys.map(key => attached.get(key)).filter(Boolean);
      },
      remove(name) {
        const key = name.toLowerCase();
        attached.delete(key);
        selectedKeys = selectedKeys.filter(selected => selected !== key);
      },
      appendTo(data) {
        data.delete('inline_images');
        for (const { name, file } of attached.values()) {
          data.append('inline_images', file, name);
        }
      },
    };
  }
  const api = { createImageAttachments };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.PdfImageAttachments = api;
})();
