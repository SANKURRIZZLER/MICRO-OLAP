"""
Milestone 7: Interactive query REPL.

This adds a way to TYPE queries interactively instead of hardcoding
them in a test script -- nothing in Milestones 1-6 changes. This file
only ever CALLS your existing engine (Table, write_table,
execute_query); it doesn't modify any of it.

Run directly:
    python test/repl.py

You'll be asked for a CSV file to load (or press Enter to use a
small built-in demo dataset), then you can type queries like:

    SELECT region, SUM(sales) FROM t WHERE year=2023 GROUP BY region
    SELECT region, sales FROM t WHERE year=2022
    SELECT region, COUNT(sales) FROM t GROUP BY region

Type 'exit' or 'quit' to stop. Type 'columns' to see what columns
are available.
"""

import sys
import os
import csv as csv_module

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column import Column, Table
from file_format import write_table
from query import execute_query

MOLP_PATH = os.path.join(os.path.dirname(__file__), "_repl_table.molp")


def _infer_column_type(raw_values):
    """
    Look at every value in a CSV column and decide whether it's safe
    to treat the whole column as int, float, or just leave it as str.
    A column is only "int" if EVERY value parses as an int -- one bad
    value falls back to a looser type instead of crashing.
    """
    non_empty = [v for v in raw_values if v != ""]
    if not non_empty:
        return str

    try:
        for v in non_empty:
            int(v)
        return int
    except ValueError:
        pass

    try:
        for v in non_empty:
            float(v)
        return float
    except ValueError:
        pass

    return str


def load_csv_into_table(csv_path: str) -> Table:
    """Read any CSV, infer each column's type, build a Table."""
    with open(csv_path, "r", newline="") as f:
        reader = csv_module.DictReader(f)
        rows = list(reader)
        fieldnames = reader.fieldnames

    if not rows:
        raise ValueError("CSV file has no data rows")

    table = Table()
    for name in fieldnames:
        raw_values = [row[name] for row in rows]
        dtype = _infer_column_type(raw_values)
        typed_values = [dtype(v) if v != "" else None for v in raw_values]
        table.add_column(Column.from_pylist(name, dtype, typed_values))

    return table


def build_demo_table() -> Table:
    """Fallback dataset if the user doesn't provide a CSV."""
    t = Table()
    t.add_column(Column.from_pylist(
        "year", int, [2020, 2020, 2021, 2021, 2022, 2022, 2023, 2023]
    ))
    t.add_column(Column.from_pylist(
        "region", str, ["East", "West", "East", "West", "East", "West", "East", "West"]
    ))
    t.add_column(Column.from_pylist(
        "sales", int, [100, 200, 150, 300, 120, 90, 400, 250]
    ))
    return t


def print_result(result: dict) -> None:
    """Pretty-print a query result as a simple aligned table."""
    if not result:
        print("(no columns returned)")
        return

    col_names = list(result.keys())
    num_rows = len(next(iter(result.values())))

    if num_rows == 0:
        print("(0 rows)")
        return

    widths = {
        name: max(len(name), max(len(str(v)) for v in result[name]))
        for name in col_names
    }

    header = "  ".join(name.ljust(widths[name]) for name in col_names)
    print(header)
    print("-" * len(header))
    for i in range(num_rows):
        row = "  ".join(str(result[name][i]).ljust(widths[name]) for name in col_names)
        print(row)
    print(f"({num_rows} row{'s' if num_rows != 1 else ''})")


def main():
    print("=== micro-olap interactive query REPL ===\n")
    csv_path = input("CSV file to load (press Enter for a small built-in demo dataset): ").strip()
    # Windows' "Copy as path" wraps the path in literal quote marks --
    # strip those off if present, so a pasted path like
    # '"C:\Users\...\sample_sales.csv"' doesn't break open()
    if len(csv_path) >= 2 and csv_path[0] == csv_path[-1] and csv_path[0] in ("'", '"'):
        csv_path = csv_path[1:-1]

    if csv_path:
        table = load_csv_into_table(csv_path)
        print(f"Loaded {table.num_rows()} rows from {csv_path}")
    else:
        table = build_demo_table()
        print(f"Loaded built-in demo dataset: {table.num_rows()} rows")

    write_table(table, MOLP_PATH, row_group_size=max(1, table.num_rows() // 4))
    column_names = list(table.columns.keys())
    print(f"Columns available: {', '.join(column_names)}")
    print("Table name to use in queries: t")
    print("Type a query, 'columns' to relist columns, or 'exit' to quit.\n")

    try:
        while True:
            sql = input("query> ").strip()
            if not sql:
                continue
            if sql.lower() in ("exit", "quit"):
                break
            if sql.lower() == "columns":
                print(f"Columns available: {', '.join(column_names)}")
                continue

            try:
                result = execute_query(sql, table_paths={"t": MOLP_PATH})
                print_result(result)
            except Exception as e:
                # a bad query should never crash the REPL -- show the
                # error and let the user try again
                print(f"Error: {e}")
            print()
    finally:
        if os.path.exists(MOLP_PATH):
            os.remove(MOLP_PATH)
        print("Goodbye.")


if __name__ == "__main__":
    main()
    