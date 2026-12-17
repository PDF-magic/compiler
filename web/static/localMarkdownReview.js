/* Review formatting against the exact selected local snapshot before writing. */
(() => {
  const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
  const readSource = async file => decoder.decode(await file.arrayBuffer());
  const supported = windowRef => typeof windowRef.showOpenFilePicker === 'function';
  const changedError = () => new Error('This file changed since you selected it. Link it again to review the latest version.');

  function diffLines(before, after) {
    const oldLines = before.split(/(?<=\n)/);
    const newLines = after.split(/(?<=\n)/);
    return oldLines.flatMap((line, index) => line === newLines[index] ? [] : [
      `Line ${index + 1}\n- ${line.replace(/\r?\n$/, '')}\n+ ${(newLines[index] ?? '').replace(/\r?\n$/, '')}`,
    ]).join('\n\n');
  }

  async function createReview(handle, file, formatter) {
    const before = await readSource(file);
    if (await readSource(await handle.getFile()) !== before) throw changedError();
    const changes = await formatter(file);
    const after = (before.startsWith('\uFEFF') ? '\uFEFF' : '') + changes;
    // The formatter only changes characters within individual lines. If that
    // contract changes, a positional line diff isn't sufficient for approval.
    if ((before.match(/\n/g) || []).length !== (after.match(/\n/g) || []).length ||
        before.endsWith('\n') !== after.endsWith('\n')) {
      throw new Error('The formatter changed line boundaries. Use the separate download to review it.');
    }
    return { before, after, diff: diffLines(before, after) };
  }

  async function applyReview(handle, review, stillCurrent = () => true) {
    if (!review.diff) return false;
    // Request permission while still in the explicit approval click.
    if (typeof handle.requestPermission === 'function' &&
        await handle.requestPermission({ mode: 'readwrite' }) !== 'granted') {
      throw new Error('Write permission was not granted. No changes were saved.');
    }
    if (!stillCurrent()) throw changedError();
    if (await readSource(await handle.getFile()) !== review.before) throw changedError();
    const writer = await handle.createWritable({ mode: 'exclusive' });
    try {
      if (!stillCurrent() || await readSource(await handle.getFile()) !== review.before) {
        throw changedError();
      }
      await writer.write(review.after);
      if (!stillCurrent() || await readSource(await handle.getFile()) !== review.before) {
        throw changedError();
      }
      await writer.close();
    } catch (error) {
      await writer.abort().catch(() => {});
      throw error;
    }
    return true;
  }

  const api = { applyReview, createReview, supported };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.PdfLocalMarkdownReview = api;
})();
