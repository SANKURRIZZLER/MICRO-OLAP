"""
Run directly:
    python test/test_query.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column import Column, Table
from file_format import write_table
from query import execute_query

OUT_PATH = os.path.join(os.path.dirname(__file__), "_scratch_query.molp")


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
    return t


def setup():
    table = build_example_table()
    write_table(table, OUT_PATH, row_group_size=2)


def test_original_query():
    result = execute_query(
        "SELECT region, SUM(sales) FROM t WHERE year=2023 GROUP BY region",
        table_paths={"t": OUT_PATH},
    )
    print("Query: SELECT region, SUM(sales) FROM t WHERE year=2023 GROUP BY region")
    print("Result:", result)

    expected = {"region": ["East", "West"], "sum_sales": [400, 250]}
    # order of groups isn't guaranteed by a hash table, so compare as sets of pairs
    actual_pairs = set(zip(result["region"], result["sum_sales"]))
    expected_pairs = set(zip(expected["region"], expected["sum_sales"]))
    assert actual_pairs == expected_pairs, f"{actual_pairs} != {expected_pairs}"
    print("test_original_query: PASS\n")


def test_group_by_without_where():
    result = execute_query(
        "SELECT region, SUM(sales) FROM t GROUP BY region",
        table_paths={"t": OUT_PATH},
    )
    print("Query: SELECT region, SUM(sales) FROM t GROUP BY region")
    print("Result:", result)

    # East: 100+150+120+400=770, West: 200+300+90+250=840
    actual = dict(zip(result["region"], result["sum_sales"]))
    assert actual == {"East": 770, "West": 840}, actual
    print("test_group_by_without_where: PASS\n")


def test_plain_select_with_where():
    result = execute_query(
        "SELECT region, sales FROM t WHERE year=2022",
        table_paths={"t": OUT_PATH},
    )
    print("Query: SELECT region, sales FROM t WHERE year=2022")
    print("Result:", result)

    assert result["region"] == ["East", "West"]
    assert result["sales"] == [120, 90]
    print("test_plain_select_with_where: PASS\n")


def test_count_aggregate():
    result = execute_query(
        "SELECT region, COUNT(sales) FROM t GROUP BY region",
        table_paths={"t": OUT_PATH},
    )
    print("Query: SELECT region, COUNT(sales) FROM t GROUP BY region")
    print("Result:", result)

    actual = dict(zip(result["region"], result["count_sales"]))
    assert actual == {"East": 4, "West": 4}, actual
    print("test_count_aggregate: PASS\n")


def test_string_where_clause():
    result = execute_query(
        "SELECT year, sales FROM t WHERE region='East'",
        table_paths={"t": OUT_PATH},
    )
    print("Query: SELECT year, sales FROM t WHERE region='East'")
    print("Result:", result)

    assert result["year"] == [2020, 2021, 2022, 2023]
    print("test_string_where_clause: PASS\n")


if __name__ == "__main__":
    setup()
    test_original_query()
    test_group_by_without_where()
    test_plain_select_with_where()
    test_count_aggregate()
    test_string_where_clause()

    os.remove(OUT_PATH)