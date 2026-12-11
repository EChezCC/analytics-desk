// Analytics Desk frontend. Reads only data/<slug>/*.json; never computes or fills in numbers that are not in the files.
const fmt = n => n == null ? '—' : Number(n).toLocaleString('en-US');
const short = n => n == null ? '—' : n >= 1e6 ? (n/1e6).toFixed(1).replace(/\.0$/, '') + 'M' : n >= 1e3 ? (n/1e3).toFixed(1).replace(/\.0$/, '') + 'K' : String(Math.round(n*10)/10);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const yt = id => 'https://www.youtube.com/watch?v=' + id;
const dur = s => s ? (s >= 3600 ? (s/3600).toFixed(1) + ' h' : Math.round(s/60) + ' min') : '';
const $ = id => document.getElementById(id);
const get = u => fetch(u).then(r => r.ok ? r.json() : null).catch(() => null);
// numFrom: index of the first right-aligned (numeric) column; headers from there on align with their td.n values.
const table = (head, rows, numFrom = Infinity) => rows.length ? `<table><tr>${head.map((h, i) => `<th${i >= numFrom ? ' class="n"' : ''}>${h}</th>`).join('')}</tr>${rows.join('')}</table>` : na('No rows', 'The data file has no entries for this list.');
const na = (title, why) => `<div class="na"><b>${esc(title)}</b><span>${esc(why)}</span></div>`;
const upd = (label, t) => t ? `<span class="upd" title="${esc(label)} from data file">${esc(label)} ${esc(t)}</span>` : '';
const card = (title, sub, body, cls = '', pill = '') => `<section class="card ${cls}"><div class="hd"><h2>${title}</h2><span class="r">${sub ? `<span class="muted">${sub}</span>` : ''}${pill}</span></div>${body}</section>`;
const kpi = (l, v, d, n) => `<div class="card kpi"><div class="l">${esc(l)}</div><b${n != null && isFinite(n) ? ` data-n="${n}"` : ''}>${v}</b><div class="d">${esc(d)}</div></div>`;
const tag = (s, cls) => `<span class="tag ${cls}">${esc(s)}</span>`;

// Horizontal bar list (top videos, pages, sources).
const hbars = (rows, label, value, link) => {
  rows = rows.filter(r => r[value] != null); if (!rows.length) return null;
  const mx = Math.max(...rows.map(r => r[value]), 1);
  return `<div class="hbars">${rows.map(r => `<div class="hb" tabindex="0" data-tip="${esc(r[label])}: ${fmt(r[value])}"><span class="t" title="${esc(r[label])}">${link ? `<a href="${esc(link(r))}" target="_blank" rel="noopener">${esc(r[label])}</a>` : esc(r[label])}</span><span class="v">${fmt(r[value])}</span><span class="tr"><i style="width:${(r[value]/mx*100).toFixed(1)}%"></i></span></div>`).join('')}</div>`;
};
// Vertical bar chart (HTML, so labels stay legible at any width): pts = [{x:'MM-DD', y}] (only reported points).
// Values show only in the hover / tap / focus tooltip (data-tip); no always-on labels.
const vbars = pts => {
  if (!pts.length) return null;
  const mx = Math.max(...pts.map(p => p.y), 1), dense = pts.length > 12, ev = Math.ceil(pts.length / (dense ? 7 : 12));
  return `<div class="vb${dense ? ' dense' : ''}" role="img">${pts.map((p, i) => { const last = i === pts.length - 1;
    return `<div class="col" tabindex="0" data-tip="${esc(p.x)}: ${fmt(p.y)}" aria-label="${esc(p.x)}: ${fmt(p.y)}"><span class="bw"><i class="b${last ? ' cur' : ''}" style="height:${(p.y/mx*100).toFixed(1)}%"></i></span><span class="x">${i % ev === 0 || last ? esc(p.x) : ''}</span></div>`; }).join('')}</div>`;
};
// X-axis label indices for the trend line. Always the first and last point,
// at most 7, spaced evenly. minGap is the smallest index step that keeps a
// 5-char "MM-DD" label (~34px) from meeting its neighbor on a narrow phone
// (chart ~240px; the plot is 554/600 of the svg). Wider charts only add air.
// The old rule (i % ev === 0 || i === n-1) also forced the final day, so when
// (n-1) % ev was 1 the last two labels sat on consecutive points — 32 days,
// stride 5, drew both 10-23 and 10-24. Even spacing has no extra end tick,
// so that collision does not come back as days are added.
const xTickIdx = n => {
  if (n <= 1) return n ? [0] : [];
  const minGap = Math.max(1, Math.ceil(34 * (n - 1) / (240 * 554 / 600)));
  const count = Math.max(2, Math.min(7, n, Math.floor((n - 1) / minGap) + 1));
  const out = [];
  for (let k = 0; k < count; k++) {
    const i = Math.round(k * (n - 1) / (count - 1));
    if (out[out.length - 1] !== i) out.push(i);
  }
  while (out.length > 2 && out[out.length - 1] - out[out.length - 2] < minGap) out.splice(-2, 1);
  return out;
};
// Line chart over reported points only; gaps are skipped, never interpolated.
const line = pts => {
  if (pts.length < 2) return null;
  const W = 600, H = 200, L = 40, B = 20, ys = pts.map(p => p.y), lo = Math.min(...ys), hi = Math.max(...ys), pad = Math.max(1, (hi-lo)*.1), a = Math.max(0, lo-pad), b = hi+pad;
  const X = i => L + i/(pts.length-1)*(W-L-6), Y = v => (H-B) - (v-a)/(b-a)*(H-B-8);
  const d = pts.map((p, i) => `${X(i).toFixed(1)},${Y(p.y).toFixed(1)}`).join(' ');
  const ticks = [0, .5, 1].map(f => { const v = a + f*(b-a); return `<line x1="${L}" x2="${W}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L-6}" y="${Y(v)+3}" text-anchor="end">${short(v)}</text>`; }).join('');
  const xlab = new Set(xTickIdx(pts.length));
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img"><g class="grid">${ticks}</g>
    <polygon class="ar" points="${X(0)},${H-B} ${d} ${X(pts.length-1)},${H-B}"/><polyline class="ln" points="${d}"/>
    ${pts.map((p, i) => `<circle r="2.5" cx="${X(i).toFixed(1)}" cy="${Y(p.y).toFixed(1)}"><title>${p.x}: ${fmt(p.y)}</title></circle>` + (xlab.has(i) ? `<text x="${X(i).toFixed(1)}" y="${H-5}" text-anchor="middle">${p.x}</text>` : '')).join('')}</svg>`;
};

// Count KPI numbers up from 0 to their real value; skipped under reduced motion.
function countUp() {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  document.querySelectorAll('[data-n]').forEach(el => { const n = +el.dataset.n, dec = Number.isInteger(n) ? 0 : 1, t0 = performance.now();
    const step = t => { const f = Math.min(1, (t - t0) / 700), e = 1 - Math.pow(1 - f, 3);
      el.textContent = f < 1 ? (n * e).toLocaleString('en-US', { maximumFractionDigits: dec, minimumFractionDigits: dec }) : fmt(n); if (f < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step); });
}
// Per-day bars from snapshots.json day_views / day_watch_hours (added by YCM from the Oct 23 pull). Only real numbers; gaps are skipped.
function daily(S, key, title) {
  const rows = [...(S || [])].filter(r => r.day && typeof r[key] === 'number' && isFinite(r[key])).sort((a, b) => a.day < b.day ? -1 : 1);
  if (!rows.length) return card(title, '', na('Collecting daily data — starts Oct 23', `snapshots.json has no ${key} values yet.`));
  return card(title, `${rows.length} day${rows.length > 1 ? 's' : ''} with data`, vbars(rows.map(r => ({ x: r.day.slice(5), y: r[key] })))
    + `<p class="muted">Days without a ${key} value are not plotted.</p>`, '', upd('Latest', rows.at(-1).day));
}
// One tooltip for every [data-tip] element: hover on desktop, tap on touch screens.
const tip = document.createElement('div'); tip.className = 'tip'; tip.hidden = true; document.body.appendChild(tip);
const showTip = el => { tip.textContent = el.dataset.tip; tip.hidden = false; const r = el.getBoundingClientRect(), w = tip.offsetWidth;
  tip.style.left = Math.max(4, Math.min(innerWidth - w - 4, r.left + r.width/2 - w/2)) + 'px'; tip.style.top = Math.max(4, r.top - tip.offsetHeight - 6) + 'px'; };
document.addEventListener('pointermove', e => { const el = e.target.closest?.('[data-tip]'); if (el && e.pointerType === 'mouse' && (tip.hidden || tip.textContent !== el.dataset.tip)) showTip(el); });
document.addEventListener('pointerout', e => { if (e.pointerType === 'mouse' && e.target.closest?.('[data-tip]')) tip.hidden = true; });
document.addEventListener('click', e => { const el = e.target.closest('[data-tip]'); if (el && !e.target.closest('a')) showTip(el); else tip.hidden = true; });
document.addEventListener('focusin', e => { const el = e.target.closest?.('[data-tip]'); if (el) showTip(el); });
addEventListener('scroll', () => { tip.hidden = true; }, { passive: true });
let channels = [];
// Only files that exist are requested (no 404s).
const OPTIONAL = { morntide: ['pace'] }; // chezerecta ypp.json is retired (earnings focus, Nov 5)
const EARN_DESK = ['chezerecta']; // channels showing earnings instead of YPP tracking
const WEB = ['chezerecta', 'morntide', 'flbh'];
const VIDEO_DESK = ['ericchez-ai']; // lane with per-video metrics, YPP, revenue/spend and pivot triggers (data/ericchez-ai/latest.json)
const TREND_EARN = [['subs', 'Subscribers'], ['an7', 'Watch hours, 7d'], ['views7', 'Views, 7d rolling'], ['est_revenue_day_usd', 'Revenue / day'], ['rpm_28d_usd', 'RPM, 28d']];
let TREND_CUR;
const TREND = [['subs', 'Subscribers'], ['earn', 'YPP hours (Earn)'], ['views7', 'Views, 7d rolling'], ['an7', 'Hours, 7d rolling']];
let trendKey = 'subs', S_cur = [];

function drawTrend() {
  const rows = [...S_cur].reverse(), pts = rows.filter(r => r[trendKey] != null).map(r => ({ x: r.day.slice(5), y: r[trendKey] })), miss = rows.filter(r => r[trendKey] == null).map(r => r.day.slice(5));
  document.querySelectorAll('#trend-seg button').forEach(b => b.setAttribute('aria-pressed', b.dataset.k === trendKey));
  $('trend').innerHTML = (line(pts) || na('Not enough readings', 'Need at least two snapshot days with this metric.'))
    + `<p class="muted">${pts.length} snapshot readings from snapshots.json${miss.length ? '; no reading on ' + miss.join(', ') + ' (skipped, not interpolated)' : ''}.</p>`;
}

async function webSection(slug) {
  const W = WEB.includes(slug) ? await get('data/' + slug + '/web.json') : null;
  if (!W) return card('Website', '', na('Website data unavailable', 'No web.json for this channel.'));
  const g = W.ga4, s = W.gsc || {}, d = g?.daily || [];
  const range = `${esc(W.domain)} · ${W.range.start} → ${W.range.end}`;
  let h = `<div class="hd"><h2>Website · ${esc(W.domain)}</h2><span class="r">${upd('Data through', W.range?.end)}</span></div><div class="grid k4">` + (g ? kpi('Users', fmt(g.users), 'GA4, 28 days', g.users) + kpi('Sessions', fmt(g.sessions), 'GA4, 28 days', g.sessions) + kpi('Pageviews', fmt(g.pageviews), 'GA4, 28 days', g.pageviews)
      : kpi('GA4', '—', 'unavailable')) + (s.error ? kpi('Search clicks', '—', 'Search Console unavailable') : kpi('Search clicks', fmt(s.clicks), `${fmt(s.impressions)} impressions`, s.clicks)) + `</div>`;
  const notes = (W.bot_spikes?.length ? `${tag('Likely bot traffic', 'warn')} ${W.bot_spikes.map(b => `${b.day}: ${fmt(b.sessions)} sessions vs median ${fmt(b.median)}, ${Math.round(b.direct_share*100)}% Direct, ${Math.round(b.offsite_share*100)}% off-site (${fmt(b.kept_sessions)} kept)`).join(' · ')}<br>` : '')
    + (W.ga4_raw ? `Filtered: ${esc(W.ga4_filter)}. Unfiltered GA4: ${fmt(W.ga4_raw.users)} users, ${fmt(W.ga4_raw.sessions)} sessions, ${fmt(W.ga4_raw.pageviews)} pageviews.` : '')
    + (W.ga4_note ? `<br>GA4: ${esc(W.ga4_note)}` : '') + (W.ga4_error ? `<br>GA4 unavailable: ${esc(W.ga4_error)}` : '') + (s.error ? `<br>Search Console unavailable: ${esc(s.error)}` : '');
  h += card('Sessions per day', `${d.length} days with traffic`, (vbars(d.map(r => ({ x: r.day.slice(5), y: r.sessions }))) || na('Daily sessions unavailable', 'web.json has no ga4.daily rows.'))
      + `<p class="muted">Only days GA4 returned rows for are shown; other days are not plotted.</p>`);
  h += `<div class="grid two">` + card('Top pages', 'pageviews', hbars(g?.top_pages || [], 'page', 'views') || na('Top pages unavailable', 'web.json has no ga4.top_pages.'))
    + card('Traffic sources', 'sessions by channel group', hbars(g?.sources || [], 'channel', 'sessions') || na('Traffic sources unavailable', 'web.json has no ga4.sources.')) + `</div>`;
  h += card('Top search queries', esc(s.property || ''), s.top_queries?.length ? table(['Query', 'Clicks', 'Impr.', 'Pos.'], s.top_queries.map(q => `<tr><td>${esc(q.query)}</td><td class="n">${fmt(q.clicks)}</td><td class="n">${fmt(q.impressions)}</td><td class="n">${q.position}</td></tr>`)) : na('No search queries', s.error || 'Search Console returned no queries.'));
  if (notes) h += `<p class="muted">${notes}</p>`;
  return h;
}

// Earnings (DJ Chezerecta). Reads latest.json kpis.earnings (YCM contract, Nov 5); null = awaiting data, never filled in.
const usd = n => n == null ? null : '$' + Number(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const wait = 'awaiting data';
const ekpi = (l, v, d, n) => v == null ? kpi(l, '—', wait, null) : kpi(l, v, d, n);
const statusTag = s => s ? tag(s, s === 'CURRENT' ? '' : s === 'UNVERIFIED' ? 'warn' : 'bad') : tag('awaiting data', 'mut');
function earningsSection(k, S) {
  const E = k.earnings || {}, r7 = E.range_7d ? ' · ' + E.range_7d : '', r28 = E.range_28d ? ' · ' + E.range_28d : '';
  const wh7 = k.watch_hours_7d ?? k.an7, wh28 = k.watch_hours_28d ?? k.an28, snap = (S || [])[0] || {}, whd = k.day_watch_hours ?? snap.day_watch_hours;
  let h = `<div class="hd"><h2>Earnings</h2><span class="r">${statusTag(E.status)}${upd('Revenue as of', E.revenue_as_of)}</span></div>`;
  h += `<div class="grid k4">` + ekpi('Earn hours, yesterday', whd == null ? null : fmt(whd), 'watch hours' + (snap.day_date ? ', ' + snap.day_date : ''), whd)
    + ekpi('Earn hours, 7d', wh7 == null ? null : fmt(wh7), 'watch hours' + (snap.an7_range ? ' · ' + snap.an7_range : ''), wh7)
    + ekpi('Earn hours, 28d', wh28 == null ? null : fmt(wh28), 'watch hours' + (snap.an28_range ? ' · ' + snap.an28_range : ''), wh28)
    + ekpi('Est. revenue, yesterday', usd(E.day_est_revenue_usd), 'estimatedRevenue, USD', null) + `</div>`;
  h += `<div class="grid k4">` + ekpi('Est. revenue, 7d', usd(E.est_revenue_7d_usd), 'estimatedRevenue, USD' + r7, null)
    + ekpi('Est. revenue, 28d', usd(E.est_revenue_28d_usd), 'estimatedRevenue, USD' + r28, null)
    + ekpi('RPM, 28d', usd(E.rpm_28d_usd), E.rpm_7d_usd != null ? `7d ${usd(E.rpm_7d_usd)}` : 'rpm, USD per 1,000 views', null)
    + ekpi('Monetized playbacks, 28d', E.monetized_playbacks_28d == null ? null : fmt(E.monetized_playbacks_28d), E.cpm_28d_usd != null ? `playback CPM ${usd(E.cpm_28d_usd)}` : 'playback CPM: ' + wait, E.monetized_playbacks_28d) + `</div>`;
  const src = E.revenue_by_source_28d || {}, srcRows = [['watch_page_ads', 'Watch page ads'], ['shorts_feed_ads', 'Shorts feed ads'], ['memberships', 'Memberships'], ['supers', 'Supers']]
    .map(([key, l]) => `<tr><td>${l}</td><td class="n">${src[key] == null ? `<span class="muted">${wait}</span>` : usd(src[key])}</td></tr>`);
  const vids = (E.top_earning_videos_28d || []).filter(v => v.revenue_usd != null);
  const revDays = [...(S || [])].filter(x => x.day && typeof x.est_revenue_day_usd === 'number').sort((a, b) => a.day < b.day ? -1 : 1);
  h += `<div class="grid two">` + card('Revenue per day', revDays.length ? `${revDays.length} days with data` : '', revDays.length ? vbars(revDays.map(x => ({ x: x.day.slice(5), y: x.est_revenue_day_usd }))) + `<p class="muted">USD, snapshots.json est_revenue_day_usd. Days without a value are not plotted.</p>` : na('Awaiting data', 'snapshots.json has no est_revenue_day_usd values yet.'))
    + daily(S, 'day_watch_hours', 'Earn hours per day') + `</div>`;
  h += `<div class="grid two">` + card('Revenue by source', '28 days', `<div class="scroll">${table(['Source', 'USD'], srcRows, 1)}</div>`)
    + card('Top earning videos', '28 days', vids.length ? `<div class="scroll">${table(['Video', 'Revenue'], vids.map(v => `<tr><td><a href="${yt(v.video_id)}" target="_blank" rel="noopener">${esc(v.title)}</a></td><td class="n">${usd(v.revenue_usd)}</td></tr>`), 1)}</div>` : na('Awaiting data', 'latest.json has no kpis.earnings.top_earning_videos_28d yet.')) + `</div>`;
  return h;
}


// @ericchez lane. Every figure in latest.json is {value, status, source, note?, as_of?}; status is CURRENT / LAST-KNOWN / UNVERIFIED / MISSING. Nothing is computed or filled in here.
const lab = f => !f ? '' : tag(f.status, f.status === 'CURRENT' ? '' : f.status === 'LAST-KNOWN' ? 'acc' : f.status === 'UNVERIFIED' ? 'warn' : 'mut');
const lbl = (st) => tag(st, st === 'CURRENT' ? '' : st === 'LAST-KNOWN' ? 'acc' : st === 'UNVERIFIED' ? 'warn' : 'mut');
const fdet = f => f ? esc([f.source, f.as_of ? 'as of ' + f.as_of : '', f.note].filter(Boolean).join(' · ')) : '';
const cell = (f, f2 = x => fmt(x)) => !f ? '<span class="muted">—</span>' : `<span title="${fdet(f)}">${f.value == null ? '—' : f2(f.value)}</span> ${lab(f)}`;
const usdf = f => f && f.value != null ? usd(f.value) : '—';
function ericchezSection(L) {
  const Y = L?.ypp || {}, V = L?.videos || [], P = L?.pivots || [], R = L?.revenue || {}, SP = L?.spend || {};
  if (!L) return card('@ericchez', '', na('Data unavailable', 'data/ericchez-ai/latest.json missing.'));
  const meter = (label, f, goal, det, fmtv = fmt) => `<div class="meter"><div class="top"><b>${label}</b><span>${f?.value == null ? '—' : fmtv(f.value)} / ${fmtv(goal)} · ${f?.value == null ? '—' : Math.min(100, f.value / goal * 100).toFixed(1) + '%'}</span></div><div class="bar"><i style="width:${f?.value == null ? 0 : Math.min(100, f.value / goal * 100)}%"></i></div><div class="muted">${lab(f)} ${fdet(f)}</div></div>`;
  const subs = Y.subs_exact?.value != null ? Y.subs_exact : Y.subs_last_known;
  const ypp = card('YPP progress', 'full ads tier', meter('Subscribers' + (Y.subs_exact?.value == null ? ' (last-known Studio exact)' : ' (Studio exact)'), subs, Y.subs_target || 1000)
    + meter('Valid public watch hours (Studio Earn)', Y.valid_public_hours, Y.watch_hours_target?.value || 4000)
    + `<dl class="props"><dt>Subs, exact</dt><dd>${cell(Y.subs_exact)}</dd><dt>Subs, API rounded</dt><dd>${cell(Y.subs_api_rounded)} <span class="muted">never used as exact</span></dd><dt>Hours target</dt><dd>${cell(Y.watch_hours_target)}</dd>${Y.analytics_365d ? `<dt>Analytics 365d</dt><dd>${fmt(Y.analytics_365d.value.watch_hours)} h ${lab(Y.analytics_365d)} <span class="muted">all-visibility, not the Earn figure · ${esc(Y.analytics_365d.value.range)}</span></dd>` : ''}</dl>`);
  const cum = R.cumulative_usd, mtd = SP.mtd_usd, cap = SP.cap_usd || 50, flag = SP.flag_usd || 42;
  const mrow = (l, f) => `<tr><td>${l}</td><td class="n">${usdf(f)}</td><td>${lab(f)}</td><td class="muted">${fdet(f)}</td></tr>`;
  const rev = card('Revenue and spend', `${esc((R.window || []).join(' → '))}`,
    meter('Cumulative revenue', cum, R.target_usd || 1000, '', usd)
    + meter(`Spend this month (${esc(SP.month || '')}) vs $${cap}/mo cap`, mtd, cap, '', usd)
    + `<p class="muted">${SP.state && /FLAG/.test(SP.state) ? tag(SP.state, 'bad') : tag(SP.state || 'UNVERIFIED', SP.state?.startsWith('OK') ? '' : 'warn')} Board-Business-Cost flag at $${flag} (85%). ${esc(SP.plan || '')}</p>`
    + `<div class="scroll">${table(['Revenue source', 'USD', 'Label', 'Source'], [mrow('AdSense', R.adsense_usd), mrow('Affiliates', R.affiliates_usd), mrow('Workflow packs (Gumroad)', R.packs_usd)], 1)}</div>`);
  const vrows = V.map(v => {
    const link = `<a href="${yt(v.id)}" target="_blank" rel="noopener">${esc(v.title || v.id)}</a> <span class="muted">Ep ${v.ep} ${esc(v.kind)}</span>`;
    if (v.privacy?.value !== 'public') return `<tr><td>${link}</td><td>${cell(v.privacy, x => esc(x))}</td><td colspan="6" class="muted">${esc(v.note || 'Not Public, tracked once Public')}</td></tr>`;
    return `<tr><td>${link}</td><td>${cell(v.privacy, x => esc(x))}<div class="muted">${esc((v.public_at?.value || '').replace('T', ' ').replace(/[-+]\d\d:\d\d$/, ''))} ET</div></td><td class="n">${cell(v.views)}</td>`
      + `<td class="n">${cell(v.ctr_48h_pct, x => x + '%')}<div class="muted">due ${esc((v.ctr_48h_due || '').replace('T', ' ').replace(/[-+]\d\d:\d\d$/, ''))}</div></td><td class="n">${cell(v.retention_30s_pct, x => x + '%')}</td><td class="n">${cell(v.avd_pct, x => x + '%')}</td><td class="n">${cell(v.watch_hours, x => x + ' h')}</td></tr>`;
  });
  const vids = card('Video performance', `${V.filter(v => v.privacy?.value === 'public').length} Public · ${V.filter(v => v.privacy?.value !== 'public').length} Unlisted`,
    `<div class="scroll">${table(['Video', 'Privacy', 'Views', '48h CTR', '30s retention', 'AVD %', 'Watch time'], vrows, 2)}</div><p class="muted">Views: Data API. 30s retention, AVD and watch time: Analytics API (lags about 3 days; new videos show MISSING until rows appear). 48h CTR is Studio-only and starts at each video's Public time. Hover a value for its source.</p>`);
  const piv = card('Fail-fast pivot triggers', '', `<div class="scroll">${table(['Trigger', 'Threshold', 'Action', 'State', 'Basis'], P.map(p => `<tr><td>${esc(p.label)}</td><td>${esc(p.threshold)}</td><td>${esc(p.action)}</td><td>${tag(p.state, p.state === 'TRIGGERED' ? 'bad' : p.state === 'CLEAR' ? '' : 'mut')} ${lbl(p.label_status)}</td><td class="muted">${esc(p.note)}</td></tr>`))}</div>`);
  return `<div class="grid two">${ypp}${rev}</div>${vids}${piv}<p class="muted">Identity: ${esc(L.identity?.check || '—')} (${esc(L.identity?.method || '')}). ${esc(L.content_source || '')}</p>`;
}

function snapshotsCard(slug, S) {
  return card('Snapshots', (S || []).length + ' days', `<div class="scroll">${EARN_DESK.includes(slug) ? table(['Day', 'Subs', 'Rev/day', 'RPM 28d', 'Views 7d', 'Hours 7d', 'Views 28d', 'Hours 28d'], (S || []).map(s => `<tr><td>${s.day}</td><td class="n">${fmt(s.subs)}</td><td class="n">${usd(s.est_revenue_day_usd) ?? '—'}</td><td class="n">${usd(s.rpm_28d_usd) ?? '—'}</td><td class="n">${fmt(s.views7)}</td><td class="n">${fmt(s.an7)}</td><td class="n">${fmt(s.views28)}</td><td class="n">${fmt(s.an28)}</td></tr>`), 1) : table(['Day', 'Subs', 'Earn h', 'Views 7d', 'Hours 7d', 'Views 28d', 'Hours 28d'], (S || []).map(s => `<tr><td>${s.day}</td><td class="n">${fmt(s.subs)}</td><td class="n">${fmt(s.earn)}</td><td class="n">${fmt(s.views7)}</td><td class="n">${fmt(s.an7)}</td><td class="n">${fmt(s.views28)}</td><td class="n">${fmt(s.an28)}</td></tr>`), 1)}</div>`);
}


// La Libreta app lane. Reads data/la-libreta/latest.json (badged metrics) and web.json; PENDING = awaiting access, never filled in.
const lbTag = s => tag(s, s === 'CURRENT' ? '' : s === 'PENDING' ? 'mut' : s === 'UNVERIFIED' ? 'bad' : 'warn');
const lbRows = o => Object.entries(o).map(([k, m]) => `<tr><td>${esc(k.replace(/_/g, ' '))}</td><td class="n">${m.value == null ? '<span class="muted">awaiting access</span>' : esc(m.value)}</td><td>${lbTag(m.status)}</td><td class="muted">${esc(m.as_of || '')} ${esc(m.note || '')}</td></tr>`);
const lbCard = (title, o, why) => card(title, '', `<div class="scroll">${table(['Metric', 'Value', 'Status', 'As of / note'], lbRows(o), 1)}</div>` + (why ? `<p class="muted">Blocker: ${esc(why)}</p>` : ''));
async function laLibretaSection() {
  const [L, W] = await Promise.all([get('data/la-libreta/latest.json'), get('data/la-libreta/web.json')]);
  if (!L) return card('La Libreta', '', na('La Libreta data unavailable', 'No latest.json.'));
  $('meta').textContent = `La Libreta · ${L.app.package} · updated ${L.updated}`;
  let h = `<div class="hd"><h2>La Libreta · Android + AdMob + ads</h2><span class="r">${upd('Updated', L.updated)}</span></div><p class="muted">${esc(L.badges)}</p>`;
  const o = W?.djchezerecta_outbound, g = W?.gsc;
  h += `<div class="grid k4">` + kpi('Android live', esc(L.play.android_live_version.value), 'Google Play', null) + kpi('AdMob Android', 'Verified', 'last seen ' + L.admob.android_verification.as_of, null)
    + kpi('Ad spend', '$' + L.ads.spend_usd.value, `of $${L.ads.budget_cap_usd.value} cap · ${L.ads.campaign_state.value}`, null)
    + kpi('Play clicks from djchezerecta.com', o && o.status === 'CURRENT' ? fmt(o.clicks_28d) : '—', o?.status === 'CURRENT' ? 'GA4, 28 days (counting since 2026-12-11)' : 'awaiting data', o?.status === 'CURRENT' ? o.clicks_28d : null) + `</div>`;
  h += lbCard('Google Play', L.play, L.blockers?.play) + lbCard('AdMob', L.admob, L.blockers?.admob) + lbCard('Paid acquisition', L.ads, L.blockers?.ads);
  h += card('Web funnel', W ? `${W.range.start} → ${W.range.end}` : '', (o?.by_utm_source?.length ? hbars(o.by_utm_source, 'source', 'clicks') : na('No Play clicks recorded yet', 'GA4 outbound clicks from djchezerecta.com; the link went live 2026-12-11.'))
    + (g?.status === 'CURRENT' ? table(['Page', 'Clicks', 'Impr.'], g.pages.map(r => `<tr><td>${esc(r.page)}</td><td class="n">${fmt(r.clicks)}</td><td class="n">${fmt(r.impressions)}</td></tr>`), 1) : `<p class="muted">Search Console for datavisualsolutions.com: awaiting access. ${esc(g?.blocker || g?.error || '')}</p>`));
  return h;
}
async function show(slug) {
  const c = channels.find(x => x.slug === slug); if (!c) return;
  if (location.hash.slice(1) !== slug) history.replaceState(null, '', '#' + slug);
  document.querySelectorAll('nav button').forEach(b => b.setAttribute('aria-selected', b.dataset.slug === slug));
  if (c.app) { $('view').innerHTML = await laLibretaSection(); countUp(); $('src').textContent = 'Sources: data/la-libreta/latest.json (console readings, badged) · GA4 / Search Console (web.json).'; return; }
  if (c.web_only) {
    $('meta').textContent = c.name.replace(/ \(web only\)/, '') + ' · website analytics';
    $('view').innerHTML = await webSection(slug); countUp(); $('src').textContent = 'Sources: GA4 Data API · Search Console API (data/' + slug + '/web.json).'; return;
  }
  const base = 'data/' + slug + '/', extra = OPTIONAL[slug] || [], opt = f => extra.includes(f) ? get(base + f + '.json') : Promise.resolve(null);
  const [L, S, T, Y, P] = await Promise.all([get(base + 'latest.json'), get(base + 'snapshots.json'), get(base + 'tracking.json'), opt('ypp'), opt('pace')]);
  const k = L?.kpis || {}, snap = (S || [])[0] || {}, prev7 = (S || []).find(x => x.day && snap.day && (new Date(snap.day) - new Date(x.day)) / 864e5 === 7);
  $('meta').textContent = VIDEO_DESK.includes(slug) ? `${c.name} · ${c.handle} · API pull ${L?.day ?? '—'} · Studio figures labelled` : `${c.name} · ${c.handle} · Studio ${L?.day ?? '—'} · public feed ${T?.fetched ?? '—'}`;
  let h = `<div class="hd"><h2>Channel · ${esc(c.handle)}</h2><span class="r">${upd('Updated', L?.day)}</span></div><div class="grid k4">`
    + (k.subs == null && k.subs_api_rounded != null
      ? kpi('Subscribers', '~' + fmt(k.subs_api_rounded), 'Data API rounded; Studio exact missing', k.subs_api_rounded)
      : kpi('Subscribers', fmt(k.subs), prev7?.subs != null && k.subs != null ? `${k.subs - prev7.subs >= 0 ? '+' : ''}${k.subs - prev7.subs} vs ${prev7.day} snapshot` : k.subs == null ? 'MISSING' : 'Studio exact', k.subs))
    + kpi('Views, 7d', fmt(k.views7), `${fmt(k.views28)} in 28d`, k.views7)
    + kpi('Watch hours, 7d', fmt(k.an7), `${fmt(k.an28)} h in 28d`, k.an7)
    + (EARN_DESK.includes(slug) ? kpi('Views, yesterday', fmt(snap.day_views), snap.day_date || 'Studio single day', snap.day_views) : k.earn == null
      ? kpi('YPP hours', 'UNVERIFIED', k.earn_last_known != null ? `Studio Earn not shown; last known ${fmt(k.earn_last_known)} h as of ${k.earn_last_known_as_of ?? '—'}` : 'Studio Earn not shown', null)
      : kpi('YPP hours', fmt(k.earn), 'Studio Earn, 365d' + ((k.earn_as_of || snap.earn_as_of) ? ', as of ' + (k.earn_as_of || snap.earn_as_of) : ''), k.earn)) + `</div>`;
  if (VIDEO_DESK.includes(slug)) h += ericchezSection(L);
  else if (EARN_DESK.includes(slug)) h += earningsSection(k, S);
  else {
  // YPP
  let pace = '';
  if (Y) pace = `<dl class="props"><dt>Goal</dt><dd>${fmt(Y.goal_hours)} h by ${Y.deadline}</dd><dt>Status</dt><dd>${tag(Y.overall_status, Y.overall_status === 'behind' ? 'warn' : '')} ${esc(Y.overall_note)}</dd><dt>Pace</dt><dd>${Y.pace_h_per_day} h/day (28d) · ${Y.pace_7d_h_per_day} h/day (7d)</dd></dl>`
    + `<div class="scroll" style="margin-top:12px">${table(['Checkpoint', 'Target', 'Projected', 'Status'], (Y.checkpoints || []).map(p => `<tr><td>${fmt(p.hours)} h</td><td>${p.target}</td><td>${p.projected}</td><td>${tag(p.status, p.status === 'behind' ? 'warn' : '')}</td></tr>`))}</div><p class="muted">${esc(Y.hours_note || '')}</p>`;
  else if (P) pace = (P.metrics || []).map(m => `<dl class="props"><dt>${esc(m.metric)}</dt><dd><b>${fmt(m.last)}</b> / ${fmt(m.goal)} · ${m.projected ? `${m.rate_per_day} ${esc(m.unit)}/day, projected <b>${m.projected}</b>` : esc(m.status)}<div class="muted">${esc(m.window || '')}</div></dd></dl>`).join('') + `<p class="muted">Method: ${esc(P.method)}</p>`;
  else pace = na('Pace unavailable', 'No ypp.json or pace.json for this channel.');
  const meter = (label, val, goal) => `<div class="meter"><div class="top"><b>${label}</b><span>${fmt(val)} / ${fmt(goal)} · ${val == null ? '—' : Math.min(100, val/goal*100).toFixed(1) + '%'}</span></div><div class="bar"><i style="width:${Math.min(100, (val||0)/goal*100)}%"></i></div></div>`;
  h += `<div class="grid two">` + card('YPP progress', 'Studio', meter(k.subs == null && k.subs_api_rounded != null ? 'Subscribers (API rounded)' : 'Subscribers', k.subs ?? k.subs_api_rounded, 1000) + (k.earn == null ? `<div class="meter"><div class="top"><b>Watch hours (Earn, 365d)</b><span>UNVERIFIED / 4,000</span></div><div class="bar"></div></div>` : meter('Watch hours (Earn, 365d; full YPP 4,000)', k.earn, 4000)) + `<p class="muted">Public yt-dlp count ${fmt(T?.subs_public)} at ${T?.fetched ?? '—'}.</p>`)
    + card('YPP pace', Y ? 'ypp.json' : P ? 'pace.json' : '', pace) + `</div>`;
  }
  // Trends
  TREND_CUR = EARN_DESK.includes(slug) ? TREND_EARN : TREND; if (!TREND_CUR.some(t => t[0] === trendKey)) trendKey = 'subs';
  h += card('Trend', 'daily snapshots', `<div class="seg" id="trend-seg" style="margin-bottom:10px">${TREND_CUR.map(([key, l]) => `<button data-k="${key}">${l}</button>`).join('')}</div><div id="trend"></div>`, '', upd('Updated', snap.day));
  h += EARN_DESK.includes(slug) ? daily(S, 'day_views', 'Views per day') : `<div class="grid two">`
    + daily(S, 'day_views', 'Views per day') + daily(S, 'day_watch_hours', 'Watch hours per day') + `</div>`;
  if (VIDEO_DESK.includes(slug)) {
    h += snapshotsCard(slug, S); $('view').innerHTML = h; S_cur = S || []; drawTrend(); countUp();
    $('trend-seg').onclick = e => { if (e.target.dataset.k) { trendKey = e.target.dataset.k; drawTrend(); } };
    $('src').textContent = 'Sources: YouTube Data API · YouTube Analytics API · vault scoreboard (Projects/ericchez-ai/README.md) · Studio eyes-on when the daily routine supplies it. Labels: CURRENT / LAST-KNOWN / UNVERIFIED / MISSING.'; return;
  }
  // Top content
  const up = T?.uploads || [], lv = T?.streams || [];
  h += `<div class="grid two">` + card('Top content', 'lifetime views', hbars((L?.content || []).slice(0, 10), 'title', 'views', r => yt(r.id)) || na('Top content unavailable', 'latest.json has no content list.'), '', upd('Updated', L?.day))
    + card('Top lives', 'public views', hbars([...lv].filter(v => v.views != null).sort((a, b) => b.views - a.views).slice(0, 10), 'title', 'views', r => yt(r.id)) || na('No live views', 'tracking.json has no streams with view counts.'), '', upd('Updated', T?.fetched?.replace('T', ' '))) + `</div>`;
  h += `<div class="grid two">` + card('Do this next', '', `<ol>${(L?.recs || []).map(t => `<li>${esc(t)}</li>`).join('') || '<li class="muted">None.</li>'}</ol>`);
  // Releases with next-up row: earliest pending release dated today or later.
  const rel = [...(T?.releases || [])].sort((a, b) => a.date < b.date ? 1 : -1), today = L?.day || new Date().toISOString().slice(0, 10);
  const next = [...rel].reverse().find(r => r.status === 'pending' && r.date >= today);
  const st = s => tag(s, s === 'live' ? '' : s === 'pending' ? 'acc' : s === 'TAKEN DOWN' ? 'bad' : 'mut');
  h += card('Next up', next ? next.date : '', next ? `<div style="font-size:18px;font-weight:600">${esc(next.title)}</div><div class="muted">${esc(next.type)} · ${st(next.status)} · checked ${esc(next.checked || '')}</div>` : na('Nothing scheduled', 'No pending release dated today or later in tracking.json.')) + `</div>`;
  h += card('Releases', rel.length + ' in registry', `<div class="scroll">${table(['Release', 'Date', 'Status', 'Stores'], rel.map(r => `<tr${r === next ? ' class="next"' : ''}><td>${esc(r.title)} <span class="muted">${esc(r.type)}</span>${r === next ? tag('next up', 'acc') : ''}</td><td>${r.date}</td><td>${st(r.status)}</td><td>${Object.entries(r.stores || {}).map(([n, u]) => `<a class="pill" href="${esc(u)}" target="_blank" rel="noopener">${esc(n)}</a>`).join('') || '<span class="muted">none verified</span>'}</td></tr>`))}</div>`, '', upd('Updated', T?.fetched?.replace('T', ' ')));
  const vids = (list, tagged) => list.map(v => `<tr><td><a href="${yt(v.id)}" target="_blank" rel="noopener">${esc(v.title)}</a>${tagged && v.tag ? tag(v.tag, 'acc') : ''}${v.live === 'is_live' ? tag('LIVE', 'bad') : ''}</td><td class="n">${dur(v.duration)}</td><td class="n">${fmt(v.views)}</td></tr>`);
  h += `<div class="grid two">` + card('Uploads', up.length + ' public', `<div class="scroll">${table(['Title', 'Length', 'Views'], vids(up))}</div>`)
    + card('Lives', lv.length + ' public' + (c.live_tag ? ` · ${lv.filter(s => s.tag).length} ${esc(c.live_tag)}` : ''), `<div class="scroll">${table(['Title', 'Length', 'Views'], vids(lv, true))}</div>`) + `</div>`;
  h += snapshotsCard(slug, S);
  h += await webSection(slug);
  $('view').innerHTML = h;
  S_cur = S || []; drawTrend(); countUp();
  $('trend-seg').onclick = e => { if (e.target.dataset.k) { trendKey = e.target.dataset.k; drawTrend(); } };
  $('src').textContent = 'Sources: ' + Object.values(T?.sources || {}).join(' · ') + ' · GA4 / Search Console (web.json). Unverified Spotify links are omitted.';
}
(async () => {
  channels = await get('channels.json') || [];
  $('tabs').innerHTML = channels.map(c => `<button role="tab" data-slug="${c.slug}">${esc(c.name.replace(/ \(web only\)/, ''))}${c.web_only ? ' <span class="muted">web</span>' : ''}</button>`).join('');
  $('tabs').onclick = e => { const b = e.target.closest('button'); b && show(b.dataset.slug); };
  addEventListener('hashchange', () => show(location.hash.slice(1)));
  show(channels.some(c => c.slug === location.hash.slice(1)) ? location.hash.slice(1) : channels[0]?.slug);
})();
