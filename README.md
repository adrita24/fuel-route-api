# Fuel Route Optimizer

A Django REST service that calculates cost-optimal refueling stops along commercial driving routes across the contiguous United States. Given an origin, destination, and optional vehicle parameters, the service geocodes endpoints, fetches the driving route, identifies fuel stations inside a configurable highway corridor using spatial indexing, and computes the minimum-cost fueling plan within vehicle range constraints.

## Capabilities

- **Route-aware spatial corridor matching:** Narrows 6,626 US fuel stations with a single composite-indexed SQL bounding-box query, then projects candidates onto highway polyline segments using a vectorized Shapely `STRtree` and segment-local metric coordinates.
- **Optimal fuel stop planning:** Pure-Python greedy lookahead optimizer using `Decimal` arithmetic to minimize total fuel expenditure under finite tank capacity and range constraints, including corridor price statistics and savings estimates.
- **Configurable vehicle and corridor parameters:** Defaults to 10 MPG, 500-mile range, 50-gallon tank, and 10-mile detour radius via environment settings, with optional per-request overrides on `POST /api/v1/route/`.
- **Three-tier persistent caching:** Caches forward geocodes (`GeocodingCache`), OSRM driving routes (`RouteCache`), and corridor station projections (`StationMatchCache`) in PostgreSQL, avoiding repeated upstream network calls and automatically invalidating station caches on data re-imports.
- **Rate-limited geocoding and CONUS validation:** Enforces OpenStreetMap Nominatim Acceptable Use Policy (1.05s thread-safe interval and required `User-Agent` contact email) and validates endpoints against a Census Gazetteer-derived contiguous US bounding box.
- **Uniform API errors and health checks:** Standardizes validation, domain, and upstream errors into `{"error": {"code", "message"}}` payloads and provides `GET /api/v1/health/` for readiness monitoring.

## Architecture

```mermaid
flowchart LR
    Client["Client"] --> API["DRF Views & Serializers\n(POST /api/v1/route/, GET /api/v1/health/)"]
    API --> Planner["Route Planner\n(planner.py)"]
    Planner --> Geocode["Geocoding Service\n(Nominatim + GeocodingCache)"]
    Planner --> Routing["Routing Service\n(OSRM + RouteCache)"]
    Planner --> Spatial["Corridor Matcher\n(SQL BBox + Shapely STRtree + StationMatchCache)"]
    Spatial --> Optimizer["Fuel Stop Optimizer\n(Greedy Lookahead, Decimal Math)"]
```

For spatial projection math, algorithm rules, caching invalidation, and architectural tradeoffs, see [docs/architecture.md](docs/architecture.md).

## Quickstart

### Prerequisites

- Python 3.12+
- PostgreSQL 14+ (or `USE_SQLITE=1` for offline test execution)

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy the example environment file and populate your PostgreSQL credentials and Nominatim contact email:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Minimum required variables in `.env`:

```ini
DB_NAME=fuel_route
DB_USER=postgres
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=5432
GEOCODER_CONTACT_EMAIL=you@example.com
```

### 3. Initialize database and import station data

Create the PostgreSQL database (if it does not exist), apply migrations, and load the 6,626 US fuel stations:

```bash
python scripts/create_db.py
python manage.py migrate
python manage.py import_fuel_data
```

### 4. Start the development server

```bash
python manage.py runserver 8000
```

### 5. Verify endpoints

Health check:

```bash
curl http://127.0.0.1:8000/api/v1/health/
```

Route fuel optimization:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "New York, NY", "finish": "Chicago, IL"}'
```

## API Summary

- `GET /api/v1/health/` - Service and database readiness plus loaded station count.
- `POST /api/v1/route/` - Computes route geometry, optimal fuel stops, gallons purchased vs. consumed, total cost, and corridor savings statistics. Accepts `start`, `finish`, and optional `mpg`, `max_range_miles`, and `corridor_miles`.

Full request/response schemas, error codes, and Postman collection details are documented in [docs/api.md](docs/api.md).

## Configuration

| Variable | Default | Description |
|---|---|---|
| `DB_NAME` | - | PostgreSQL database name (required unless `USE_SQLITE=1`) |
| `DB_USER` | - | PostgreSQL user (required unless `USE_SQLITE=1`) |
| `DB_PASSWORD` | `""` | PostgreSQL password |
| `DB_HOST` | `localhost` | PostgreSQL host |
| `DB_PORT` | `5432` | PostgreSQL port |
| `USE_SQLITE` | `0` | Set to `1` to run offline tests against local SQLite |
| `SECRET_KEY` | dev fallback | Django secret key (set a strong random key in production) |
| `DEBUG` | `True` | Django debug mode |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated allowed hostnames |
| `MPG` | `10` | Default vehicle fuel efficiency (miles per gallon) |
| `MAX_RANGE_MILES` | `500` | Default full-tank driving range (miles) |
| `TANK_CAPACITY_GALLONS` | `MAX_RANGE_MILES / MPG` | Default fuel tank capacity (gallons) |
| `ROUTE_CORRIDOR_MILES` | `10` | Default perpendicular highway search radius (miles) |
| `GEOCODER_CONTACT_EMAIL` | - | Contact email sent in Nominatim `User-Agent` header |
| `OSRM_BASE_URL` | `https://router.project-osrm.org` | OSRM routing server base URL |

## Testing

All external HTTP calls (Nominatim and OSRM) are mocked in the test suite.

Run against PostgreSQL:

```bash
python -m pytest
```

Run offline with SQLite:

```bash
USE_SQLITE=1 python -m pytest
```

On Windows PowerShell:

```powershell
$env:USE_SQLITE="1"; python -m pytest; Remove-Item env:USE_SQLITE
```

## Project Structure

```text
.
|-- config/
|   |-- settings.py                  # Django, database, vehicle defaults, logging
|   |-- urls.py                      # Root router (/admin/, /api/v1/)
|   |-- asgi.py / wsgi.py
|-- data/
|   |-- fuel_prices.csv              # Raw OPIS fuel price records (8,151 rows)
|   |-- station_coordinates.csv      # Precomputed coordinates for 6,626 US stations
|   |-- unresolved_stations.csv      # Unresolved station output (0 rows)
|-- docs/
|   |-- api.md                       # Endpoint contracts and error taxonomy
|   |-- architecture.md              # Spatial projection, optimizer, caching, tradeoffs
|   |-- fuel_route_optimizer.postman_collection.json
|-- fuel_route/
|   |-- management/commands/
|   |   |-- import_fuel_data.py      # Idempotent CSV ingestion and cache invalidation
|   |-- migrations/
|   |-- services/
|   |   |-- exceptions.py            # Domain exceptions and HTTP status mapping
|   |   |-- geocoding.py             # Nominatim client, rate limiter, CONUS check
|   |   |-- routing.py               # OSRM client and route caching
|   |   |-- stations.py              # SQL bbox prefilter and Shapely STRtree projection
|   |   |-- optimizer.py             # Greedy lookahead fuel stop optimizer
|   |   |-- planner.py               # End-to-end route planning orchestrator
|   |-- handlers.py                  # Uniform DRF exception formatter
|   |-- models.py                    # FuelStation, GeocodingCache, RouteCache, StationMatchCache
|   |-- serializers.py               # Input and vehicle override validation
|   |-- urls.py                      # /api/v1/health/ and /api/v1/route/
|   |-- views.py                     # Thin DRF API views
|-- scripts/
|   |-- analyze_dataset.py           # Dataset statistics and quality audit
|   |-- create_db.py                 # PostgreSQL database bootstrapper
|   |-- geocode_stations.py          # Multi-tier offline station geocoding pipeline
|-- tests/                           # Pytest suite (69 tests across 9 modules)
```

## Documentation

- [API Reference](docs/api.md)
- [Architecture & Algorithms](docs/architecture.md)
- [Postman Collection](docs/fuel_route_optimizer.postman_collection.json)
