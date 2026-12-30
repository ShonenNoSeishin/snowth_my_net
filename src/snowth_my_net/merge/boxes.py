"""A drawing made of boxes that hold cards: networks and their hosts, applications and their
services, hosts and their containers. Deterministic: same content, same drawing.

The layout is the one of a wall of folders: each box is a grid of its cards, about twice as wide
as it is high, and the boxes are set on shelves, those that are linked first.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

CARD_W, CARD_H = 156, 42
GAP, PAD, HEAD = 10, 14, 46              # between cards, inside a box, its title
WIDE = 30                                # between cards when arrows go from one to another
BETWEEN = 48                             # between two boxes: room for the lines
MAX_CARDS = 60                           # in one box; the rest is counted on a last card


@dataclass
class Card:
    id: str
    label: str
    sub: str = ""
    kind: str = ""                       # a CSS class: a device type, "off", "more"
    href: str = ""
    weight: int = 0                      # kept first when a box holds too many
    x: float = 0                         # top left corner
    y: float = 0


@dataclass
class Box:
    id: str
    title: str
    sub: str = ""
    kind: str = ""
    cards: list[Card] = field(default_factory=list)
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0


@dataclass
class Edge:
    a: str
    b: str
    label: str = ""
    kind: str = ""                       # "route" (one device), "path" or "hub"


@dataclass
class Drawing:
    boxes: list[Box]
    edges: list[Edge]
    width: float = 0
    height: float = 0


def _shelves(boxes: list[Box], width: float) -> tuple[float, float]:
    """Set the boxes side by side, a new shelf when one is full; the size of the whole."""
    x = y = high = right = 0.0
    for box in boxes:
        if x and x + box.w > width:
            x, y, high = 0.0, y + high + BETWEEN, 0.0
        box.x, box.y = x, y
        x += box.w + BETWEEN
        high, right = max(high, box.h), max(right, box.x + box.w)
    return right, y + high


def place(boxes: list[Box], edges: list[Edge], more: str = "+{count}",
          more_href: str = "", limit: int = MAX_CARDS) -> Drawing:
    """Give every box and card its place; drop the lines whose end is not drawn."""
    there = {c.id for box in boxes for c in box.cards}
    linked = {end for e in edges if e.a in there and e.b in there for end in (e.a, e.b)}
    inside = {frozenset((e.a, e.b)) for e in edges}
    for box in boxes:
        box.cards.sort(key=lambda c: (c.id not in linked, -c.weight, c.label.casefold(), c.id))
        if len(box.cards) > limit:
            left = len(box.cards) - limit + 1
            box.cards = [*box.cards[:limit - 1],
                         Card(f"{box.id}+", more.format(count=left), "", "more", more_href)]
        ids = {c.id for c in box.cards}
        gap = WIDE if any(pair <= ids and len(pair) == 2 for pair in inside) else GAP
        columns = max(1, math.ceil(math.sqrt(len(box.cards) * 0.6)))
        rows = max(1, math.ceil(len(box.cards) / columns))
        columns = max(columns, 2 if len(box.title) > 18 else 1)
        box.w = 2 * PAD + columns * CARD_W + (columns - 1) * gap
        box.h = HEAD + PAD + rows * CARD_H + (rows - 1) * gap
        for i, card in enumerate(box.cards):
            card.x = PAD + (i % columns) * (CARD_W + gap)
            card.y = HEAD + (i // columns) * (CARD_H + gap)
    joined = {c.id: b.id for b in boxes for c in b.cards}
    kept = [e for e in edges if e.a in joined and e.b in joined and e.a != e.b]
    busy = {joined[end] for e in kept for end in (e.a, e.b)}
    boxes.sort(key=lambda b: (b.id not in busy, -b.h, b.title.casefold(), b.id))
    # The shelf width that lets a screen (twice as wide as high) show the whole the largest.
    widest = max((b.w for b in boxes), default=0)
    total = sum(b.w + BETWEEN for b in boxes)
    tries = [widest + (total - widest) * i / 40 for i in range(41)]
    shelf = min(tries, key=lambda width: (lambda w, h: max(w / 2, h))(*_shelves(boxes, width)))
    _shelves(boxes, shelf)
    for box in boxes:
        for card in box.cards:
            card.x += box.x
            card.y += box.y
    return Drawing(boxes, kept, max((b.x + b.w for b in boxes), default=0),
                   max((b.y + b.h for b in boxes), default=0))


def ends(a: Card, b: Card) -> tuple[float, float, float, float]:
    """Where the line between two cards leaves one and reaches the other: on their edges."""
    ax, ay = a.x + CARD_W / 2, a.y + CARD_H / 2
    bx, by = b.x + CARD_W / 2, b.y + CARD_H / 2
    dx, dy = bx - ax, by - ay
    reach = min((CARD_W / 2) / abs(dx) if dx else math.inf,
                (CARD_H / 2) / abs(dy) if dy else math.inf)
    reach = min(reach, 0.5)
    return ax + dx * reach, ay + dy * reach, bx - dx * reach, by - dy * reach
