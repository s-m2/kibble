"""Bounded graph traversal over symbols and edges.

Traversals start from a symbol name and follow edges through the call/import/
inheritance graph. Breadth-first search with `max_depth` and `max_nodes` limits
prevents runaway queries on large graphs; `truncated` is set when limits are hit.

Direction conventions:

- `find_callers`: follows edges *toward* the root (who calls this symbol?).
- `get_dependencies`: follows edges *away* from the root (what does this symbol
  import or inherit from?).
- `impact_of_change`: follows edges both ways (who calls this symbol, and what
  does it call/import/inherit?).
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import PurePosixPath

from kibble_engine.store.base import Store
from kibble_engine.store.models import (
    CalleeRef,
    SymbolRef,
    TraversalEdge,
    TraversalNode,
    TraversalResult,
)

_ANON_RE = re.compile(r"^__anon_(\d+)_(\d+)_(.+)$")


def _display_symbol(sym: SymbolRef, *, include_anonymous: bool) -> SymbolRef:
    """Format synthetic `__anon_*` symbols into readable call-site labels."""
    if include_anonymous or not sym.name.startswith("__anon_"):
        return sym
    m = _ANON_RE.match(sym.name)
    if not m:
        return sym
    line, _col, label = m.groups()
    base = PurePosixPath(sym.file_path).name if sym.file_path else ""
    display = f"{label}@{base}:{line}" if base else f"{label}:{line}"
    return SymbolRef(sym.id, display, sym.kind, sym.file_path, sym.start_line, sym.end_line)


def _neighbor_name(neighbor: CalleeRef | SymbolRef | tuple[SymbolRef, str]) -> str:
    """Extract the symbol name from a CalleeRef, SymbolRef, or (SymbolRef, kind)."""
    if isinstance(neighbor, tuple):
        return neighbor[0].name
    if isinstance(neighbor, SymbolRef):
        return neighbor.name
    return neighbor.target.name if neighbor.target is not None else neighbor.target_name


def _neighbor_kind(neighbor: CalleeRef | SymbolRef | tuple[SymbolRef, str]) -> str:
    if isinstance(neighbor, tuple):
        return neighbor[1]
    if isinstance(neighbor, SymbolRef):
        return "calls"
    return neighbor.kind


def _neighbor_symbol(
    neighbor: CalleeRef | SymbolRef | tuple[SymbolRef, str], name: str
) -> SymbolRef:
    """Build a SymbolRef for a neighbor, falling back to a stub if unresolved."""
    if isinstance(neighbor, tuple):
        return neighbor[0]
    if isinstance(neighbor, SymbolRef):
        return neighbor
    if neighbor.target is not None:
        return neighbor.target
    return SymbolRef(-1, name, "", "", 0, 0)


def _node_key(sym: SymbolRef, raw_name: str) -> tuple[int, str]:
    return (sym.id, raw_name) if sym.id > 0 else (-1, raw_name)


def _bfs(
    store: Store,
    root_name: str,
    get_neighbors: Callable[
        [Store, str, int | None], Sequence[CalleeRef | SymbolRef | tuple[SymbolRef, str]]
    ],
    edge_kind_filter: set[str] | None = None,
    *,
    reverse: bool = False,
    include_anonymous: bool = False,
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """Bounded BFS over the symbol graph.

    `get_neighbors(store, name, symbol_id)` returns neighbors of `name`.
    `edge_kind_filter` restricts which edge kinds are followed.
    When `reverse` is True, neighbors are incoming callers/dependents, so
    emitted edges point from neighbor -> current symbol.
    """
    root = store.get_symbol_by_name(root_name)
    raw_root = root if root is not None else SymbolRef(-1, root_name, "", "", 0, 0)
    disp_root = _display_symbol(raw_root, include_anonymous=include_anonymous)
    root_key = _node_key(raw_root, root_name)

    symbol_by_key: dict[tuple[int, str], SymbolRef] = {root_key: disp_root}
    visited: dict[tuple[int, str], int] = {root_key: 0}
    nodes: list[TraversalNode] = [TraversalNode(symbol=disp_root, depth=0, via=None)]
    edges: list[TraversalEdge] = []
    seen_edges: set[tuple[int, str, int, str, str]] = set()
    queue: deque[tuple[str, int | None, int]] = deque(
        [(root_name, raw_root.id if raw_root.id > 0 else None, 0)]
    )
    truncated = False

    while queue:
        name, sym_id, depth = queue.popleft()
        if depth >= max_depth:
            truncated = True
            continue

        cur_key = (sym_id if sym_id is not None else -1, name)
        source_symbol = symbol_by_key[cur_key]
        neighbors = get_neighbors(store, name, sym_id)

        for neighbor in neighbors:
            neighbor_name = _neighbor_name(neighbor)
            edge_kind = _neighbor_kind(neighbor)

            if edge_kind_filter is not None and edge_kind not in edge_kind_filter:
                continue

            raw_target = _neighbor_symbol(neighbor, neighbor_name)
            target_symbol = _display_symbol(
                raw_target,
                include_anonymous=include_anonymous,
            )
            src, dst = (target_symbol, source_symbol) if reverse else (source_symbol, target_symbol)
            edge_key = (src.id, src.name, dst.id, dst.name, edge_kind)
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                edges.append(TraversalEdge(source=src, target=dst, kind=edge_kind))

            n_key = _node_key(raw_target, neighbor_name)
            if n_key not in visited:
                if len(nodes) - 1 >= max_nodes:
                    truncated = True
                    continue
                visited[n_key] = depth + 1
                symbol_by_key[n_key] = target_symbol
                nodes.append(TraversalNode(symbol=target_symbol, depth=depth + 1, via=edge_kind))
                if raw_target.id > 0:
                    queue.append((neighbor_name, raw_target.id, depth + 1))

    return TraversalResult(
        root=disp_root,
        nodes=nodes,
        edges=edges,
        truncated=truncated,
        max_depth=max_depth,
        max_nodes=max_nodes,
    )


def find_callers(
    store: Store,
    symbol: str,
    *,
    include_anonymous: bool = False,
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """Transitive callers of `symbol` (who calls or references it, and who calls them).

    Follows incoming `calls` and `references` edges up to `max_depth` hops.
    """
    return _bfs(
        store,
        symbol,
        lambda s, name, sym_id: s.get_incoming_edges(name, target_id=sym_id),
        edge_kind_filter={"calls", "references"},
        reverse=True,
        include_anonymous=include_anonymous,
        max_depth=max_depth,
        max_nodes=max_nodes,
    )


def get_dependencies(
    store: Store,
    symbol: str,
    *,
    include_anonymous: bool = False,
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """Transitive dependencies of `symbol` (what it imports/inherits from).

    Follows outgoing edges of kind `imports` or `inherits` only.
    """
    return _bfs(
        store,
        symbol,
        lambda s, name, sym_id: s.get_outgoing(name, source_id=sym_id),
        edge_kind_filter={"imports", "inherits"},
        include_anonymous=include_anonymous,
        max_depth=max_depth,
        max_nodes=max_nodes,
    )


def impact_of_change(
    store: Store,
    symbol: str,
    *,
    include_anonymous: bool = False,
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """All symbols affected by changing `symbol` (callers + dependents).

    Follows incoming edges (who depends on `symbol`) and outgoing edges
    (what `symbol` calls/imports/inherits) independently without cross-bouncing,
    up to `max_depth` hops and `max_nodes` visited symbols.
    """
    root = store.get_symbol_by_name(symbol)
    raw_root = root if root is not None else SymbolRef(-1, symbol, "", "", 0, 0)
    disp_root = _display_symbol(raw_root, include_anonymous=include_anonymous)
    root_key = _node_key(raw_root, symbol)
    root_id = raw_root.id if raw_root.id > 0 else None

    symbol_by_key: dict[tuple[int, str], SymbolRef] = {root_key: disp_root}
    visited_depth: dict[tuple[int, str], int] = {root_key: 0}
    seen_dirs: set[tuple[tuple[int, str], str]] = {(root_key, "in"), (root_key, "out")}
    nodes: list[TraversalNode] = [TraversalNode(symbol=disp_root, depth=0, via=None)]
    edges: list[TraversalEdge] = []
    seen_edges: set[tuple[int, str, int, str, str]] = set()
    queue: deque[tuple[str, int | None, int, str]] = deque(
        [(symbol, root_id, 0, "in"), (symbol, root_id, 0, "out")]
    )
    truncated = False

    while queue:
        name, sym_id, depth, direction = queue.popleft()
        if depth >= max_depth:
            truncated = True
            continue

        cur_key = (sym_id if sym_id is not None else -1, name)
        current_symbol = symbol_by_key[cur_key]
        neighbors: Sequence[CalleeRef | SymbolRef | tuple[SymbolRef, str]] = (
            store.get_incoming_edges(name, target_id=sym_id)
            if direction == "in"
            else store.get_outgoing(name, source_id=sym_id)
        )

        for neighbor in neighbors:
            neighbor_name = _neighbor_name(neighbor)
            edge_kind = _neighbor_kind(neighbor)
            raw_neighbor = _neighbor_symbol(neighbor, neighbor_name)
            neighbor_symbol = _display_symbol(
                raw_neighbor,
                include_anonymous=include_anonymous,
            )

            if direction == "in":
                src, dst = neighbor_symbol, current_symbol
            else:
                src, dst = current_symbol, neighbor_symbol

            edge_key = (src.id, src.name, dst.id, dst.name, edge_kind)
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                edges.append(TraversalEdge(source=src, target=dst, kind=edge_kind))

            n_key = _node_key(raw_neighbor, neighbor_name)
            if n_key not in visited_depth:
                if len(nodes) - 1 >= max_nodes:
                    truncated = True
                    continue
                visited_depth[n_key] = depth + 1
                symbol_by_key[n_key] = neighbor_symbol
                nodes.append(TraversalNode(symbol=neighbor_symbol, depth=depth + 1, via=edge_kind))

            if (n_key, direction) not in seen_dirs and n_key in visited_depth:
                seen_dirs.add((n_key, direction))
                if raw_neighbor.id > 0:
                    queue.append((neighbor_name, raw_neighbor.id, depth + 1, direction))

    return TraversalResult(
        root=disp_root,
        nodes=nodes,
        edges=edges,
        truncated=truncated,
        max_depth=max_depth,
        max_nodes=max_nodes,
    )
