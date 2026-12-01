// Candidate indexes of the frozen workloads, from mongodb-auto-index (Espona et al. 2023).
// Usage: node generator/candidates.js
// Writes to results/raw/b2_workload/, per design:
//   candidates_<design>.csv              name, collection, key, role, in_minimize_true (whole folder)
//   candidates_by_pipeline_<design>.csv  pipeline, name, collection, key (generator run on one file)
// role: "base" if the generator names the index combine_lookup_* (a $lookup foreignField index that
// every configuration has), else "selectable".
const fs = require('fs');
const os = require('os');
const path = require('path');
const AutoIndex = require('mongodb-auto-index/source/autoindex');

const ROOT = path.join(__dirname, '..');
const OUT = path.join(ROOT, 'results', 'raw', 'b2_workload');

function generate(dir, minimize) {
  const log = console.log;
  console.log = () => {}; // the generator prints alias notes
  try {
    return new AutoIndex().autoindex(dir, null, minimize, false);
  } finally {
    console.log = log;
  }
}
const id = i => `${i.collection} ${JSON.stringify(i.key)}`;
const cell = v => `"${String(v).replace(/"/g, '""')}"`;
const csv = rows => rows.map(r => r.map(cell).join(',')).join('\n') + '\n';
const byId = (a, b) => (id(a) < id(b) ? -1 : 1);

fs.mkdirSync(OUT, { recursive: true });
for (const design of ['s2', 's3']) {
  const dir = path.join(ROOT, 'workloads', 'frozen', design);
  const all = generate(dir, false).sort(byId);
  const minimized = new Set(generate(dir, true).map(id));
  const role = i => (i.name.startsWith('combine_lookup_') ? 'base' : 'selectable');
  fs.writeFileSync(path.join(OUT, `candidates_${design}.csv`), csv([
    ['name', 'collection', 'key', 'role', 'in_minimize_true'],
    ...all.map(i => [i.name, i.collection, JSON.stringify(i.key), role(i), minimized.has(id(i))]),
  ]));

  const perPipeline = [['pipeline', 'name', 'collection', 'key']];
  for (const file of fs.readdirSync(dir).filter(f => f.endsWith('.json')).sort()) {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'candidates-'));
    fs.copyFileSync(path.join(dir, file), path.join(tmp, file));
    for (const i of generate(tmp, false).sort(byId)) {
      perPipeline.push([file, i.name, i.collection, JSON.stringify(i.key)]);
    }
    fs.rmSync(tmp, { recursive: true });
  }
  fs.writeFileSync(path.join(OUT, `candidates_by_pipeline_${design}.csv`), csv(perPipeline));

  const selectable = all.filter(i => role(i) === 'selectable').length;
  console.log(`${design}: ${all.length} indexes, ${all.length - selectable} base, ${selectable} selectable, `
    + `${minimized.size} with minimize=true`);
}
