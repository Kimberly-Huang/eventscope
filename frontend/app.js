/* EventScope — frontend JavaScript */

/**
 * API base URL — resolved in priority order:
 *  1. window.EVENTSCOPE_API_URL  set by nginx envsubst at deploy time
 *  2. /api                       when served through nginx proxy (any non-localhost origin)
 *  3. http://localhost:8000      direct local dev via `python3 -m http.server 3000`
 */
const API = (() => {
  if (typeof window.EVENTSCOPE_API_URL === 'string' && window.EVENTSCOPE_API_URL) {
    return window.EVENTSCOPE_API_URL.replace(/\/$/, '');
  }
  if (window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1') {
    return '/api';
  }
  // Local dev: python http.server doesn't proxy, so hit FastAPI directly
  return 'http://localhost:8000';
})();

let priceChart = null;
let eventTypeChart = null;

// ── Bootstrap ─────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  await Promise.all([loadDashboard(), loadCompanies(), loadEventTypes()]);
  loadEvents();
  document.getElementById('apply-filters').addEventListener('click', loadEvents);
  document.getElementById('search-btn').addEventListener('click', handleSearch);
  document.getElementById('ticker-input').addEventListener('keydown', e => {
    if (e.key === 'Enter') handleSearch();
  });
  document.getElementById('ticker-select').addEventListener('change', e => {
    if (e.target.value) loadPriceChart(e.target.value);
  });
});

// ── API helpers ────────────────────────────────────────────────────────────
async function api(path) {
  try {
    const r = await fetch(API + path);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  } catch (e) {
    console.error('API error', path, e);
    return null;
  }
}

function fmt(n) {
  if (n == null) return '—';
  return n >= 1_000_000 ? (n / 1_000_000).toFixed(1) + 'M'
    : n >= 1_000 ? (n / 1_000).toFixed(1) + 'K'
    : String(n);
}

// ── Dashboard metrics ──────────────────────────────────────────────────────
async function loadDashboard() {
  const data = await api('/dashboard/');
  if (!data) return;
  const s = data.summary;
  document.getElementById('m-companies').textContent = fmt(s.total_companies);
  document.getElementById('m-filings').textContent = fmt(s.total_filings);
  document.getElementById('m-events').textContent = fmt(s.total_events);
  document.getElementById('m-market').textContent = fmt(s.total_market_rows);

  renderEventTypeChart(data.events_by_type);
}

function renderEventTypeChart(eventsByType) {
  const ctx = document.getElementById('event-type-chart').getContext('2d');
  if (eventTypeChart) eventTypeChart.destroy();

  const sorted = [...eventsByType].sort((a, b) => b.count - a.count).slice(0, 10);

  eventTypeChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: sorted.map(e => e.type.replace(/_/g, ' ')),
      datasets: [{
        label: 'Events',
        data: sorted.map(e => e.count),
        backgroundColor: '#4f8ef799',
        borderColor: '#4f8ef7',
        borderWidth: 1,
        borderRadius: 4,
      }],
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: '#2a2d3a' }, ticks: { color: '#8891aa' } },
        y: { grid: { display: false }, ticks: { color: '#8891aa', font: { size: 11 } } },
      },
    },
  });
}

// ── Companies dropdown ─────────────────────────────────────────────────────
async function loadCompanies() {
  const companies = await api('/companies/');
  if (!companies) return;
  const sel = document.getElementById('ticker-select');
  companies.forEach(c => {
    const opt = document.createElement('option');
    opt.value = c.ticker;
    opt.textContent = `${c.ticker} — ${c.name}`;
    sel.appendChild(opt);
  });
  if (companies.length > 0) {
    sel.value = companies[0].ticker;
    loadPriceChart(companies[0].ticker);
  }
}

// ── Price + events timeline chart ──────────────────────────────────────────
async function loadPriceChart(ticker) {
  document.getElementById('price-chart-title').textContent =
    `${ticker} — Price & Event Timeline`;

  const [marketData, events] = await Promise.all([
    api(`/companies/${ticker}/market`),
    api(`/companies/${ticker}/events`),
  ]);

  if (!marketData || marketData.length === 0) {
    if (priceChart) { priceChart.destroy(); priceChart = null; }
    return;
  }

  const labels = marketData.map(d => d.date);
  const closes = marketData.map(d => d.close);

  // Build a map: date string → {close, eventList}
  // Fuzzy: if event date is a weekend, snap to nearest trading day in ±3 days
  const dateIndex = {};
  labels.forEach((d, i) => { dateIndex[d] = i; });

  const eventsByIdx = {};
  for (const ev of (events || [])) {
    if (!ev.signal_date) continue;
    let idx = dateIndex[ev.signal_date];
    if (idx == null) {
      // Try ±3 days
      for (let delta = 1; delta <= 3; delta++) {
        const d = new Date(ev.signal_date);
        d.setDate(d.getDate() + delta);
        idx = dateIndex[d.toISOString().slice(0, 10)];
        if (idx != null) break;
        d.setDate(d.getDate() - 2 * delta);
        idx = dateIndex[d.toISOString().slice(0, 10)];
        if (idx != null) break;
      }
    }
    if (idx == null) continue;
    if (!eventsByIdx[idx]) eventsByIdx[idx] = [];
    eventsByIdx[idx].push(ev);
  }

  // Scatter data: one point per event cluster
  const eventPoints = closes.map((c, i) => eventsByIdx[i] ? c : null);

  const ctx = document.getElementById('price-chart').getContext('2d');
  if (priceChart) priceChart.destroy();

  // Severity color map for dots
  const sevColor = { critical: '#ef4444', high: '#f59e0b', medium: '#4f8ef7', low: '#22c55e' };

  priceChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: 'Close',
          data: closes,
          borderColor: '#4f8ef7',
          backgroundColor: 'rgba(79,142,247,0.07)',
          borderWidth: 1.5,
          pointRadius: 0,
          fill: true,
          tension: 0.1,
          yAxisID: 'y',
          order: 2,
        },
        {
          label: 'Events',
          data: eventPoints,
          type: 'scatter',
          pointRadius: 7,
          pointHoverRadius: 9,
          pointBackgroundColor: closes.map((_, i) => {
            const evs = eventsByIdx[i];
            if (!evs) return 'transparent';
            // Color by worst severity
            const order = ['critical','high','medium','low'];
            const worst = order.find(s => evs.some(e => e.severity === s)) || 'medium';
            return sevColor[worst];
          }),
          pointBorderColor: '#fff',
          pointBorderWidth: 1.5,
          showLine: false,
          yAxisID: 'y',
          order: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'nearest', intersect: true },
      plugins: {
        legend: {
          labels: { color: '#8891aa', font: { size: 11 }, boxWidth: 12 },
        },
        tooltip: {
          backgroundColor: '#1a1d27',
          borderColor: '#2a2d3a',
          borderWidth: 1,
          titleColor: '#e2e5f0',
          bodyColor: '#8891aa',
          padding: 10,
          callbacks: {
            label(ctx) {
              if (ctx.datasetIndex === 0) {
                return `  $${ctx.parsed.y.toFixed(2)}`;
              }
              // Event dataset — show all events for this date
              const evs = eventsByIdx[ctx.dataIndex] || [];
              return evs.map(e =>
                `  [${e.severity}] ${e.event_type.replace(/_/g,' ')}: ${(e.description||'').slice(0,60)}`
              );
            },
          },
        },
      },
      scales: {
        x: {
          grid: { color: '#2a2d3a' },
          ticks: {
            color: '#8891aa',
            maxTicksLimit: 10,
            font: { size: 10 },
            maxRotation: 0,
          },
        },
        y: {
          grid: { color: '#2a2d3a' },
          ticks: {
            color: '#8891aa',
            font: { size: 10 },
            callback: v => '$' + v.toFixed(0),
          },
        },
      },
    },
  });
}

// ── Event types for filter dropdown ───────────────────────────────────────
async function loadEventTypes() {
  const types = await api('/events/types');
  if (!types) return;
  const sel = document.getElementById('filter-type');
  types.forEach(t => {
    const opt = document.createElement('option');
    opt.value = t;
    opt.textContent = t.replace(/_/g, ' ');
    sel.appendChild(opt);
  });
}

// ── Events table ───────────────────────────────────────────────────────────
async function loadEvents() {
  const type = document.getElementById('filter-type').value;
  const severity = document.getElementById('filter-severity').value;
  const start = document.getElementById('filter-start').value;
  const end = document.getElementById('filter-end').value;

  let qs = '?limit=200';
  if (type) qs += `&event_type=${encodeURIComponent(type)}`;
  if (severity) qs += `&severity=${severity}`;
  if (start) qs += `&start=${start}`;
  if (end) qs += `&end=${end}`;

  const events = await api('/events/' + qs);
  renderEventsTable(events || []);
}

function renderEventsTable(events) {
  const tbody = document.getElementById('events-body');
  if (events.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="no-data">No events found.</td></tr>`;
    return;
  }
  tbody.innerHTML = events.map(ev => `
    <tr>
      <td>${ev.signal_date || '—'}</td>
      <td><span class="ticker-tag">${ev.ticker || '—'}</span></td>
      <td>${(ev.event_type || '').replace(/_/g, ' ')}</td>
      <td><span class="badge badge-${ev.severity || 'medium'}">${ev.severity || '—'}</span></td>
      <td>${ev.description || '—'}</td>
    </tr>
  `).join('');
}

// ── Company search ─────────────────────────────────────────────────────────
async function handleSearch() {
  const raw = document.getElementById('ticker-input').value.trim().toUpperCase();
  if (!raw) return;
  const sel = document.getElementById('ticker-select');
  if ([...sel.options].some(o => o.value === raw)) {
    sel.value = raw;
    loadPriceChart(raw);
  } else {
    // Try to load anyway — may not be in dropdown yet
    loadPriceChart(raw);
  }
}
