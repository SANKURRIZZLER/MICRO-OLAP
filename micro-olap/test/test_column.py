"""
Run this directly (no pytest needed):
    python tests/test_column.py

It builds the same tiny example table we've been discussing:

    id | year | region | sales | customer_name
    ---+------+--------+-------+--------------
    1  | 2023 | East   | 100   | Alice
    2  | 2023 | West   | 200   | Bob
    3  | 2022 | East   | 150   | Carol
    4  | 2023 | East   | 300   | Dave
    5  | 2022 | West   | 120   | Eve

...but stores it COLUMN by column, and proves that's really what's
happening by printing each column's raw underlying storage.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column import Column, Table


def build_example_table() -> Table:
    t = Table()
    t.add_column(Column.from_pylist("id", int, [1, 2, 3, 4, 5]))
    t.add_column(Column.from_pylist("year", int, [2023, 2023, 2022, 2023, 2022]))
    t.add_column(Column.from_pylist("region", str, ["East", "West", "East", "East", "West"]))
    t.add_column(Column.from_pylist("sales", int, [100, 200, 150, 300, 120]))
    t.add_column(Column.from_pylist(
        "customer_name", str, ["Alice", "Bob", "Carol", "Dave", "Eve"]
    ))
    return t


def test_basic_storage():
    t = build_example_table()
    assert t.num_rows() == 5
    assert t.columns["region"].to_list() == ["East", "West", "East", "East", "West"]
    assert t.columns["sales"].to_list() == [100, 200, 150, 300, 120]
    print("test_basic_storage: PASS")


def test_nulls():
    # sales has a missing value at index 2
    col = Column.from_pylist("sales", int, [100, 200, None, 300, 120])
    assert col.validity == [True, True, False, True, True]
    assert col.to_list() == [100, 200, None, 300, 120]
    # the underlying placeholder at the null slot is 0, not None --
    # this is the "out-of-band nullness" idea from the docstring
    assert col.values[2] == 0
    print("test_nulls: PASS")


def demo_columnar_layout():
    t = build_example_table()
    print("\n--- What's actually stored, column by column ---")
    for name, col in t.columns.items():
        print(f"{name:15s} {col.values}")

    print("\nNotice: to answer a query touching only year/region/sales,")
    print("you'd only need col.values for those 3 columns.")
    print("'id' and 'customer_name' never have to be touched.")


def demo_memory_cost():
    big_col = Column.from_pylist("region", str, ["East", "West"] * 500_000)
    print(f"\n1,000,000-value region column (only 2 distinct values):")
    print(f"  values list: {sys.getsizeof(big_col.values):,} bytes (just the list object)")
    print(f"  first value: {sys.getsizeof(big_col.values[0])} bytes (one 'East' string)")


if __name__ == "__main__":
    test_basic_storage()
    test_nulls()
    demo_columnar_layout()
    demo_memory_cost()