"""Clarke–Wright construction and iterated neighborhood search, implemented here."""

from dataclasses import dataclass
from math import floor, hypot, isfinite
from random import Random
from time import monotonic

from .model import Instance, RouteMetrics, validate


DEFAULT_SECONDS = 30.0
DEFAULT_SEED = 42


@dataclass(frozen=True)
class Result:
    routes: tuple[tuple[int, ...], ...]
    distance: int | None
    elapsed: float
    best_at: float | None
    initial_distance: int | None
    metrics: tuple[RouteMetrics, ...]
    status: str
    errors: tuple[str, ...] = ()


class DeadlineReached(Exception):
    pass


class Search:
    def __init__(self, instance, capacity, fleet_limit, seed, start, deadline):
        self.ids = (instance.depot, *instance.customers)
        self.demands = [instance.demands[node] for node in self.ids]
        self.capacity = capacity
        self.fleet_limit = fleet_limit
        self.rng = Random(seed)
        self.start = start
        self.deadline = deadline
        self.best = None
        self.best_cost = None
        self.best_at = None
        self.initial_cost = None
        self.nodes = list(range(1, len(self.ids)))
        self.points = [instance.coordinates[node] for node in self.ids]

    def check_time(self):
        if monotonic() >= self.deadline:
            raise DeadlineReached

    def prepare_distances(self):
        size = len(self.ids)
        self.distance = [[0] * size for _ in range(size)]
        for a, (ax, ay) in enumerate(self.points):
            self.check_time()
            row = self.distance[a]
            for b in range(a):
                bx, by = self.points[b]
                distance = floor(hypot(ax - bx, ay - by) + 0.5)
                row[b] = distance
                self.distance[b][a] = distance

    def prepare_candidates(self):
        self.neighbors = [[]]
        savings = []
        depot = self.distance[0]
        for a in self.nodes:
            self.check_time()
            row = self.distance[a]
            self.neighbors.append(sorted(self.nodes, key=row.__getitem__)[:25])
            savings.extend((depot[a] + depot[b] - row[b], a, b) for b in range(1, a))
        self.savings = sorted(savings, reverse=True)

    def remember(self, routes):
        nonempty = [route for route in routes if route]
        if self.fleet_limit is not None and len(nonempty) > self.fleet_limit:
            return
        d = self.distance
        cost = sum(d[0][route[0]] + d[route[-1]][0] +
                   sum(d[a][b] for a, b in zip(route, route[1:])) for route in nonempty)
        if self.best_cost is None or cost < self.best_cost:
            snapshot = [route.copy() for route in nonempty]
            now = monotonic()
            if now >= self.deadline:
                raise DeadlineReached
            if self.initial_cost is None:
                self.initial_cost = cost
            self.best = snapshot
            self.best_cost = cost
            self.best_at = now - self.start

    def construct(self, savings):
        routes = [[]] + [[node] for node in self.nodes]
        owners = list(range(len(routes)))
        loads = self.demands.copy()
        count = len(self.nodes)
        for index, (saving, a, b) in enumerate(savings):
            if index % 256 == 0:
                self.check_time()
            if saving < 0 and (self.fleet_limit is None or count <= self.fleet_limit):
                continue
            left, right = owners[a], owners[b]
            if left == right or loads[left] + loads[right] > self.capacity:
                continue
            first, second = routes[left], routes[right]
            if a not in (first[0], first[-1]) or b not in (second[0], second[-1]):
                continue
            if first[-1] != a:
                first.reverse()
            if second[0] != b:
                second.reverse()
            first.extend(second)
            loads[left] += loads[right]
            for node in second:
                owners[node] = left
            routes[right] = []
            count -= 1
        return [route for route in routes if route]

    def pack_fleet(self, randomized=False):
        """Best-fit packing supplies a feasible starting point for tight fleet limits."""
        if randomized:
            order = sorted(self.nodes, key=lambda node: self.demands[node] * self.rng.uniform(.75, 1.25), reverse=True)
        else:
            order = sorted(self.nodes, key=self.demands.__getitem__, reverse=True)
        routes = []
        loads = []
        for node in order:
            self.check_time()
            load = self.demands[node]
            candidates = [i for i, used in enumerate(loads) if used + load <= self.capacity]
            if candidates:
                best = max(candidates, key=loads.__getitem__)
                _, position = self.insertion(node, routes[best])
                routes[best].insert(position, node)
                loads[best] += load
            elif len(routes) < self.fleet_limit:
                routes.append([node])
                loads.append(load)
            else:
                return None
        return routes

    def insertion(self, node, route):
        d = self.distance
        previous = 0
        best = (d[0][node] + d[node][0], 0) if not route else (
            d[route[-1]][node] + d[node][0] - d[route[-1]][0], len(route)
        )
        for position, current in enumerate(route):
            delta = d[previous][node] + d[node][current] - d[previous][current]
            if delta < best[0]:
                best = delta, position
            previous = current
        return best

    def improve(self, routes):
        """First-improvement 2-opt, relocate, swap and tail exchange."""
        routes = [route.copy() for route in routes if route]
        self.remember(routes)
        d, demands = self.distance, self.demands
        order = self.nodes.copy()
        self.rng.shuffle(order)
        while True:
            self.check_time()
            for route in routes:
                self.two_opt(route, routes)
            owners = {node: (r, i) for r, route in enumerate(routes) for i, node in enumerate(route)}
            loads = [sum(demands[node] for node in route) for route in routes]
            prefixes = [self.prefix_loads(route) for route in routes]
            moved = False
            for a in order:
                self.check_time()
                r, i = owners[a]
                left = routes[r]
                p = left[i - 1] if i else 0
                q = left[i + 1] if i + 1 < len(left) else 0
                removal = d[p][q] - d[p][a] - d[a][q]
                for b in self.neighbors[a]:
                    if a == b:
                        continue
                    s, j = owners[b]
                    right = routes[s]
                    u = right[j - 1] if j else 0
                    v = right[j + 1] if j + 1 < len(right) else 0
                    if r == s or loads[s] + demands[a] <= self.capacity:
                        for position, before, after in ((j, u, b), (j + 1, b, v)):
                            if a in (before, after):
                                continue
                            if removal + d[before][a] + d[a][after] - d[before][after] < 0:
                                left.pop(i)
                                right.insert(position - (r == s and i < position), a)
                                moved = True
                                break
                        if moved:
                            break
                    if r == s:
                        continue
                    shift = demands[b] - demands[a]
                    if loads[r] + shift <= self.capacity and loads[s] - shift <= self.capacity:
                        delta = d[p][b] + d[b][q] + d[u][a] + d[a][v] - d[p][a] - d[a][q] - d[u][b] - d[b][v]
                        if delta < 0:
                            left[i], right[j] = b, a
                            moved = True
                            break
                    for cut_l, cut_r, edge_l, edge_r in (
                        (i + 1, j, (a, q), (u, b)), (i, j + 1, (p, a), (b, v))
                    ):
                        x, y = edge_l
                        z, w = edge_r
                        if d[x][w] + d[z][y] >= d[x][y] + d[z][w]:
                            continue
                        load_l = prefixes[r][cut_l] + loads[s] - prefixes[s][cut_r]
                        load_r = prefixes[s][cut_r] + loads[r] - prefixes[r][cut_l]
                        if max(load_l, load_r) <= self.capacity:
                            left[cut_l:], right[cut_r:] = right[cut_r:], left[cut_l:]
                            moved = True
                            break
                    if moved:
                        break
                if moved:
                    self.remember(routes)
                    break
            if not moved:
                return [route for route in routes if route]

    def prefix_loads(self, route):
        loads = [0]
        for node in route:
            loads.append(loads[-1] + self.demands[node])
        return loads

    def two_opt(self, route, routes):
        d = self.distance
        while len(route) >= 3:
            best = 0
            for i, a in enumerate(route[:-1]):
                self.check_time()
                previous = route[i - 1] if i else 0
                for j in range(i + 1, len(route)):
                    b = route[j]
                    following = route[j + 1] if j + 1 < len(route) else 0
                    delta = d[previous][b] + d[a][following] - d[previous][a] - d[b][following]
                    if delta < best:
                        best, first, last = delta, i, j
            if not best:
                return
            route[first:last + 1] = reversed(route[first:last + 1])
            self.remember(routes)

    def perturb(self, routes, iteration):
        """Remove a related group of customers and reinsert with regret-2."""
        anchor = self.rng.choice(self.nodes)
        size = min(len(self.nodes), self.rng.randint(8, max(12, len(self.nodes) // 9)))
        if iteration % 4:
            row = self.distance[anchor]
            removed = sorted(self.nodes, key=lambda node: row[node] * self.rng.uniform(.65, 1.45))[:size]
        else:
            removed = self.rng.sample(self.nodes, size)
        missing = set(removed)
        routes = [[node for node in route if node not in missing] for route in routes]
        loads = [sum(self.demands[node] for node in route) for route in routes]
        while removed:
            self.check_time()
            choice = None
            for node in removed:
                self.check_time()
                candidates = []
                for index, route in enumerate(routes):
                    if loads[index] + self.demands[node] <= self.capacity:
                        cost, position = self.insertion(node, route)
                        candidates.append((cost, index, position))
                if not candidates:
                    if self.fleet_limit is not None and len(routes) >= self.fleet_limit:
                        return None
                    candidates.append((2 * self.distance[0][node], len(routes), 0))
                candidates.sort()
                cost, index, position = candidates[0]
                regret = candidates[1][0] - cost if len(candidates) > 1 else 0
                priority = (len(candidates) == 1, regret, -cost)
                if choice is None or priority > choice[0]:
                    choice = priority, node, index, position
            _, node, index, position = choice
            if index == len(routes):
                routes.append([])
                loads.append(0)
            routes[index].insert(position, node)
            loads[index] += self.demands[node]
            removed.remove(node)
        return routes

    def run(self):
        self.prepare_distances()
        if not self.nodes:
            self.remember([])
            return
        if self.fleet_limit is None:
            self.remember([[node] for node in self.nodes])
            self.initial_cost = None
        self.prepare_candidates()
        start = self.construct(self.savings)
        if self.fleet_limit is None or len(start) <= self.fleet_limit:
            self.improve(start)
        else:
            for attempt in range(120):
                start = self.pack_fleet(randomized=attempt > 0)
                if start is not None:
                    self.improve(start)
                    break
        iteration = 0
        current = self.best
        while current is not None and len(self.nodes) > 2:
            self.check_time()
            iteration += 1
            if iteration % 9 == 0:
                current = self.best
            candidate = self.perturb(current, iteration)
            if candidate is not None:
                current = self.improve(candidate)


def solve(instance: Instance, *, capacity: int | None = None, fleet_limit: int | None = None,
          seconds: float = DEFAULT_SECONDS, seed: int = DEFAULT_SEED) -> Result:
    start = monotonic()
    capacity = instance.capacity if capacity is None else capacity
    if capacity < 1 or (fleet_limit is not None and fleet_limit < 1):
        raise ValueError("Capacity and optional fleet limit must be positive.")
    if not isfinite(seconds) or not 0 < seconds <= DEFAULT_SECONDS:
        raise ValueError("Optimization time must be greater than 0 and at most 30 seconds.")
    # Allow time to unwind from a deadline check and record the elapsed time.
    deadline = start + seconds - min(.08, seconds * .05)
    if max(instance.demands.values()) > capacity:
        return Result((), None, monotonic() - start, None, None, (), "infeasible",
                      ("A customer demand exceeds the vehicle capacity.",))
    if fleet_limit is not None and sum(instance.demands.values()) > capacity * fleet_limit:
        return Result((), None, monotonic() - start, None, None, (), "infeasible",
                      ("Total demand exceeds the combined capacity of the available fleet.",))
    search = Search(instance, capacity, fleet_limit, seed, start, deadline)
    try:
        search.run()
    except DeadlineReached:
        pass
    elapsed = monotonic() - start
    if search.best is None:
        return Result((), None, elapsed, None, None, (), "not_found")
    routes = tuple(tuple(search.ids[node] for node in (0, *route, 0)) for route in search.best)
    metrics, errors = validate(instance, routes, capacity, fleet_limit, search.best_cost)
    initial = search.initial_cost if search.initial_cost is not None else search.best_cost
    return Result(routes, search.best_cost, elapsed, search.best_at, initial, metrics,
                  "invalid" if errors else "feasible", errors)
