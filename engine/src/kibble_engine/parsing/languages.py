"""Language adapters: the only place that knows tree-sitter node type names.

Each adapter answers three questions about a syntax node, using plain tree walking
(no tree-sitter queries, whose binding API has changed between releases):

- `unwrap`:   if this node is a wrapper (`export ...`, a Python decorator), which
              child is the real definition?
- `describe`: what is it (function, class, ...) and what is it called?
- `members`:  for containers (classes), which children are the members?

Grammar assumptions live here and are checked against real grammars by
tests/test_chunker_grammars.py. If a grammar release renames a node type,
`scripts/dump_ast.py <file>` shows the tree so the fix is a one-line change.

Grammar imports are lazy (in `_load_*` functions) so a missing grammar package
degrades to the text fallback instead of breaking `import kibble_engine`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from kibble_engine.parsing.nodes import SyntaxNode


@dataclass(frozen=True, slots=True)
class Described:
    """Result of describing a syntax node.

    `kind` is one of: function, class, interface, type, enum, method, property,
    variable.
    """

    kind: str
    name: str | None
    container: bool = False


@dataclass(frozen=True, slots=True)
class ModuleCallable:
    """Module-level anonymous callback or registration call site."""

    start_byte: int
    end_byte: int
    label: str
    edges: list[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class NestedSymbol:
    """A factory-returned inner function extracted as a child symbol."""

    name: str
    kind: str
    start_byte: int
    end_byte: int
    edges: list[tuple[str, str]]
    node: SyntaxNode


@dataclass(frozen=True)
class LanguageSpec:
    """`load` returns a tree_sitter.Language."""

    name: str
    extensions: tuple[str, ...]
    load: Callable[[], Any]
    comment_types: frozenset[str]
    unwrap: Callable[[SyntaxNode], SyntaxNode]
    describe: Callable[[SyntaxNode, bytes], Described | None]
    members: Callable[[SyntaxNode], Sequence[SyntaxNode]]
    edges: Callable[[SyntaxNode, bytes], list[tuple[str, str]]] | None = None
    imports: Callable[[SyntaxNode, bytes], dict[str, str]] | None = None
    module_callables: Callable[[SyntaxNode, bytes], list[ModuleCallable]] | None = None
    nested_symbols: Callable[[SyntaxNode, bytes], list[NestedSymbol]] | None = None


def node_text(node: SyntaxNode, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _name_of(node: SyntaxNode, source: bytes, field: str = "name") -> str | None:
    child = node.child_by_field_name(field)
    return node_text(child, source) if child is not None else None


# --------------------------------------------------------- JavaScript / TypeScript

_JS_FUNCTION_VALUES = frozenset(
    {"arrow_function", "function_expression", "function", "generator_function"}
)
_JS_PUNCTUATION = frozenset({"{", "}", ";", ","})


def _js_unwrap(node: SyntaxNode) -> SyntaxNode:
    if node.type == "export_statement":
        return node.child_by_field_name("declaration") or node.child_by_field_name("value") or node
    return node


def _js_describe(node: SyntaxNode, source: bytes) -> Described | None:
    t = node.type
    if t in ("function_declaration", "generator_function_declaration", "function_signature"):
        return Described("function", _name_of(node, source))
    if t in ("function_expression", "arrow_function", "generator_function", "function"):
        return Described("function", _name_of(node, source) or "default")
    if t in ("class_declaration", "abstract_class_declaration", "class"):
        return Described("class", _name_of(node, source) or "default", container=True)
    if t == "interface_declaration":
        return Described("interface", _name_of(node, source))
    if t == "type_alias_declaration":
        return Described("type", _name_of(node, source))
    if t == "enum_declaration":
        return Described("enum", _name_of(node, source))
    if t in ("lexical_declaration", "variable_declaration"):
        declarator = next((c for c in node.children if c.type == "variable_declarator"), None)
        if declarator is None:
            return None
        name_node = declarator.child_by_field_name("name")
        if name_node is None or name_node.type != "identifier":
            return None
        value = declarator.child_by_field_name("value")
        kind = "function" if value is not None and value.type in _JS_FUNCTION_VALUES else "variable"
        return Described(kind, node_text(name_node, source))
    if t in ("method_definition", "abstract_method_signature", "method_signature"):
        return Described("method", _name_of(node, source))
    if t in ("public_field_definition", "field_definition"):
        name = _name_of(node, source) or _name_of(node, source, "property")
        value = node.child_by_field_name("value")
        kind = "method" if value is not None and value.type in _JS_FUNCTION_VALUES else "property"
        return Described(kind, name)
    return None


def _js_members(node: SyntaxNode) -> Sequence[SyntaxNode]:
    body = node.child_by_field_name("body")
    if body is None:
        return []
    return [c for c in body.children if c.type not in _JS_PUNCTUATION]


def _js_call_target(func_node: SyntaxNode, source: bytes) -> str | None:
    """Extract the call target name from a call_expression's `function` field."""
    if func_node.type == "identifier":
        return node_text(func_node, source)
    if func_node.type in ("member_expression", "property_access_expression"):
        prop = func_node.child_by_field_name("property")
        if prop is not None:
            return node_text(prop, source)
    return None


def _js_call_edges(
    node: SyntaxNode,
    source: bytes,
    *,
    skip_spans: frozenset[tuple[int, int]] = frozenset(),
) -> list[tuple[str, str]]:
    """Find call expressions within `node`, returning ("calls", target_name) edges.

    Descends into nested anonymous callbacks (`arrow_function`,
    `function_expression`, `function`, `generator_function`) so calls inside
    inline closures are attributed to the enclosing named definition. Skips
    nested named declarations and any factory-returned spans in `skip_spans`.
    """
    if (node.start_byte, node.end_byte) in skip_spans:
        return []
    edges: list[tuple[str, str]] = []
    if node.type == "call_expression":
        func = node.child_by_field_name("function")
        if func is not None:
            name = _js_call_target(func, source)
            if name:
                edges.append(("calls", name))
    for child in node.children:
        if child.type in (
            "function_declaration",
            "generator_function_declaration",
            "method_definition",
            "class_declaration",
            "abstract_class_declaration",
        ):
            continue
        edges.extend(_js_call_edges(child, source, skip_spans=skip_spans))
    return edges


def _js_returned_names(body: SyntaxNode, source: bytes) -> set[str]:
    names: set[str] = set()
    for stmt in body.children:
        if stmt.type != "return_statement":
            continue
        for child in stmt.children:
            if child.type == "identifier":
                names.add(node_text(child, source))
            elif child.type == "object":
                for prop in child.children:
                    if prop.type == "shorthand_property_identifier":
                        names.add(node_text(prop, source))
                    elif prop.type == "pair":
                        val = prop.child_by_field_name("value")
                        if val is not None and val.type == "identifier":
                            names.add(node_text(val, source))
            elif child.type == "array":
                for item in child.children:
                    if item.type == "identifier":
                        names.add(node_text(item, source))
    return names


def _js_factory_children(
    fn_node: SyntaxNode, source: bytes
) -> list[tuple[str, int, int, SyntaxNode]]:
    body = fn_node.child_by_field_name("body")
    if body is None or body.type != "statement_block":
        return []
    returned = _js_returned_names(body, source)
    if not returned:
        return []
    out: list[tuple[str, int, int, SyntaxNode]] = []
    for stmt in body.children:
        if stmt.type in ("function_declaration", "generator_function_declaration"):
            name = _name_of(stmt, source)
            if name and name in returned:
                out.append((name, stmt.start_byte, stmt.end_byte, stmt))
        elif stmt.type in ("lexical_declaration", "variable_declaration"):
            decl = next((c for c in stmt.children if c.type == "variable_declarator"), None)
            if decl is None:
                continue
            name = _name_of(decl, source)
            val = decl.child_by_field_name("value")
            if name and name in returned and val is not None and val.type in _JS_FUNCTION_VALUES:
                out.append((name, stmt.start_byte, stmt.end_byte, val))
    return out


def _js_nested_symbols(node: SyntaxNode, source: bytes) -> list[NestedSymbol]:
    """Extract inner functions returned from a JS/TS factory function."""
    fn_node = node
    if node.type in ("lexical_declaration", "variable_declaration"):
        decl = next((c for c in node.children if c.type == "variable_declarator"), None)
        if decl is None:
            return []
        val = decl.child_by_field_name("value")
        if val is None or val.type not in _JS_FUNCTION_VALUES:
            return []
        fn_node = val
    elif node.type not in (
        "function_declaration",
        "generator_function_declaration",
        "function_expression",
        "arrow_function",
        "generator_function",
        "function",
        "method_definition",
    ):
        return []

    return [
        NestedSymbol(name, "function", s_byte, e_byte, _js_edges(inner, source), inner)
        for name, s_byte, e_byte, inner in _js_factory_children(fn_node, source)
    ]


def _js_heritage_edges(node: SyntaxNode, source: bytes) -> list[tuple[str, str]]:
    """Extract ("inherits", base_name) edges from class_heritage / heritage_clause."""
    edges: list[tuple[str, str]] = []
    for child in node.children:
        if child.type in ("identifier", "type_identifier"):
            edges.append(("inherits", node_text(child, source)))
        elif child.type in ("extends_clause", "implements_clause"):
            edges.extend(_js_heritage_edges(child, source))
    return edges


def _js_edges(node: SyntaxNode, source: bytes) -> list[tuple[str, str]]:
    """Extract edges from a TS/JS definition node.

    Does not descend into nested named definitions.
    """
    edges: list[tuple[str, str]] = []
    t = node.type

    if t in (
        "function_declaration",
        "generator_function_declaration",
        "function_expression",
        "arrow_function",
        "generator_function",
        "function",
        "method_definition",
    ):
        body = node.child_by_field_name("body")
        if body is not None:
            skip_spans = frozenset(
                (s_byte, e_byte) for _, s_byte, e_byte, _ in _js_factory_children(node, source)
            )
            edges.extend(_js_call_edges(body, source, skip_spans=skip_spans))
    elif t in ("lexical_declaration", "variable_declaration"):
        declarator = next((c for c in node.children if c.type == "variable_declarator"), None)
        if declarator is not None:
            value = declarator.child_by_field_name("value")
            if value is not None and value.type in _JS_FUNCTION_VALUES:
                return _js_edges(value, source)
    elif t in ("public_field_definition", "field_definition"):
        value = node.child_by_field_name("value")
        if value is not None and value.type in _JS_FUNCTION_VALUES:
            return _js_edges(value, source)
    elif t in ("class_declaration", "abstract_class_declaration", "class"):
        for child in node.children:
            if child.type in ("class_heritage", "heritage_clause"):
                edges.extend(_js_heritage_edges(child, source))

    return edges


def _js_call_label(call_node: SyntaxNode, source: bytes) -> str:
    """Build a short safe label like `router_post` for a call_expression."""
    func = call_node.child_by_field_name("function")
    if func is None:
        return "anon"
    if func.type == "identifier":
        return node_text(func, source)
    if func.type in ("member_expression", "property_access_expression"):
        obj = func.child_by_field_name("object")
        prop = func.child_by_field_name("property")
        parts = []
        if obj is not None and obj.type == "identifier":
            parts.append(node_text(obj, source))
        if prop is not None:
            parts.append(node_text(prop, source))
        if parts:
            return "_".join(parts)
    return "anon"


def _js_call_arg_refs(call_node: SyntaxNode, source: bytes) -> list[tuple[str, str]]:
    """Extract ("references", ident) edges for bare identifier args on a call."""
    args = call_node.child_by_field_name("arguments")
    if args is None:
        return []
    refs: list[tuple[str, str]] = []
    for arg in args.children:
        if arg.type == "identifier":
            refs.append(("references", node_text(arg, source)))
    return refs


def _js_is_require_call(node: SyntaxNode, source: bytes) -> bool:
    if node.type != "call_expression":
        return False
    func = node.child_by_field_name("function")
    return func is not None and func.type == "identifier" and node_text(func, source) == "require"


def _js_imports(root: SyntaxNode, source: bytes) -> dict[str, str]:
    """Return local_name -> imported_symbol_name for ESM imports and CommonJS requires."""
    out: dict[str, str] = {}
    for top in root.children:
        node = _js_unwrap(top)
        if node.type == "import_statement":
            for clause in node.children:
                if clause.type != "import_clause":
                    continue
                for item in clause.children:
                    if item.type == "identifier":
                        name = node_text(item, source)
                        out[name] = name
                    elif item.type == "namespace_import":
                        ident = next((c for c in item.children if c.type == "identifier"), None)
                        if ident is not None:
                            name = node_text(ident, source)
                            out[name] = name
                    elif item.type == "named_imports":
                        for spec in item.children:
                            if spec.type != "import_specifier":
                                continue
                            orig = spec.child_by_field_name("name")
                            alias = spec.child_by_field_name("alias")
                            if orig is not None:
                                orig_name = node_text(orig, source)
                                local_name = (
                                    node_text(alias, source) if alias is not None else orig_name
                                )
                                out[local_name] = orig_name
        elif node.type in ("lexical_declaration", "variable_declaration"):
            declarator = next((c for c in node.children if c.type == "variable_declarator"), None)
            if declarator is None:
                continue
            value = declarator.child_by_field_name("value")
            if value is None or not _js_is_require_call(value, source):
                continue
            lhs = declarator.child_by_field_name("name")
            if lhs is None:
                continue
            if lhs.type == "identifier":
                name = node_text(lhs, source)
                out[name] = name
            elif lhs.type == "object_pattern":
                for prop in lhs.children:
                    if prop.type == "shorthand_property_identifier_pattern":
                        name = node_text(prop, source)
                        out[name] = name
                    elif prop.type == "pair_pattern":
                        key = prop.child_by_field_name("key")
                        val = prop.child_by_field_name("value")
                        if key is not None and val is not None and val.type == "identifier":
                            out[node_text(val, source)] = node_text(key, source)
    return out


def _js_module_callables(node: SyntaxNode, source: bytes) -> list[ModuleCallable]:
    """Extract module-level anonymous callbacks and registration call sites."""
    if node.type == "import_statement":
        return []

    found: list[tuple[SyntaxNode, SyntaxNode | None]] = []
    seen_spans: set[tuple[int, int]] = set()

    def walk_anon(cur: SyntaxNode, enclosing_call: SyntaxNode | None) -> None:
        if cur.type in _JS_FUNCTION_VALUES:
            span = (cur.start_byte, cur.end_byte)
            if span not in seen_spans:
                seen_spans.add(span)
                found.append((cur, enclosing_call))
            return
        if cur.type in (
            "function_declaration",
            "generator_function_declaration",
            "class_declaration",
            "abstract_class_declaration",
        ):
            return
        if cur.type == "call_expression":
            func = cur.child_by_field_name("function")
            if func is not None:
                walk_anon(func, enclosing_call)
            args = cur.child_by_field_name("arguments")
            if args is not None:
                walk_anon(args, cur)
            return
        for child in cur.children:
            walk_anon(child, enclosing_call)

    walk_anon(node, None)

    if found:
        call_refs_added: set[tuple[int, int]] = set()
        out: list[ModuleCallable] = []
        for cb, enclosing_call in found:
            edges = _js_edges(cb, source)
            label = "anon"
            if enclosing_call is not None:
                label = _js_call_label(enclosing_call, source)
                call_span = (enclosing_call.start_byte, enclosing_call.end_byte)
                if call_span not in call_refs_added:
                    call_refs_added.add(call_span)
                    edges.extend(_js_call_arg_refs(enclosing_call, source))
            out.append(ModuleCallable(cb.start_byte, cb.end_byte, label, edges))
        return out

    stmt_edges: list[tuple[str, str]] = []
    first_label = "stmt"
    saw_call = False

    def walk_calls(cur: SyntaxNode) -> None:
        nonlocal first_label, saw_call
        if cur.type == "call_expression":
            if _js_is_require_call(cur, source):
                return
            if not saw_call:
                first_label = _js_call_label(cur, source)
                saw_call = True
            func = cur.child_by_field_name("function")
            if func is not None:
                target = _js_call_target(func, source)
                if target:
                    stmt_edges.append(("calls", target))
            stmt_edges.extend(_js_call_arg_refs(cur, source))
        for child in cur.children:
            walk_calls(child)

    walk_calls(node)
    if not stmt_edges:
        return []
    return [ModuleCallable(node.start_byte, node.end_byte, first_label, stmt_edges)]


# ------------------------------------------------------------------------- Python


def _py_unwrap(node: SyntaxNode) -> SyntaxNode:
    if node.type == "decorated_definition":
        return node.child_by_field_name("definition") or node
    return node


def _py_describe(node: SyntaxNode, source: bytes) -> Described | None:
    """Describe a Python syntax node.

    `function_definition` covers both `def` and `async def` (they share the node type).
    """
    t = node.type
    if t == "function_definition":
        return Described("function", _name_of(node, source))
    if t == "class_definition":
        return Described("class", _name_of(node, source), container=True)
    if t == "expression_statement":
        first = node.children[0] if node.children else None
        if first is not None and first.type == "assignment":
            left = first.child_by_field_name("left")
            if left is not None and left.type == "identifier":
                return Described("variable", node_text(left, source))
    return None


def _py_members(node: SyntaxNode) -> Sequence[SyntaxNode]:
    body = node.child_by_field_name("body")
    return list(body.children) if body is not None else []


def _py_call_target(func_node: SyntaxNode, source: bytes) -> str | None:
    """Extract the call target name from a call's `function` field."""
    if func_node.type == "identifier":
        return node_text(func_node, source)
    if func_node.type == "attribute":
        attr = func_node.child_by_field_name("attribute")
        if attr is not None:
            return node_text(attr, source)
    return None


def _py_call_edges(node: SyntaxNode, source: bytes) -> list[tuple[str, str]]:
    """Find call expressions within `node`, returning ("calls", target_name) edges.

    Descends into inline `lambda` expressions, attributing their calls to the
    enclosing named definition. Skips nested `def`/`class` definitions.
    """
    edges: list[tuple[str, str]] = []
    if node.type == "call":
        func = node.child_by_field_name("function")
        if func is not None:
            name = _py_call_target(func, source)
            if name:
                edges.append(("calls", name))
    for child in node.children:
        if child.type in ("function_definition", "class_definition"):
            continue
        edges.extend(_py_call_edges(child, source))
    return edges


def _py_edges(node: SyntaxNode, source: bytes) -> list[tuple[str, str]]:
    """Extract edges from a Python definition node.

    Does not descend into nested definitions (they collect their own edges).
    """
    edges: list[tuple[str, str]] = []
    t = node.type

    if t == "function_definition":
        body = node.child_by_field_name("body")
        if body is not None:
            edges.extend(_py_call_edges(body, source))
    elif t == "class_definition":
        bases = node.child_by_field_name("bases") or node.child_by_field_name("superclasses")
        if bases is not None:
            for base in bases.children:
                if base.type == "identifier":
                    edges.append(("inherits", node_text(base, source)))
                elif base.type == "attribute":
                    attr = base.child_by_field_name("attribute")
                    if attr is not None:
                        edges.append(("inherits", node_text(attr, source)))

    return edges


def _py_dotted_last(node: SyntaxNode, source: bytes) -> str:
    idents = [c for c in node.children if c.type == "identifier"]
    if idents:
        return node_text(idents[-1], source)
    return node_text(node, source)


def _py_imports(root: SyntaxNode, source: bytes) -> dict[str, str]:
    """Return local_name -> imported_symbol_name for Python imports."""
    out: dict[str, str] = {}
    for node in root.children:
        if node.type == "future_import_statement":
            continue
        if node.type == "import_statement":
            for child in node.children:
                if child.type == "dotted_name":
                    idents = [c for c in child.children if c.type == "identifier"]
                    if idents:
                        name = node_text(idents[0], source)
                        out[name] = name
                elif child.type == "aliased_import":
                    orig = child.child_by_field_name("name")
                    alias = child.child_by_field_name("alias")
                    if orig is not None and alias is not None:
                        out[node_text(alias, source)] = _py_dotted_last(orig, source)
        elif node.type == "import_from_statement":
            mod = node.child_by_field_name("module_name")
            mod_span = (mod.start_byte, mod.end_byte) if mod is not None else None
            for child in node.children:
                if mod_span is not None and (child.start_byte, child.end_byte) == mod_span:
                    continue
                if child.type == "dotted_name":
                    name = _py_dotted_last(child, source)
                    out[name] = name
                elif child.type == "aliased_import":
                    orig = child.child_by_field_name("name")
                    alias = child.child_by_field_name("alias")
                    if orig is not None and alias is not None:
                        out[node_text(alias, source)] = _py_dotted_last(orig, source)
    return out


def _py_call_label(call_node: SyntaxNode, source: bytes) -> str:
    func = call_node.child_by_field_name("function")
    if func is None:
        return "anon"
    if func.type == "identifier":
        return node_text(func, source)
    if func.type == "attribute":
        obj = func.child_by_field_name("object")
        attr = func.child_by_field_name("attribute")
        parts = []
        if obj is not None and obj.type == "identifier":
            parts.append(node_text(obj, source))
        if attr is not None:
            parts.append(node_text(attr, source))
        if parts:
            return "_".join(parts)
    return "anon"


def _py_call_arg_refs(call_node: SyntaxNode, source: bytes) -> list[tuple[str, str]]:
    args = call_node.child_by_field_name("arguments")
    if args is None:
        return []
    refs: list[tuple[str, str]] = []
    for arg in args.children:
        if arg.type == "identifier":
            refs.append(("references", node_text(arg, source)))
    return refs


def _py_module_callables(node: SyntaxNode, source: bytes) -> list[ModuleCallable]:
    """Extract module-level lambdas and registration call sites in Python."""
    if node.type in ("import_statement", "import_from_statement", "future_import_statement"):
        return []

    found: list[tuple[SyntaxNode, SyntaxNode | None]] = []
    seen_spans: set[tuple[int, int]] = set()

    def walk_anon(cur: SyntaxNode, enclosing_call: SyntaxNode | None) -> None:
        if cur.type == "lambda":
            span = (cur.start_byte, cur.end_byte)
            if span not in seen_spans:
                seen_spans.add(span)
                found.append((cur, enclosing_call))
            return
        if cur.type in ("function_definition", "class_definition"):
            return
        if cur.type == "call":
            func = cur.child_by_field_name("function")
            if func is not None:
                walk_anon(func, enclosing_call)
            args = cur.child_by_field_name("arguments")
            if args is not None:
                walk_anon(args, cur)
            return
        for child in cur.children:
            walk_anon(child, enclosing_call)

    walk_anon(node, None)

    if found:
        call_refs_added: set[tuple[int, int]] = set()
        out: list[ModuleCallable] = []
        for cb, enclosing_call in found:
            body = cb.child_by_field_name("body")
            edges = _py_call_edges(body, source) if body is not None else []
            label = "anon"
            if enclosing_call is not None:
                label = _py_call_label(enclosing_call, source)
                call_span = (enclosing_call.start_byte, enclosing_call.end_byte)
                if call_span not in call_refs_added:
                    call_refs_added.add(call_span)
                    edges.extend(_py_call_arg_refs(enclosing_call, source))
            out.append(ModuleCallable(cb.start_byte, cb.end_byte, label, edges))
        return out

    stmt_edges: list[tuple[str, str]] = []
    first_label = "stmt"
    saw_call = False

    def walk_calls(cur: SyntaxNode) -> None:
        nonlocal first_label, saw_call
        if cur.type == "call":
            if not saw_call:
                first_label = _py_call_label(cur, source)
                saw_call = True
            func = cur.child_by_field_name("function")
            if func is not None:
                target = _py_call_target(func, source)
                if target:
                    stmt_edges.append(("calls", target))
            stmt_edges.extend(_py_call_arg_refs(cur, source))
        for child in cur.children:
            walk_calls(child)

    walk_calls(node)
    if not stmt_edges:
        return []
    return [ModuleCallable(node.start_byte, node.end_byte, first_label, stmt_edges)]


def _py_returned_names(body: SyntaxNode, source: bytes) -> set[str]:
    names: set[str] = set()
    for stmt in body.children:
        if stmt.type != "return_statement":
            continue
        for child in stmt.children:
            if child.type == "identifier":
                names.add(node_text(child, source))
            elif child.type in ("tuple", "list"):
                for item in child.children:
                    if item.type == "identifier":
                        names.add(node_text(item, source))
            elif child.type == "dictionary":
                for pair in child.children:
                    if pair.type == "pair":
                        val = pair.child_by_field_name("value")
                        if val is not None and val.type == "identifier":
                            names.add(node_text(val, source))
    return names


def _py_nested_symbols(node: SyntaxNode, source: bytes) -> list[NestedSymbol]:
    """Extract inner functions returned from a Python factory function."""
    if node.type != "function_definition":
        return []
    body = node.child_by_field_name("body")
    if body is None:
        return []
    returned = _py_returned_names(body, source)
    if not returned:
        return []
    out: list[NestedSymbol] = []
    for stmt in body.children:
        inner = _py_unwrap(stmt)
        if inner.type != "function_definition":
            continue
        name = _name_of(inner, source)
        if name and name in returned:
            out.append(
                NestedSymbol(
                    name,
                    "function",
                    stmt.start_byte,
                    stmt.end_byte,
                    _py_edges(inner, source),
                    inner,
                )
            )
    return out


# ----------------------------------------------------------------------- loaders


def _load_python() -> Any:
    import tree_sitter_python
    from tree_sitter import Language

    return Language(tree_sitter_python.language())


def _load_javascript() -> Any:
    import tree_sitter_javascript
    from tree_sitter import Language

    return Language(tree_sitter_javascript.language())


def _load_typescript() -> Any:
    import tree_sitter_typescript
    from tree_sitter import Language

    return Language(tree_sitter_typescript.language_typescript())


def _load_tsx() -> Any:
    import tree_sitter_typescript
    from tree_sitter import Language

    return Language(tree_sitter_typescript.language_tsx())


_COMMENTS = frozenset({"comment"})

LANGUAGES: tuple[LanguageSpec, ...] = (
    LanguageSpec(
        "typescript",
        (".ts", ".mts", ".cts"),
        _load_typescript,
        _COMMENTS,
        _js_unwrap,
        _js_describe,
        _js_members,
        _js_edges,
        _js_imports,
        _js_module_callables,
        _js_nested_symbols,
    ),
    LanguageSpec(
        "tsx",
        (".tsx",),
        _load_tsx,
        _COMMENTS,
        _js_unwrap,
        _js_describe,
        _js_members,
        _js_edges,
        _js_imports,
        _js_module_callables,
        _js_nested_symbols,
    ),
    LanguageSpec(
        "javascript",
        (".js", ".jsx", ".mjs", ".cjs"),
        _load_javascript,
        _COMMENTS,
        _js_unwrap,
        _js_describe,
        _js_members,
        _js_edges,
        _js_imports,
        _js_module_callables,
        _js_nested_symbols,
    ),
    LanguageSpec(
        "python",
        (".py", ".pyi"),
        _load_python,
        _COMMENTS,
        _py_unwrap,
        _py_describe,
        _py_members,
        _py_edges,
        _py_imports,
        _py_module_callables,
        _py_nested_symbols,
    ),
)

_BY_EXTENSION = {ext: spec for spec in LANGUAGES for ext in spec.extensions}


def language_for_path(path: str) -> LanguageSpec | None:
    return _BY_EXTENSION.get(PurePosixPath(path).suffix.lower())
