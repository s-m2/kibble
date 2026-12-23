"""Graph edge extraction tested with hand-built syntax trees (no tree-sitter needed).

Covers calls and inheritance edges for TypeScript and Python, plus resolution of
edge source names to symbol indices in ParsedFile.edges.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from kibble_engine.parsing.chunker import chunk_tree
from kibble_engine.parsing.languages import LANGUAGES
from kibble_engine.parsing.models import ParsedFile
from kibble_engine.store.models import EdgeRecord

TS = next(spec for spec in LANGUAGES if spec.name == "typescript")
PY = next(spec for spec in LANGUAGES if spec.name == "python")


@dataclass
class FakeNode:
    type: str
    start_byte: int
    end_byte: int
    children: list[FakeNode] = field(default_factory=list)
    fields: dict[str, FakeNode] = field(default_factory=dict)
    has_error: bool = False

    def child_by_field_name(self, name: str) -> FakeNode | None:
        return self.fields.get(name)


@dataclass
class T:
    """Tree spec: node type, its exact source text, children, and field->child-index."""

    type: str
    text: str
    kids: tuple[T, ...] = ()
    fields: dict[str, int] = field(default_factory=dict)


def tree(type_: str, text: str, *kids: T, **fields: int) -> T:
    return T(type_, text, kids, dict(fields))


def build(source: bytes, spec: T, lo: int, hi: int) -> FakeNode:
    start = source.index(spec.text.encode(), lo, hi)
    end = start + len(spec.text.encode())
    node = FakeNode(spec.type, start, end)
    pos = start
    for kid in spec.kids:
        child = build(source, kid, pos, end)
        node.children.append(child)
        pos = child.end_byte
    node.fields = {name: node.children[i] for name, i in spec.fields.items()}
    return node


def parse_ts(source: str, *tops: T, path: str = "src/a.ts", **options: Any) -> ParsedFile:
    data = source.encode()
    root = FakeNode("program", 0, len(data))
    pos = 0
    for top in tops:
        node = build(data, top, pos, len(data))
        root.children.append(node)
        pos = node.end_byte
    return chunk_tree(root, data, TS, path, **options)


def parse_py(source: str, *tops: T, path: str = "src/a.py", **options: Any) -> ParsedFile:
    data = source.encode()
    root = FakeNode("module", 0, len(data))
    pos = 0
    for top in tops:
        node = build(data, top, pos, len(data))
        root.children.append(node)
        pos = node.end_byte
    return chunk_tree(root, data, PY, path, **options)


def call_expr_node(name: str) -> T:
    """A call_expression: `name()`"""
    return tree(
        "call_expression",
        f"{name}()",
        tree("identifier", name),
        function=0,
    )


def py_call_node(name: str) -> T:
    """A Python call node: `name()`"""
    return tree(
        "call",
        f"{name}()",
        tree("identifier", name),
        function=0,
    )


# ---------------------------------------------------------------- TS calls


def test_ts_function_call_edge() -> None:
    src = "function foo() {\n  bar();\n}\n"
    fn = tree(
        "function_declaration",
        src.strip(),
        tree("function", "function"),
        tree("identifier", "foo"),
        tree("formal_parameters", "()"),
        tree(
            "statement_block",
            "{\n  bar();\n}",
            tree("{", "{"),
            tree(
                "expression_statement",
                "bar();",
                call_expr_node("bar"),
            ),
            tree("}", "}"),
        ),
        name=1,
        body=3,
    )
    parsed = parse_ts(src, fn)
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert edges == [(0, "calls", "bar")]
    assert [s.name for s in parsed.symbols] == ["foo"]


def test_ts_method_call_edge() -> None:
    src = "class A {\n  foo() {\n    bar();\n  }\n}\n"
    method = tree(
        "method_definition",
        "foo() {\n    bar();\n  }",
        tree("property_identifier", "foo"),
        tree(
            "statement_block",
            "{\n    bar();\n  }",
            tree("{", "{"),
            tree(
                "expression_statement",
                "bar();",
                call_expr_node("bar"),
            ),
            tree("}", "}"),
        ),
        name=0,
        body=1,
    )
    cls = tree(
        "class_declaration",
        "class A {\n  foo() {\n    bar();\n  }\n}",
        tree("class", "class"),
        tree("type_identifier", "A"),
        tree(
            "class_body",
            "{\n  foo() {\n    bar();\n  }\n}",
            tree("{", "{"),
            method,
            tree("}", "}"),
        ),
        name=1,
        body=2,
    )
    parsed = parse_ts(src, cls)
    # Symbols: A (class, index 0), foo (method, index 1)
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert edges == [(1, "calls", "bar")]
    assert [s.name for s in parsed.symbols] == ["A", "foo"]


def test_ts_class_inheritance_edge() -> None:
    src = "class A extends B implements C, D {\n}\n"
    heritage = tree(
        "class_heritage",
        "extends B implements C, D",
        tree("type_identifier", "B"),
        tree("type_identifier", "C"),
        tree("type_identifier", "D"),
    )
    cls = tree(
        "class_declaration",
        "class A extends B implements C, D {\n}",
        tree("class", "class"),
        tree("type_identifier", "A"),
        heritage,
        tree("class_body", "{\n}", tree("{", "{"), tree("}", "}")),
        name=1,
        body=2,
    )
    parsed = parse_ts(src, cls)
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert edges == [(0, "inherits", "B"), (0, "inherits", "C"), (0, "inherits", "D")]
    assert [s.name for s in parsed.symbols] == ["A"]


def test_ts_nested_definitions_do_not_double_count() -> None:
    """Edges from a nested function's body are not attributed to the outer function.

    Nested functions inside other functions are not separate units in v1
    (existing chunker limitation), so the outer function should not pick up
    calls from the nested function's body.
    """
    src = "function outer() {\n  function inner() {\n    bar();\n  }\n}\n"
    inner_fn = tree(
        "function_declaration",
        "function inner() {\n    bar();\n  }",
        tree("function", "function"),
        tree("identifier", "inner"),
        tree("formal_parameters", "()"),
        tree(
            "statement_block",
            "{\n    bar();\n  }",
            tree("{", "{"),
            tree(
                "expression_statement",
                "bar();",
                call_expr_node("bar"),
            ),
            tree("}", "}"),
        ),
        name=1,
        body=3,
    )
    outer_fn = tree(
        "function_declaration",
        src.strip(),
        tree("function", "function"),
        tree("identifier", "outer"),
        tree("formal_parameters", "()"),
        tree(
            "statement_block",
            "{\n  function inner() {\n    bar();\n  }\n}",
            tree("{", "{"),
            inner_fn,
            tree("}", "}"),
        ),
        name=1,
        body=3,
    )
    parsed = parse_ts(src, outer_fn)
    # Outer function's body skips nested function_definition when looking for calls;
    # inner function is not a separate unit. No edges should be found.
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert edges == []


# ---------------------------------------------------------------- Python calls


def test_py_function_call_edge() -> None:
    src = "def foo():\n    bar()\n"
    fn = tree(
        "function_definition",
        src.strip(),
        tree("function", "def"),
        tree("identifier", "foo"),
        tree("parameters", "()"),
        tree(
            "block",
            "    bar()",
            tree("expression_statement", "bar()", py_call_node("bar")),
        ),
        name=1,
        body=3,
    )
    parsed = parse_py(src, fn)
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert edges == [(0, "calls", "bar")]
    assert [s.name for s in parsed.symbols] == ["foo"]


def test_py_class_inheritance_edge() -> None:
    src = "class A(Base):\n    pass\n"
    bases = tree("bases", "Base", tree("identifier", "Base"))
    cls = tree(
        "class_definition",
        "class A(Base):\n    pass",
        tree("class", "class"),
        tree("identifier", "A"),
        bases,
        tree("block", "    pass"),
        name=1,
        body=3,
        bases=2,
    )
    parsed = parse_py(src, cls)
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert edges == [(0, "inherits", "Base")]
    assert [s.name for s in parsed.symbols] == ["A"]


def test_py_small_class_method_call_edges() -> None:
    """Calls inside methods of a small class (fits in max_chars) are collected."""
    src = "class A:\n    def foo(self):\n        bar()\n"
    method_fn = tree(
        "function_definition",
        "def foo(self):\n        bar()",
        tree("function", "def"),
        tree("identifier", "foo"),
        tree("parameters", "(self)"),
        tree(
            "block",
            "        bar()",
            tree("expression_statement", "bar()", py_call_node("bar")),
        ),
        name=1,
        body=3,
    )
    cls = tree(
        "class_definition",
        "class A:\n    def foo(self):\n        bar()",
        tree("class", "class"),
        tree("identifier", "A"),
        tree(
            "block",
            "    def foo(self):\n        bar()",
            method_fn,
        ),
        name=1,
        body=2,
    )
    parsed = parse_py(src, cls, max_chars=1000)
    # Symbols: A (class, index 0), foo (method, index 1)
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert (1, "calls", "bar") in edges
    assert [s.name for s in parsed.symbols] == ["A", "foo"]


# ---------------------------------------------------------------- resolution


def test_edges_resolve_to_symbol_indices() -> None:
    """Edge source_index must be the position in ParsedFile.symbols."""
    src = "function foo() {\n  bar();\n}\nfunction baz() {\n  qux();\n}\n"
    fn1 = tree(
        "function_declaration",
        "function foo() {\n  bar();\n}",
        tree("function", "function"),
        tree("identifier", "foo"),
        tree("formal_parameters", "()"),
        tree(
            "statement_block",
            "{\n  bar();\n}",
            tree("{", "{"),
            tree(
                "expression_statement",
                "bar();",
                call_expr_node("bar"),
            ),
            tree("}", "}"),
        ),
        name=1,
        body=3,
    )
    fn2 = tree(
        "function_declaration",
        "function baz() {\n  qux();\n}",
        tree("function", "function"),
        tree("identifier", "baz"),
        tree("formal_parameters", "()"),
        tree(
            "statement_block",
            "{\n  qux();\n}",
            tree("{", "{"),
            tree(
                "expression_statement",
                "qux();",
                call_expr_node("qux"),
            ),
            tree("}", "}"),
        ),
        name=1,
        body=3,
    )
    parsed = parse_ts(src, fn1, fn2)
    # Symbols: foo (index 0), baz (index 1)
    edges = sorted((e.source_index, e.kind, e.target_name) for e in parsed.edges)
    assert edges == [(0, "calls", "bar"), (1, "calls", "qux")]
    assert [s.name for s in parsed.symbols] == ["foo", "baz"]


def test_edge_record_type() -> None:
    """ParsedFile.edges contains EdgeRecord objects with correct fields."""
    src = "function foo() {\n  bar();\n}\n"
    fn = tree(
        "function_declaration",
        src.strip(),
        tree("function", "function"),
        tree("identifier", "foo"),
        tree("formal_parameters", "()"),
        tree(
            "statement_block",
            "{\n  bar();\n}",
            tree("{", "{"),
            tree(
                "expression_statement",
                "bar();",
                call_expr_node("bar"),
            ),
            tree("}", "}"),
        ),
        name=1,
        body=3,
    )
    parsed = parse_ts(src, fn)
    assert len(parsed.edges) == 1
    e = parsed.edges[0]
    assert isinstance(e, EdgeRecord)
    assert e.source_index == 0
    assert e.kind == "calls"
    assert e.target_name == "bar"


# ---------------------------------------------------------------- no edges


def test_statement_block_with_no_definition_has_no_edges() -> None:
    src = "import x from 'x';\nconst a = 1;\n"
    parsed = parse_ts(
        src,
        tree("import_statement", "import x from 'x';"),
        tree(
            "lexical_declaration",
            "const a = 1;",
            tree("const", "const"),
            tree(
                "variable_declarator",
                "a = 1",
                tree("identifier", "a"),
                tree("number", "1"),
                name=0,
                value=1,
            ),
        ),
        min_chars=1,
    )
    assert parsed.edges == []
    assert parsed.symbols == []
