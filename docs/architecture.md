# Architecture & Engineering Design

## 1. Request Lifecycle

When a client calls `POST /api/v1/route/`, execution flows through five decoupled layers:

```mermaid
sequenceDiagram
    participant C as Client
    participant V as RoutePlanView
    participant G as GeocodingService
    participant R as RoutingService
    participant S as StationMatcher
    participant O as Optimizer

    C->>V: POST /api/v1/route/ (start, finish, optional overrides)
    V->>G: geocode(start), geocode(finish)
    G-->>V: CONUS-validated coordinates (GeocodingCache or Nominatim)
    V->>R: get_route(start_coords, end_coords)
    R-->>V: Distance (mi), duration (s), GeoJSON LineString (RouteCache or OSRM)
    V->>S: get_candidate_stations_with_cache(route_key, geometry, corridor_miles)
    S-->>V: Corridor stations sorted by mile marker (StationMatchCache or SQL + STRtree)
    V->>O: optimize_fuel_stops(distance_miles, stations, mpg, max_range)
    O-->>C: 200 OK (route, fuel_summary, fuel_stops)
```

## 2. Fuel Station Dataset & Coordinate Pipeline

The source dataset (`data/fuel_prices.csv`) contains 8,151 OPIS fuel records across 6,738 unique `OPIS Truckstop ID`s, including 620 Canadian rows and 26 redundant exact duplicate rows. Because the CSV contains no coordinates and 96.8% of addresses are interstate interchange descriptions (e.g., `I-44, EXIT 283 & US-69`) rather than postal street addresses, runtime station geocoding is avoided via offline preprocessing (`scripts/geocode_stations.py`).

Ingestion (`python manage.py import_fuel_data`):

1. Excludes Canadian provinces (`AB`, `BC`, `MB`, `NB`, `NL`, `NS`, `NT`, `NU`, `ON`, `PE`, `QC`, `SK`, `YT`).
2. Deduplicates identical CSV rows and selects the minimum retail price per `OPIS Truckstop ID`.
3. Joins stations with `data/station_coordinates.csv` (6,626 US stations, 100% resolved):
   - `us_census_gazetteer` (`approximate_city`): 4,702 stations (71.0%)
   - `osm_nominatim` (`poi_match`): 1,174 stations (17.7%)
   - `us_census_batch` (`street_interpolated`): 480 stations (7.2%)
   - `geonames_centroid` (`approximate_city`): 270 stations (4.1%)
4. Upserts records atomically via `bulk_create(..., update_conflicts=True)` and clears `StationMatchCache`.

A single `FuelStation` table with a composite index on `(latitude, longitude)` replaces separate price joins, keeping bounding-box prefiltering fast on both PostgreSQL and SQLite.

## 3. Spatial Corridor Matching

Implemented in `fuel_route/services/stations.py`:

1. **SQL Bounding-Box Prefilter:** Computes the route's min/max latitude and longitude and expands them by `corridor_miles`. Because meridians converge toward the poles, longitude expansion accounts for the route's maximum latitude:
   $$\Delta \text{lon} = \frac{\text{corridor\_miles}}{69.0 \cdot \max(0.1, \cos(\max(|\text{min\_lat}|, |\text{max\_lat}|)))}$$
   This guarantees full recall across northern US corridors (e.g., North Dakota at 49 deg N) with a single indexed SQL query.
2. **Vectorized Spatial Indexing:** Builds a Shapely `STRtree` over highway polyline segments using vectorized `shapely.linestrings` and queries candidate station bounding boxes in batch via `shapely.box`.
3. **Segment-Local Metric Projection:** A single global equirectangular projection across a 2,800-mile north-south route (such as Seattle to Miami) introduces double-digit percentage scale distortion. Projecting each station onto its nearby candidate segments in a local Cartesian frame centered on each segment's midpoint keeps local curvature distortion negligible.
4. **OSRM Odometer Calibration:** Cumulative Haversine chord lengths along polyline vertices are scaled proportionally to match OSRM's authoritative total road distance so station mile markers align with vehicle odometer distance.

## 4. Fuel Stop Optimization Algorithm

Implemented in `fuel_route/services/optimizer.py` as a pure-Python module with zero Django imports and exact `Decimal` arithmetic (rounding only at output formatting):

- **Assumptions:** The vehicle departs mile 0 with a full tank (`tank_capacity_gallons = max_range_miles / mpg`) at zero charged cost, consumes fuel linearly at `1 / mpg` gal/mile, and can arrive at a station or destination at `0.0` gallons.
- **Early Exit:** If `total_route_miles <= max_range_miles`, no refueling stops are required.
- **Greedy Lookahead Loop:** From current station $S_{\text{curr}}$ (or mile 0 with virtual price $\infty$), inspect all candidate stations within full-tank range $(d_{\text{curr}}, d_{\text{curr}} + R]$:
  1. If current fuel reaches the destination, complete the trip.
  2. **Cheaper station in range:** Select the nearest strictly cheaper station $S_{\text{next}}$, purchase only enough fuel at $S_{\text{curr}}$ to reach $S_{\text{next}}$ with zero reserve (or 0 gallons if current fuel suffices), and advance.
  3. **Local price minimum:** If destination is within $R$, buy only enough fuel to reach destination; otherwise fill the tank to full capacity and advance to the next immediate station.
  4. **Feasibility check:** If no station or destination lies within $R$, raise `RouteNotFeasibleError` (HTTP 422).
- **Penny Reconciliation & Corridor Stats:** `total_fuel_cost` equals the exact `Decimal` sum of rounded per-stop costs. `corridor_stats` reports stations evaluated, min/avg/max corridor prices, and estimated savings versus buying at the corridor mean price.

## 5. Caching Strategy & Tradeoffs

| Cache Table | Key | Invalidated On | Purpose |
|---|---|---|---|
| `GeocodingCache` | Normalized lowercase query | Permanent | Avoids repeat Nominatim calls and 1.05s rate-limit delays |
| `RouteCache` | `lat1,lon1->lat2,lon2` (4 decimals, ~11m) | Permanent | Avoids repeat OSRM route queries and geometry transfers |
| `StationMatchCache` | `route_key\|corridor_miles` | `import_fuel_data` | Bypasses corridor spatial projection on repeated routes while keeping optimizer inputs dynamic |

### Key Tradeoffs

- **PostgreSQL cache tables vs. Redis:** Avoids operating a separate stateful cache daemon for a minimal-dependency deployment, trading sub-millisecond memory reads for 2-5 ms indexed database lookups (still negligible vs. external HTTP calls).
- **In-process Nominatim rate limiter:** `geocoding.py` uses a `threading.Lock()` enforcing a 1.05s interval between outbound calls inside one Python process. Multi-worker production deployments (e.g., Gunicorn with multiple processes) should place an external proxy or distributed rate limiter in front of Nominatim.
- **Public OSRM demo server:** Defaults to `https://router.project-osrm.org` for zero-setup evaluation, while `OSRM_BASE_URL` allows switching to a self-hosted OSRM instance with no code changes.
- **Cost-only objective:** Minimizes fuel cost without adding a per-stop time penalty, so small opportunistic fills can occur when a cheaper station sits shortly ahead.
