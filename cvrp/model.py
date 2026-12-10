"""VRPLIB input and an independent check of complete depot-to-depot routes."""

from collections import Counter
from dataclasses import dataclass
from math import floor, hypot, isfinite


@dataclass(frozen=True)
class Instance:
    name: str
    depot: int
    capacity: int
    coordinates: dict[int, tuple[float, float]]
    demands: dict[int, int]

    @property
    def customers(self):
        return tuple(sorted(self.demands.keys() - {self.depot}))


@dataclass(frozen=True)
class RouteMetrics:
    distance: int
    load: int


def parse_vrp(data: str, filename: str = "Uploaded instance") -> Instance:
    headers = {}
    sections = {name: [] for name in ("NODE_COORD_SECTION", "DEMAND_SECTION", "DEPOT_SECTION")}
    section = None
    for raw in data.splitlines():
        line = raw.strip().removeprefix("\ufeff").strip()
        if not line:
            continue
        if line == "EOF":
            break
        if line in sections:
            section = line
        elif line.endswith("_SECTION"):
            raise ValueError(f"Unsupported section: {line}")
        elif section:
            sections[section].append(line.split())
        else:
            key, separator, value = line.partition(":")
            if not separator:
                parts = line.split(maxsplit=1)
                if len(parts) != 2:
                    raise ValueError(f"Malformed header: {line}")
                key, value = parts
            headers[key.strip().upper()] = value.strip()

    if headers.get("TYPE", "").upper() != "CVRP" or headers.get("EDGE_WEIGHT_TYPE", "").upper() != "EUC_2D":
        raise ValueError("Expected TYPE CVRP and EDGE_WEIGHT_TYPE EUC_2D.")
    try:
        capacity = int(headers["CAPACITY"])
        dimension = int(headers["DIMENSION"])
        coordinates = {}
        for node, x, y in sections["NODE_COORD_SECTION"]:
            node = int(node)
            position = float(x), float(y)
            if node in coordinates or not all(isfinite(value) for value in position):
                raise ValueError
            coordinates[node] = position
        demands = {}
        for node, demand in sections["DEMAND_SECTION"]:
            node, demand = int(node), int(demand)
            if node in demands or demand < 0:
                raise ValueError
            demands[node] = demand
        depot_values = [int(value) for row in sections["DEPOT_SECTION"] for value in row]
    except (KeyError, ValueError) as exc:
        raise ValueError("Check the capacity, dimension, coordinates, demands and depot sections.") from exc

    if len(depot_values) != 2 or depot_values[-1] != -1 or depot_values[0] == -1:
        raise ValueError("Specify a single depot followed by -1.")
    depot = depot_values[0]
    if capacity < 1 or dimension < 1 or dimension != len(coordinates) or coordinates.keys() != demands.keys():
        raise ValueError("Capacity must be positive and every declared node needs coordinates and a demand.")
    if demands.get(depot) != 0 or -1 in coordinates:
        raise ValueError("The designated depot must exist and have zero demand. Node ID -1 is reserved.")
    return Instance(headers.get("NAME") or filename, depot, capacity, coordinates, demands)


def validate(instance: Instance, routes, capacity: int, fleet_limit: int | None, claimed_distance: int):
    """Recompute feasibility and distances from the original IDs and coordinates."""
    visits = Counter()
    errors = []
    metrics = []
    if fleet_limit is not None and len(routes) > fleet_limit:
        errors.append("Fleet limit exceeded.")
    for index, route in enumerate(routes, 1):
        if len(route) < 3 or route[0] != instance.depot or route[-1] != instance.depot:
            errors.append(f"Route {index} must start and end at the depot and serve a customer.")
            continue
        if instance.depot in route[1:-1] or any(node not in instance.coordinates for node in route):
            errors.append(f"Route {index} contains an invalid node or an intermediate depot.")
            continue
        visits.update(route[1:-1])
        load = sum(instance.demands[node] for node in route[1:-1])
        if load > capacity:
            errors.append(f"Route {index} exceeds capacity.")
        distance = 0
        for a, b in zip(route, route[1:]):
            ax, ay = instance.coordinates[a]
            bx, by = instance.coordinates[b]
            distance += floor(hypot(ax - bx, ay - by) + 0.5)
        metrics.append(RouteMetrics(distance, load))
    if visits != Counter(instance.customers):
        errors.append("Every customer must be visited exactly once.")
    if sum(item.distance for item in metrics) != claimed_distance:
        errors.append("The claimed total distance differs from the recomputed distance.")
    return tuple(metrics), tuple(errors)
