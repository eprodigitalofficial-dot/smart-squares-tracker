// Smart Squares tracker collector. Paste into a Seller Central tab (javascript tool), then call
// window.SS.run('us') while the marketplace is United States, or window.SS.run('ca') while it is Canada.
// Poll window.SS.state until 'done', then read window.SS.out() (array of short strings) and save them joined as us.txt / ca.txt.
(() => {
  const CFG = __CONFIG__;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const SS = (window.SS = { state: 'idle', lines: [], progress: '' });
  const mkFrame = () => { const f = document.createElement('iframe'); f.style.cssText = 'position:fixed;left:-3000px;top:0;width:1500px;height:6000px'; document.body.append(f); return f; };
  async function load(f, url, probe, tries = 44) {
    f.src = 'about:blank'; await sleep(250); f.src = url;
    for (let k = 0; k < tries; k++) { await sleep(500); try { const r = probe(f.contentDocument, k); if (r !== undefined) return r; } catch (e) {} }
    return null;
  }
  const leaf = (d, txt) => [...d.querySelectorAll('a,span,div')].find((e) => e.childElementCount === 0 && e.textContent.trim() === txt);
  function rowOf(el) { let r = el; for (let j = 0; j < 16 && r; j++) { const t = r.innerText || ''; if (/\bASIN\b/.test(t) && /(On-hand \(FBA\)|Available \(FBM\))/.test(t)) return r; r = r.parentElement; } return null; }
  function readRow(r) {
    const t = (r.innerText || '').replace(/\s+/g, ' ');
    const st = (t.match(/^(Active|Closed|Out of stock|Inactive|Incomplete|Search suppressed|Stranded|Deleted)/) || [])[1] || '?';
    const m = t.match(/On-hand \(FBA\) (\d+) Available (\d+) Inbound (\d+)/);
    let fbm = '';
    if (/Available \(FBM\)/.test(t)) { const i = r.querySelector('kat-input'); fbm = i ? String(i.getAttribute('value') || '').replace(/,/g, '') : '?'; }
    return { st, fba: m ? [m[1], m[2], m[3]] : ['', '', ''], fbm };
  }
  // classic Manage All Inventory, exact SKU search
  async function sku(f, s) {
    const url = '/myinventory/inventory?fulfilledBy=all&page=1&pageSize=25&searchField=all&searchTerm=' + encodeURIComponent(s) + '&sort=date_created_desc&status=all&ngs_redirect=false';
    const r = await load(f, url, (d, k) => { const el = leaf(d, s); if (el) { const row = rowOf(el); if (row) return readRow(row); } if (k > 30 && /0 - 0 of 0/.test(d.body.innerText)) return 'none'; });
    if (!r) return `S|${s}|timeout`;
    if (r === 'none') return `S|${s}|none`;
    return `S|${s}|${r.st}|${r.fba.join('|')}|${r.fbm}`;
  }
  // parent variation family page: child ASIN, SKU, status, FBM qty
  async function parent(f, fam, url) {
    const out = await load(f, url, (d) => {
      const tot = +((d.body.innerText.match(/\d+ - \d+ of (\d+)/) || [])[1] || 0);
      const labels = [...d.querySelectorAll('*')].filter((e) => e.childElementCount === 0 && e.textContent.trim() === 'ASIN');
      const rows = [...new Set(labels.map((l) => { let r = l; while (r && r.parentElement) { const p = r.parentElement; const t = p.innerText || ''; if ((t.match(/\bASIN\b/g) || []).length > 1 || /Child SKUs|Parent SKU/.test(t)) break; r = p; } return r; }))];
      const got = rows.map((r) => { const t = (r.innerText || '').replace(/\s+/g, ' '); const a = (t.match(/ASIN (B0\w{8})/) || [])[1]; const sk = (t.match(/SKU (\S+)/) || [])[1]; if (!a) return null; const x = readRow(r); return `C|${fam}|${a}|${sk}|${x.st}|${x.fbm}`; }).filter(Boolean);
      if (tot && got.length >= tot) return got;
    }, 50);
    return out || [`C|${fam}|timeout`];
  }
  // FBA inventory page by ASIN (pallet): per SKU units at FBA and shipping charge
  async function fbaAsin(f, mk, a) {
    const out = await load(f, '/manage/fba-inventory?ref=ngs_inventory&searchTerm=' + a, (d, k) => {
      const m = d.querySelector('main'); if (!m) return;
      const L = m.innerText.split('\n').map((s) => s.trim()).filter(Boolean);
      const cnt = (m.innerText.match(/Manage Amazon inventory \((\d+)\)/) || [])[1];
      const idx = []; for (let i = 0; i < L.length; i++) if (/^B0[A-Z0-9]{8}$/.test(L[i]) && L[i + 1] === '|' && L[i - 1] !== '|') idx.push(i);
      if (!idx.length) { if (k > 20 && cnt === '0') return []; return; }
      if (!idx.every((i) => L[i] === a)) return;
      if (k < 4) return; // let the table settle
      const rows = [];
      idx.forEach((i, n) => {
        const seg = L.slice(i, idx[n + 1] || L.length); let s = L[i + 2];
        const af = seg.find((x) => /^\d+\/\d+$/.test(x)) || '0/0';
        const ship = ((seg.find((x) => /^\S*\$[\d,.]+ \+ \S*\$[\d,.]+$/.test(x)) || '').split('+')[1] || '').replace(/[^\d.]/g, '');
        if (/^(New|-|Used.*)$/.test(s) && rows.length) { const p = rows[rows.length - 1]; if (p.af === '0/0') p.af = af; if (!p.ship) p.ship = ship; return; }
        rows.push({ s, af, ship });
      });
      return rows.map((r) => `P|${mk}|${a}|${r.s}|${r.af.split('/')[1]}|${r.ship}`);
    }, 44);
    return out || [`P|${mk}|${a}|timeout`];
  }
  async function pool(jobs, n, key) { let store = {}; try { store = JSON.parse(localStorage.getItem(key) || '{}'); } catch (e) {}
    const res = jobs.map((_, j) => store[j]); let i = 0; const frames = [...Array(n)].map(mkFrame);
    const left = () => res.filter((x) => x !== undefined).length;
    await Promise.all(frames.map(async (f) => { while (i < jobs.length) { const j = i++; if (res[j] !== undefined) continue; const r = await jobs[j](f); res[j] = r; store[j] = r; try { localStorage.setItem(key, JSON.stringify(store)); } catch (e) {} SS.progress = `${left()}/${jobs.length}`; } }));
    frames.forEach((f) => f.remove()); return res.flat(); }
  SS.run = async (mk) => {
    SS.state = 'running'; SS.lines = [];
    const mkNow = ((document.body.innerText.match(/Genan Market\s*\|?\s*(United States|Canada)/) || [])[1] || '?');
    const jobs = [];
    if (mk === 'us') {
      CFG.skus.forEach((s) => jobs.push((f) => sku(f, s)));
      Object.entries(CFG.parents).forEach(([fam, url]) => jobs.push((f) => parent(f, fam, url)));
    }
    CFG.pallet.forEach((a) => jobs.push((f) => fbaAsin(f, mk, a)));
    let lines = await pool(jobs, 3, 'SSjob_' + mk + '_' + new Date().toISOString().slice(0,10));
    // retry anything not found or timed out, once, one at a time
    const again = lines.map((l, i) => [l, i]).filter(([l]) => /^S\|.*\|(none|timeout)$|^[CP]\|.*timeout/.test(l));
    if (again.length) {
      const f = mkFrame();
      for (const [l] of again) {
        const fx = l.split('|'); let r;
        if (fx[0] === 'S') r = [await sku(f, fx[1])];
        else if (fx[0] === 'C') r = await parent(f, fx[1], CFG.parents[fx[1]]);
        else r = await fbaAsin(f, fx[1], fx[2]);
        lines = lines.filter((x) => x !== l).concat(r);
      }
      f.remove();
    }
    SS.lines = [`M|${mk}|${mkNow}|${new Date().toISOString()}`, ...lines];
    SS.state = 'done'; return SS.lines.length;
  };
  // compact code for the nightly run: read SS.out() (array of short strings), save joined as us.txt / ca.txt
  const ST = { Active: 'A', Closed: 'C', 'Out of stock': 'O', Inactive: 'I', none: 'N', timeout: 'T' };
  const h = (x) => { let v = 5381; for (const c of x) v = ((v * 33) ^ c.charCodeAt(0)) >>> 0; return v.toString(36).slice(-5); };
  SS.code = () => SS.lines.map((l) => {
    const f = l.split('|');
    if (f[0] === 'M') return 'M' + f[1] + ':' + f[2].replace(/ /g, '_');
    if (f[0] === 'S') { const i = CFG.skus.indexOf(f[1]); const st = ST[f[2]] || 'X'; return 's' + i + ':' + st + (f.length > 3 ? ',' + f.slice(3).join(',') : ''); }
    if (f[0] === 'C') { const fi = Object.keys(CFG.parents).indexOf(f[1]); return f[2] === 'timeout' ? 'c' + fi + ':T' : 'c' + fi + ':' + f[2] + ',' + (ST[f[4]] || 'X') + ',' + (f[5] || ''); }
    if (f[0] === 'P') { const ai = CFG.pallet.indexOf(f[2]); if (f[3] === 'timeout') return 'p' + ai + ':T'; const u = /^amzn\.gr\.|USED/i.test(f[3]) ? 'u' : 'n'; return 'p' + ai + ':' + u + h(f[3]) + ',' + f[4]; }
    return '';
  }).filter(Boolean).join(' ');
  SS.out = () => { const s = SS.code(); const a = []; for (let i = 0; i < s.length; i += 900) a.push(s.slice(i, i + 900)); return a; };
  SS.page = (n, size = 25) => SS.lines.slice(n * size, n * size + size);
  return 'SS ready: ' + CFG.skus.length + ' SKUs, ' + CFG.pallet.length + ' pallet ASINs';
})();
