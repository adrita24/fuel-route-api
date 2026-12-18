# API Reference

Base prefix: `/api/v1/`

All error responses follow a uniform JSON structure:

```json
{
  "error": {
    "code": "<ERROR_CODE>",
    "message": "<Human-readable description>"
  }
}
```

## 1. Health Check

`GET /api/v1/health/`

Reports service readiness, database connectivity, and the number of loaded `FuelStation` records.

### Responses

**`200 OK`**

```json
{
  "status": "ok",
  "database": "connected",
  "stations_loaded": 6626
}
```

**`503 Service Unavailable`**

```json
{
  "status": "degraded",
  "database": "unavailable",
  "stations_loaded": 0
}
```

## 2. Plan Fuel Route

`POST /api/v1/route/`

Computes the driving route, corridor fuel stops, fuel volumes, total trip fuel cost, and corridor savings statistics between two contiguous US locations.

### Request Headers

| Header | Value | Required |
|---|---|---|
| `Content-Type` | `application/json` | Yes |
| `Accept` | `application/json` | Optional |

### Request Body

| Field | Type | Required | Constraints | Description |
|---|---|---|---|---|
| `start` | `string` | Yes | Non-empty, max 255 chars | Origin query (e.g., `"New York, NY"`) |
| `finish` | `string` | Yes | Non-empty, max 255 chars | Destination query (e.g., `"Chicago, IL"`) |
| `mpg` | `number` | No | `0.1 <= mpg <= 200.0` | Override configured vehicle MPG |
| `max_range_miles` | `number` | No | `1.0 <= max_range_miles <= 5000.0` | Override configured full-tank driving range |
| `corridor_miles` | `number` | No | `0.5 <= corridor_miles <= 50.0` | Override configured highway detour radius |

When `mpg` or `max_range_miles` is provided on the request, `tank_capacity_gallons` is derived as `max_range_miles / mpg`.

### Example Request

```json
{
  "start": "New York, NY",
  "finish": "Chicago, IL"
}
```

### Success Response (`200 OK`)

```json
{
  "route": {
    "start": "New York, United States",
    "finish": "Chicago, South Chicago Township, Cook County, Illinois, United States",
    "distance_miles": 790.57,
    "duration_seconds": 53450.1,
    "duration_formatted": "14h 50m",
    "geometry": {
      "type": "LineString",
      "coordinates": [
        [-74.005737, 40.712118],
        [-87.624351, 41.875563]
      ]
    }
  },
  "fuel_summary": {
    "gallons_consumed": 79.06,
    "gallons_purchased": 29.06,
    "total_gallons": 29.06,
    "total_fuel_cost": 87.72,
    "stops_count": 2,
    "starting_tank_note": "Vehicle departs origin with a full 50-gallon tank at no additional cost; gallons_purchased reflects fuel pumped along the route.",
    "vehicle": {
      "mpg": 10.0,
      "max_range_miles": 500.0,
      "tank_capacity_gallons": 50.0
    },
    "corridor_stats": {
      "stations_evaluated": 227,
      "min_price": 3.009,
      "avg_price": 3.6103,
      "max_price": 4.299,
      "estimated_savings_vs_avg": 17.19
    }
  },
  "fuel_stops": [
    {
      "stop_number": 1,
      "opis_id": 72445,
      "name": "SHEETZ #639",
      "address": "I-80 Exit 223",
      "city": "Youngstown",
      "state": "OH",
      "latitude": 41.099095,
      "longitude": -80.645902,
      "precision": "approximate_city",
      "geocode_source": "us_census_gazetteer",
      "distance_from_start_miles": 391.0,
      "gallons_pumped": 5.67,
      "price_per_gallon": 3.059,
      "cost": 17.34
    },
    {
      "stop_number": 2,
      "opis_id": 72288,
      "name": "S&G #88",
      "address": "I-475 Exit 13 & US-20",
      "city": "Toledo",
      "state": "OH",
      "latitude": 41.664071,
      "longitude": -83.581861,
      "precision": "approximate_city",
      "geocode_source": "us_census_gazetteer",
      "distance_from_start_miles": 556.7,
      "gallons_pumped": 23.39,
      "price_per_gallon": 3.009,
      "cost": 70.38
    }
  ]
}
```

### Field Notes

- `fuel_stops[].geocode_source`: One of `us_census_batch`, `osm_nominatim`, `us_census_gazetteer`, or `geonames_centroid`.
- `fuel_stops[].precision`: One of `street_interpolated`, `poi_match`, or `approximate_city`.
- `fuel_summary.total_gallons`: Alias for `gallons_purchased`.
- `fuel_summary.corridor_stats.estimated_savings_vs_avg`: Difference between purchasing `gallons_purchased` at the corridor mean station price and `total_fuel_cost`.

## 3. Error Codes

| HTTP Status | `error.code` | Condition |
|---|---|---|
| `400 Bad Request` | `MISSING_INPUT` | Missing/blank `start` or `finish`, invalid field type, or out-of-range override parameter |
| `400 Bad Request` | `INVALID_INPUT` | Malformed JSON body |
| `404 Not Found` | `LOCATION_NOT_FOUND` | Geocoder returned zero results for the query within the US (`countrycodes=us`) |
| `405 Method Not Allowed` | `METHOD_NOT_ALLOWED` | Unsupported HTTP method on endpoint |
| `422 Unprocessable Entity` | `LOCATION_NOT_US` | Resolved coordinates fall outside the contiguous US bounding box (`[24.0, 50.0]` lat, `[-125.0, -66.5]` lon) |
| `422 Unprocessable Entity` | `NO_ROUTE_FOUND` | OSRM found no drivable route between endpoints |
| `422 Unprocessable Entity` | `ROUTE_NOT_FEASIBLE` | A leg between available stations or to the destination exceeds `max_range_miles` |
| `429 Too Many Requests` | `GEOCODER_RATE_LIMITED` | Upstream Nominatim geocoder returned HTTP 429 |
| `502 Bad Gateway` | `GEOCODER_ERROR` | Upstream Nominatim failure or invalid response |
| `502 Bad Gateway` | `ROUTING_ERROR` | Upstream OSRM failure, rate limit, or invalid response |
| `504 Gateway Timeout` | `GEOCODER_TIMEOUT` | Nominatim request timed out (> 5.0s) |
| `504 Gateway Timeout` | `ROUTING_TIMEOUT` | OSRM request timed out (> 10.0s) |

## 4. Example Requests

### Successful Route

```bash
curl -X POST http://127.0.0.1:8000/api/v1/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "Austin, TX", "finish": "Nashville, TN"}'
```

### Custom Vehicle Parameters

```bash
curl -X POST http://127.0.0.1:8000/api/v1/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "New York, NY", "finish": "Chicago, IL", "mpg": 8.0, "max_range_miles": 400.0}'
```

### Non-Contiguous US Error (422)

```bash
curl -X POST http://127.0.0.1:8000/api/v1/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "New York, NY", "finish": "Anchorage, AK"}'
```
