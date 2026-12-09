/* Mirror the server's source selection for the browser's Markdown editor. */
(() => {
  function folderPath(file) {
    return file.webkitRelativePath || file.name;
  }

  function selectFolderMarkdown(files) {
    const sources = Array.from(files).filter(file =>
      /\.(md|markdown)$/i.test(file.name)
      && !folderPath(file).split('/').some(part => part.startsWith('.')));
    if (sources.length <= 1) return sources[0] || null;
    const readmes = sources.filter(file => /^readme\.(md|markdown)$/i.test(file.name));
    const depth = Math.min(...readmes.map(file => folderPath(file).split('/').length));
    const closest = readmes.filter(file => folderPath(file).split('/').length === depth);
    if (closest.length === 1) return closest[0];
    throw new Error('Choose a folder with one Markdown file or an unambiguous README.md.');
  }

  function folderUploadFiles(files) {
    // PDFs are companion documents, not Markdown sources or raster assets.
    return Array.from(files).filter(file => !/\.pdf$/i.test(file.name));
  }

  const api = { selectFolderMarkdown, folderUploadFiles };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.PdfDocumentFolder = api;
})();
