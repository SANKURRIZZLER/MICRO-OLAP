"""
Milestone 6: Benchmark.

The reckoning. Everything so far has been about DESIGN CHOICES that
were argued to matter (columnar layout, encodings, zone maps,
vectorized batches). This milestone actually measures whether they
did -- by running the exact same query, on the exact same data, on
four different engines:

    1. Naive Python  -- loop over rows one at a time, no columnar
                         anything. This is the baseline every other
                         approach should beat.
    2. micro-olap     -- your engine, from Milestones 1-5, reading
                         from its own .molp file on disk.
    3. pandas         -- reads a CSV, then filters + groups with
                         pandas' vectorized (numpy-backed) operations.
    4. DuckDB         -- a real, production-grade columnar engine,
                         reading the same CSV directly.

Query being benchmarked (the one from the very first project
description):

    SELECT region, SUM(sales) FROM t WHERE year = 2023 GROUP BY region

Run directly:
    python test/benchmark.py
"""

import sys
import os
import time
import random
import csv

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column import Column, Table
from file_format import write_table
from query import execute_query

import pandas as pd
import duckdb


N_ROWS = 2_000_000
ROW_GROUP_SIZE = 100_000
MOLP_PATH = os.path.join(os.path.dirname(__file__), "_benchmark.molp")
CSV_PATH = os.path.join(os.path.dirname(__file__), "_benchmark.csv")


def generate_data():
    """
    Build 2,000,000 synthetic sales rows. Fixed seed so every run of
    this script (and every engine within a run) sees IDENTICAL data,
    which is the whole point of a fair benchmark.
    """
    random.seed(42)
    years = [2020, 2021, 2022, 2023]
    regions = ["East", "West", "North", "South"]

    year_col = [random.choice(years) for _ in range(N_ROWS)]
    region_col = [random.choice(regions) for _ in range(N_ROWS)]
    sales_col = [random.randint(1, 1000) for _ in range(N_ROWS)]

    return year_col, region_col, sales_col


def write_molp_file(year_col, region_col, sales_col):
    t = Table()
    t.add_column(Column.from_pylist("year", int, year_col))
    t.add_column(Column.from_pylist("region", str, region_col))
    t.add_column(Column.from_pylist("sales", int, sales_col))
    write_table(t, MOLP_PATH, row_group_size=ROW_GROUP_SIZE)


def write_csv_file(year_col, region_col, sales_col):
    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["year", "region", "sales"])
        writer.writerows(zip(year_col, region_col, sales_col))


def run_naive_python():
    """
    No columns, no batches, no encodings -- just loop over every row,
    row by row, exactly like reading straight out of the CSV one line
    at a time. This is the thing Milestone 1's opening explanation
    argued columnar storage beats.
    """
    totals = {}
    with open(CSV_PATH, "r", newline="") as f:
        reader = csv.reader(f)
        next(reader)  # skip header
        for row in reader:
            year, region, sales = row
            if int(year) == 2023:
                totals[region] = totals.get(region, 0) + int(sales)
    return totals


def run_micro_olap():
    result = execute_query(
        "SELECT region, SUM(sales) FROM t WHERE year=2023 GROUP BY region",
        table_paths={"t": MOLP_PATH},
    )
    return dict(zip(result["region"], result["sum_sales"]))


def run_pandas():
    df = pd.read_csv(CSV_PATH)
    filtered = df[df["year"] == 2023]
    grouped = filtered.groupby("region")["sales"].sum()
    return grouped.to_dict()


def run_duckdb():
    con = duckdb.connect()
    query = f"""
        SELECT region, SUM(sales) AS sum_sales
        FROM read_csv_auto('{CSV_PATH}')
        WHERE year = 2023
        GROUP BY region
    """
    rows = con.execute(query).fetchall()
    return {region: total for region, total in rows}


def time_it(label, fn, expected):
    start = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - start

    assert result == expected, f"{label} produced wrong result: {result} != {expected}"
    print(f"{label:15s} {elapsed:8.4f}s   result={result}")
    return elapsed


if __name__ == "__main__":
    print(f"Generating {N_ROWS:,} synthetic rows...")
    year_col, region_col, sales_col = generate_data()

    print("Writing .molp file (micro-olap format)...")
    t0 = time.perf_counter()
    write_molp_file(year_col, region_col, sales_col)
    print(f"  write time: {time.perf_counter() - t0:.4f}s (not counted in query benchmark)")

    print("Writing .csv file (for naive/pandas/duckdb)...")
    t0 = time.perf_counter()
    write_csv_file(year_col, region_col, sales_col)
    print(f"  write time: {time.perf_counter() - t0:.4f}s (not counted in query benchmark)\n")

    # ground truth, computed once, that every engine's result must match
    truth = {}
    for y, r, s in zip(year_col, region_col, sales_col):
        if y == 2023:
            truth[r] = truth.get(r, 0) + s

    print(f"--- Benchmarking: SELECT region, SUM(sales) FROM t WHERE year=2023 GROUP BY region ---")
    print(f"    ({N_ROWS:,} rows)\n")

    results = {}
    results["naive python"] = time_it("naive python", run_naive_python, truth)
    results["micro-olap"] = time_it("micro-olap", run_micro_olap, truth)
    results["pandas"] = time_it("pandas", run_pandas, truth)
    results["duckdb"] = time_it("duckdb", run_duckdb, truth)

    print("\n--- Summary (relative to naive python) ---")
    baseline = results["naive python"]
    for label, elapsed in results.items():
        print(f"{label:15s} {elapsed:8.4f}s   {baseline / elapsed:6.1f}x vs naive python")

    os.remove(MOLP_PATH)
    os.remove(CSV_PATH)