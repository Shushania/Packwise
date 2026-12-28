"""Exhaustive assignment. At most ten lines and exactly two stores."""
from dataclasses import dataclass
from itertools import product

from .catalog import Offer
from .search import Need


@dataclass(frozen=True)
class Line:
    need: Need
    offer: Offer
    packs: int

    @property
    def total(self):
        return self.packs * self.offer.price


@dataclass(frozen=True)
class Order:
    index: int
    lines: tuple[Line, ...]
    subtotal: int
    shipping: int


@dataclass(frozen=True)
class Plan:
    orders: tuple[Order, ...]

    @property
    def total(self):
        return sum(o.subtotal + o.shipping for o in self.orders)


def select(need, store):
    offer = store.offers.get(need.key)
    if not offer:
        return None
    size = 1 if need.packs else offer.size
    packs = (need.quantity + size - 1) // size
    return Line(need, offer, packs) if packs <= offer.stock else None


def optimize(needs, stores):
    """Return the lowest delivered total per feasible store combination and any gaps."""
    if not 1 <= len(needs) <= 10 or len(stores) != 2:
        raise ValueError("Expected 1–10 items and two stores")
    options = [[(i, line) for i, s in enumerate(stores) if (line := select(n, s))]
               for n in needs]
    missing = [n.key for n, rows in zip(needs, options) if not rows]
    if missing:
        return [], missing
    best = {}
    for assignment in product(*options):
        orders = []
        for i, store in enumerate(stores):
            lines = tuple(line for index, line in assignment if i == index)
            if not lines:
                continue
            subtotal = sum(line.total for line in lines)
            cost = store.shipping(subtotal)
            if cost is None:
                break
            orders.append(Order(i, lines, subtotal, cost))
        else:
            plan = Plan(tuple(orders))
            key = tuple(o.index for o in orders)
            if key not in best or plan.total < best[key].total:
                best[key] = plan
    return sorted(best.values(), key=lambda p: (p.total, len(p.orders))), []
