/* MediBridge AI Frontend Controller */

const state = {
  currentView: "dashboard",
  hospitals: [],
  inventory: [],
  transfers: [],
  transferStatusFilter: "all",
  forecasts: [],
  selectedForecastId: null,
};

const VIEW_META = {
  dashboard: ["Network Dashboard", "Real-time overview of regional medicine availability and coordination"],
  inventory: ["Medicine Inventory", "Manage stock levels, thresholds, and expiry dates across facilities"],
  search: ["Medicine Search", "Locate available medicine stock across participating hospitals"],
  alerts: ["Shortage Alerts", "Medicines below minimum threshold with nearby donor recommendations"],
  transfers: ["Transfer Requests", "Coordinate and approve inter-hospital medicine transfers"],
  forecast: ["Smart Forecasting", "Transparent rule-based demand projection from historical usage"],
};

// ---- Helpers ----

let adminToken = null;

async function api(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    if (!adminToken) {
      adminToken = window.prompt("Enter the MediBridge admin token:");
    }

    if (!adminToken) {
      throw new Error("Admin token is required to make changes.");
    }

    headers.Authorization = `Bearer ${adminToken}`;
  }

  const res = await fetch(url, {
    ...options,
    headers,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function showToast(msg, type = "success") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `toast ${type}`;
  clearTimeout(el._timer);
  el._timer = setTimeout(() => el.classList.add("hidden"), 3400);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function statusBadge(status) {
  const s = (status || "").toLowerCase();
  if (s === "in stock" || s === "approved" || s === "healthy") return `<span class="badge green">${escapeHtml(status)}</span>`;
  if (s === "low stock" || s === "expiring soon" || s === "pending" || s === "urgent" || s === "moderate")
    return `<span class="badge amber">${escapeHtml(status)}</span>`;
  if (s === "critical" || s === "out of stock" || s === "rejected" || s === "high")
    return `<span class="badge red">${escapeHtml(status)}</span>`;
  return `<span class="badge gray">${escapeHtml(status)}</span>`;
}

// ---- Navigation ----

function switchView(viewName) {
  state.currentView = viewName;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${viewName}`);
  });
  const [title, sub] = VIEW_META[viewName] || ["MediBridge AI", ""];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;
  document.getElementById("sidebar").classList.remove("open");

  if (viewName === "dashboard") loadDashboard();
  if (viewName === "inventory") loadInventory();
  if (viewName === "search") runSearch(document.getElementById("global-med-search").value);
  if (viewName === "alerts") loadAlerts();
  if (viewName === "transfers") loadTransfers();
  if (viewName === "forecast") loadForecasts();
}

// ---- Initial Load & Hospitals ----

async function loadHospitals() {
  const data = await api("/api/hospitals");
  state.hospitals = data.hospitals;

  const invFilter = document.getElementById("inv-hospital-filter");
  const medHosp = document.getElementById("med-hospital");
  const trFrom = document.getElementById("tr-from");
  const trTo = document.getElementById("tr-to");

  invFilter.innerHTML = `<option value="">All Hospitals</option>` +
    state.hospitals.map((h) => `<option value="${h.id}">${escapeHtml(h.name)}</option>`).join("");

  const hospOpts = state.hospitals
    .map((h) => `<option value="${h.id}">${escapeHtml(h.name)} (${escapeHtml(h.city)})</option>`)
    .join("");
  medHosp.innerHTML = hospOpts;
  trFrom.innerHTML = hospOpts;
  trTo.innerHTML = hospOpts;
  if (state.hospitals.length > 1) trTo.selectedIndex = 1;
}

// ---- Dashboard ----

async function loadDashboard() {
  try {
    const data = await api("/api/dashboard");
    const k = data.kpis;
    document.getElementById("kpi-total-medicines").textContent = k.total_medicines;
    document.getElementById("kpi-total-rows").textContent = `${k.total_inventory_rows} stock records across network`;
    document.getElementById("kpi-hospitals").textContent = k.connected_hospitals;
    document.getElementById("kpi-low-stock").textContent = k.low_stock_medicines;
    document.getElementById("kpi-pending").textContent = k.pending_requests;

    document.getElementById("nav-alert-badge").textContent = k.low_stock_medicines;
    document.getElementById("nav-transfer-badge").textContent = k.pending_requests;

    renderHospitalChart(data.hospital_summary);
    renderDashboardAlerts(data.top_alerts);
    renderDashboardTransfers(data.recent_transfers);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderHospitalChart(summary) {
  const container = document.getElementById("dashboard-chart");
  if (!summary.length) {
    container.innerHTML = `<p class="muted">No hospital inventory data available.</p>`;
    return;
  }

  const width = 520;
  const height = 220;
  const pad = { top: 20, right: 20, bottom: 52, left: 36 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const maxVal = Math.max(1, ...summary.map((s) => s.healthy + s.low));
  const groupW = plotW / summary.length;
  const barW = Math.min(28, groupW * 0.28);

  let bars = "";
  summary.forEach((s, i) => {
    const cx = pad.left + i * groupW + groupW / 2;
    const hHealthy = (s.healthy / maxVal) * plotH;
    const hLow = (s.low / maxVal) * plotH;
    const yHealthy = pad.top + plotH - hHealthy;
    const yLow = pad.top + plotH - hLow;
    const shortName = s.hospital_name.split(" ").slice(0, 2).join(" ");

    bars += `
      <rect x="${cx - barW - 3}" y="${yHealthy}" width="${barW}" height="${hHealthy}" rx="4" fill="#0f9d58" />
      <text x="${cx - barW / 2 - 3}" y="${yHealthy - 5}" text-anchor="middle" font-size="11" fill="#0f172a" font-weight="600">${s.healthy}</text>
      <rect x="${cx + 3}" y="${yLow}" width="${barW}" height="${hLow}" rx="4" fill="#dc2626" />
      <text x="${cx + barW / 2 + 3}" y="${yLow - 5}" text-anchor="middle" font-size="11" fill="#0f172a" font-weight="600">${s.low}</text>
      <text x="${cx}" y="${height - 20}" text-anchor="middle" font-size="11" fill="#475569">${escapeHtml(shortName)}</text>
    `;
  });

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" width="100%" height="220" role="img" aria-label="Hospital stock health bar chart">
      <line x1="${pad.left}" y1="${pad.top + plotH}" x2="${width - pad.right}" y2="${pad.top + plotH}" stroke="#cbd5e1" />
      ${bars}
    </svg>
  `;
}

function renderDashboardAlerts(alerts) {
  const el = document.getElementById("dashboard-alerts-list");
  if (!alerts.length) {
    el.innerHTML = `<p class="muted">All medicines are currently above minimum thresholds.</p>`;
    return;
  }
  el.innerHTML = alerts
    .map(
      (a) => `
    <div class="alert-row">
      <div>
        <strong>${escapeHtml(a.medicine_name)}</strong>
        <div class="muted">${escapeHtml(a.hospital_name)} · ${a.quantity} / ${a.min_threshold} ${escapeHtml(a.unit)}</div>
      </div>
      <div style="display:flex;align-items:center;gap:8px;">
        ${statusBadge(a.stock_status)}
        <button class="btn btn-sm btn-outline" onclick="openTransferModal('${escapeHtml(a.medicine_name)}', '', '${a.hospital_id}')">Request</button>
      </div>
    </div>`
    )
    .join("");
}

function renderDashboardTransfers(transfers) {
  const tbody = document.getElementById("dashboard-transfers-body");
  if (!transfers.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted">No transfer requests yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = transfers
    .map(
      (t) => `
    <tr>
      <td><strong>${escapeHtml(t.medicine_name)}</strong></td>
      <td>${escapeHtml(t.from_hospital_name)}</td>
      <td>${escapeHtml(t.to_hospital_name)}</td>
      <td>${t.quantity}</td>
      <td>${statusBadge(t.urgency)}</td>
      <td>${statusBadge(t.status)}</td>
    </tr>`
    )
    .join("");
}

// ---- Inventory ----

async function loadInventory() {
  const q = document.getElementById("inv-search").value.trim();
  const hosp = document.getElementById("inv-hospital-filter").value;
  const status = document.getElementById("inv-status-filter").value;

  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (hosp) params.set("hospital_id", hosp);
  if (status && status !== "all") params.set("status", status);

  try {
    const data = await api(`/api/inventory?${params.toString()}`);
    state.inventory = data.inventory;
    renderInventoryTable(data.inventory);
    refreshMedicineSuggestions(data.inventory);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function refreshMedicineSuggestions(items) {
  const unique = [...new Set(items.map((i) => i.medicine_name))];
  document.getElementById("medicine-suggestions").innerHTML = unique
    .map((m) => `<option value="${escapeHtml(m)}">`)
    .join("");
}

function renderInventoryTable(items) {
  const tbody = document.getElementById("inventory-body");
  if (!items.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted">No matching medicines found.</td></tr>`;
    return;
  }
  tbody.innerHTML = items
    .map(
      (it) => `
    <tr>
      <td>
        <strong>${escapeHtml(it.medicine_name)}</strong>
        <div class="muted">${escapeHtml(it.category)} · ${escapeHtml(it.unit)}</div>
      </td>
      <td>${escapeHtml(it.hospital_name)}</td>
      <td>
        <div class="qty-control">
          <button class="qty-btn" title="Decrease by 10" onclick="adjustStock(${it.id}, -10)">-</button>
          <strong>${it.quantity}</strong>
          <button class="qty-btn" title="Increase by 10" onclick="adjustStock(${it.id}, 10)">+</button>
        </div>
      </td>
      <td>${it.min_threshold}</td>
      <td>${escapeHtml(it.expiry_date)}</td>
      <td>${statusBadge(it.stock_status)}</td>
      <td>
        <div style="display:flex;gap:6px;">
          <button class="btn btn-sm btn-outline" onclick="openEditMedicine(${it.id})">Edit</button>
          <button class="btn btn-sm btn-danger" onclick="deleteMedicine(${it.id}, '${escapeHtml(it.medicine_name)}')">Delete</button>
        </div>
      </td>
    </tr>`
    )
    .join("");
}

async function adjustStock(id, delta) {
  try {
    await api(`/api/inventory/${id}/stock`, {
      method: "PATCH",
      body: JSON.stringify({ delta }),
    });
    showToast(`Stock updated (${delta > 0 ? "+" : ""}${delta}).`);
    await Promise.all([loadInventory(), loadDashboard()]);
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function deleteMedicine(id, name) {
  if (!confirm(`Remove ${name} from this hospital's inventory?`)) return;
  try {
    await api(`/api/inventory/${id}`, { method: "DELETE" });
    showToast("Medicine removed.");
    await Promise.all([loadInventory(), loadDashboard()]);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openAddMedicine() {
  document.getElementById("modal-med-title").textContent = "Add Medicine";
  document.getElementById("med-id").value = "";
  document.getElementById("medicine-form").reset();
  document.getElementById("med-hospital").disabled = false;
  document.getElementById("med-form-error").classList.add("hidden");
  document.getElementById("modal-medicine").classList.remove("hidden");
}

function openEditMedicine(id) {
  const item = state.inventory.find((i) => i.id === id);
  if (!item) return;
  document.getElementById("modal-med-title").textContent = "Edit Medicine";
  document.getElementById("med-id").value = item.id;
  document.getElementById("med-name").value = item.medicine_name;
  document.getElementById("med-hospital").value = item.hospital_id;
  document.getElementById("med-hospital").disabled = true;
  document.getElementById("med-category").value = item.category;
  document.getElementById("med-unit").value = item.unit;
  document.getElementById("med-qty").value = item.quantity;
  document.getElementById("med-threshold").value = item.min_threshold;
  document.getElementById("med-expiry").value = item.expiry_date;
  document.getElementById("med-form-error").classList.add("hidden");
  document.getElementById("modal-medicine").classList.remove("hidden");
}

async function submitMedicineForm(e) {
  e.preventDefault();
  const errBox = document.getElementById("med-form-error");
  errBox.classList.add("hidden");

  const id = document.getElementById("med-id").value;
  const payload = {
    medicine_name: document.getElementById("med-name").value.trim(),
    hospital_id: Number(document.getElementById("med-hospital").value),
    category: document.getElementById("med-category").value.trim(),
    unit: document.getElementById("med-unit").value.trim(),
    quantity: Number(document.getElementById("med-qty").value),
    min_threshold: Number(document.getElementById("med-threshold").value),
    expiry_date: document.getElementById("med-expiry").value,
  };

  try {
    if (id) {
      await api(`/api/inventory/${id}`, { method: "PUT", body: JSON.stringify(payload) });
      showToast("Medicine updated successfully.");
    } else {
      await api("/api/inventory", { method: "POST", body: JSON.stringify(payload) });
      showToast("Medicine added to inventory.");
    }
    document.getElementById("modal-medicine").classList.add("hidden");
    await Promise.all([loadInventory(), loadDashboard()]);
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  }
}

// ---- Medicine Search ----

async function runSearch(queryText = "") {
  const q = queryText.trim();
  document.getElementById("global-med-search").value = q;
  try {
    const data = await api(`/api/search?q=${encodeURIComponent(q)}`);
    const container = document.getElementById("search-results-container");
    if (!data.results.length) {
      container.innerHTML = `<div class="card"><p class="muted">No hospitals currently list "${escapeHtml(q)}".</p></div>`;
      return;
    }
    container.innerHTML = data.results
      .map(
        (r) => `
      <div class="result-card">
        <div style="display:flex;justify-content:space-between;align-items:start;gap:8px;">
          <div>
            <strong>${escapeHtml(r.medicine_name)}</strong>
            <div class="muted">${escapeHtml(r.category)}</div>
          </div>
          ${statusBadge(r.stock_status)}
        </div>
        <div>
          <div style="font-weight:600;">${escapeHtml(r.hospital_name)}</div>
          <div class="muted">${escapeHtml(r.hospital_city)} · ${r.distance_km} km away · ${escapeHtml(r.contact_phone)}</div>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <span>Available: <strong>${r.quantity} ${escapeHtml(r.unit)}</strong></span>
          <span class="muted">Surplus: ${r.surplus}</span>
        </div>
        <button class="btn btn-sm ${r.quantity > 0 ? "btn-primary" : "btn-outline"}" ${r.quantity <= 0 ? "disabled" : ""}
          onclick="openTransferModal('${escapeHtml(r.medicine_name)}', '${r.hospital_id}', '')">
          Request Transfer from Here
        </button>
      </div>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---- Shortage Alerts ----

async function loadAlerts() {
  try {
    const data = await api("/api/alerts");
    const el = document.getElementById("alerts-list");
    if (!data.alerts.length) {
      el.innerHTML = `<p class="muted">No active shortage or expiry alerts.</p>`;
      return;
    }

    el.innerHTML = data.alerts
      .map((a) => {
        const pct = Math.min(100, Math.round((a.quantity / Math.max(1, a.min_threshold)) * 100));
        const fillColor = pct <= 40 ? "#dc2626" : "#d97706";
        const donorHtml = a.suggested_donors.length
          ? a.suggested_donors
              .slice(0, 2)
              .map(
                (d) => `
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px;">
              <span><strong>${escapeHtml(d.hospital_name)}</strong> (${d.distance_km} km) · ${d.available_surplus} surplus</span>
              <button class="btn btn-sm btn-success" onclick="openTransferModal('${escapeHtml(a.medicine_name)}', '${d.hospital_id}', '${a.hospital_id}', ${Math.min(d.available_surplus, Math.max(10, a.deficit))})">
                Request
              </button>
            </div>`
              )
              .join("")
          : `<div class="muted">No nearby hospital currently has surplus stock.</div>`;

        return `
        <div class="alert-card">
          <div style="display:flex;justify-content:space-between;align-items:start;">
            <div>
              <strong>${escapeHtml(a.medicine_name)}</strong>
              <div class="muted">${escapeHtml(a.hospital_name)}</div>
            </div>
            ${statusBadge(a.stock_status)}
          </div>
          <div>
            <div style="display:flex;justify-content:space-between;font-size:0.84rem;margin-bottom:4px;">
              <span>Current: <strong>${a.quantity}</strong> ${escapeHtml(a.unit)}</span>
              <span>Min: ${a.min_threshold}</span>
            </div>
            <div class="progress-track"><div class="progress-fill" style="width:${pct}%;background:${fillColor};"></div></div>
          </div>
          <div class="donor-box">
            <strong>Suggested Nearby Donors:</strong>
            ${donorHtml}
          </div>
        </div>`;
      })
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---- Transfers ----

async function loadTransfers() {
  try {
    const data = await api("/api/transfers");
    state.transfers = data.transfers;
    renderTransfers();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderTransfers() {
  const tbody = document.getElementById("transfers-body");
  const filtered =
    state.transferStatusFilter === "all"
      ? state.transfers
      : state.transfers.filter((t) => t.status === state.transferStatusFilter);

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="muted">No transfer requests in this category.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map(
      (t) => `
    <tr>
      <td>#${t.id}</td>
      <td><strong>${escapeHtml(t.medicine_name)}</strong></td>
      <td>${escapeHtml(t.from_hospital_name)}</td>
      <td>${escapeHtml(t.to_hospital_name)}</td>
      <td><strong>${t.quantity}</strong></td>
      <td>${statusBadge(t.urgency)}</td>
      <td>${statusBadge(t.status)}</td>
      <td class="muted">${escapeHtml(t.notes || "—")}</td>
      <td>
        ${
          t.status === "pending"
            ? `<div style="display:flex;gap:6px;">
                 <button class="btn btn-sm btn-success" onclick="resolveTransfer(${t.id}, 'approved')">Approve</button>
                 <button class="btn btn-sm btn-danger" onclick="resolveTransfer(${t.id}, 'rejected')">Reject</button>
               </div>`
            : `<span class="muted">Resolved ${escapeHtml(t.resolved_at || "")}</span>`
        }
      </td>
    </tr>`
    )
    .join("");
}

async function resolveTransfer(id, status) {
  try {
    await api(`/api/transfers/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    showToast(`Transfer #${id} ${status}. Inventory updated.`);
    await Promise.all([loadTransfers(), loadDashboard()]);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openTransferModal(medicine = "", fromId = "", toId = "", qty = 25) {
  document.getElementById("tr-form-error").classList.add("hidden");
  document.getElementById("tr-medicine").value = medicine;
  if (fromId) document.getElementById("tr-from").value = String(fromId);
  if (toId) document.getElementById("tr-to").value = String(toId);
  document.getElementById("tr-qty").value = qty;
  document.getElementById("tr-notes").value = "";
  document.getElementById("modal-transfer").classList.remove("hidden");
}

async function submitTransferForm(e) {
  e.preventDefault();
  const errBox = document.getElementById("tr-form-error");
  errBox.classList.add("hidden");

  const payload = {
    medicine_name: document.getElementById("tr-medicine").value.trim(),
    from_hospital_id: Number(document.getElementById("tr-from").value),
    to_hospital_id: Number(document.getElementById("tr-to").value),
    quantity: Number(document.getElementById("tr-qty").value),
    urgency: document.getElementById("tr-urgency").value,
    notes: document.getElementById("tr-notes").value.trim(),
  };

  try {
    await api("/api/transfers", { method: "POST", body: JSON.stringify(payload) });
    document.getElementById("modal-transfer").classList.add("hidden");
    showToast("Transfer request submitted.");
    await Promise.all([loadTransfers(), loadDashboard()]);
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  }
}

// ---- Smart Forecasting ----

async function loadForecasts() {
  try {
    const data = await api("/api/forecast");
    state.forecasts = data.forecasts;

    const select = document.getElementById("forecast-select");
    select.innerHTML = state.forecasts
      .map(
        (f) =>
          `<option value="${f.inventory_id}">${escapeHtml(f.medicine_name)} — ${escapeHtml(f.hospital_name)} (${f.days_until_stockout}d left)</option>`
      )
      .join("");

    if (!state.selectedForecastId && state.forecasts.length) {
      state.selectedForecastId = state.forecasts[0].inventory_id;
    }
    if (state.selectedForecastId) {
      select.value = String(state.selectedForecastId);
    }

    renderSelectedForecast();
    renderForecastTable();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderSelectedForecast() {
  const id = Number(document.getElementById("forecast-select").value);
  state.selectedForecastId = id;
  const f = state.forecasts.find((x) => x.inventory_id === id);
  if (!f) return;

  document.getElementById("forecast-metrics").innerHTML = `
    <div class="metric-box"><div class="label">Current Stock</div><div class="val">${f.current_quantity} ${escapeHtml(f.unit)}</div></div>
    <div class="metric-box"><div class="label">Projected Daily Use</div><div class="val">${f.projected_daily_rate} / day</div></div>
    <div class="metric-box"><div class="label">Days Until Stockout</div><div class="val">${f.days_until_stockout} days</div></div>
    <div class="metric-box"><div class="label">7-Day / 14-Day Need</div><div class="val">${f.forecast_7d_units} / ${f.forecast_14d_units}</div></div>
  `;

  document.getElementById("forecast-explanation").innerHTML = `
    <strong>Method:</strong> ${escapeHtml(f.method)}<br/>
    ${escapeHtml(f.explanation)}
  `;

  renderForecastChart(f);
}

function renderForecastChart(f) {
  const container = document.getElementById("forecast-chart");
  const series = f.daily_series || [];
  if (!series.length) {
    container.innerHTML = `<p class="muted" style="padding:24px 0;">No 14-day daily usage logs recorded for this item yet. Log today's consumption on the left to start building a trend chart.</p>`;
    return;
  }

  const width = 560;
  const height = 260;
  const pad = { top: 24, right: 20, bottom: 38, left: 42 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const maxVal = Math.max(f.projected_daily_rate, ...series.map((s) => s.units_used), 5) * 1.15;
  const stepX = series.length > 1 ? plotW / (series.length - 1) : plotW;

  const points = series.map((s, idx) => {
    const x = pad.left + idx * stepX;
    const y = pad.top + plotH - (s.units_used / maxVal) * plotH;
    return { x, y, ...s };
  });

  const polylinePts = points.map((p) => `${p.x},${p.y}`).join(" ");
  const areaPts = `${pad.left},${pad.top + plotH} ${polylinePts} ${points[points.length - 1].x},${pad.top + plotH}`;
  const projY = pad.top + plotH - (f.projected_daily_rate / maxVal) * plotH;

  const dots = points
    .map(
      (p) =>
        `<circle cx="${p.x}" cy="${p.y}" r="4" fill="#0f62fe" /><title>${p.date}: ${p.units_used} ${escapeHtml(f.unit)}</title>`
    )
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" width="100%" height="260" role="img" aria-label="14-day consumption forecast chart">
      <line x1="${pad.left}" y1="${pad.top + plotH}" x2="${width - pad.right}" y2="${pad.top + plotH}" stroke="#cbd5e1" />
      <line x1="${pad.left}" y1="${pad.top}" x2="${pad.left}" y2="${pad.top + plotH}" stroke="#cbd5e1" />
      <polygon points="${areaPts}" fill="rgba(15, 98, 254, 0.12)" />
      <polyline points="${polylinePts}" fill="none" stroke="#0f62fe" stroke-width="2.5" />
      <line x1="${pad.left}" y1="${projY}" x2="${width - pad.right}" y2="${projY}" stroke="#0f9d58" stroke-width="2" stroke-dasharray="6 4" />
      <text x="${width - pad.right}" y="${projY - 6}" text-anchor="end" font-size="11" fill="#0b7a43" font-weight="700">Projected: ${f.projected_daily_rate}/day</text>
      ${dots}
      <text x="${pad.left}" y="${height - 10}" font-size="11" fill="#64748b">${escapeHtml(series[0].date)}</text>
      <text x="${width - pad.right}" y="${height - 10}" text-anchor="end" font-size="11" fill="#64748b">${escapeHtml(series[series.length - 1].date)}</text>
    </svg>
  `;
}

function renderForecastTable() {
  const tbody = document.getElementById("forecast-table-body");
  tbody.innerHTML = state.forecasts
    .map(
      (f) => `
    <tr>
      <td><strong>${escapeHtml(f.medicine_name)}</strong></td>
      <td>${escapeHtml(f.hospital_name)}</td>
      <td>${f.current_quantity} ${escapeHtml(f.unit)}</td>
      <td>${f.projected_daily_rate} / day</td>
      <td>${f.forecast_7d_units} ${escapeHtml(f.unit)}</td>
      <td><strong>${f.days_until_stockout} days</strong></td>
      <td>${statusBadge(f.risk_level)}</td>
      <td>${f.recommended_reorder_qty > 0 ? `+${f.recommended_reorder_qty} ${escapeHtml(f.unit)}` : "Sufficient"}</td>
    </tr>`
    )
    .join("");
}

async function submitLogUsage(e) {
  e.preventDefault();
  const invId = Number(document.getElementById("forecast-select").value);
  const units = Number(document.getElementById("log-units").value);
  try {
    await api("/api/forecast/log", {
      method: "POST",
      body: JSON.stringify({ inventory_id: invId, units_used: units }),
    });
    document.getElementById("log-units").value = "";
    showToast(`Logged ${units} units used. Forecast recalculated.`);
    await Promise.all([loadForecasts(), loadDashboard()]);
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---- Event Listeners & Boot ----

function bindEvents() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.goto));
  });

  document.getElementById("menu-toggle").addEventListener("click", () => {
    document.getElementById("sidebar").classList.toggle("open");
  });

  document.getElementById("btn-quick-search").addEventListener("click", () => switchView("search"));
  document.getElementById("btn-quick-transfer").addEventListener("click", () => openTransferModal());
  document.getElementById("btn-new-transfer").addEventListener("click", () => openTransferModal());
  document.getElementById("btn-add-medicine").addEventListener("click", openAddMedicine);

  document.getElementById("inv-search").addEventListener("input", loadInventory);
  document.getElementById("inv-hospital-filter").addEventListener("change", loadInventory);
  document.getElementById("inv-status-filter").addEventListener("change", loadInventory);

  document.getElementById("btn-run-search").addEventListener("click", () => {
    runSearch(document.getElementById("global-med-search").value);
  });
  document.getElementById("global-med-search").addEventListener("keydown", (e) => {
    if (e.key === "Enter") runSearch(e.target.value);
  });
  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => runSearch(chip.dataset.q));
  });

  document.querySelectorAll("#transfer-tabs .pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll("#transfer-tabs .pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.transferStatusFilter = pill.dataset.status;
      renderTransfers();
    });
  });

  document.getElementById("forecast-select").addEventListener("change", renderSelectedForecast);
  document.getElementById("log-usage-form").addEventListener("submit", submitLogUsage);
  document.getElementById("medicine-form").addEventListener("submit", submitMedicineForm);
  document.getElementById("transfer-form").addEventListener("submit", submitTransferForm);

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById(btn.dataset.closeModal).classList.add("hidden");
    });
  });
}

(async function init() {
  bindEvents();
  await loadHospitals();
  await loadDashboard();
})();
