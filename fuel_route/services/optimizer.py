"""
Pure Python Fuel Stop Optimizer.
Decoupled optimization module with zero Django imports.

Core Assumptions:
  1. Starting Fuel: Vehicle departs start (mile 0) with a completely full tank (tank_capacity_gallons).
  2. No Minimum Reserve: Fuel can safely reach 0.0 gallons at the exact moment of pulling into a station
     or reaching the final destination.
  3. Constant Fuel Consumption: Fuel consumption is linear at 1.0 / mpg gallons per mile driven.
  4. Precise Math: All arithmetic on fuel volumes, prices, and costs uses Python's Decimal type.
     Rounding is applied only when preparing output data.

Algorithm (Greedy Lookahead with Local Minimum Filling):
  At each position S_curr (initially mile 0 with full tank):
    1. If destination is reachable on current fuel: proceed to destination and finish.
    2. To decide whether a cheaper station exists, use FULL-TANK range (max_range_miles) from S_curr.
       - Case 1: A cheaper station (price < current_price) exists within full-tank range.
         Buy just enough fuel at S_curr to reach the NEAREST (first) cheaper station with 0 fuel remaining.
         (If current fuel is already sufficient, buy 0 gallons). Advance to that station.
       - Case 2: No cheaper station exists within full-tank range (S_curr is the local minimum):
         - Subcase 2a: Destination is within full-tank range:
           Buy just enough fuel to reach destination with 0 fuel remaining. Proceed to destination.
         - Subcase 2b: Destination is NOT within full-tank range:
           Fill tank to FULL capacity at S_curr. Advance to the NEXT immediate station on the route,
           then re-evaluate.
  Feasibility:
    If at any point the distance to the next station (or destination) exceeds max_range_miles,
    raises RouteNotFeasibleError (ROUTE_NOT_FEASIBLE).
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import List, Dict, Any, Tuple, Optional

from fuel_route.services.exceptions import InvalidInputError, RouteNotFeasibleError


def _to_decimal(val: Any) -> Decimal:
    """Safely convert float/int/str/Decimal to Decimal."""
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


def _compute_corridor_stats(
    candidate_stations: List[Dict[str, Any]],
    total_miles: Decimal,
    total_gallons_purchased: Decimal,
    total_fuel_cost: Decimal,
) -> Dict[str, Any]:
    """Compute corridor-wide price statistics and estimated savings vs corridor mean price."""
    prices = [
        _to_decimal(s['retail_price'])
        for s in candidate_stations
        if Decimal('0') <= _to_decimal(s['distance_from_start_miles']) <= total_miles
    ]
    if not prices:
        return {
            'stations_evaluated': 0,
            'min_price': None,
            'avg_price': None,
            'max_price': None,
            'estimated_savings_vs_avg': 0.0,
        }

    min_price = min(prices)
    max_price = max(prices)
    avg_price = sum(prices) / Decimal(len(prices))
    baseline_avg_cost = (total_gallons_purchased * avg_price).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    savings = (baseline_avg_cost - total_fuel_cost).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )

    return {
        'stations_evaluated': len(prices),
        'min_price': float(min_price.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)),
        'avg_price': float(avg_price.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)),
        'max_price': float(max_price.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)),
        'estimated_savings_vs_avg': float(savings),
    }


def _build_summary(
    total_miles: Decimal,
    mpg_dec: Decimal,
    max_range: Decimal,
    tank_capacity: Decimal,
    formatted_stops: List[Dict[str, Any]],
    total_gallons: Decimal,
    candidate_stations: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build a consistent fuel_summary dictionary across all return paths."""
    total_fuel_cost_dec = sum(
        (Decimal(str(s['cost'])) for s in formatted_stops),
        Decimal('0.00'),
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    gallons_purchased_dec = total_gallons.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    gallons_purchased_val = float(gallons_purchased_dec)

    effective_miles = max(Decimal('0'), total_miles)
    gallons_consumed_val = float(
        (effective_miles / mpg_dec).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    )
    tank_cap_float = float(tank_capacity)
    tank_label = f"{tank_cap_float:g}"

    return {
        'gallons_consumed': gallons_consumed_val,
        'gallons_purchased': gallons_purchased_val,
        'total_gallons': gallons_purchased_val,
        'total_fuel_cost': float(total_fuel_cost_dec),
        'stops_count': len(formatted_stops),
        'starting_tank_note': (
            f"Vehicle departs origin with a full {tank_label}-gallon tank at no additional cost; "
            "gallons_purchased reflects fuel pumped along the route."
        ),
        'vehicle': {
            'mpg': float(mpg_dec),
            'max_range_miles': float(max_range),
            'tank_capacity_gallons': tank_cap_float,
        },
        'corridor_stats': _compute_corridor_stats(
            candidate_stations=candidate_stations,
            total_miles=effective_miles,
            total_gallons_purchased=gallons_purchased_dec,
            total_fuel_cost=total_fuel_cost_dec,
        ),
    }


def optimize_fuel_stops(
    total_route_miles: float,
    candidate_stations: List[Dict[str, Any]],
    max_range_miles: float = 500.0,
    mpg: float = 10.0,
    tank_capacity_gallons: Optional[float] = None
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Compute the cost-optimal fuel stops along a highway route.

    Parameters:
      total_route_miles: Total driving distance of the route in miles.
      candidate_stations: List of candidate stations along the corridor.
                          Each dict must have 'distance_from_start_miles', 'retail_price', and station details.
      max_range_miles: Maximum driving range on a full tank (default: 500.0).
      mpg: Vehicle miles per gallon (default: 10.0).
      tank_capacity_gallons: Tank capacity in gallons (default: max_range_miles / mpg).

    Returns:
      Tuple of (fuel_stops, fuel_summary)

    Raises:
      InvalidInputError: If vehicle parameters are non-positive.
      RouteNotFeasibleError: If a gap between stations (or to destination) exceeds max range.
    """
    total_miles = _to_decimal(total_route_miles)
    max_range = _to_decimal(max_range_miles)
    mpg_dec = _to_decimal(mpg)

    if mpg_dec <= Decimal('0') or max_range <= Decimal('0'):
        raise InvalidInputError("Vehicle 'mpg' and 'max_range_miles' must be positive numbers.")

    if tank_capacity_gallons is not None:
        tank_capacity = _to_decimal(tank_capacity_gallons)
        if tank_capacity <= Decimal('0'):
            raise InvalidInputError("Vehicle 'tank_capacity_gallons' must be a positive number.")
    else:
        tank_capacity = max_range / mpg_dec

    # 1. Edge Case: 0/negative route miles or completes on initial full tank
    if total_miles <= Decimal('0') or total_miles <= max_range:
        return [], _build_summary(
            total_miles=total_miles,
            mpg_dec=mpg_dec,
            max_range=max_range,
            tank_capacity=tank_capacity,
            formatted_stops=[],
            total_gallons=Decimal('0'),
            candidate_stations=candidate_stations,
        )

    # 2. Clean, deduplicate, and sort stations within [0, total_miles]
    unique_stations_by_dist: Dict[Decimal, Dict[str, Any]] = {}
    for s in candidate_stations:
        d = _to_decimal(s['distance_from_start_miles'])
        p = _to_decimal(s['retail_price'])
        if Decimal('0') <= d <= total_miles:
            if d not in unique_stations_by_dist or p < unique_stations_by_dist[d]['price']:
                unique_stations_by_dist[d] = {'data': s, 'dist': d, 'price': p}

    stations: List[Dict[str, Any]] = sorted(unique_stations_by_dist.values(), key=lambda item: item['dist'])

    # 3. Simulation Setup
    current_pos = Decimal('0')
    current_fuel = tank_capacity  # Departs with full tank
    current_price = Decimal('Infinity')  # Virtual start node has infinite price
    current_station_data: Optional[Dict[str, Any]] = None

    raw_stops: List[Dict[str, Any]] = []
    total_gallons = Decimal('0')

    def _record_purchase(gallons_to_buy: Decimal) -> None:
        nonlocal total_gallons
        if gallons_to_buy <= Decimal('0') or current_station_data is None:
            return
        cost = gallons_to_buy * current_price
        total_gallons += gallons_to_buy
        raw_stops.append({
            'station': current_station_data,
            'dist': current_pos,
            'price': current_price,
            'gallons': gallons_to_buy,
            'cost': cost,
        })

    # 4. Greedy Lookahead Loop
    while current_pos < total_miles:
        dist_to_dest = total_miles - current_pos
        fuel_needed_for_dest = dist_to_dest / mpg_dec

        if current_fuel >= fuel_needed_for_dest:
            current_fuel -= fuel_needed_for_dest
            current_pos = total_miles
            break

        ahead_stations = [s for s in stations if s['dist'] > current_pos]
        in_range_stations = [s for s in ahead_stations if s['dist'] <= current_pos + max_range]

        if not in_range_stations:
            if dist_to_dest <= max_range:
                _record_purchase(fuel_needed_for_dest - current_fuel)
                current_pos = total_miles
                break
            raise RouteNotFeasibleError(
                f"No fuel station reachable within {float(max_range)} miles after mile {float(current_pos):.1f} "
                f"(destination is {float(dist_to_dest):.1f} miles away)."
            )

        cheaper_stations = [s for s in in_range_stations if s['price'] < current_price]

        if cheaper_stations:
            # Case 1: Cheaper station exists within full range -> advance to nearest cheaper station
            next_station = cheaper_stations[0]
            fuel_needed_to_next = (next_station['dist'] - current_pos) / mpg_dec

            if fuel_needed_to_next > current_fuel:
                _record_purchase(fuel_needed_to_next - current_fuel)
                current_fuel = Decimal('0')
            else:
                current_fuel -= fuel_needed_to_next

            current_pos = next_station['dist']
            current_price = next_station['price']
            current_station_data = next_station['data']

        else:
            # Case 2: Current station is a local price minimum
            if dist_to_dest <= max_range:
                _record_purchase(fuel_needed_for_dest - current_fuel)
                current_pos = total_miles
                break

            # Fill tank to full capacity, then advance to the next immediate station
            _record_purchase(tank_capacity - current_fuel)
            current_fuel = tank_capacity

            next_station = in_range_stations[0]
            dist_to_next = next_station['dist'] - current_pos
            if dist_to_next > max_range:
                raise RouteNotFeasibleError(
                    f"Gap of {float(dist_to_next):.1f} miles to next station exceeds vehicle range ({float(max_range)} mi)."
                )

            current_fuel -= dist_to_next / mpg_dec
            current_pos = next_station['dist']
            current_price = next_station['price']
            current_station_data = next_station['data']

    # 5. Format Output (round only at output boundary)
    formatted_stops = []
    for idx, stop in enumerate(raw_stops, 1):
        s_data = stop['station']
        formatted_stops.append({
            'stop_number': idx,
            'opis_id': s_data.get('opis_id'),
            'name': s_data.get('name'),
            'address': s_data.get('address'),
            'city': s_data.get('city'),
            'state': s_data.get('state'),
            'latitude': s_data.get('latitude'),
            'longitude': s_data.get('longitude'),
            'precision': s_data.get('precision'),
            'geocode_source': s_data.get('geocode_source'),
            'distance_from_start_miles': float(stop['dist'].quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)),
            'gallons_pumped': float(stop['gallons'].quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
            'price_per_gallon': float(stop['price'].quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)),
            'cost': float(stop['cost'].quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
        })

    summary = _build_summary(
        total_miles=total_miles,
        mpg_dec=mpg_dec,
        max_range=max_range,
        tank_capacity=tank_capacity,
        formatted_stops=formatted_stops,
        total_gallons=total_gallons,
        candidate_stations=candidate_stations,
    )

    return formatted_stops, summary
