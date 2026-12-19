"""FastAPI searchable web UI and JSON API for mandi-price-tracker."""

import csv
import io
import os
from pathlib import Path
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, Response

from .db import MandiStore
from .fetcher import DEFAULT_RESOURCE_ID, fetch_and_store, seed_sample_data

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Mandi Price Tracker</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 960px; margin: 1.5rem auto; padding: 0 1rem; background: #f8fafc; color: #0f172a; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 1rem; margin-bottom: 1rem; }
  .filters { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 0.6rem; }
  input, select, button { padding: 0.5rem; border: 1px solid #cbd5e1; border-radius: 8px; font: inherit; }
  button { background: #15803d; color: #fff; border: 0; font-weight: 600; cursor: pointer; }
  table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
  th, td { padding: 0.5rem 0.4rem; border-bottom: 1px solid #e2e8f0; text-align: left; }
  .banner { padding: 0.6rem 0.9rem; border-radius: 8px; background: #fef3c7; color: #92400e; margin-bottom: 1rem; display: none; }
</style>
</head>
<body>
  <h1>Agmarknet Mandi Price Tracker</h1>
  <div id="banner" class="banner"></div>
  <div class="card">
    <div class="filters">
      <input id="state" list="state-options" placeholder="State (e.g. Karnataka)" />
      <datalist id="state-options"></datalist>
      <input id="district" list="district-options" placeholder="District (e.g. Belagavi)" />
      <datalist id="district-options"></datalist>
      <input id="market" list="market-options" placeholder="Market" />
      <datalist id="market-options"></datalist>
      <input id="commodity" list="commodity-options" placeholder="Commodity (e.g. Onion)" />
      <datalist id="commodity-options"></datalist>
      <button onclick="loadData()">Search</button>
      <button style="background:#0369a1;" onclick="syncNow()">Sync data.gov.in</button>
    </div>
  </div>
  <div class="card">
    <h3 style="margin-top:0;">Price Trend (<span id="trendTitle">Onion</span>, ₹/quintal)</h3>
    <svg id="chart" viewBox="0 0 600 160" style="width:100%; max-height:170px; background:#f8fafc; border-radius:8px;"></svg>
  </div>
  <div class="card">
    <a id="export" href="/api/prices.csv">Download CSV</a>
    <table>
      <thead><tr><th>Date</th><th>State</th><th>District</th><th>Market</th><th>Commodity</th><th>Min</th><th>Modal</th><th>Max</th></tr></thead>
      <tbody id="rows"></tbody>
    </table>
  </div>
  <footer style="font-size:0.8rem; color:#64748b;">
    Source: Ministry of Agriculture &amp; Farmers Welfare / Agmarknet / data.gov.in (GODL-India). Prices in INR per quintal.
  </footer>
<script>
async function loadData() {
  const qs = new URLSearchParams({
    state: document.getElementById("state").value,
    district: document.getElementById("district").value,
    market: document.getElementById("market").value,
    commodity: document.getElementById("commodity").value
  });
  const res = await fetch("/api/prices?" + qs.toString());
  const data = await res.json();
  for (const field of ["state", "district", "market", "commodity"]) {
    const list = document.getElementById(field + "-options");
    const values = data.filters[field + "s"];
    list.replaceChildren(...values.map(value => new Option(value, value)));
  }
  document.getElementById("export").href = "/api/prices.csv?" + qs.toString();
  document.getElementById("rows").innerHTML = data.records.map(r =>
    `<tr><td>${r.arrival_date}</td><td>${r.state}</td><td>${r.district}</td><td>${r.market}</td><td>${r.commodity} (${r.variety})</td><td>₹${r.min_price}</td><td><strong>₹${r.modal_price}</strong></td><td>₹${r.max_price}</td></tr>`
  ).join("") || "<tr><td colspan='8'>No matching records.</td></tr>";

  const comm = document.getElementById("commodity").value.trim() || (data.records[0]?.commodity || "Onion");
  document.getElementById("trendTitle").textContent = comm;
  const trRes = await fetch("/api/trend?commodity=" + encodeURIComponent(comm));
  const tr = await trRes.json();
  drawChart(tr.points);
}
function drawChart(pts) {
  const svg = document.getElementById("chart");
  if (!pts.length) { svg.innerHTML = "<text x='20' y='80' fill='#64748b'>No trend points.</text>"; return; }
  const maxP = Math.max(...pts.map(p => p.modal_price)) || 1;
  const minP = Math.min(...pts.map(p => p.modal_price));
  const span = (maxP - minP) || 1;
  const coords = pts.map((p, i) => {
    const x = 40 + (pts.length === 1 ? 260 : (i / (pts.length - 1)) * 520);
    const y = 130 - ((p.modal_price - minP) / span) * 95;
    return { x, y, label: p.arrival_date + ": ₹" + p.modal_price };
  });
  const poly = coords.map(c => `${c.x},${c.y}`).join(" ");
  const dots = coords.map(c => `<circle cx='${c.x}' cy='${c.y}' r='4' fill='#15803d'><title>${c.label}</title></circle>`).join("");
  svg.innerHTML = `<polyline fill='none' stroke='#15803d' stroke-width='3' points='${poly}' />${dots}`;
}
async function syncNow() {
  const res = await fetch("/api/sync", { method: "POST" });
  const d = await res.json();
  const b = document.getElementById("banner");
  b.style.display = "block";
  b.textContent = d.message;
  loadData();
}
loadData();
</script>
</body>
</html>
"""


def create_app(db_path: Path, sample_path: Path | None = None) -> FastAPI:
    app = FastAPI(title="mandi-price-tracker")
    store = MandiStore(db_path)
    if sample_path and sample_path.is_file() and not store.search_prices(limit=1):
        seed_sample_data(store, sample_path)

    @app.get("/", response_class=HTMLResponse)
    def home():
        return HTML_PAGE

    @app.get("/api/prices")
    def get_prices(
        state: str = Query(""),
        district: str = Query(""),
        market: str = Query(""),
        commodity: str = Query(""),
    ):
        return {
            "records": store.search_prices(state=state, district=district, market=market, commodity=commodity),
            "filters": store.list_filters(),
        }

    @app.get("/api/prices.csv", response_class=Response)
    def export_prices(state: str = "", district: str = "", market: str = "", commodity: str = ""):
        rows = store.search_prices(state=state, district=district, market=market, commodity=commodity)
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=(
            "arrival_date", "state", "district", "market", "commodity", "variety",
            "min_price", "modal_price", "max_price",
        ))
        writer.writeheader()
        writer.writerows(rows)
        return Response(output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="mandi-prices.csv"'})

    @app.get("/api/trend")
    def get_trend(commodity: str = Query(...), market: str = Query("")):
        return {"commodity": commodity, "points": store.get_trend(commodity=commodity, market=market)}

    @app.post("/api/sync")
    def sync_prices(state: str = Query("")):
        return fetch_and_store(
            store=store,
            api_key=os.environ.get("DATA_GOV_API_KEY", ""),
            resource_id=os.environ.get("AGMARKNET_RESOURCE_ID", DEFAULT_RESOURCE_ID),
            state=state,
            ttl_minutes=float(os.environ.get("CACHE_TTL_MINUTES", "60") or 60),
            force=True,
        )

    return app
