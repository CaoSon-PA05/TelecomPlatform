// Chạy đúng engine của ứng dụng (cell-lac-parser.js) trên file/thư mục CDR → <so>_export_all.xlsx
// Dùng: node run_cdr.js <file|thư mục> [...] [-o thư_mục_ra]
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '../../../..');
const XLSX = require(path.join(ROOT, 'node_modules/xlsx'));
global.XLSX = XLSX; global.window = global; global.document = {};
(0, eval)(fs.readFileSync(path.join(ROOT, 'cell-lac-parser.js'), 'utf8') + '\n;global.CLP = CellLacParser;');
const log = console.log; console.log = console.warn = console.error = () => {};

const args = process.argv.slice(2); let outDir = null; const inputs = [];
for (let i = 0; i < args.length; i++) args[i] === '-o' ? (outDir = args[++i]) : inputs.push(args[i]);
if (!inputs.length) { log('Thiếu đường dẫn file/thư mục'); process.exit(1); }

const files = [];
for (const p of inputs) {
  if (fs.statSync(p).isDirectory()) fs.readdirSync(p).filter(f => /\.xlsx?$/i.test(f) && !f.startsWith('~$')).sort().forEach(f => files.push(path.join(p, f)));
  else files.push(p);
}
outDir = outDir || path.join(fs.statSync(inputs[0]).isDirectory() ? inputs[0] : path.dirname(inputs[0]), 'CDR_KetQua');
fs.mkdirSync(outDir, { recursive: true });

(async () => {
  const rows = [];
  for (const f of files) {
    const name = path.basename(f);
    try {
      const buf = fs.readFileSync(f);
      global.FileReader = class { readAsArrayBuffer() { setTimeout(() => this.onload({ target: { result: buf } }), 0); } };
      const r = await CLP.parseFile({ name, size: buf.length, type: '' }, 'auto');
      const d = CLP.buildDerived(r.records, r.pii, r.carrier_name);
      if (!r.records.length) { rows.push([name, r.carrier, 0, '-', '-', '-', 'Không có dữ liệu — bỏ qua']); continue; }
      const wb = CLP.exportToExcel({ ...r, records: r.records, pii: d.subscriber, _contacts: d.contactsData, _imei: d.imeiData, _location: d.locationData });
      const out = path.join(outDir, `${d.subscriber.phone || name.replace(/\.\w+$/, '')}_export_all.xlsx`);
      XLSX.writeFile(wb, out);
      const c = Object.values(d.contactsData), s = k => c.reduce((a, v) => a + v[k], 0);
      rows.push([name, r.carrier, r.records.length, c.length, `${s('in')}/${s('out')}`, Object.keys(d.locationData).length, path.basename(out)]);
    } catch (e) { rows.push([name, '?', 0, '-', '-', '-', 'LỖI: ' + e.message]); }
  }
  log('File | Nhà mạng | Bản ghi | Số liên hệ | Đến/Đi | Số trạm | Kết quả');
  rows.forEach(r => log(r.join(' | ')));
  log('Thư mục ra: ' + outDir);
})();
