"""
Milestone 5: a tiny SQL-ish query layer.

This does NOT reimplement SQL. It supports exactly the shape of
query from the original project description, plus a couple of
simpler variants, and turns that query STRING into the SAME operator
tree you were building by hand in Milestone 4:

    SELECT region, SUM(sales) FROM t WHERE year=2023 GROUP BY region
                                |
                                v
    HashAggregateOperator(group_column="region", agg_column="sales", agg_func=sum)
        -> FilterOperator(column="year", predicate=lambda y: y == 2023)
            -> ScanOperator(path, columns=[...], filter_column="year", filter_equals=2023)

Supported grammar (case-insensitive keywords):

    SELECT <col> [, <col> ...]         -- plain columns, and/or agg_func(col)
    FROM <table_name>
    [WHERE <col> = <value>]            -- single equality filter only
    [GROUP BY <col>]                   -- single grouping column only

Supported aggregate functions in SELECT: SUM, COUNT, AVG, MIN, MAX
(only meaningful together with GROUP BY).

Everything harder than this (AND/OR, JOINs, ORDER BY, multiple
aggregates, ranges) is intentionally out of scope -- the point of
this milestone is the PARSING -> OPERATOR TREE translation, not
building a full SQL grammar.
"""

from __future__ import annotations
import re
from typing import Any, Dict, List, Optional, Tuple

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from execution import (
    Operator,
    ScanOperator,
    FilterOperator,
    ProjectOperator,
    HashAggregateOperator,
    run_to_completion,
)

_AGG_FUNCS = {
    "SUM": sum,
    "COUNT": len,
    "MIN": min,
    "MAX": max,
    "AVG": lambda values: sum(values) / len(values),
}

# matches: SELECT <stuff> FROM <table> [WHERE <col> = <val>] [GROUP BY <col>]
_QUERY_RE = re.compile(
    r"""
    SELECT\s+(?P<select_list>.+?)\s+
    FROM\s+(?P<table>\w+)
    (?:\s+WHERE\s+(?P<where_col>\w+)\s*=\s*(?P<where_val>[\w.'"]+))?
    (?:\s+GROUP\s+BY\s+(?P<group_col>\w+))?
    \s*;?\s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)

_AGG_CALL_RE = re.compile(r"^(\w+)\((\w+)\)$")


class ParsedSelectItem:
    """One item from the SELECT list: either a plain column, or an
    aggregate function call like SUM(sales)."""
    def __init__(self, is_agg: bool, column: str, agg_func_name: Optional[str] = None):
        self.is_agg = is_agg
        self.column = column
        self.agg_func_name = agg_func_name


def _parse_value(raw: str) -> Any:
    """Turn a WHERE clause's right-hand side into a real Python value."""
    if (raw.startswith("'") and raw.endswith("'")) or (raw.startswith('"') and raw.endswith('"')):
        return raw[1:-1]
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        pass
    return raw  # fall back to a bare string (e.g. unquoted identifiers)


def _parse_select_list(select_list_str: str) -> List[ParsedSelectItem]:
    items = []
    for part in select_list_str.split(","):
        part = part.strip()
        agg_match = _AGG_CALL_RE.match(part)
        if agg_match:
            func_name, col = agg_match.groups()
            func_name = func_name.upper()
            if func_name not in _AGG_FUNCS:
                raise ValueError(f"Unsupported aggregate function: {func_name}")
            items.append(ParsedSelectItem(is_agg=True, column=col, agg_func_name=func_name))
        else:
            items.append(ParsedSelectItem(is_agg=False, column=part))
    return items


def parse_query(sql: str, table_paths: Dict[str, str]) -> Tuple[Operator, List[str]]:
    """
    Parse a query string and build the corresponding operator tree.

    table_paths maps a table name used in FROM to the actual .molp
    file path on disk -- this project doesn't have a real catalog,
    so the caller just tells it where each table name lives.

    Returns (root_operator, output_column_names) -- output_column_names
    is the order/names the result batches will actually use, which is
    handy for printing results without re-deriving it from the query.
    """
    match = _QUERY_RE.match(sql.strip())
    if not match:
        raise ValueError(f"Could not parse query (unsupported syntax): {sql!r}")

    select_items = _parse_select_list(match.group("select_list"))
    table = match.group("table")
    where_col = match.group("where_col")
    where_val = _parse_value(match.group("where_val")) if match.group("where_val") else None
    group_col = match.group("group_col")

    if table not in table_paths:
        raise ValueError(f"Unknown table {table!r} -- not found in table_paths")
    path = table_paths[table]

    # figure out every column the Scan actually needs to read: every
    # plain SELECT column, every aggregate's argument column, the
    # WHERE column, and the GROUP BY column -- exactly the "predicate
    # pushdown" idea from Milestone 3, now driven by the parsed query
    needed_columns = set()
    for item in select_items:
        needed_columns.add(item.column)
    if where_col:
        needed_columns.add(where_col)
    if group_col:
        needed_columns.add(group_col)

    scan = ScanOperator(
        path,
        column_names=sorted(needed_columns),
        filter_column=where_col,
        filter_equals=where_val,
    )

    op: Operator = scan
    if where_col:
        op = FilterOperator(op, column=where_col, predicate=lambda v: v == where_val)

    if group_col:
        agg_items = [i for i in select_items if i.is_agg]
        if len(agg_items) != 1:
            raise ValueError(
                "This tiny query layer only supports exactly one aggregate "
                "function alongside GROUP BY (e.g. SUM(sales))"
            )
        agg_item = agg_items[0]
        agg_func = _AGG_FUNCS[agg_item.agg_func_name]
        # name the output column from the SQL function name the user
        # typed (e.g. "COUNT"), not agg_func.__name__ -- COUNT maps to
        # Python's builtin `len`, whose __name__ is "len", which would
        # otherwise leak this implementation detail into the result
        output_name = f"{agg_item.agg_func_name.lower()}_{agg_item.column}"
        op = HashAggregateOperator(
            op,
            group_column=group_col,
            agg_column=agg_item.column,
            agg_func=agg_func,
            output_column_name=output_name,
        )
        output_columns = [group_col, output_name]
    else:
        if any(i.is_agg for i in select_items):
            raise ValueError("Aggregate functions require a GROUP BY clause in this project")
        output_columns = [i.column for i in select_items]
        op = ProjectOperator(op, column_names=output_columns)

    return op, output_columns


def execute_query(sql: str, table_paths: Dict[str, str]) -> Dict[str, List[Any]]:
    """
    Convenience wrapper: parse + run a query, materializing every
    result batch into one combined dict of columns -- easiest form
    for printing/inspecting results, though a real engine would keep
    returning batches lazily to whatever consumes the result.
    """
    op, output_columns = parse_query(sql, table_paths)
    batches = run_to_completion(op)

    result: Dict[str, List[Any]] = {name: [] for name in output_columns}
    for batch in batches:
        for name in output_columns:
            result[name].extend(batch.columns[name])
    return result