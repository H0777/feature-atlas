"""Bounded syntax observations. No evaluation, user strings or arbitrary values in the cache."""

import re

BRANCHES = set(
    "if_statement if_expression switch_statement switch_expression switch_entry match_expression when_expression guard_statement conditional_expression for_statement while_statement try_statement try_expression".split()
)
WRITES = set(
    "assignment assignment_expression assignment_statement augmented_assignment assignable_expression update_expression compound_assignment_expr".split()
)
RETURNS = {"return_statement", "return_expression", "jump_expression", "control_transfer_statement"}
LITERALS = {
    "true": "true",
    "false": "false",
    "null": "null",
    "nil": "null",
    "none": "null",
    "0": "0",
    "1": "1",
}
LANGUAGES = {"python", "java", "kotlin", "swift", "rust", "go", "ecma"}
SKIP = {"comment", "line_comment", "block_comment"}


def observe(node, adapter, family):
    if family not in LANGUAGES:
        return None
    body = node.child_by_field_name("body")
    if body is None:
        body = next(
            (c for c in node.named_children if c.type in ("function_body", "block", "statements")), None
        )
    if body is None or node.has_error or body.end_byte - body.start_byte > 65536:
        return None
    branches, returns, writes, calls, flows = [], [], [], [], []
    definitions = {}
    paths = []
    stack = [body]
    seen = 0
    while stack:
        cur = stack.pop()
        seen += 1
        if seen > 4096:
            return None
        if cur.type in SKIP:
            continue
        if cur != body and (
            cur.type in adapter.local_scopes or cur.type in adapter.types or adapter.function(cur)
        ):
            continue
        line = cur.start_point.row + 1
        if cur.type in BRANCHES:
            branches.append(line)
        if cur.type in WRITES:
            writes.append(line)
        # Potential def-use witnesses only. Never infer reachability from order.
        if cur.type in WRITES or cur.type in (
            "variable_declarator",
            "let_declaration",
            "short_var_declaration",
        ):
            left = (
                cur.child_by_field_name("left")
                or cur.child_by_field_name("name")
                or cur.child_by_field_name("pattern")
            )
            right = cur.child_by_field_name("right") or cur.child_by_field_name("value")
            if left is not None and right is not None and left.type in ("identifier", "simple_identifier"):
                definitions[left.text] = (line, bool(adapter.call(right)))
        if cur.type in RETURNS and cur.text.lstrip().startswith(b"return"):
            returns.append(line)
            kids = cur.named_children
            if len(kids) == 1 and kids[0].type in ("identifier", "simple_identifier"):
                flows.append(line)
                witness = definitions.get(kids[0].text)
                if witness:
                    paths.append(dict(assignment=witness[0], returned=line, from_call=witness[1]))
        if adapter.call(cur):
            calls.append(line)
        stack.extend(reversed(cur.named_children))
    # Only attribute a constant to a single syntactic return, never a nested or conditional one.
    raw = body.text.decode("utf-8").strip()
    if raw.startswith("{") and raw.endswith("}"):
        raw = raw[1:-1].strip()
    single = re.fullmatch(r"return[ \t]+(True|False|None|true|false|null|nil|0|1)\s*;?", raw)
    if family == "rust" and body.type == "block":
        single = single or re.fullmatch(r"(true|false|0|1)", raw)
    value = None
    if single and not (branches or writes or calls):
        token = single[1]
        allowed = {
            "python": {"True", "False", "None", "0", "1"},
            "go": {"0", "1"},
            "rust": {"true", "false", "0", "1"},
            "swift": {"true", "false", "nil", "0", "1"},
        }.get(family, {"true", "false", "null", "0", "1"})
        if token in allowed:
            value = LITERALS[token.lower()]
    facts = summary(branches, returns, writes, calls, flows, value, "syntax")
    if paths:
        facts["possible_value_paths"] = paths[:8]
        facts["truncated"] |= len(paths) > 8
    return facts


def summary(branches, returns, writes, calls, flows, value, method):
    groups = dict(branches=branches, returns=returns, writes=writes, calls=calls, returned_references=flows)
    return dict(
        **{k: sorted(set(v))[:8] for k, v in groups.items()},
        truncated=any(len(v) > 8 for v in groups.values()),
        single_literal=value,
        possible_stub=value is not None,
        method=method,
        runtime_verified=False,
    )


def dart_line(raw, label, line):
    # Native Dart graph anchors the name. Only a complete one-line body is accepted here.
    name = label.removeprefix(".").removesuffix("()")
    if not name.isidentifier() or len(raw) > 2048:
        return None
    m = re.fullmatch(
        r"\s*(?:[\w?<>]+\s+)*"
        + re.escape(name)
        + r"\s*\([^(){}]*\)\s*(?:=>\s*(true|false|null|0|1)\s*;|\{\s*return\s+(true|false|null|0|1)\s*;\s*\})\s*",
        raw.decode(),
    )
    if not m:
        return None
    return summary([], [line], [], [], [], m[1] or m[2], "dart_single_line")
