const assert = require('node:assert/strict');
const test = require('node:test');
const { applyReview, createReview, supported } = require('../web/static/localMarkdownReview.js');

function fakeSource(initial, permission = 'granted') {
  let text = initial;
  let writes = 0;
  let aborts = 0;
  let afterStaging = () => {};
  const handle = {
    getFile: async () => new Blob([text]),
    requestPermission: async options => {
      assert.equal(options.mode, 'readwrite');
      return permission;
    },
    async createWritable(options) {
      assert.equal(options.mode, 'exclusive');
      let pending;
      return {
        async write(value) {
          pending = value;
          afterStaging();
        },
        async close() { text = pending; writes++; },
        async abort() { aborts++; },
      };
    },
  };
  return {
    handle,
    state: () => ({ text, writes, aborts }),
    edit: value => { text = value; },
    editDuringWrite: value => { afterStaging = () => { text = value; }; },
  };
}

test('linking and reviewing leave the original untouched until explicit application', async () => {
  const source = fakeSource('\uFEFF* original\r\n');
  const file = await source.handle.getFile();
  const review = await createReview(source.handle, file, async uploaded => {
    assert.equal(uploaded, file);
    return '- original\r\n';
  });
  assert.match(review.diff, /Line 1\n- .*\* original\n\+ .*\- original/);
  assert.equal(source.state().writes, 0);
  assert.equal(await applyReview(source.handle, review), true);
  assert.deepEqual(source.state(), { text: '\uFEFF- original\r\n', writes: 1, aborts: 0 });
});

test('discarded reviews and changed-file conflicts never overwrite the source', async () => {
  const source = fakeSource('* original\n');
  const file = await source.handle.getFile();
  const proposal = await createReview(source.handle, file, async () => '- original\n');
  await assert.rejects(applyReview(source.handle, proposal, () => false), /changed since/);
  source.edit('external change\n');
  await assert.rejects(applyReview(source.handle, proposal), /changed since/);
  await assert.rejects(createReview(source.handle, file, async () => ''), /changed since/);
  assert.deepEqual(source.state(), { text: 'external change\n', writes: 0, aborts: 0 });
});

test('abort pending writes if the file changes while staging replacement bytes', async () => {
  const source = fakeSource('* original\n');
  const review = await createReview(source.handle, await source.handle.getFile(), async () => '- original\n');
  source.editDuringWrite('external change\n');
  await assert.rejects(applyReview(source.handle, review), /changed since/);
  assert.deepEqual(source.state(), { text: 'external change\n', writes: 0, aborts: 1 });
});

test('permission denial does not write; unsupported contexts use the download fallback', async () => {
  assert.equal(supported({}), false);
  assert.equal(supported({ showOpenFilePicker() {} }), true);
  const source = fakeSource('* original\n', 'denied');
  const proposal = await createReview(source.handle, await source.handle.getFile(), async () => '- original\n');
  await assert.rejects(applyReview(source.handle, proposal), /not granted/);
  assert.equal(source.state().writes, 0);
});

test('unexpected formatter line structure is not offered for in-place application', async () => {
  const source = fakeSource('* original\n');
  await assert.rejects(
    createReview(source.handle, await source.handle.getFile(), async () => '- result\n- extra\n'),
    /changed line boundaries/,
  );
});
