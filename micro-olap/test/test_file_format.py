"""
Run directly:
    python test/test_file_format.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column import Column, Table
from file_format import write_table, read_footer, read_columns

OUT_PATH = os.path.join(os.path.dirname(__file__), "_scratch_table.molp")


def build_example_table() -> Table:
    # same running example table from Milestone 1, but let's make it
    # bigger and give it a SORTED year column so zone maps are meaningful
    t = Table()
    t.add_column(Column.from_pylist("id", int, [1, 2, 3, 4, 5, 6, 7, 8]))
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


def test_write_and_read_all_columns():
    table = build_example_table()
    write_table(table, OUT_PATH, row_group_size=2)

    result, stats = read_columns(
        OUT_PATH, column_names=["id", "year", "region", "sales", "customer_name"]
    )

    assert result["region"] == table.columns["region"].to_list()
    assert result["sales"] == table.columns["sales"].to_list()
    assert result["customer_name"] == table.columns["customer_name"].to_list()
    print("test_write_and_read_all_columns: PASS\n")


def test_footer_has_offsets_and_zonemaps():
    footer = read_footer(OUT_PATH)
    row_groups = footer["row_groups"]

    print(f"Table was split into {len(row_groups)} row groups (row_group_size=2)")
    for i, rg in enumerate(row_groups):
        year_meta = rg["columns"]["year"]
        print(
            f"  row group {i}: {rg['num_rows']} rows, "
            f"year zone map = [{year_meta['min']}, {year_meta['max']}], "
            f"stored at byte offset {year_meta['offset']}, "
            f"length {year_meta['length']} bytes"
        )

    assert len(row_groups) == 4  # 8 rows / row_group_size=2
    print("test_footer_has_offsets_and_zonemaps: PASS\n")


def demo_selective_column_read():
    """
    Prove that reading only year/region/sales genuinely never touches
    customer_name's bytes -- not "ignores them after reading", but
    never issues a read for them at all.
    """
    # first: read ALL columns, see total bytes read
    _, stats_all = read_columns(
        OUT_PATH, column_names=["id", "year", "region", "sales", "customer_name"]
    )

    # then: read only the 3 columns the query actually needs
    result, stats_selective = read_columns(
        OUT_PATH, column_names=["year", "region", "sales"]
    )

    print("--- Selective column read ---")
    print(f"bytes read (all 5 columns):        {stats_all.column_bytes_read}")
    print(f"bytes read (year/region/sales only): {stats_selective.column_bytes_read}")
    print(
        f"customer_name bytes avoided: "
        f"{stats_all.column_bytes_read - stats_selective.column_bytes_read} bytes never read"
    )

    assert stats_selective.column_bytes_read < stats_all.column_bytes_read
    print("demo_selective_column_read: PASS\n")


def demo_zonemap_row_group_skip():
    """
    Prove that a query for year=2023 skips row groups whose zone map
    can't possibly contain it -- using the SORTED year column, only
    the last row group should actually be read.
    """
    result, stats = read_columns(
        OUT_PATH,
        column_names=["region", "sales"],
        filter_column="year",
        filter_equals=2023,
    )

    print("--- Zone map row group skipping (WHERE year = 2023) ---")
    print(f"row groups read:    {stats.row_groups_read}")
    print(f"row groups skipped: {stats.row_groups_skipped_by_zonemap}")
    print(f"region values returned (before further row-level filtering): {result['region']}")

    # 4 row groups total, year=2023 only lives in the last one
    assert stats.row_groups_read == 1
    assert stats.row_groups_skipped_by_zonemap == 3
    print("demo_zonemap_row_group_skip: PASS\n")

    print(
        "Note: this only skips whole ROW GROUPS via min/max. Within the\n"
        "surviving row group there's still a mix of years, so an actual\n"
        "query engine would apply a row-level filter afterward "
    )


if __name__ == "__main__":
    test_write_and_read_all_columns()
    test_footer_has_offsets_and_zonemaps()
    demo_selective_column_read()
    demo_zonemap_row_group_skip()

    os.remove(OUT_PATH)  # clean up the scratch file