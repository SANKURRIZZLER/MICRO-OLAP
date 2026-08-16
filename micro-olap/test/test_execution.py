"""
Run directly:
    python test/test_execution.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column import Column, Table
from file_format import write_table
from execution import (
    Batch,
    ScanOperator,
    FilterOperator,
    ProjectOperator,
    HashAggregateOperator,
    run_to_completion,
)

OUT_PATH = os.path.join(os.path.dirname(__file__), "_scratch_exec.molp")


def build_example_table() -> Table:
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
    t.add_column(Column.from_pylist(
        "customer_name", str,
        ["Alice", "Bob", "Carol", "Dave", "Eve", "Frank", "Grace", "Heidi"]
    ))
    return t


def test_batch_shape_validation():
    # a Batch should reject mismatched column lengths -- this is a
    # basic invariant every operator downstream relies on
    try:
        Batch({"a": [1, 2, 3], "b": [1, 2]})
        assert False, "should have raised on mismatched lengths"
    except AssertionError as e:
        if "should have raised" in str(e):
            raise
    print("test_batch_shape_validation: PASS\n")


def test_scan_reads_row_groups_as_batches():
    table = build_example_table()
    write_table(table, OUT_PATH, row_group_size=2)

    scan = ScanOperator(OUT_PATH, column_names=["year", "region", "sales"])
    batches = run_to_completion(scan)

    print(f"Scan produced {len(batches)} batches (one per row group)")
    for b in batches:
        print(f"  {b}")

    assert len(batches) == 4  # 8 rows / row_group_size=2
    assert all(b.num_rows == 2 for b in batches)
    print("test_scan_reads_row_groups_as_batches: PASS\n")


def test_filter_operator():
    scan = ScanOperator(OUT_PATH, column_names=["year", "region", "sales"])
    filt = FilterOperator(scan, column="year", predicate=lambda y: y == 2022)
    batches = run_to_completion(filt)

    all_years = [y for b in batches for y in b.columns["year"]]
    print(f"Filtered years: {all_years}")
    assert all(y == 2022 for y in all_years)
    assert len(all_years) == 2
    print("test_filter_operator: PASS\n")


def demo_full_query_pipeline():
    """
    The original example query, built as a real operator tree:

        SELECT region, SUM(sales)
        FROM t
        WHERE year = 2023
        GROUP BY region

    Operator tree (bottom to top, matching how data actually flows):

        ScanOperator (zone-map skips row groups where year can't be 2023)
            -> FilterOperator (row-level year == 2023 check)
                -> HashAggregateOperator (GROUP BY region, SUM(sales))
    """
    scan = ScanOperator(
        OUT_PATH,
        column_names=["year", "region", "sales"],
        filter_column="year",     # zone-map pushdown: skip row groups early
        filter_equals=2023,
    )
    filt = FilterOperator(scan, column="year", predicate=lambda y: y == 2023)
    agg = HashAggregateOperator(filt, group_column="region", agg_column="sales", agg_func=sum)

    result_batches = run_to_completion(agg)

    print("--- SELECT region, SUM(sales) FROM t WHERE year=2023 GROUP BY region ---")
    assert len(result_batches) == 1  # aggregate always emits exactly one batch
    result = result_batches[0]
    for region, total in zip(result.columns["region"], result.columns["sum_sales"]):
        print(f"  region={region!r}  sum(sales)={total}")

    # verify against the source data directly
    expected = {"East": 400, "West": 250}  # only the year=2023 rows
    actual = dict(zip(result.columns["region"], result.columns["sum_sales"]))
    assert actual == expected, f"{actual} != {expected}"
    print("\ndemo_full_query_pipeline: PASS")


if __name__ == "__main__":
    test_batch_shape_validation()
    test_scan_reads_row_groups_as_batches()
    test_filter_operator()
    demo_full_query_pipeline()

    os.remove(OUT_PATH)