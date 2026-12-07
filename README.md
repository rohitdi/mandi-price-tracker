# mandi-price-tracker

Fetch daily Agmarknet crop prices from India's official `data.gov.in` API, store historical prices in SQLite, and search by state, district, market, and commodity with trend charts.

## Features

- Fetches official Agmarknet daily prices (`api.data.gov.in`) with configurable TTL caching.
- Graceful error banners (`missing_key`, `api_down`, `http_error`) while falling back to cached/sample SQLite history.
- Searchable FastAPI web dashboard with inline SVG price trend chart.
- Auto-seeds `examples/sample_mandi_prices.json` so it runs out of the box without an API key.

## API Terms & License

- **Official Endpoint:** `https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070` (*Current Daily Price of Various Commodities from Various Markets / Mandis*).
- **Terms:** Requires a free `data.gov.in` API key (`DATA_GOV_API_KEY` in `.env`).
- **Dataset License:** Government Open Data License - India ([GODL](https://data.gov.in/sites/default/files/Gazette_Notification_OGDL.pdf)) — free for commercial and non-commercial use with attribution (*Ministry of Agriculture and Farmers Welfare / Agmarknet / data.gov.in*).

![mandi-price-tracker demo](docs/demo.svg)

## Install

```bash
cd projects/mandi-price-tracker
python -m venv .venv
# On Windows: .venv\Scripts\activate
# On macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Usage

Seed sample history and launch the web dashboard:

```bash
mandi-price-tracker seed
mandi-price-tracker serve --port 8002
```

Fetch live records (after adding `DATA_GOV_API_KEY` to `.env`):

```bash
mandi-price-tracker fetch --state Karnataka
```

Sample output:

```text
Seeded 8 sample mandi price record(s).
[missing_key] DATA_GOV_API_KEY is not configured. Showing locally cached/sample data.
```

Check the latest cached modal price for each matching market and variety against a threshold:

```bash
mandi-price-tracker alert --commodity Onion --above 2500
```

This reports prices strictly above the threshold in INR per quintal, using the existing case-insensitive commodity search. Older prices for the same market/variety are ignored. It reads local history only: run `fetch` first to refresh it. An empty cache or no matching prices prints a no-alert message. Successful checks exit 0; invalid arguments exit 2. This does not schedule checks or send notifications.

## Running tests

```bash
pytest -q
```

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and commit guidelines.

### Good first issues

1. Add dropdown autocomplete `<datalist>` suggestions populated from `/api/prices` filter options in the web UI.
2. Add CSV export (`/api/prices.csv`) for filtered market results.
3. Add price alert thresholds via CLI (`mandi-price-tracker alert --commodity Onion --above 2500`).

## Roadmap

- [ ] Multi-commodity comparison overlay on trend chart
- [ ] Pagination for large `data.gov.in` sync offsets (`offset` loop)
- [ ] Optional scheduled daily background fetch
