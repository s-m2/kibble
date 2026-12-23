"""Graph traversal tests using a real SQLite store.

Tests find_callers, get_dependencies, impact_of_change with bounded BFS,
truncation, unresolved edges, and missing root symbols.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from kibble_engine.store.models import (
    EdgeRecord,
    FileRecord,
    SymbolRecord,
)
from kibble_engine.store.sqlite import SqliteStore

DIM = 4
EMBEDDER = "test-embedder"


def _vec0_available() -> bool:
    try:
        import sqlite_vec
    except ImportError:
        return False
    conn = sqlite3.connect(":memory:")
    try:
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
    except (AttributeError, sqlite3.Error):
        return False
    finally:
        conn.close()
    return True


@pytest.fixture(params=["python", "vec0"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[SqliteStore]:
    backend = request.param
    if backend == "vec0" and not _vec0_available():
        pytest.skip("sqlite-vec extension not loadable here")
    s = SqliteStore.open(
        tmp_path / "index.db", embedder_id=EMBEDDER, embed_dim=DIM, vector_backend=backend
    )
    yield s
    s.close()


def _setup_graph(store: SqliteStore) -> None:
    """Build a small call/import/inheritance graph across three files.

    Graph:
      a.ts:  handler -> calls validate, calls log
             handler -> imports fs
      b.ts:  validate -> calls sanitize
      c.ts:  sanitize -> (no outgoing)
      d.ts:  class Service extends Base
             Service -> imports config
    """
    store.replace_file(
        FileRecord("a.ts", "h1", 1, 10, "ts", ""),
        [],
        [
            SymbolRecord("handler", "function", 1, 5, None),
            SymbolRecord("fs", "variable", 10, 10, None),
        ],
        [
            EdgeRecord(0, "calls", "validate"),
            EdgeRecord(0, "calls", "log"),
            EdgeRecord(0, "imports", "fs"),
        ],
    )
    store.replace_file(
        FileRecord("b.ts", "h2", 1, 10, "ts", ""),
        [],
        [SymbolRecord("validate", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "sanitize")],
    )
    store.replace_file(
        FileRecord("c.ts", "h3", 1, 10, "ts", ""),
        [],
        [SymbolRecord("sanitize", "function", 1, 5, None)],
        [],
    )
    store.replace_file(
        FileRecord("d.ts", "h4", 1, 10, "ts", ""),
        [],
        [
            SymbolRecord("Service", "class", 1, 5, None),
            SymbolRecord("Base", "class", 10, 10, None),
            SymbolRecord("config", "variable", 20, 20, None),
        ],
        [
            EdgeRecord(0, "inherits", "Base"),
            EdgeRecord(0, "imports", "config"),
        ],
    )
    store.resolve_edges()


# ----------------------------------------------------------------- find_callers


def test_find_callers_direct(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "validate")
    assert result.root.name == "validate"
    caller_names = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert caller_names == {"handler"}
    assert not result.truncated


def test_find_callers_transitive(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "sanitize")
    names_by_depth = {n.symbol.name: n.depth for n in result.nodes if n.depth > 0}
    assert names_by_depth == {"validate": 1, "handler": 2}
    assert not result.truncated


def test_find_callers_nonexistent_root(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "doesNotExist")
    assert result.root.name == "doesNotExist"
    assert len(result.nodes) == 1  # only the root
    assert result.edges == []
    assert not result.truncated


# ------------------------------------------------------------ get_dependencies


def test_get_dependencies_imports_and_inherits(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import get_dependencies

    result = get_dependencies(store, "handler")
    dep_names = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert dep_names == {"fs"}
    assert not result.truncated


def test_get_dependencies_inherits(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import get_dependencies

    result = get_dependencies(store, "Service")
    dep_names = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert dep_names == {"Base", "config"}
    assert not result.truncated


def test_get_dependencies_excludes_calls(store: SqliteStore) -> None:
    """get_dependencies should NOT follow `calls` edges."""
    _setup_graph(store)
    from kibble_engine.core.graph import get_dependencies

    result = get_dependencies(store, "handler")
    # handler calls validate and log, but those are `calls` edges, not imports/inherits
    assert "validate" not in {n.symbol.name for n in result.nodes}
    assert "log" not in {n.symbol.name for n in result.nodes}


# ----------------------------------------------------------- impact_of_change


def test_impact_of_change_all_outgoing(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import impact_of_change

    result = impact_of_change(store, "handler")
    affected = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert affected == {"validate", "log", "fs", "sanitize"}
    assert not result.truncated


def test_impact_of_change_transitive(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import impact_of_change

    result = impact_of_change(store, "handler")
    # handler -> validate -> sanitize (transitive)
    names_by_depth = {n.symbol.name: n.depth for n in result.nodes if n.depth > 0}
    assert names_by_depth.get("validate") == 1
    assert names_by_depth.get("sanitize") == 2
    assert not result.truncated


# ----------------------------------------------------------------- truncation


def test_max_depth_limits_traversal(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "sanitize", max_depth=1)
    # depth 0: sanitize, depth 1: validate. handler at depth 2 is excluded.
    names_by_depth = {n.symbol.name: n.depth for n in result.nodes if n.depth > 0}
    assert names_by_depth == {"validate": 1}
    assert result.truncated


def test_max_nodes_limits_traversal(store: SqliteStore) -> None:
    _setup_graph(store)
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "sanitize", max_nodes=1)
    # root + max_nodes non-root nodes = 2 total. handler at depth 2 is excluded.
    assert len(result.nodes) <= 2
    names_by_depth = {n.symbol.name: n.depth for n in result.nodes if n.depth > 0}
    assert names_by_depth == {"validate": 1}
    assert result.truncated


# ------------------------------------------------------------- unresolved edges


def test_unresolved_edge_target(store: SqliteStore) -> None:
    """Edges to symbols not in the symbols table still produce traversal nodes."""
    store.replace_file(
        FileRecord("x.ts", "h1", 1, 10, "ts", ""),
        [],
        [SymbolRecord("caller", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "missingSymbol")],
    )
    store.resolve_edges()

    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "missingSymbol")
    # caller calls missingSymbol, so caller is a caller of missingSymbol
    assert len(result.nodes) == 2  # root + caller
    caller_names = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert caller_names == {"caller"}
    assert not result.truncated

    from kibble_engine.core.graph import impact_of_change

    result = impact_of_change(store, "caller")
    affected = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert affected == {"missingSymbol"}
    assert not result.truncated


# ------------------------------------------------------------------ edge records


def test_traversal_edge_kinds(store: SqliteStore) -> None:
    """Edges in the result carry the correct kind."""
    _setup_graph(store)
    from kibble_engine.core.graph import impact_of_change

    result = impact_of_change(store, "handler")
    call_edges = {e.kind for e in result.edges if e.target.name == "validate"}
    assert call_edges == {"calls"}
    import_edges = {e.kind for e in result.edges if e.target.name == "fs"}
    assert import_edges == {"imports"}


def test_find_callers_edge_direction(store: SqliteStore) -> None:
    """find_callers edges point from caller -> callee."""
    _setup_graph(store)
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "validate")
    assert [(e.source.name, e.kind, e.target.name) for e in result.edges] == [
        ("handler", "calls", "validate")
    ]


def test_impact_of_change_includes_incoming_callers(store: SqliteStore) -> None:
    """impact_of_change finds callers affected by changing a leaf or intermediate symbol."""
    _setup_graph(store)
    from kibble_engine.core.graph import impact_of_change

    leaf_impact = impact_of_change(store, "sanitize")
    assert {n.symbol.name: n.depth for n in leaf_impact.nodes if n.depth > 0} == {
        "validate": 1,
        "handler": 2,
    }
    assert {(e.source.name, e.target.name) for e in leaf_impact.edges} == {
        ("validate", "sanitize"),
        ("handler", "validate"),
    }


def test_impact_of_change_does_not_cross_bounce_directions(store: SqliteStore) -> None:
    """Outgoing dependencies of root should not pull in unrelated callers of those deps."""
    _setup_graph(store)
    store.replace_file(
        FileRecord("other.ts", "h5", 1, 10, "ts", ""),
        [],
        [SymbolRecord("otherCaller", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "validate")],
    )
    store.resolve_edges()
    from kibble_engine.core.graph import impact_of_change

    result = impact_of_change(store, "handler")
    names = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert "otherCaller" not in names
    assert names == {"validate", "log", "fs", "sanitize"}


def test_find_callers_follows_references_and_ignores_imports(store: SqliteStore) -> None:
    """find_callers includes `calls` and `references` but excludes `imports`/`inherits`."""
    store.replace_file(
        FileRecord("routes.js", "h1", 1, 20, "javascript", ""),
        [],
        [
            SymbolRecord("authenticateToken", "function", 1, 3, None),
            SymbolRecord("__anon_10_1_router_use", "function", 10, 10, None),
            SymbolRecord("helper", "function", 12, 15, None),
        ],
        [
            EdgeRecord(1, "references", "authenticateToken"),
            EdgeRecord(2, "imports", "authenticateToken"),
        ],
    )
    store.resolve_edges()
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "authenticateToken")
    names = {n.symbol.name for n in result.nodes if n.depth > 0}
    assert names == {"router_use@routes.js:10"}
    assert "helper" not in names

    raw = find_callers(store, "authenticateToken", include_anonymous=True)
    raw_names = {n.symbol.name for n in raw.nodes if n.depth > 0}
    assert raw_names == {"__anon_10_1_router_use"}


def test_find_callers_does_not_cross_languages_or_collide_same_line_anon(
    store: SqliteStore,
) -> None:
    """Resolved target_id scopes incoming edges and distinct __anon_* ids do not collide."""
    store.replace_file(
        FileRecord("src/index.ts", "h1", 1, 10, "typescript", ""),
        [],
        [SymbolRecord("tsMain", "function", 1, 5, None)],
    )
    store.replace_file(
        FileRecord("src/a.js", "h2", 1, 10, "javascript", ""),
        [],
        [SymbolRecord("__anon_10_1_beforeAll", "function", 10, 10, None)],
        [EdgeRecord(0, "calls", "tsMain")],
    )
    store.replace_file(
        FileRecord("src/b.js", "h3", 1, 10, "javascript", ""),
        [],
        [SymbolRecord("__anon_10_1_beforeAll", "function", 10, 10, None)],
        [EdgeRecord(0, "calls", "tsMain")],
    )
    store.replace_file(
        FileRecord("cli.py", "h4", 1, 10, "python", ""),
        [],
        [SymbolRecord("pyCaller", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "tsMain")],
    )
    store.resolve_edges()
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "tsMain")
    caller_files = {n.symbol.file_path for n in result.nodes if n.depth > 0}
    assert caller_files == {"src/a.js", "src/b.js"}
    assert "cli.py" not in caller_files


def test_impact_does_not_expand_unresolved_stub_across_languages(store: SqliteStore) -> None:
    """An unresolved leaf call (`JSON.parse`) must not expand into another language's `parse`."""
    store.replace_file(
        FileRecord("launcher.ts", "h1", 1, 10, "typescript", ""),
        [],
        [SymbolRecord("parseLine", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "parse")],
    )
    store.replace_file(
        FileRecord("test_core.py", "h2", 1, 10, "python", "test"),
        [],
        [SymbolRecord("parse", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "pyHelper")],
    )
    store.resolve_edges()
    from kibble_engine.core.graph import impact_of_change

    result = impact_of_change(store, "parseLine")
    names = {n.symbol.name for n in result.nodes}
    assert "pyHelper" not in names
    assert "parse" in names


def test_find_callers_ranks_non_test_files_before_tests(store: SqliteStore) -> None:
    """Production callers appear before test-tagged callers even if path sorts later."""
    store.replace_file(
        FileRecord("a_tests.py", "h1", 1, 10, "python", "test"),
        [],
        [SymbolRecord("test_fn", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "target")],
    )
    store.replace_file(
        FileRecord("z_app.py", "h2", 1, 10, "python", ""),
        [],
        [SymbolRecord("prod_fn", "function", 1, 5, None)],
        [EdgeRecord(0, "calls", "target")],
    )
    store.replace_file(
        FileRecord("core.py", "h3", 1, 10, "python", ""),
        [],
        [SymbolRecord("target", "function", 1, 5, None)],
    )
    store.resolve_edges()
    from kibble_engine.core.graph import find_callers

    result = find_callers(store, "target")
    callers = [n.symbol.name for n in result.nodes if n.depth > 0]
    assert callers == ["prod_fn", "test_fn"]
