const moneyFmt = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 2,
});

const numberFmt = new Intl.NumberFormat("en-US");

function fmtMoney(value) {
  return moneyFmt.format(Number(value || 0));
}

function fmtPct(value) {
  return `${(Number(value || 0) * 100).toFixed(2)}%`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

function notify(message, type = "info") {
  const stack = document.getElementById("toast-stack");
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  stack.appendChild(toast);

  setTimeout(() => {
    toast.remove();
  }, 3800);
}

function setText(id, text) {
  const node = document.getElementById(id);
  if (!node) {
    return;
  }
  node.textContent = text;
}

function renderBars(targetId, data, bankroll) {
  const container = document.getElementById(targetId);
  container.innerHTML = "";

  const entries = Object.entries(data || {});
  if (!entries.length) {
    container.innerHTML = '<div class="bar-row"><div class="bar-meta"><span>None</span><span>$0.00</span></div><div class="bar-track"><div class="bar-fill" style="width:0%"></div></div></div>';
    return;
  }

  const max = Math.max(...entries.map(([, value]) => Number(value)), 1);

  for (const [key, rawValue] of entries) {
    const value = Number(rawValue);
    const pct = bankroll > 0 ? value / bankroll : 0;
    const width = (value / max) * 100;

    const row = document.createElement("div");
    row.className = "bar-row";
    row.innerHTML = `
      <div class="bar-meta">
        <span>${key}</span>
        <span>${fmtMoney(value)} (${fmtPct(pct)})</span>
      </div>
      <div class="bar-track">
        <div class="bar-fill" style="width:${width}%"></div>
      </div>
    `;
    container.appendChild(row);
  }
}

function renderLimits(limits) {
  const grid = document.getElementById("limits-grid");
  grid.innerHTML = "";

  const items = [
    {
      title: "Per Bet",
      used: null,
      limit: limits.max_bet_amount,
      util: null,
    },
    {
      title: "Total Open",
      used: limits.open_exposure,
      limit: limits.max_total_open_amount,
      util: limits.open_exposure_utilization,
    },
    {
      title: "Per Category",
      used: null,
      limit: limits.max_category_amount,
      util: null,
    },
  ];

  for (const item of items) {
    const card = document.createElement("div");
    card.className = "limit-chip";
    card.innerHTML = `
      <p>${item.title}</p>
      <h4>Limit ${fmtMoney(item.limit)}</h4>
      <p class="sub">${item.used === null ? "Usage shown below" : `Current ${fmtMoney(item.used)}`}</p>
      <p class="sub">${item.util === null ? "" : `Utilization ${fmtPct(item.util)}`}</p>
    `;
    grid.appendChild(card);
  }

  const tbody = document.getElementById("category-utilization");
  tbody.innerHTML = "";

  const rows = Object.entries(limits.category_utilization || {});
  if (!rows.length) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>-</td><td>${fmtMoney(0)}</td><td>${fmtMoney(limits.max_category_amount)}</td><td>0.00%</td>`;
    tbody.appendChild(tr);
    return;
  }

  for (const [category, row] of rows) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${category}</td>
      <td>${fmtMoney(row.used)}</td>
      <td>${fmtMoney(row.limit)}</td>
      <td>${fmtPct(row.pct_used)}</td>
    `;
    tbody.appendChild(tr);
  }
}

function fillConfigForm(cfg) {
  document.getElementById("cfg-bankroll").value = cfg.bankroll ?? "";
  document.getElementById("cfg-max-bet").value = cfg.risk_limits?.max_bet_pct ?? "";
  document.getElementById("cfg-max-category").value = cfg.risk_limits?.max_category_pct ?? "";
  document.getElementById("cfg-max-open").value = cfg.risk_limits?.max_total_open_pct ?? "";
  document.getElementById("cfg-max-dd").value = cfg.drawdown?.max_drawdown_pct ?? "";
  document.getElementById("cfg-dd-reduce").value = cfg.drawdown?.drawdown_reduction_pct ?? "";
  document.getElementById("cfg-daily-loss").value = cfg.drawdown?.daily_loss_limit_pct ?? "";
  document.getElementById("cfg-cooldown-hours").value = cfg.drawdown?.cooldown_hours ?? "";
  document.getElementById("cfg-loss-step").value = cfg.kelly?.losing_streak_step ?? "";
  document.getElementById("cfg-win-step").value = cfg.kelly?.winning_streak_step ?? "";
}

function renderCheckResult(result) {
  const panel = document.getElementById("check-result");
  panel.classList.remove("empty", "ok", "bad");
  panel.classList.add(result.approved ? "ok" : "bad");

  const violations = (result.violations || []).map((item) => `<li>${item}</li>`).join("");
  const warnings = (result.warnings || []).map((item) => `<li>${item}</li>`).join("");

  panel.innerHTML = `
    <strong>${result.approved ? "Approved" : "Rejected"}</strong>
    <p>Proposed ${fmtMoney(result.proposed_size)} | Recommended ${fmtMoney(result.recommended_size)} | Hard Cap ${fmtMoney(result.hard_cap)}</p>
    ${violations ? `<p><strong>Violations:</strong></p><ul>${violations}</ul>` : ""}
    ${warnings ? `<p><strong>Warnings:</strong></p><ul>${warnings}</ul>` : ""}
  `;

  const kelly = result.kelly;
  const stats = document.getElementById("check-kelly");
  stats.innerHTML = "";

  const cells = [
    ["Full Kelly", `${(kelly.full_fraction * 100).toFixed(2)}% / ${fmtMoney(kelly.full_size)}`],
    ["Half Kelly", `${(kelly.half_fraction * 100).toFixed(2)}% / ${fmtMoney(kelly.half_size)}`],
    ["Quarter Kelly", `${(kelly.quarter_fraction * 100).toFixed(2)}% / ${fmtMoney(kelly.quarter_size)}`],
    ["Simultaneous", `${(kelly.simultaneous_fraction * 100).toFixed(2)}% / ${fmtMoney(kelly.simultaneous_size)}`],
    ["Dynamic Multiplier", `x${kelly.dynamic_multiplier.toFixed(3)} / ${fmtMoney(kelly.dynamic_size)}`],
  ];

  for (const [label, value] of cells) {
    const cell = document.createElement("article");
    cell.className = "stat";
    cell.innerHTML = `<p>${label}</p><h4>${value}</h4>`;
    stats.appendChild(cell);
  }
}

function renderSimulation(sim) {
  const stats = document.getElementById("simulate-stats");
  stats.innerHTML = "";

  const cells = [
    ["Samples", numberFmt.format(sim.samples)],
    ["Expected P&L", fmtMoney(sim.expected_pnl)],
    ["Probability of Ruin", fmtPct(sim.probability_of_ruin)],
    ["5th Percentile", fmtMoney(sim.percentile_5)],
    ["Median", fmtMoney(sim.percentile_50)],
    ["95th Percentile", fmtMoney(sim.percentile_95)],
  ];

  for (const [label, value] of cells) {
    const cell = document.createElement("article");
    cell.className = "stat";
    cell.innerHTML = `<p>${label}</p><h4>${value}</h4>`;
    stats.appendChild(cell);
  }

  const image = document.getElementById("simulate-histogram");
  image.src = `${sim.histogram_url}?t=${Date.now()}`;
  image.hidden = false;
}

async function refreshDashboard() {
  const dashboard = await api("/api/dashboard");
  const portfolio = dashboard.portfolio;
  const limits = dashboard.limits;

  setText("metric-bankroll", fmtMoney(portfolio.bankroll));
  setText("metric-open-exposure", fmtMoney(portfolio.open_exposure));
  setText("metric-realized", fmtMoney(portfolio.realized_pnl));
  setText("metric-max-dd", fmtPct(portfolio.drawdown.max_drawdown_pct));
  setText("metric-position-count", numberFmt.format(dashboard.position_count || 0));
  setText("metric-cooldown", portfolio.drawdown.cooldown_active ? "Yes" : "No");

  renderBars("bars-category", portfolio.exposure_by_category, portfolio.bankroll);
  renderBars("bars-horizon", portfolio.exposure_by_horizon, portfolio.bankroll);
  renderBars("bars-cluster", portfolio.exposure_by_cluster, portfolio.bankroll);

  renderLimits(limits);
  fillConfigForm(dashboard.config);
}

function wireForms() {
  const refreshButton = document.getElementById("refresh-button");
  refreshButton.addEventListener("click", async () => {
    try {
      await refreshDashboard();
      notify("Dashboard refreshed");
    } catch (error) {
      notify(error.message, "error");
    }
  });

  const checkForm = document.getElementById("check-form");
  checkForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const payload = {
      new_bet: Number(document.getElementById("check-new-bet").value),
      edge: document.getElementById("check-edge").value,
      odds: document.getElementById("check-odds").value,
      size: Number(document.getElementById("check-size").value),
      category: document.getElementById("check-category").value,
      time_horizon: document.getElementById("check-horizon").value,
      cluster: document.getElementById("check-cluster").value,
    };

    try {
      const result = await api("/api/check", { method: "POST", body: JSON.stringify(payload) });
      renderCheckResult(result);
      notify(result.approved ? "Bet approved by hard limits" : "Bet blocked by risk controls", result.approved ? "info" : "error");
      await refreshDashboard();
    } catch (error) {
      notify(error.message, "error");
    }
  });

  const simulateForm = document.getElementById("simulate-form");
  simulateForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const payload = {
      sims: Number(document.getElementById("simulate-sims").value || 10000),
    };

    try {
      const result = await api("/api/simulate", { method: "POST", body: JSON.stringify(payload) });
      renderSimulation(result);
      notify("Simulation complete");
    } catch (error) {
      notify(error.message, "error");
    }
  });

  const importForm = document.getElementById("import-form");
  importForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const payload = {
      source: document.getElementById("import-source").value,
      replace: document.getElementById("import-replace").checked,
      payload: document.getElementById("import-payload").value,
    };

    try {
      const result = await api("/api/import", { method: "POST", body: JSON.stringify(payload) });
      notify(`Imported ${result.imported} positions`);
      await refreshDashboard();
    } catch (error) {
      notify(error.message, "error");
    }
  });

  const configForm = document.getElementById("config-form");
  configForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const payload = {
      bankroll: document.getElementById("cfg-bankroll").value,
      max_bet_pct: document.getElementById("cfg-max-bet").value,
      max_category_pct: document.getElementById("cfg-max-category").value,
      max_total_open_pct: document.getElementById("cfg-max-open").value,
      max_drawdown_pct: document.getElementById("cfg-max-dd").value,
      drawdown_reduction_pct: document.getElementById("cfg-dd-reduce").value,
      daily_loss_limit_pct: document.getElementById("cfg-daily-loss").value,
      cooldown_hours: document.getElementById("cfg-cooldown-hours").value,
      losing_streak_step: document.getElementById("cfg-loss-step").value,
      winning_streak_step: document.getElementById("cfg-win-step").value,
    };

    try {
      await api("/api/config", { method: "POST", body: JSON.stringify(payload) });
      notify("Configuration saved");
      await refreshDashboard();
    } catch (error) {
      notify(error.message, "error");
    }
  });
}

async function bootstrap() {
  wireForms();
  try {
    await refreshDashboard();
    notify("Risk engine dashboard ready");
  } catch (error) {
    notify(error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", bootstrap);
