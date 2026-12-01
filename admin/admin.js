/* Solewise admin site. Analysis figures come from the warehouse database;
   shoppers, activity and messages come from the demo store database.
   Nothing is emailed, texted or pushed. */
(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = n => Number(n).toLocaleString('en-GB', { maximumFractionDigits: 0 });
  let rate = 0; // rupees per pound, sent by the server
  const inr = v => {
    const short = (value, unit, digits) => '₹' + value.toLocaleString('en-IN', { maximumFractionDigits: digits }) + ' ' + unit;
    if (v >= 1e7) return short(v / 1e7, 'crore', 2);
    if (v >= 1e5) return short(v / 1e5, 'lakh', 1);
    return '₹' + Math.round(v).toLocaleString('en-IN');
  };
  const gbp = n => inr(n * rate); // for amounts held in pounds
  const pct = (n, d = 0) => (n * 100).toFixed(d) + '%';
  const when = iso => iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—';
  const day = text => new Date(text + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  // risk is empty for an account with no order yet
  const level = risk => risk == null ? 'New' : risk >= 90 ? 'High' : risk >= 50 ? 'Medium' : 'Low';
  const badge = risk => `<span class="badge ${level(risk)}">${level(risk)}</span>`;
  const riskText = risk => risk == null ? 'no order yet' : `${level(risk)} risk`;
  const joined = iso => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
  const lastOrder = c => c.orders ? num(c.days) : '—';
  const today = iso => new Date(iso).toDateString() === new Date().toDateString();

  const table = (head, body, numeric = []) => {
    const cls = i => numeric.includes(i) ? ' class="num"' : '';
    return `<table><thead><tr>${head.map((h, i) => `<th${cls(i)}>${esc(h)}</th>`).join('')}</tr></thead><tbody>${body.map(r =>
      `<tr${r.cls ? ` class="${r.cls}"` : ''}>${r.cells.map((c, i) => `<td${cls(i)}>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
  };

  async function api(path, body) {
    const options = body === undefined ? { cache: 'no-store' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
  }

  const tip = $('tip');
  function showTip(event, text) {
    tip.textContent = text;
    tip.hidden = false;
    tip.style.left = Math.min(event.clientX + 12, innerWidth - tip.offsetWidth - 8) + 'px';
    tip.style.top = (event.clientY + 14) + 'px';
  }
  document.addEventListener('mousemove', event => {
    const mark = event.target.closest('[data-tip]');
    if (mark) showTip(event, mark.dataset.tip);
    else if (!event.target.closest('#fcChart')) tip.hidden = true;
  });

  /* ---------- navigation ---------- */
  const TOUR = [['overview', 'Dashboard'], ['warehouse', 'Sales'], ['churn', 'Churn risk'], ['segments', 'Customers'],
    ['rules', 'Cross-sell'], ['forecast', 'Forecast'], ['retention', 'Campaigns']];
  document.querySelectorAll('[data-page]').forEach(section => {
    const box = section.querySelector('.tour');
    if (!box) return;
    const i = TOUR.findIndex(t => t[0] === section.dataset.page);
    const next = TOUR[i + 1];
    box.innerHTML = `<a class="btn" href="#${TOUR[i - 1][0]}">Back: ${TOUR[i - 1][1]}</a>` +
      (next ? `<a class="btn" href="#${next[0]}">Next: ${next[1]}</a>` : '<a class="btn" href="#overview">Dashboard</a>');
  });
  /* Charts grow in when a page is opened. Live updates redraw them without replaying. */
  let playTimer;
  function countUp(el) {
    const parts = el.textContent.match(/^([^\d]*)([\d,]+(?:\.\d+)?)(.*)$/);
    if (!parts) return;
    const [full, before, digits, after] = parts;
    const target = Number(digits.replace(/,/g, ''));
    const places = (digits.split('.')[1] || '').length;
    const format = v => before + v.toLocaleString('en-IN', { minimumFractionDigits: places, maximumFractionDigits: places }) + after;
    const start = performance.now();
    const step = now => {
      const t = Math.min(1, (now - start) / 1100);
      el.textContent = t < 1 ? format(target * (1 - Math.pow(1 - t, 3))) : full;
      if (t < 1 && el.isConnected) requestAnimationFrame(step);
    };
    el.textContent = format(0);
    requestAnimationFrame(step);
    setTimeout(() => { el.textContent = full; }, 1500); // in case frames are paused
  }
  function playCharts() {
    const section = document.querySelector('[data-page]:not([hidden])');
    if (!section) return;
    clearTimeout(playTimer);
    document.querySelectorAll('.animate').forEach(s => s.classList.remove('animate'));
    void section.offsetWidth; // restart the CSS animations
    section.classList.add('animate');
    if (!document.hidden && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      section.querySelectorAll('.stat strong, .facts-big strong').forEach(countUp);
    }
    playTimer = setTimeout(() => section.classList.remove('animate'), 2000);
  }

  function route() {
    const name = location.hash.slice(1);
    const pages = [...document.querySelectorAll('[data-page]')];
    const page = pages.some(p => p.dataset.page === name) ? name : 'overview';
    pages.forEach(p => { p.hidden = p.dataset.page !== page; });
    document.querySelectorAll('#nav a').forEach(a => {
      if (a.getAttribute('href') === '#' + page) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    });
    tip.hidden = true;
    document.body.classList.remove('menu-open');
    scrollTo(0, 0);
    playCharts();
  }
  addEventListener('hashchange', route);
  $('nav').addEventListener('click', event => {
    const link = event.target.closest('a');
    if (link && link.getAttribute('aria-current') === 'page') playCharts();
  });

  /* ---------- analysis pages ---------- */
  let analytics = null;
  let horizon = 1;
  const technical = () => document.body.classList.contains('technical');

  const answer = (id, short, how) => { $(id).innerHTML = `<strong>${esc(short)}</strong><span>${esc(how)}</span>`; };
  const methodName = n => n === 'Recency rule' ? 'Simple rule: days since last order' : n;

  function facts() {
    const { churn, mining, selected } = analytics;
    return {
      test: churn.snapshots.find(s => s.use === 'test'),
      best: churn.results[selected],
      top: mining.segments.profiles[0]
    };
  }

  // product and country names arrive in capitals
  const nice = s => String(s).toLowerCase().replace(/(^|[\s(+\/-])([a-z])/g, (m, a, b) => a + b.toUpperCase());

  const icon = id => `<i><svg><use href="#i-${id}"/></svg></i>`;

  /* ---------- the shop's own customers ---------- */
  const sum = list => list.reduce((total, v) => total + v, 0);
  const median = list => {
    const s = [...list].sort((x, y) => x - y);
    return s.length ? (s[Math.floor((s.length - 1) / 2)] + s[Math.ceil((s.length - 1) / 2)]) / 2 : 0;
  };
  function shopFigures() {
    const list = live.state.customers;
    const total = sum(list.map(c => c.spend));
    const bands = { High: 0, Medium: 0, Low: 0, New: 0 };
    list.forEach(c => { bands[level(c.risk)] += 1; });
    const groups = analytics.mining.segments.profiles.map(p => {
      const members = list.filter(c => c.segment === p.segment);
      const revenue = sum(members.map(c => c.spend));
      return { name: p.name, count: members.length, share: members.length / list.length, revenue, revenueShare: revenue / total,
        days: median(members.map(c => c.days)), orders: median(members.map(c => c.orders)), spend: median(members.map(c => c.spend)) };
    });
    const top = groups.reduce((best, g) => g.revenue > best.revenue ? g : best, groups[0]);
    const valuable = list.filter(c => c.risk >= 50).sort((x, y) => y.spend - x.spend);
    return { list, total, bands, groups, top, valuable, todays: live.state.orders.filter(o => today(o.at)) };
  }

  function monthColumns() {
    const months = live.state.monthly;
    const max = Math.max(...months.map(m => m[1]));
    return months.map(([month, value], i) => {
      const label = new Date(month + '-01T00:00:00').toLocaleDateString('en-GB', { month: 'short' }) + ' ’' + month.slice(2, 4);
      const part = month === new Date().toISOString().slice(0, 7);
      // the best month is coloured differently; it and the latest month show their value
      const peak = value === max, latest = i === months.length - 1;
      return `<div class="${peak ? 'peak' : ''}" data-tip="${label}${part ? ' (part month)' : ''}${peak ? ' · best month' : ''}\n${gbp(value)}">${peak || latest ? `<em>${gbp(value)}</em>` : ''}<b style="height:${value / max * 80}%"></b><span>${label.split(' ')[0]}${part ? '*' : ''}</span></div>`;
    }).join('');
  }

  function renderShop() {
    if (!live.state || !analytics) return;
    if (!played) { played = true; setTimeout(playCharts, 0); }
    const { list, total, bands, groups, top, valuable, todays } = shopFigures();
    const fc = analytics.forecast['1_week_ahead'];

    // one main figure with its change on the month before, three smaller ones beside it
    const current = new Date().toISOString().slice(0, 7);
    const complete = live.state.monthly.filter(m => m[0] !== current);
    const [before, last] = complete.slice(-2);
    const monthName = m => new Date(m + '-01T00:00:00').toLocaleDateString('en-GB', { month: 'long' });
    let change = '';
    if (before && last) {
      const diff = Math.round((last[1] / before[1] - 1) * 100);
      change = `<p class="change"><b class="${diff >= 0 ? 'up' : 'down'}">${diff >= 0 ? '▲' : '▼'} ${Math.abs(diff)}%</b> ${monthName(last[0])} (${gbp(last[1])}) against ${monthName(before[0])} (${gbp(before[1])})</p>`;
    }
    const joinedToday = list.filter(c => today(c.createdAt)).length;
    const small = (page, label, value, note) => `<a class="card stat small" href="#${page}"><small>${label}</small><strong>${esc(value)}</strong><span>${esc(note)}</span></a>`;
    $('ovStats').innerHTML = `
      <a class="card stat lead-card" href="#warehouse"><small>Sales to date</small><strong>${esc(gbp(total))}</strong>
        <span>From ${list.length} customers${joinedToday ? `, ${joinedToday} of whom joined today` : ''}</span>${change}</a>` +
      small('churn', 'Customers at risk', num(bands.High + bands.Medium), `${bands.High} high, ${bands.Medium} medium, out of ${list.length}`) +
      small('segments', 'Revenue from the top group', pct(top.revenueShare), `${top.count} of ${list.length} customers`) +
      small('forecast', 'Typical forecast gap', fc.results[fc.selected_on_validation].mape.toFixed(0) + '%', 'for one week of sales');

    const levels = [['High', '#d0636d'], ['Medium', '#e0a13a'], ['Low', '#9fb2cc']];
    const rings = levels.map(([k, colour], i) => {
      const r = 84 - i * 22, round = 2 * Math.PI * r, share = bands[k] / list.length;
      return `<circle cx="100" cy="100" r="${r}" stroke="#dbe7f1"/><circle cx="100" cy="100" r="${r}" stroke="${colour}" stroke-dasharray="${share * round} ${round}" transform="rotate(-90 100 100)" data-tip="${k} risk: ${bands[k]} customers (${pct(share)})"/>`;
    }).join('');
    $('ovRings').innerHTML = `<svg viewBox="0 0 200 200" role="img" aria-label="Customers by risk level">${rings}</svg><ul>${levels.map(([k, colour]) =>
      `<li><span><i style="background:${colour}"></i>${k}</span><b>${bands[k]}</b></li>`).join('')}<li><span><i style="background:#9fb2c8"></i>New, no order yet</span><b>${bands.New}</b></li></ul>`;
    $('ovQuarters').innerHTML = monthColumns();
    $('ovTop').innerHTML = table(['Customer', 'Risk', 'Days since order', 'Total spend'],
      valuable.slice(0, 5).map(c => ({ cells: [esc(c.name), badge(c.risk), lastOrder(c), gbp(c.spend)] })), [2, 3]);

    // sales page
    const todayText = todays.length
      ? `${todays.length} order${todays.length === 1 ? '' : 's'} so far today, worth ${inr(sum(todays.map(o => o.total)))}.`
      : 'No orders yet today.';
    answer('whAnswer', `${gbp(total)} in sales from ${list.length} customers to date.`, todayText);
    $('salesToday').textContent = todayText;
    $('salesOrders').innerHTML = table(['Order', 'Customer', 'Items', 'Total', 'Placed'], live.state.orders.slice(0, 12).map(o => ({
      cells: [esc(o.id), esc(o.customerName), o.items.map(i => `${esc(i.qty)} × ${esc(i.name)}`).join('<br>'), inr(o.total), esc(joined(o.at))] })), [3]);
    $('salesMonths').innerHTML = monthColumns();
    $('salesTop').innerHTML = table(['Customer', 'Orders', 'Total spend'],
      [...list].sort((x, y) => y.spend - x.spend).slice(0, 6).map(c => ({ cells: [esc(c.name), num(c.orders), gbp(c.spend)] })), [1, 2]);
    $('salesGroups').innerHTML = table(['Group', 'Customers', 'Sales', 'Share'],
      groups.map(g => ({ cells: [esc(g.name), num(g.count), gbp(g.revenue), pct(g.revenueShare)] })), [1, 2, 3]);

    // churn page
    answer('churnAnswer', `${bands.High + bands.Medium} of ${list.length} customers have not ordered for 90 days or more.`,
      'High: 180 days or more. Medium: 90 to 179 days. Low: ordered in the last 90 days.');
    $('churnBands').innerHTML = ['High', 'Medium', 'Low'].map(k => `<p><strong>${bands[k]}</strong><span><span class="badge ${k}">${k}</span> risk</span></p>`).join('');
    $('churnTop').innerHTML = table(['Customer', 'Risk', 'Days since last order', 'Orders', 'Total spend'],
      valuable.slice(0, 8).map(c => ({ cells: [esc(c.name), badge(c.risk), num(c.days), num(c.orders), gbp(c.spend)] })), [2, 3, 4]);

    // customer groups page
    $('segAll').innerHTML = table(['Customer', 'Account created', 'Orders', 'Total spend', 'Risk'],
      [...list].sort((x, y) => y.createdAt.localeCompare(x.createdAt)).map(c => ({
        cells: [esc(c.name), esc(joined(c.createdAt)), num(c.orders), gbp(c.spend), badge(c.risk)] })), [2, 3]);
    answer('segAnswer', `${top.count} of ${list.length} customers (${pct(top.share)}) bring in ${pct(top.revenueShare)} of revenue.`,
      `Customers are grouped by how recently, how often and how much they buy.${bands.New ? ` ${bands.New} new account${bands.New === 1 ? ' has' : 's have'} no order yet.` : ''}`);
    const actions = ['Reward loyalty to keep them', 'Encourage the next order', 'Send a win-back message'];
    $('segGroups').innerHTML = groups.map((g, i) => `<article class="card"><h2>${esc(g.name)}</h2>
      <p class="big">${g.count}<small>of ${list.length} customers</small></p>
      <ul><li>Last order about ${num(g.days)} days ago</li><li>${num(g.orders)} order${Math.round(g.orders) === 1 ? '' : 's'} so far</li><li>${gbp(g.spend)} total spend</li></ul>
      <p class="action"><span>Recommended action</span>${esc(actions[i] || 'Review this group')}</p></article>`).join('');
    $('segBars').innerHTML = groups.map(g => `<div class="hbar"><b>${esc(g.name)}</b><div class="bars">
      ${[['Customers', g.share, '--s3'], ['Revenue', g.revenueShare, '--s1']].map(([label, share, colour]) =>
        `<div class="meter" data-tip="${esc(g.name)}\n${label}: ${pct(share, 1)}"><span style="width:${share * 75}%;background:var(${colour})"></span>${pct(share)}</div>`).join('')}
    </div></div>`).join('');
  }

  function renderOverview() { renderShop(); }
  let played = false;

  const queries = {};
  const query = name => queries[name] || (queries[name] = api('/api/olap?query=' + name));

  // technical view only: how the full dataset is stored
  function renderWarehouse() {
    const { totals, churn } = analytics;
    const raw = churn.cleaning['raw rows'];
    $('whFlow').innerHTML = [
      [num(raw), 'rows loaded'], [num(raw - totals.lines), 'removed in cleaning'],
      [num(totals.lines), 'rows in the fact table'], [num(totals.customers), 'customers in the training data']
    ].map(([value, label]) => `<div><strong>${value}</strong><span>${label}</span></div>`).join('');
    $('whCounts').innerHTML = table(['Table', 'Rows'], analytics.table_counts.map(t => ({ cells: [esc(t.table), num(t.rows)] })), [1]);
    $('whButtons').innerHTML = analytics.queries.map(q => `<button type="button" data-query="${esc(q.name)}" aria-pressed="false">${esc(q.title)}</button>`).join('');
  }

  function renderChurn() {
    const { churn, selected } = analytics;
    const { test, best } = facts();
    $('churnModelNote').textContent = `Churn model, trained and tested on the public dataset (not used to score the shop's customers): of the 10% it rated riskiest, ${pct(best.churn_rate_in_top_10pct)} stopped buying, against ${pct(test.churn_rate)} overall.`;
    const c = best.confusion;
    $('churnConfusion').innerHTML = [
      [c.caught_churn / (c.caught_churn + c.missed_churn), 'of customers who left were warned about in advance'],
      [c.false_alarm / (c.false_alarm + c.true_stay), 'of customers who stayed were warned about by mistake']
    ].map(([share, text]) => `<p><strong>${pct(share)}</strong><span>${text}</span></p>`).join('') +
      '<p class="note">Percentages from testing the method on past purchase data. They are not a count of your customers.</p>';

    const names = Object.keys(churn.results).sort((x, y) => churn.results[y].roc_auc - churn.results[x].roc_auc);
    $('churnModels').innerHTML = names.map(n => {
      const score = Math.round(churn.results[n].roc_auc * 100);
      return `<div class="score${n === selected ? ' chosen' : ''}"><span>${esc(methodName(n))}${n === selected ? ' (chosen)' : ''}</span><div class="meter"><span style="width:${score}%"></span></div><b>${score}</b></div>`;
    }).join('');
    $('churnDefinition').textContent = `Churn: ${churn.churn_definition}. Chosen on a validation period, then scored once on ${num(test.customers)} customers in a later test period.`;
    $('churnTable').innerHTML = table(['Method', 'ROC-AUC', '95% interval', 'Precision', 'Recall', 'F1', 'Accuracy'], names.map(n => {
      const r = churn.results[n];
      return { cls: n === selected ? 'chosen' : '', cells: [esc(methodName(n)), r.roc_auc.toFixed(3), `${r.roc_auc_95ci[0].toFixed(3)}–${r.roc_auc_95ci[1].toFixed(3)}`,
        r.precision.toFixed(2), r.recall.toFixed(2), r.f1.toFixed(2), r.accuracy.toFixed(2)] };
    }), [1, 2, 3, 4, 5, 6]);
    $('churnCaveat').textContent = `Limit: the model expected ${pct(best.mean_predicted_churn)} to leave in the test period when ${pct(test.churn_rate)} did.`;
  }

  function renderSegments() {
    const { segments } = analytics.mining;
    const chosen = segments.selection.find(s => s.k === segments.chosen_k);
    $('segTech').textContent = `K-Means on recency, frequency and monetary value (log-scaled, standardised), fitted on ${num(analytics.totals.scored_customers)} customers. ${segments.chosen_k} groups had the best silhouette score from 3 to 6 (${chosen.silhouette.toFixed(2)}), so the groups overlap. Group names and actions are our own. The shop's 30 sample customers are grouped by the same method on their own purchases.`;
    renderShop();
  }

  function renderRules() {
    if (!analytics) return;
    const info = analytics.mining.rules;
    // technical view: FP-Growth on the public dataset
    $('rulesTech').textContent = `FP-Growth on ${num(info.mined_baskets)} invoices of the public gift-retailer dataset before 10 September 2011, rechecked on ${num(info.later_baskets)} later ones. ${num(info.rules)} rules; median confidence ${pct(info.median_confidence)} when found and ${pct(info.median_later_confidence)} later. Minimum support ${pct(info.min_support)}, minimum confidence ${pct(info.min_confidence)}.`;
    $('rulesDataset').innerHTML = table(['Gift data: when bought', 'Also bought', 'Confidence', 'Later', 'Lift'],
      analytics.rules_list.slice(0, 8).map(r => ({ cells: [esc(nice(r.if_bought)), esc(nice(r.also_bought)), pct(r.confidence), r.later_confidence == null ? '—' : pct(r.later_confidence), r.lift.toFixed(1)] })), [2, 3, 4]);
    if (!live.state) return;

    // the shop's own shoes
    const pairs = live.state.pairings;
    const best = pairs[0];
    if (best) {
      answer('rulesAnswer', `Suggest ${best.alsoBought} to customers who buy ${best.ifBought}.`,
        `${best.together} of ${best.buyers} customers who bought it also bought that pair. Based on only ${live.state.customers.length} customers, so treat these as ideas to try.`);
    } else {
      answer('rulesAnswer', 'Not enough purchases yet to suggest pairs.', 'A pair appears once at least 3 customers have bought both.');
    }
    const term = $('ruleSearch').value.trim().toLowerCase();
    const found = pairs.filter(r => !term || (r.ifBought + ' ' + r.alsoBought).toLowerCase().includes(term));
    $('rulesTable').innerHTML = found.length ? table(['When a customer buys', 'Recommend', 'Customers who bought both', 'Share'],
      found.slice(0, 10).map(r => ({ cells: [esc(r.ifBought), esc(r.alsoBought), `${r.together} of ${r.buyers}`, pct(r.confidence)] })), [2, 3]) : '';
    $('rulesCount').textContent = found.length ? `Showing ${Math.min(10, found.length)} of ${num(found.length)} pairs, highest share first.` : 'No pair matches that search.';
  }

  const SERIES = [['Actual', 'var(--ink)', ''], ['Forecast', 'var(--s2)', '6 4'], ['Random Forest', 'var(--s3)', '']];

  function renderForecast() {
    const { forecast, forecast_points: points, upcoming } = analytics;
    const result = forecast[`${horizon}_week_ahead`];
    const of = method => points.filter(p => p.horizon === horizon && p.method === method);
    const weeks = of('Random Forest').map(p => p.week_start);
    const typical = forecast.average_test_week;
    const values = [of('Random Forest').map(p => p.actual), of('Same week last year').map(p => p.predicted), of('Random Forest').map(p => p.predicted)]
      .map(series => series.map(v => v / typical * 100));
    const guess = result.results['Same week last year'];
    answer('fcAnswer', `Weekly sales follow last year's pattern, typically within ${guess.mape.toFixed(0)}%.`,
      `100 means a typical week. Tested over ${weeks.length} weeks.`);

    const W = 900, H = 300, L = 54, R = 12, T = 10, B = 26;
    const step = 50;
    const max = Math.ceil(Math.max(...values.flat()) / step) * step;
    const x = i => L + i * (W - L - R) / (weeks.length - 1);
    const y = v => T + (1 - v / max) * (H - T - B);
    let svg = '';
    for (let n = 0; n <= Math.round(max / step); n++) {
      const v = n * step;
      svg += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#dbe7f1"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
    }
    weeks.forEach((w, i) => { if (i % 5 === 0) svg += `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === weeks.length - 1 ? 'end' : 'middle'}">${esc(day(w).replace(/ \d{4}$/, ''))}</text>`; });
    const shown = technical() ? SERIES : SERIES.slice(0, 2);
    shown.forEach(([, colour, dash], s) => {
      svg += `<polyline fill="none" stroke="${colour}" stroke-width="${s ? 2 : 2.8}" stroke-dasharray="${dash}" points="${values[s].map((v, i) => `${x(i)},${y(v)}`).join(' ')}"/>`;
    });
    svg += `<line id="cross" y1="${T}" y2="${H - B}" stroke="#7d917f" visibility="hidden"/>`;
    $('fcChart').innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Actual and forecast weekly sales">${svg}</svg>`;

    const chart = $('fcChart').firstElementChild;
    const cross = chart.querySelector('#cross');
    chart.addEventListener('mousemove', event => {
      const box = chart.getBoundingClientRect();
      const i = Math.max(0, Math.min(weeks.length - 1, Math.round(((event.clientX - box.left) * W / box.width - L) / (W - L - R) * (weeks.length - 1))));
      cross.setAttribute('x1', x(i));
      cross.setAttribute('x2', x(i));
      cross.setAttribute('visibility', 'visible');
      showTip(event, `Week of ${day(weeks[i])}\n` + shown.map(([name], s) => `${name}: ${Math.round(values[s][i])}`).join('\n'));
    });
    chart.addEventListener('mouseleave', () => { cross.setAttribute('visibility', 'hidden'); tip.hidden = true; });

    $('fcData').innerHTML = table(['Week of', ...shown.map(s => s[0])], weeks.map((w, i) => ({ cells: [esc(day(w)), ...shown.map((_, s) => Math.round(values[s][i]))] })), [1, 2, 3]);
    const ranked = Object.entries(result.results).sort((a, b) => a[1].mae - b[1].mae);
    const picked = name => name === result.selected_on_validation ? 'chosen' : '';
    $('fcErrors').innerHTML = table(['Method', 'Average miss, % of a typical week', 'Average % error'], ranked.map(([name, r]) =>
      ({ cls: picked(name), cells: [esc(name), (r.mae / typical * 100).toFixed(0) + '%', r.mape.toFixed(0) + '%'] })), [1, 2]);
    const pounds = v => '£' + num(v); // the full dataset, in its own currency
    $('fcTech').innerHTML = table(['Method (full dataset)', 'MAE', 'RMSE', 'MSE', 'MAPE'], ranked.map(([name, r]) =>
      ({ cls: picked(name), cells: [esc(name), pounds(r.mae), pounds(r.rmse), r.mse.toExponential(2), r.mape.toFixed(1) + '%'] })), [1, 2, 3, 4]);
    $('fcNext').innerHTML = table(['Week of', 'Expected sales, % of a typical week'], upcoming.map(u => ({ cells: [esc(day(u.week_start)), Math.round(u.predicted / typical * 100) + '%'] })), [1]) +
      '<p class="note">The last week shows zero because of the Christmas closure.</p>';
    document.querySelectorAll('#fcToggle button').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.h === horizon)));
  }

  async function runQuery(name) {
    $('whResult').innerHTML = '<p class="note">Running…</p>';
    try {
      const result = await api('/api/olap?query=' + encodeURIComponent(name));
      const numeric = result.columns.map((_, i) => i).filter(i => typeof result.rows[0]?.[i] === 'number');
      const plain = /^(Year|Quarter)$/;
      $('whResult').innerHTML = table(result.columns, result.rows.map(r => ({
        cells: r.map((v, i) => typeof v === 'number' && !plain.test(result.columns[i]) ? num(v) : esc(v))
      })), numeric);
      $('whSql').textContent = result.sql;
      $('whSql').hidden = false;
    } catch (error) {
      $('whResult').innerHTML = `<p class="note">${esc(error.message)}</p>`;
    }
    document.querySelectorAll('#whButtons button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.query === name)));
  }

  $('ruleSearch').addEventListener('input', () => renderRules());
  $('ruleExamples').addEventListener('click', event => {
    const button = event.target.closest('button');
    if (button && analytics) { $('ruleSearch').value = button.dataset.term; renderRules(); }
  });
  $('fcToggle').addEventListener('click', event => {
    const button = event.target.closest('button');
    if (button && analytics) { horizon = +button.dataset.h; renderForecast(); }
  });
  $('whButtons').addEventListener('click', event => {
    const button = event.target.closest('button');
    if (button) runQuery(button.dataset.query);
  });

  /* ---------- demo store: shoppers, messages, activity ---------- */
  const TEMPLATES = {
    picks: ["We've saved your picks", 'Your picks are waiting. Take another look at the styles you were browsing.'],
    news: ['New things since your last visit', "It's been a while. Drop by the shop and see what's on the shelves."],
    custom: ['', '']
  };
  const live = { state: null, version: null, connected: false, selected: null, busy: false, confirmReset: null };
  const storeLink = id => `${live.state.storeUrl}?customer=${encodeURIComponent(id)}`;
  const segmentName = n => analytics?.mining.segments.profiles.find(p => p.segment === n)?.name || '';
  const shopLink = (id, name) => `<a href="${esc(storeLink(id))}" target="_blank" rel="noopener">Open ${esc(name.split(' ')[0])}'s shop</a>`;

  function describe(e) {
    switch (e.type) {
      case 'sign_in': return 'visited the store';
      case 'sign_up': return 'created an account';
      case 'view_product': return `viewed ${e.productName}`;
      case 'add_to_cart': return `added ${e.productName} to their bag`;
      case 'remove_from_cart': return `removed ${e.productName} from their bag`;
      case 'checkout': return `placed an order for ₹${Number(e.total).toLocaleString('en-IN')}. ${e.riskBefore == null ? `First order: ${level(e.riskAfter)} risk` : `Risk ${level(e.riskBefore)} → ${level(e.riskAfter)}`}`;
      case 'notification_read': return e.count ? `read ${e.count} messages` : `read “${e.notificationTitle}”`;
      default: return e.type;
    }
  }

  const feed = (events, empty) => events.length
    ? `<ul class="feed">${events.map(e => `<li><span><b>${esc(e.customerName)}</b> ${esc(describe(e))}</span><time>${esc(when(e.at))}</time></li>`).join('')}</ul>`
    : `<p class="note">${esc(empty)}</p>`;

  function renderRecipient() {
    if (!live.state) return;
    const list = live.state.customers;
    if (!list.some(c => c.id === live.selected)) live.selected = list[0]?.id ?? null;
    const select = $('customer');
    if (document.activeElement !== select) { // never rebuild an open dropdown
      select.innerHTML = list.map(c => `<option value="${esc(c.id)}">${esc(c.name)} · ${riskText(c.risk)}</option>`).join('');
      select.value = live.selected;
    }
    const c = list.find(item => item.id === live.selected);
    $('context').innerHTML = c ? `<div class="facts">${badge(c.risk)}<span>Account created ${esc(joined(c.createdAt))}</span><span>${c.orders ? `Last order ${num(c.days)} days ago` : 'No order yet'}</span><span>${num(c.orders)} order${c.orders === 1 ? '' : 's'}, ${gbp(c.spend)} in total</span><span>${esc(segmentName(c.segment))}</span>
      <a href="${esc(storeLink(c.id))}" target="_blank" rel="noopener">View their store</a></div>` : '';
    $('send').disabled = !live.connected || !c || live.busy;
  }

  function renderAuto() {
    const { auto, notifications } = live.state;
    const tier = (p, i) => ['High risk (180 days or more)', 'Medium risk (90 to 179 days)', 'Low risk (under 90 days)'][i];
    const clock = h => `${h % 12 || 12} ${h < 12 ? 'am' : 'pm'}`;
    const span = ([from, to]) => `${clock(from)} to ${clock(to)}`;
    $('autoPlan').innerHTML = table(['Risk', 'Messages a day', 'Each customer gets their own time in', 'Customers'],
      [...auto.plan.map((p, i) => ({ cells: [tier(p, i), num(p.perDay), p.windows.map(span).join(', '), num(p.customers)] })),
        { cells: ['New, no order yet (welcome)', num(auto.new.perDay), auto.new.windows.map(span).join(', '), num(auto.new.customers)] }], [1, 3]);
    $('autoToggle').textContent = `Automatic: ${auto.enabled ? 'on' : 'off'}`;
    $('autoToggle').setAttribute('aria-pressed', String(auto.enabled));
    const waiting = notifications.filter(n => n.auto && !n.deliveredAt).length;
    $('autoNote').textContent = `${num(auto.today)} automatic message${auto.today === 1 ? '' : 's'} sent today. ${num(waiting)} waiting for the customer to open the store.`;
  }

  function renderChecklist() {
    if (!live.state) return;
    const c = live.state.customers.find(item => item.id === live.selected);
    if (!c) return;
    const notes = live.state.notifications.filter(n => n.customerId === c.id && !n.auto);
    const order = live.state.events.find(e => e.customerId === c.id && e.type === 'checkout' && !e.daily);
    const shop = `<a href="${esc(storeLink(c.id))}" target="_blank" rel="noopener">View ${esc(c.name)}'s store</a>`;
    const steps = [
      [true, `Customer selected: ${esc(c.name)}`, c.risk == null ? 'New account' : `${level(c.risk)} risk`],
      [notes.length > 0, 'Message sent', 'Choose a template and send it'],
      [notes.some(n => n.deliveredAt), 'Delivered', shop],
      [notes.some(n => n.readAt), 'Read', 'When the customer opens their inbox'],
      [Boolean(order), 'Purchased', order ? (order.riskBefore == null ? `First order: ${level(order.riskAfter)} risk` : `Risk moved from ${level(order.riskBefore)} to ${level(order.riskAfter)}`) : 'Their risk is scored again after an order']
    ];
    const current = steps.findIndex(s => !s[0]);
    $('rtCheck').innerHTML = steps.map(([done, title, help], i) =>
      `<li class="${done ? 'done' : i === current ? 'now' : ''}"><b aria-hidden="true">${done ? '✓' : i + 1}</b><span><strong>${title}</strong><small>${help}</small></span></li>`).join('');
  }

  function renderLive() {
    const { customers, events, notifications } = live.state;
    $('rtFeed').innerHTML = feed(events.slice(0, 10), 'No activity yet.');
    $('ovFeed').innerHTML = feed(events.slice(0, 6), 'No activity yet.');
    const unread = notifications.filter(n => n.status !== 'read').length;
    const high = customers.filter(c => c.risk >= 50).length;
    $('bellCount').textContent = unread;
    $('bellCount').hidden = !unread;
    $('navBadge').textContent = high;
    $('navBadge').hidden = !high;
    $('navCustomers').textContent = customers.length;
    $('navStore').href = live.state.storeUrl;
    if (!customers.some(c => c.id === live.selected)) live.selected = customers[0]?.id ?? null;
    $('rtShoppers').innerHTML = table(['Customer', 'Risk', 'A day', 'Days since last order', 'Account created', ''], customers.map(c => ({
      cls: c.id === live.selected ? 'picked' : '',
      cells: [esc(c.name), badge(c.risk), num(c.perDay), lastOrder(c), esc(joined(c.createdAt)), `<button type="button" class="btn small" data-pick="${esc(c.id)}">${c.id === live.selected ? 'Selected' : 'Select'}</button>`]
    })), [2, 3]);
    $('rtNotes').innerHTML = notifications.length ? table(['Customer', 'Message', 'Type', 'Status', 'Time'], notifications.slice(0, 12).map(n => ({
      cells: [`<b>${esc(n.customerName)}</b>`, `<b>${esc(n.title)}</b><br>${esc(n.message)}`, n.auto ? 'Automatic' : 'By you',
        `<span class="badge ${esc(n.status)}">${esc(n.status[0].toUpperCase() + n.status.slice(1))}</span>`,
        `Sent ${esc(when(n.sentAt))}${n.deliveredAt ? `<br>Delivered ${esc(when(n.deliveredAt))}` : ''}${n.readAt ? `<br>Read ${esc(when(n.readAt))}` : ''}`]
    }))) + (notifications.length > 12 ? `<p class="note">Showing the latest 12 of ${num(notifications.length)}.</p>` : '') : '<p class="note">No messages sent yet.</p>';
    $('bellCount').textContent = unread > 99 ? '99+' : unread;
    renderRecipient();
    renderChecklist();
    renderAuto();
    renderShop();
    renderRules();
  }

  async function refresh() {
    clearTimeout(refresh.timer);
    try {
      const state = await api('/api/state');
      rate = state.inrPerGbp;
      live.state = state;
      live.connected = true;
      if (state.version !== live.version) { live.version = state.version; renderLive(); }
      $('connection').textContent = 'Store online';
    } catch (error) {
      live.connected = false;
      live.version = null;
      $('connection').textContent = 'Store offline';
      $('send').disabled = true;
    }
    refresh.timer = setTimeout(refresh, 2500);
  }

  function pick(id) {
    live.selected = id;
    $('sendResult').textContent = '';
    renderLive();
  }

  $('autoToggle').addEventListener('click', async () => {
    try { await api('/api/autopilot', { enabled: !live.state.auto.enabled }); } catch (error) { $('autoNote').textContent = error.message; }
    refresh();
  });
  $('autoRun').addEventListener('click', async () => {
    $('autoRun').disabled = true;
    try {
      const { notification } = await api('/api/autopilot/run', {});
      await refresh();
      // kept apart from the daily count line, which is redrawn on every change
      $('autoSent').innerHTML = notification
        ? `Sent “${esc(notification.title)}” to <b>${esc(notification.customerName)}</b>, next in line. Only their shop shows it. ${shopLink(notification.customerId, notification.customerName)}`
        : "Everyone has had today's messages already.";
    } catch (error) {
      $('autoSent').textContent = error.message;
    }
    $('autoRun').disabled = false;
  });

  $('rtShoppers').addEventListener('click', event => {
    const button = event.target.closest('[data-pick]');
    if (button) pick(button.dataset.pick);
  });
  $('customer').addEventListener('change', event => { event.target.blur(); pick(event.target.value); });
  const applyTemplate = () => { [$('title').value, $('message').value] = TEMPLATES[$('template').value]; };
  $('template').addEventListener('change', applyTemplate);

  $('sendForm').addEventListener('submit', async event => {
    event.preventDefault();
    const title = $('title').value.trim();
    const message = $('message').value.trim();
    if (live.busy || !live.selected || !title || !message) return;
    live.busy = true;
    $('send').disabled = true;
    try {
      const { notification } = await api('/api/notifications', { customerId: live.selected, title, message });
      $('sendResult').innerHTML = `Message sent to <b>${esc(notification.customerName)}</b>. Only their shop shows it. ${shopLink(notification.customerId, notification.customerName)}`;
    } catch (error) {
      $('sendResult').textContent = error.message;
    }
    live.busy = false;
    await refresh();
    renderRecipient();
  });

  // Two clicks to reset, so one slip does not wipe a demo.
  $('reset').addEventListener('click', async () => {
    const button = $('reset');
    const restore = () => { clearTimeout(live.confirmReset); live.confirmReset = null; button.textContent = 'Reset activity'; button.classList.remove('danger'); };
    if (!live.confirmReset) {
      button.textContent = 'Click again to clear activity';
      button.classList.add('danger');
      live.confirmReset = setTimeout(restore, 4000);
      return;
    }
    restore();
    try { await api('/api/reset', {}); live.selected = null; $('sendResult').textContent = ''; }
    catch (error) { $('sendResult').textContent = error.message; }
    refresh();
  });

  /* ---------- about and technical view ---------- */
  function setTechnical(on) {
    document.body.classList.toggle('technical', on);
    $('techToggle').setAttribute('aria-pressed', String(on));
    $('techToggle').textContent = on ? 'Hide technical view' : 'Show technical view';
    try { localStorage.setItem('shopwise-technical', on ? '1' : ''); } catch (error) { /* storage blocked */ }
    if (!on) horizon = 1;
    if (analytics) renderForecast();
  }
  $('aboutOpen').addEventListener('click', () => $('about').showModal());
  $('aboutClose').addEventListener('click', () => $('about').close());
  $('techToggle').addEventListener('click', () => { setTechnical(!technical()); $('about').close(); });

  /* ---------- menu and search ---------- */
  $('menuBtn').addEventListener('click', () =>
    document.body.classList.toggle(matchMedia('(max-width: 900px)').matches ? 'menu-open' : 'menu-collapsed'));
  $('scrim').addEventListener('click', () => document.body.classList.remove('menu-open'));

  // A customer name opens their campaign; anything else searches the cross-sell pairings.
  $('searchForm').addEventListener('submit', event => {
    event.preventDefault();
    const term = $('search').value.trim().toLowerCase();
    if (!term) return;
    const found = live.state?.customers.find(c => c.name.toLowerCase().includes(term));
    if (found) { pick(found.id); location.hash = 'retention'; }
    else if (analytics) { $('ruleSearch').value = term; renderRules(); location.hash = 'rules'; }
    $('search').value = '';
    $('search').blur();
  });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); $('search').focus(); }
  });

  /* ---------- start ---------- */
  try { setTechnical(localStorage.getItem('shopwise-technical') === '1'); } catch (error) { setTechnical(false); }
  applyTemplate();
  route();
  api('/api/analytics').then(data => {
    analytics = data;
    rate = data.inr_per_gbp;
    $('rate').textContent = rate;
    renderOverview();
    renderChurn();
    renderSegments();
    renderRules();
    renderForecast();
    renderWarehouse();
    if (live.state) renderLive();
  }).catch(error => {
    $('loadError').textContent = `Could not load the analysis: ${error.message}`;
    $('loadError').hidden = false;
  });
  refresh();
})();
