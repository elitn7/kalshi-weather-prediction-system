"""
Flask dashboard — reads from SQLite, auto-refreshes via JS fetch.
Run separately: python dashboard.py
Port: 5051
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
import os
from flask import Flask, jsonify, render_template_string

import config
import database as db

app = Flask(__name__)
db.init_db()


# ---------------------------------------------------------------------------
# HTML template
# ---------------------------------------------------------------------------

_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Weather Trading Bot</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
  :root {
    --bg:      #0d0d10;
    --card:    #111116;
    --border:  #1c1c24;
    --text:    #e8e8f0;
    --muted:   #44445a;
    --muted2:  #888899;
    --green:   #00e878;
    --red:     #ff2244;
    --purple:  #aa44ff;
    --yellow:  #ffcc00;
    --blue:    #4488ff;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--text); font-family: 'Inter', 'Segoe UI', system-ui, sans-serif; font-size: 13px; }

  /* ── Header ── */
  header {
    background: var(--card);
    border-bottom: 1px solid var(--border);
    padding: 11px 24px;
    display: flex; align-items: center; justify-content: space-between;
  }
  header h1 { font-size: 12px; font-weight: 700; letter-spacing: 1.5px; text-transform: uppercase; color: var(--muted2); }
  header h1 span { color: var(--purple); }
  .badge { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 3px; font-size: 10px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; }
  .badge-live { background: #001a0a; color: var(--green);  border: 1px solid #004422; }
  .badge-dry  { background: #1a1200; color: var(--yellow); border: 1px solid #443300; }
  .dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; animation: blink 2s infinite; }
  @keyframes blink { 0%,100%{opacity:1} 50%{opacity:.25} }

  /* ── Stats grids ── */
  .stats-grid { display: grid; grid-template-columns: repeat(4, 1fr); border-bottom: 1px solid var(--border); }
  .stat-card { padding: 22px 26px; border-right: 1px solid var(--border); }
  .stat-card:last-child { border-right: none; }
  .stat-label {
    font-size: 10px; font-weight: 700; letter-spacing: 1.2px;
    text-transform: uppercase; color: var(--purple);
    margin-bottom: 10px; display: flex; align-items: center; gap: 5px;
  }
  .stat-label.plain { color: var(--muted2); }
  .stat-value { font-size: 30px; font-weight: 700; line-height: 1; letter-spacing: -0.5px; }
  .stat-sub { color: var(--muted2); font-size: 11px; margin-top: 7px; }

  /* ── Section ── */
  .section { border-bottom: 1px solid var(--border); }
  .section-header {
    padding: 12px 24px;
    font-size: 10px; font-weight: 700; letter-spacing: 1.5px; text-transform: uppercase;
    color: var(--muted); border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
  }

  /* ── Equity chart ── */
  #equity-wrap { padding: 20px 24px; height: 230px; }

  /* ── Calendar ── */
  .cal-header {
    padding: 14px 24px; display: flex; align-items: center; justify-content: space-between;
    border-bottom: 1px solid var(--border);
  }
  .cal-month-title { font-size: 15px; font-weight: 600; }
  .cal-nav { display: flex; gap: 6px; }
  .cal-nav-btn {
    background: transparent; border: 1px solid var(--border);
    color: var(--muted2); width: 28px; height: 28px; border-radius: 4px;
    cursor: pointer; font-size: 16px; display: flex; align-items: center; justify-content: center;
    transition: border-color .15s, color .15s;
  }
  .cal-nav-btn:hover { border-color: var(--purple); color: var(--text); }
  .cal-weekdays { display: grid; grid-template-columns: repeat(7, 1fr); border-bottom: 1px solid var(--border); }
  .cal-wday {
    padding: 9px 14px;
    font-size: 10px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; color: var(--muted);
    border-right: 1px solid var(--border);
  }
  .cal-wday:last-child { border-right: none; }
  .cal-grid { display: grid; grid-template-columns: repeat(7, 1fr); }
  .cal-cell {
    min-height: 110px; border-right: 1px solid var(--border);
    border-bottom: 1px solid var(--border); padding: 10px 14px;
  }
  .cal-cell:nth-child(7n) { border-right: none; }
  .cal-cell.other-month  { opacity: 0.15; pointer-events: none; }
  .cal-cell.has-trades   { cursor: pointer; }
  .cal-cell.has-trades:hover { background: #ffffff03; }
  .cal-cell.selected     { background: #18143a !important; }
  .cal-cell.day-pos      { background: #001408; }
  .cal-cell.day-neg      { background: #1a0008; }
  .cal-cell.today .cal-day-num { color: var(--purple); font-weight: 700; }
  .cal-day-num { font-size: 12px; color: var(--muted2); margin-bottom: 8px; }
  .cal-pnl {
    font-size: 16px; font-weight: 700; line-height: 1; margin-bottom: 5px;
    display: flex; align-items: center; gap: 5px;
  }
  .cal-dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; flex-shrink: 0; }
  .cal-meta { font-size: 10px; color: var(--muted2); line-height: 1.7; }
  .cal-detail {
    display: none; padding: 18px 24px;
    border-top: 1px solid var(--border); background: #0f0f14;
  }
  .cal-detail-title {
    font-size: 11px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase;
    color: var(--muted2); margin-bottom: 12px;
    display: flex; align-items: center; justify-content: space-between;
  }

  /* ── Tables ── */
  .tbl-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; }
  th {
    padding: 9px 16px; text-align: left;
    font-size: 10px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase;
    color: var(--muted); border-bottom: 1px solid var(--border);
    background: var(--card); white-space: nowrap;
  }
  td { padding: 10px 16px; border-bottom: 1px solid #13131a; font-size: 12px; white-space: nowrap; }
  tr:last-child td { border-bottom: none; }
  tr:hover td { background: #ffffff03; }

  .pill { display: inline-block; padding: 2px 7px; border-radius: 3px; font-size: 10px; font-weight: 700; letter-spacing: .5px; text-transform: uppercase; }
  .pill-yes    { background: #001e10; color: var(--green); }
  .pill-no     { background: #1a0010; color: var(--red); }
  .pill-skip   { background: #16161e; color: var(--muted2); }
  .pill-dry    { background: #1a1200; color: var(--yellow); }
  .pill-live   { background: #110820; color: var(--purple); }
  .pill-killed { background: #1a0800; color: #ff8800; }

  .pos   { color: var(--green); }
  .neg   { color: var(--red); }
  .muted { color: var(--muted2); }
  .ticker { font-family: 'Consolas', monospace; font-size: 11px; color: var(--muted2); }
  .empty  { padding: 40px; text-align: center; color: var(--muted); font-size: 10px; letter-spacing: 1px; text-transform: uppercase; }

  @media(max-width:900px) {
    .stats-grid { grid-template-columns: repeat(2, 1fr); }
    .cal-cell   { min-height: 70px; }
  }
</style>
</head>
<body>

<!-- ── Header ── -->
<header>
  <h1>WEATHER <span>TRADING BOT</span></h1>
  <div style="display:flex;align-items:center;gap:16px">
    <span id="mode-badge" class="badge badge-dry"><span class="dot"></span>LOADING</span>
    <span id="refresh-info" style="color:var(--muted);font-size:11px">—</span>
  </div>
</header>

<!-- ── Stats row 1 ── -->
<div class="stats-grid">
  <div class="stat-card">
    <div class="stat-label">● TOTAL PNL</div>
    <div class="stat-value" id="s-pnl">—</div>
    <div class="stat-sub" id="s-pnl-sub">settled trades</div>
  </div>
  <div class="stat-card">
    <div class="stat-label plain">BANKROLL</div>
    <div class="stat-value" id="s-bankroll">—</div>
    <div class="stat-sub">available balance</div>
  </div>
  <div class="stat-card">
    <div class="stat-label plain">WIN RATE</div>
    <div class="stat-value" id="s-winrate">—</div>
    <div class="stat-sub" id="s-wl">— W / — L</div>
  </div>
  <div class="stat-card">
    <div class="stat-label plain">AVG RETURN</div>
    <div class="stat-value" id="s-avg-return">—</div>
    <div class="stat-sub" id="s-avg-sub">avg across settled trades</div>
  </div>
</div>

<!-- ── Stats row 2 ── -->
<div class="stats-grid">
  <div class="stat-card">
    <div class="stat-label plain">OPEN TRADES</div>
    <div class="stat-value" id="s-open">—</div>
    <div class="stat-sub">awaiting settlement</div>
  </div>
  <div class="stat-card">
    <div class="stat-label plain">TOTAL ORDERS</div>
    <div class="stat-value" id="s-orders">—</div>
    <div class="stat-sub" id="s-orders-sub">— placed last cycle</div>
  </div>
  <div class="stat-card">
    <div class="stat-label">● TOTAL DEPLOYED</div>
    <div class="stat-value" id="s-deployed">—</div>
    <div class="stat-sub">across open positions</div>
  </div>
  <div class="stat-card">
    <div class="stat-label plain">SCAN CYCLE</div>
    <div class="stat-value" id="s-cycle">—</div>
    <div class="stat-sub" id="s-cycle-sub">—</div>
  </div>
</div>

<!-- ── Equity curve ── -->
<div class="section">
  <div class="section-header">
    EQUITY CURVE — CUMULATIVE PNL (USD)
    <span id="eq-subtitle" style="color:var(--muted2);font-weight:400;letter-spacing:0">—</span>
  </div>
  <div id="equity-wrap"><canvas id="chart-equity"></canvas></div>
</div>

<!-- ── Calendar ── -->
<div class="section" id="cal-section">
  <div class="cal-header">
    <span class="cal-month-title" id="cal-month-label">—</span>
    <div style="display:flex;align-items:center;gap:16px">
      <span id="cal-month-pnl" style="font-size:12px"></span>
      <div class="cal-nav">
        <button class="cal-nav-btn" id="cal-prev">&#8249;</button>
        <button class="cal-nav-btn" id="cal-next">&#8250;</button>
      </div>
    </div>
  </div>
  <div class="cal-weekdays">
    <div class="cal-wday">SUN</div><div class="cal-wday">MON</div>
    <div class="cal-wday">TUE</div><div class="cal-wday">WED</div>
    <div class="cal-wday">THU</div><div class="cal-wday">FRI</div>
    <div class="cal-wday">SAT</div>
  </div>
  <div id="cal-grid" class="cal-grid"></div>
  <div id="cal-day-detail" class="cal-detail"></div>
</div>

<!-- ── Open Positions ── -->
<div class="section">
  <div class="section-header">
    OPEN POSITIONS
    <span id="pos-count" style="color:var(--muted2);font-weight:400;letter-spacing:0">—</span>
  </div>
  <div class="tbl-wrap">
    <table>
      <thead><tr>
        <th>Opened</th><th>Ticker</th><th>City</th><th>Variable</th>
        <th>Side</th><th>Contracts</th><th>Entry</th><th>Cost</th>
        <th>Model</th><th>Edge</th><th>Target Date</th>
      </tr></thead>
      <tbody id="pos-body">
        <tr><td colspan="11" class="empty">No open positions</td></tr>
      </tbody>
    </table>
  </div>
</div>

<!-- ── Trade Results ── -->
<div class="section">
  <div class="section-header">
    WEATHER TRADE RESULTS
    <span id="trade-count" style="color:var(--muted2);font-weight:400;letter-spacing:0">—</span>
  </div>
  <div class="tbl-wrap">
    <table>
      <thead><tr>
        <th>Time</th><th>Ticker</th><th>City</th><th>Variable</th>
        <th>Side</th><th>Contracts</th><th>Price</th>
        <th>Model</th><th>Mid</th><th>Edge</th><th>Composite</th>
        <th>Result</th><th>P&amp;L</th>
      </tr></thead>
      <tbody id="trade-body">
        <tr><td colspan="13" class="empty">No trades yet</td></tr>
      </tbody>
    </table>
  </div>
</div>

<!-- ── Recent Decisions ── -->
<div class="section">
  <div class="section-header">
    RECENT DECISIONS
    <span id="decision-count" style="color:var(--muted2);font-weight:400;letter-spacing:0">—</span>
  </div>
  <div class="tbl-wrap">
    <table>
      <thead><tr>
        <th>Time</th><th>Ticker</th><th>City</th><th>Action</th>
        <th>Skip Reason</th><th>Edge</th><th>Composite</th>
        <th>Model</th><th>Mid</th><th>Vol</th><th>Members</th><th>Agree</th>
      </tr></thead>
      <tbody id="decision-body">
        <tr><td colspan="12" class="empty">No decisions yet</td></tr>
      </tbody>
    </table>
  </div>
</div>

<!-- ── Scan Cycle Log ── -->
<div class="section">
  <div class="section-header">
    SCAN CYCLE LOG
    <span id="cycle-count" style="color:var(--muted2);font-weight:400;letter-spacing:0">—</span>
  </div>
  <div class="tbl-wrap">
    <table>
      <thead><tr>
        <th>Time</th><th>Markets</th><th>Candidates</th><th>Placed</th>
        <th>Bankroll</th><th>Daily P&amp;L</th><th>Kill Switch</th><th>Notes</th>
      </tr></thead>
      <tbody id="cycle-body">
        <tr><td colspan="8" class="empty">No scan cycles yet</td></tr>
      </tbody>
    </table>
  </div>
</div>

<script>
let chartEquity    = null;
let calCurrentDate = new Date();
let calSelectedDay = null;
let _lastState     = null;

// ── Formatters ────────────────────────────────────────────────────────────────

function fmt_pnl_cents(cents) {
  if (cents === null || cents === undefined)
    return '<span class="muted" style="font-size:10px">OPEN</span>';
  const d = cents / 100;
  const s = (d >= 0 ? '+$' : '-$') + Math.abs(d).toFixed(2);
  return `<span class="${d >= 0 ? 'pos' : 'neg'}">${s}</span>`;
}
function fmt_pct(v) {
  if (v === null || v === undefined) return '—';
  return (v * 100).toFixed(1) + '%';
}
function fmt_edge(v) {
  if (v === null || v === undefined) return '—';
  const s = (v >= 0 ? '+' : '') + (v * 100).toFixed(1) + '¢';
  return `<span class="${v >= 0 ? 'pos' : 'neg'}">${s}</span>`;
}
function fmt_time(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
}
function fmt_dt(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleDateString([], {month:'short', day:'numeric'}) + ' ' +
         d.toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
}
function pill_side(side) {
  const c = side === 'yes' ? 'pill-yes' : side === 'no' ? 'pill-no' : 'pill-skip';
  return `<span class="pill ${c}">${(side||'—').toUpperCase()}</span>`;
}
function pill_result(r) {
  if (!r) return '<span class="muted" style="font-size:10px">OPEN</span>';
  return `<span class="pill ${r === 'yes' ? 'pill-yes' : 'pill-no'}">${r.toUpperCase()}</span>`;
}
function _date_key(isoTs) {
  const d = new Date(isoTs);
  return d.getFullYear() + '-' +
    String(d.getMonth()+1).padStart(2,'0') + '-' +
    String(d.getDate()).padStart(2,'0');
}

// ── Equity chart init ─────────────────────────────────────────────────────────

function init_equity() {
  const ctx  = document.getElementById('chart-equity').getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 200);
  grad.addColorStop(0, '#ff224430');
  grad.addColorStop(1, '#ff224400');
  return new Chart(ctx, {
    type: 'line',
    data: { labels: [], datasets: [{
      label: 'PNL USD', data: [],
      borderColor: '#ff2244', backgroundColor: grad,
      borderWidth: 1.5, pointRadius: 0, tension: 0.2, fill: true
    }]},
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: ctx => ' $' + ctx.parsed.y.toFixed(2) } }
      },
      scales: {
        x: { grid: { color: '#1a1a24' }, ticks: { color: '#44445a', maxTicksLimit: 10, font: { size: 10 } } },
        y: { grid: { color: '#1a1a24' }, ticks: { color: '#44445a', font: { size: 10 }, callback: v => '$' + v.toFixed(2) } }
      }
    }
  });
}

// ── Main refresh ──────────────────────────────────────────────────────────────

async function refresh() {
  let state;
  try {
    const r = await fetch('/api/state');
    state = await r.json();
  } catch(e) {
    document.getElementById('refresh-info').textContent = 'Connection error';
    return;
  }
  _lastState = state;

  // Mode badge
  const mb = document.getElementById('mode-badge');
  if (state.dry_run) {
    mb.className = 'badge badge-dry';
    mb.innerHTML = '<span class="dot"></span>DRY RUN';
  } else {
    mb.className = 'badge badge-live';
    mb.innerHTML = '<span class="dot"></span>LIVE';
  }

  const settlements = state.settlements || [];
  const decisions   = state.decisions   || [];
  const cycles      = state.cycles      || [];

  // ── Compute stats ──
  const settled  = settlements.filter(s => s.pnl_cents !== null && s.pnl_cents !== undefined);
  const pnlTotal = settled.reduce((sum, s) => sum + (s.pnl_cents || 0), 0);
  const wins     = settled.filter(s => (s.pnl_cents || 0) > 0).length;
  const losses   = settled.filter(s => (s.pnl_cents || 0) <= 0).length;
  const winRate  = settled.length > 0 ? wins / settled.length : null;

  let retSum = 0, retCount = 0;
  for (const s of settled) {
    const cost = (s.contracts || 1) * (s.entry_price || 0);
    if (cost > 0) { retSum += (s.pnl_cents || 0) / cost; retCount++; }
  }
  const avgRet = retCount > 0 ? retSum / retCount : null;

  // Row 1
  const pnlDollars = pnlTotal / 100;
  const pnlEl = document.getElementById('s-pnl');
  pnlEl.textContent = (pnlDollars >= 0 ? '+$' : '-$') + Math.abs(pnlDollars).toFixed(2);
  pnlEl.className   = 'stat-value ' + (pnlDollars >= 0 ? 'pos' : 'neg');
  document.getElementById('s-pnl-sub').textContent =
    settled.length + ' settled trade' + (settled.length !== 1 ? 's' : '');

  document.getElementById('s-bankroll').textContent = '$' + ((state.bankroll_cents || 0) / 100).toFixed(2);

  const wrEl = document.getElementById('s-winrate');
  if (winRate !== null) {
    wrEl.textContent = (winRate * 100).toFixed(1) + '%';
    wrEl.className   = 'stat-value ' + (winRate >= 0.5 ? 'pos' : 'neg');
  } else { wrEl.textContent = '—'; wrEl.className = 'stat-value muted'; }
  document.getElementById('s-wl').textContent = wins + 'W / ' + losses + 'L';

  const arEl = document.getElementById('s-avg-return');
  if (avgRet !== null) {
    arEl.textContent = (avgRet >= 0 ? '+' : '') + (avgRet * 100).toFixed(2) + '%';
    arEl.className   = 'stat-value ' + (avgRet >= 0 ? 'pos' : 'neg');
  } else { arEl.textContent = '—'; arEl.className = 'stat-value muted'; }
  document.getElementById('s-avg-sub').textContent = 'avg across ' + settled.length + ' settled';

  // Row 2
  document.getElementById('s-open').textContent = state.open_count ?? 0;
  document.getElementById('s-orders').textContent = state.total_orders ?? 0;
  document.getElementById('s-orders-sub').textContent =
    ((state.last_cycle && state.last_cycle.orders_placed != null) ? state.last_cycle.orders_placed : '—') +
    ' placed last cycle';
  document.getElementById('s-deployed').textContent = '$' + ((state.deployed_cents || 0) / 100).toFixed(2);
  if (state.cycle) {
    document.getElementById('s-cycle').textContent    = '#' + state.cycle;
    document.getElementById('s-cycle-sub').textContent = 'last scan ' + fmt_time(state.last_scan);
  }

  // ── Equity curve ──
  const sorted = [...settled].sort((a, b) => new Date(a.ts) - new Date(b.ts));
  let cum = 0;
  const eq_labels = ['0'];
  const eq_data   = [0];
  for (let i = 0; i < sorted.length; i++) {
    cum += (sorted[i].pnl_cents || 0) / 100;
    eq_labels.push(String(i + 1));
    eq_data.push(parseFloat(cum.toFixed(4)));
  }
  const lineColor = cum >= 0 ? '#00e878' : '#ff2244';
  const ctx2  = document.getElementById('chart-equity').getContext('2d');
  const grad2 = ctx2.createLinearGradient(0, 0, 0, 200);
  grad2.addColorStop(0, lineColor + '35');
  grad2.addColorStop(1, lineColor + '00');
  chartEquity.data.labels                          = eq_labels;
  chartEquity.data.datasets[0].data               = eq_data;
  chartEquity.data.datasets[0].borderColor        = lineColor;
  chartEquity.data.datasets[0].backgroundColor    = grad2;
  chartEquity.update();
  document.getElementById('eq-subtitle').textContent =
    sorted.length + ' settled trade' + (sorted.length !== 1 ? 's' : '');

  // ── Open positions ──
  const positions = state.open_positions || [];
  document.getElementById('pos-count').textContent =
    positions.length + ' position' + (positions.length !== 1 ? 's' : '');
  const posBody = document.getElementById('pos-body');
  if (positions.length === 0) {
    posBody.innerHTML = '<tr><td colspan="11" class="empty">No open positions</td></tr>';
  } else {
    posBody.innerHTML = positions.map(p => {
      const cost = ((p.contracts || 0) * (p.price_cents || 0) / 100).toFixed(2);
      return `<tr>
        <td class="muted">${fmt_dt(p.ts)}</td>
        <td><span class="ticker">${p.ticker}</span></td>
        <td>${p.city || '—'}</td>
        <td class="muted">${p.variable || '—'}</td>
        <td>${pill_side(p.side)}</td>
        <td>${p.contracts ?? '—'}</td>
        <td>${p.price_cents != null ? p.price_cents + '¢' : '—'}</td>
        <td>$${cost}</td>
        <td class="muted">${fmt_pct(p.model_prob)}</td>
        <td>${fmt_edge(p.side === 'no' ? -p.model_edge : p.model_edge)}</td>
        <td class="muted">${p.target_date || '—'}</td>
      </tr>`;
    }).join('');
  }

  // ── Trade results ──
  const tradedDecisions = decisions.filter(d => d.action && d.action !== 'skip');
  const settlementMap = {};
  for (const s of settlements) settlementMap[s.ticker] = s;

  document.getElementById('trade-count').textContent =
    tradedDecisions.length + ' trade' + (tradedDecisions.length !== 1 ? 's' : '');
  const tradeBody = document.getElementById('trade-body');
  if (tradedDecisions.length === 0) {
    tradeBody.innerHTML = '<tr><td colspan="13" class="empty">No trades yet</td></tr>';
  } else {
    tradeBody.innerHTML = tradedDecisions.slice(0, 200).map(d => {
      const s   = settlementMap[d.ticker];
      const pnl = s ? s.pnl_cents : null;
      return `<tr>
        <td class="muted">${fmt_dt(d.ts)}</td>
        <td><span class="ticker">${d.ticker}</span></td>
        <td>${d.city || '—'}</td>
        <td class="muted">${d.variable || '—'}</td>
        <td>${pill_side(d.side)}</td>
        <td>${d.contracts ?? '—'}</td>
        <td>${d.price_cents != null ? d.price_cents + '¢' : '—'}</td>
        <td class="muted">${fmt_pct(d.model_prob)}</td>
        <td class="muted">${d.market_mid != null ? (d.market_mid * 100).toFixed(0) + '¢' : '—'}</td>
        <td>${fmt_edge(d.side === 'no' ? -d.model_edge : d.model_edge)}</td>
        <td class="muted">${d.composite_score != null ? d.composite_score.toFixed(3) : '—'}</td>
        <td>${pill_result(s ? s.result : null)}</td>
        <td>${fmt_pnl_cents(pnl)}</td>
      </tr>`;
    }).join('');
  }

  // ── Recent decisions ──
  document.getElementById('decision-count').textContent =
    decisions.length + ' decision' + (decisions.length !== 1 ? 's' : '');
  const decisionBody = document.getElementById('decision-body');
  if (decisions.length === 0) {
    decisionBody.innerHTML = '<tr><td colspan="12" class="empty">No decisions yet</td></tr>';
  } else {
    decisionBody.innerHTML = decisions.slice(0, 100).map(d => {
      const isSkip = !d.action || d.action === 'skip';
      const actionHtml = isSkip
        ? `<span class="pill pill-skip">SKIP</span>`
        : `<span class="pill ${d.side === 'yes' ? 'pill-yes' : 'pill-no'}">${d.action.replace('_',' ')}</span>`;
      return `<tr>
        <td class="muted">${fmt_dt(d.ts)}</td>
        <td><span class="ticker">${d.ticker}</span></td>
        <td>${d.city || '—'}</td>
        <td>${actionHtml}</td>
        <td class="muted" style="font-size:11px">${isSkip ? (d.skip_reason || '—') : '—'}</td>
        <td>${fmt_edge(isSkip ? d.model_edge : (d.side === 'no' ? -d.model_edge : d.model_edge))}</td>
        <td class="muted">${d.composite_score != null ? d.composite_score.toFixed(3) : '—'}</td>
        <td class="muted">${fmt_pct(d.model_prob)}</td>
        <td class="muted">${d.market_mid != null ? (d.market_mid * 100).toFixed(0) + '¢' : '—'}</td>
        <td class="muted">${d.volume ?? '—'}</td>
        <td class="muted">${d.ensemble_members ?? '—'}</td>
        <td class="muted">${d.ensemble_agree != null ? (d.ensemble_agree * 100).toFixed(0) + '%' : '—'}</td>
      </tr>`;
    }).join('');
  }

  // ── Scan cycles ──
  document.getElementById('cycle-count').textContent =
    cycles.length + ' cycle' + (cycles.length !== 1 ? 's' : '');
  const cycleBody = document.getElementById('cycle-body');
  if (cycles.length === 0) {
    cycleBody.innerHTML = '<tr><td colspan="8" class="empty">No scan cycles yet</td></tr>';
  } else {
    cycleBody.innerHTML = cycles.slice(0, 50).map(c => {
      const bd = (c.bankroll_cents || 0) / 100;
      const pd = (c.daily_pnl_cents || 0) / 100;
      return `<tr>
        <td class="muted">${fmt_dt(c.ts)}</td>
        <td>${c.markets_seen ?? '—'}</td>
        <td>${c.candidates ?? '—'}</td>
        <td>${c.orders_placed ?? '—'}</td>
        <td>$${bd.toFixed(2)}</td>
        <td class="${pd >= 0 ? 'pos' : 'neg'}">${pd >= 0 ? '+$' : '-$'}${Math.abs(pd).toFixed(2)}</td>
        <td>${c.killed ? '<span class="pill pill-killed">ACTIVE</span>' : '<span class="muted">off</span>'}</td>
        <td class="muted" style="font-size:11px">${c.notes || ''}</td>
      </tr>`;
    }).join('');
  }

  // ── Calendar ──
  build_calendar(settlements);

  document.getElementById('refresh-info').textContent =
    'Updated ' + new Date().toLocaleTimeString();
}

// ── Calendar ──────────────────────────────────────────────────────────────────

function build_calendar(settlements) {
  const byDay = {};
  for (const s of settlements) {
    if (!s.ts) continue;
    const key = _date_key(s.ts);
    if (!byDay[key]) byDay[key] = { pnl: 0, count: 0 };
    byDay[key].pnl   += (s.pnl_cents || 0) / 100;
    byDay[key].count += 1;
  }

  const y = calCurrentDate.getFullYear();
  const m = calCurrentDate.getMonth();
  document.getElementById('cal-month-label').textContent =
    new Date(y, m, 1).toLocaleDateString([], {month:'long', year:'numeric'});

  // Monthly summary
  let mPnl = 0, mCount = 0;
  for (const [key, v] of Object.entries(byDay)) {
    const d = new Date(key + 'T12:00:00');
    if (d.getFullYear() === y && d.getMonth() === m) { mPnl += v.pnl; mCount += v.count; }
  }
  const mpEl = document.getElementById('cal-month-pnl');
  if (mCount > 0) {
    const cls = mPnl >= 0 ? 'pos' : 'neg';
    mpEl.innerHTML = `<span class="${cls}" style="font-weight:600">${mPnl >= 0 ? '+$' : '-$'}${Math.abs(mPnl).toFixed(2)}</span> &middot; ${mCount} trade${mCount !== 1 ? 's' : ''}`;
  } else {
    mpEl.innerHTML = '';
  }

  const firstWD   = new Date(y, m, 1).getDay();
  const daysInMon = new Date(y, m + 1, 0).getDate();
  const todayKey  = _date_key(new Date().toISOString());

  let html = '';
  for (let i = 0; i < firstWD; i++)
    html += '<div class="cal-cell other-month"></div>';

  for (let day = 1; day <= daysInMon; day++) {
    const key  = y + '-' + String(m+1).padStart(2,'0') + '-' + String(day).padStart(2,'0');
    const data = byDay[key];
    let cls = 'cal-cell';
    if (key === todayKey)    cls += ' today';
    if (key === calSelectedDay) cls += ' selected';
    if (data) {
      cls += ' has-trades';
      cls += data.pnl >= 0 ? ' day-pos' : ' day-neg';
    }
    let inner = `<div class="cal-day-num">${day}</div>`;
    if (data) {
      const sign = data.pnl >= 0 ? '+$' : '-$';
      inner += `<div class="cal-pnl ${data.pnl >= 0 ? 'pos' : 'neg'}">
        <span class="cal-dot"></span>${sign}${Math.abs(data.pnl).toFixed(4)}
      </div>
      <div class="cal-meta">${data.count} trade${data.count !== 1 ? 's' : ''}</div>`;
    }
    html += `<div class="${cls}" onclick="cal_click('${key}')">${inner}</div>`;
  }
  document.getElementById('cal-grid').innerHTML = html;
}

function cal_click(key) {
  if (!_lastState) return;
  const settlements = (_lastState.settlements || []).filter(s => _date_key(s.ts) === key);
  if (settlements.length === 0) return;

  const detail = document.getElementById('cal-day-detail');
  if (calSelectedDay === key) {
    calSelectedDay = null;
    detail.style.display = 'none';
    document.querySelectorAll('.cal-cell.selected').forEach(c => c.classList.remove('selected'));
    build_calendar(_lastState.settlements || []);
    return;
  }
  calSelectedDay = key;
  document.querySelectorAll('.cal-cell.selected').forEach(c => c.classList.remove('selected'));
  build_calendar(_lastState.settlements || []);

  const dayPnl = settlements.reduce((s, x) => s + (x.pnl_cents || 0), 0);
  detail.style.display = 'block';
  detail.innerHTML = `
    <div class="cal-detail-title">
      <span>${key} &mdash; ${settlements.length} settlement${settlements.length !== 1 ? 's' : ''}</span>
      <span class="${dayPnl >= 0 ? 'pos' : 'neg'}" style="font-size:14px;font-weight:700">
        ${dayPnl >= 0 ? '+$' : '-$'}${Math.abs(dayPnl/100).toFixed(2)}
      </span>
    </div>
    <div class="tbl-wrap"><table>
      <thead><tr>
        <th>Time</th><th>Ticker</th><th>Side</th>
        <th>Contracts</th><th>Entry</th><th>Result</th><th>P&amp;L</th>
      </tr></thead>
      <tbody>${settlements.map(s => `<tr>
        <td class="muted">${fmt_dt(s.ts)}</td>
        <td><span class="ticker">${s.ticker}</span></td>
        <td>${pill_side(s.side)}</td>
        <td>${s.contracts}</td>
        <td>${s.entry_price}¢</td>
        <td>${pill_result(s.result)}</td>
        <td>${fmt_pnl_cents(s.pnl_cents)}</td>
      </tr>`).join('')}</tbody>
    </table></div>`;
}

document.getElementById('cal-prev').addEventListener('click', () => {
  calCurrentDate = new Date(calCurrentDate.getFullYear(), calCurrentDate.getMonth() - 1, 1);
  if (_lastState) build_calendar(_lastState.settlements || []);
});
document.getElementById('cal-next').addEventListener('click', () => {
  calCurrentDate = new Date(calCurrentDate.getFullYear(), calCurrentDate.getMonth() + 1, 1);
  if (_lastState) build_calendar(_lastState.settlements || []);
});

// ── Boot ──────────────────────────────────────────────────────────────────────
chartEquity = init_equity();
refresh();
setInterval(refresh, 30000);
</script>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template_string(_HTML)


@app.route("/api/state")
def api_state():
    decisions   = db.get_recent_decisions(200)
    settlements = db.get_recent_settlements(500)
    cycles      = db.get_recent_cycles(50)
    bankroll_h  = db.get_bankroll_history(1)

    bankroll_cents = bankroll_h[0]["cents"] if bankroll_h else 0
    last_cycle     = cycles[0] if cycles else None

    # Fetch open positions with full detail
    conn = db._conn()
    open_pos_rows = conn.execute(
        """SELECT td.ticker, td.city, td.side, td.contracts, td.price_cents,
                  td.ts, td.variable, td.target_date, td.model_prob, td.model_edge,
                  td.composite_score, td.ensemble_members, td.ensemble_agree
           FROM trade_decisions td
           WHERE td.action != 'skip'
             AND td.order_id != ''
             AND td.ticker NOT IN (SELECT ticker FROM settlements)
           ORDER BY td.ts DESC"""
    ).fetchall()
    open_positions = [dict(r) for r in open_pos_rows]
    deployed_cents = sum(
        (p.get("contracts") or 0) * (p.get("price_cents") or 0)
        for p in open_positions
    )

    # Total non-skip orders ever placed (approximate via recent 5000 decisions)
    all_decisions  = db.get_recent_decisions(5000)
    total_orders   = sum(
        1 for d in all_decisions
        if d.get("action") and d.get("action") != "skip" and d.get("order_id")
    )

    return jsonify({
        "dry_run":       config.DRY_RUN,
        "bankroll_cents": bankroll_cents,
        "cycle":         last_cycle["id"] if last_cycle else None,
        "last_scan":     last_cycle["ts"] if last_cycle else None,
        "last_cycle":    last_cycle,
        "open_positions": open_positions,
        "open_count":    len(open_positions),
        "total_orders":  total_orders,
        "deployed_cents": deployed_cents,
        "decisions":     decisions,
        "settlements":   settlements,
        "cycles":        cycles,
    })


if __name__ == "__main__":
    port = int(os.environ.get("DASHBOARD_PORT", "5051"))
    app.run(host="0.0.0.0", port=port, debug=False)
