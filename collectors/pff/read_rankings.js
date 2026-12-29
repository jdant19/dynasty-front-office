// PFF weekly ranks reader, run with Claude in Chrome javascript_tool on
// https://www.pff.com/fantasy/rankings/weekly?pos=<QB|RB|WR|TE|K|DST>&scoring=halfPPR (replace __NEED__).
// A copy lives in the two PFF scheduled-task prompts; keep them in step. See docs/frontdoor.md "PFF ranks".
const NEED = __NEED__, sleep = ms => new Promise(r => setTimeout(r, ms)), t0 = performance.now();
const P = new URLSearchParams(location.search).get('pos') || '';
const tag = P === 'DST' ? '(?:DST|DEF|D/ST)' : P;
const parse = () => {
  const t = document.body ? document.body.innerText : '';
  const rows = [];
  for (const c of t.split(/\nPOS\. RANK\n/).slice(1)) {
    const L = c.split('\n').map(s => s.trim()).filter(Boolean);
    const i = L.findIndex(s => new RegExp('^' + tag + '-\\d+$').test(s));
    if (i < 2 || !/^\d+$/.test(L[0])) continue;
    rows.push({ name: L[1], pos: P, team: '', rank: +L[i].split('-').pop() });
  }
  return { t, rows };
};
let r = parse();
while (performance.now() - t0 < 25000) {
  r = parse();
  if (/New Rankings Coming Soon/i.test(r.t)) break;
  if (r.rows.length >= NEED) break;
  if (r.rows.length) window.scrollTo(0, document.body.scrollHeight);
  await sleep(700);
}
const seen = new Set(); const rows = r.rows.filter(x => !seen.has(x.rank) && seen.add(x.rank)).slice(0, NEED);
({ pos: P, soon: /New Rankings Coming Soon/i.test(r.t), week: +((r.t.match(/Week (\d+) Rankings/) || [])[1] || 0),
  scoring: [...document.querySelectorAll('button')].map(b => b.innerText.trim()).find(x => /^(Half PPR|PPR|Standard)$/.test(x)) || '',
  updated: (r.t.match(/Updated - [^\n]+/) || [''])[0], secs: Math.round((performance.now() - t0) / 1000), n: rows.length, rows })
