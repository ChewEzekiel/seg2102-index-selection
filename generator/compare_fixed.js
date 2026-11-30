// Check that fixing the date literals does not change mongodb-auto-index's candidate indexes.
const path = require('path');
const AutoIndex = require('mongodb-auto-index/source/autoindex');

const ROOT = path.join(__dirname, '..');
const keys = dir => new AutoIndex().autoindex(path.join(ROOT, dir), null, false, false)
  .map(i => `${i.collection} ${JSON.stringify(i.key)}`).sort();

let same = true;
for (const set of ['s2/pqe', 's2/tpch', 's3/pqe', 's3/tpch']) {
  const original = keys(`workloads/espona/${set}`);
  const fixed = keys(`workloads/espona_fixed/${set}`);
  const ok = JSON.stringify(original) === JSON.stringify(fixed);
  same = same && ok;
  console.log(`${set}  ${ok ? 'SAME' : 'DIFFERS'}  ${fixed.length}: ${fixed.join(' | ')}`);
}
process.exitCode = same ? 0 : 1;
