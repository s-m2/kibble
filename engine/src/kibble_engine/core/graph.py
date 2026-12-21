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

from collections import deque
from collections.abc import Callable, Sequence

from kibble_engine.store.base import Store
from kibble_engine.store.models import (
    CalleeRef,
    SymbolRef,
    TraversalEdge,
    TraversalNode,
    TraversalResult,
)


def _neighbor_name(neighbor: CalleeRef | SymbolRef) -> str:
    """Extract the symbol name from a CalleeRef or SymbolRef."""
    if isinstance(neighbor, SymbolRef):
        return neighbor.name
    return neighbor.target.name if neighbor.target is not None else neighbor.target_name


def _neighbor_symbol(neighbor: CalleeRef | SymbolRef, name: str) -> SymbolRef:
    """Build a SymbolRef for a neighbor, falling back to a stub if unresolved."""
    if isinstance(neighbor, SymbolRef):
        return neighbor
    if neighbor.target is not None:
        return neighbor.target
    return SymbolRef(-1, name, "", "", 0, 0)


def _bfs(
    store: Store,
    root_name: str,
    get_neighbors: Callable[[Store, str], Sequence[CalleeRef | SymbolRef]],
    edge_kind_filter: set[str] | None = None,
    *,
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """Bounded BFS over the symbol graph.

    `get_neighbors(store, name)` returns neighbors of `name`.
    `edge_kind_filter` restricts which edge kinds are followed.
    """
    root = store.get_symbol_by_name(root_name)
    root_symbol = root if root is not None else SymbolRef(-1, root_name, "", "", 0, 0)

    symbol_by_name: dict[str, SymbolRef] = {root_name: root_symbol}
    visited: dict[str, int] = {root_name: 0}
    nodes: list[TraversalNode] = [TraversalNode(symbol=root_symbol, depth=0, via=None)]
    edges: list[TraversalEdge] = []
    queue: deque[tuple[str, int]] = deque([(root_name, 0)])
    truncated = False

    while queue:
        name, depth = queue.popleft()
        if depth >= max_depth:
            truncated = True
            continue

        source_symbol = symbol_by_name[name]
        neighbors = get_neighbors(store, name)

        for neighbor in neighbors:
            neighbor_name = _neighbor_name(neighbor)

            # Determine edge kind
            if isinstance(neighbor, SymbolRef):
                edge_kind = "calls"
            else:
                edge_kind = neighbor.kind

            if edge_kind_filter is not None and edge_kind not in edge_kind_filter:
                continue

            target_symbol = _neighbor_symbol(neighbor, neighbor_name)
            edges.append(TraversalEdge(source=source_symbol, target=target_symbol, kind=edge_kind))

            if neighbor_name not in visited:
                if len(nodes) - 1 >= max_nodes:
                    truncated = True
                    continue
                visited[neighbor_name] = depth + 1
                symbol_by_name[neighbor_name] = target_symbol
                nodes.append(TraversalNode(symbol=target_symbol, depth=depth + 1, via=edge_kind))
                queue.append((neighbor_name, depth + 1))

    return TraversalResult(
        root=root_symbol,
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
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """Transitive callers of `symbol` (who calls it, and who calls them).

    Follows incoming edges (any kind) up to `max_depth` hops.
    """
    return _bfs(
        store,
        symbol,
        lambda s, name: s.get_incoming(name),
        max_depth=max_depth,
        max_nodes=max_nodes,
    )


def get_dependencies(
    store: Store,
    symbol: str,
    *,
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """Transitive dependencies of `symbol` (what it imports/inherits from).

    Follows outgoing edges of kind `imports` or `inherits` only.
    """
    return _bfs(
        store,
        symbol,
        lambda s, name: s.get_outgoing(name),
        edge_kind_filter={"imports", "inherits"},
        max_depth=max_depth,
        max_nodes=max_nodes,
    )


def impact_of_change(
    store: Store,
    symbol: str,
    *,
    max_depth: int = 3,
    max_nodes: int = 100,
) -> TraversalResult:
    """All symbols affected by changing `symbol` (callers + dependents).

    Follows outgoing edges of any kind up to `max_depth` hops.
    """
    return _bfs(
        store,
        symbol,
        lambda s, name: s.get_outgoing(name),
        max_depth=max_depth,
        max_nodes=max_nodes,
    )
