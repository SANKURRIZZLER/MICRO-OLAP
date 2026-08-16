# MICRO-OLAP

# micro-olap

A miniature columnar OLAP query engine, built from scratch in Python
— the same family of ideas behind DuckDB, ClickHouse, and Spark's
execution layer, scaled down to something you can read end to end.

Given a query like:

```sql
SELECT region, SUM(sales) FROM t WHERE year = 2023 GROUP BY region
```

micro-olap stores the underlying data column-by-column, compresses it
with dictionary/RLE/delta/bit-packing encodings, writes it to an
on-disk file format with byte-offset metadata and min/max zone maps,
and executes the query as a chain of vectorized batch operators
(Scan → Filter → Aggregate) — parsed directly from the SQL string
above.

## Why columnar storage

A normal (row-oriented) database stores each row's fields together.
Analytical queries usually touch only a few columns out of many, so
storing column-by-column means the engine only reads the bytes it
actually needs, and similar values sitting next to each other
compress far better. This project builds that idea up from first
principles, one milestone at a time, and measures whether each
design choice actually helped.

## Project structure

```
src/
  column.py            Milestone 1 — Column/Table storage core (values + validity bitmap)
  column_encodings.py  Milestone 2 — dictionary encoding, RLE, delta encoding, bit-packing
  file_format.py        Milestone 3 — on-disk format: row groups, byte offsets, zone maps
  execution.py           Milestone 4 — vectorized Batch + Volcano-model operators
  query.py                Milestone 5 — SQL-ish parser -> operator tree

tests/
  test_column.py         Milestone 1 tests
  test_encodings.py       Milestone 2 tests (dictionary encoding)
  test_rle.py              Milestone 2 tests (RLE)
  test_delta.py            Milestone 2 tests (delta encoding)
  test_bitpacking.py       Milestone 2 tests (bit-packing + full pipeline demo)
  test_file_format.py      Milestone 3 tests (selective reads, zone-map skipping)
  test_execution.py        Milestone 4 tests (operator tree, full query)
  test_query.py             Milestone 5 tests (real SQL-ish query strings)
  benchmark.py               Milestone 6 — micro-olap vs. naive Python vs. pandas vs. DuckDB
  repl.py                      Milestone 7 — interactive query REPL (load any CSV, type queries)

full_project_recap.md    Full write-up explaining every milestone and every piece of code
milestone2_recap.md       Deep-dive write-up on the four encodings specifically
```

## Running it

Requires Python 3.10+. No dependencies for Milestones 1-5 and 7
(standard library only). Milestone 6's benchmark needs:

```bash
pip install pandas duckdb
```

Run any test/demo script directly, e.g.:

```bash
python tests/test_bitpacking.py
python tests/test_query.py
python tests/benchmark.py
python tests/repl.py          # interactive: load a CSV, type your own queries
```

## What was actually measured

- **Compression**: dictionary encoding + bit-packing together achieved
  a real, verified **64x size reduction** on a 1,000,000-row
  low-cardinality column (8,000,056 bytes → 125,008 bytes),
  round-tripped back to the exact original data.
- **I/O savings**: selective column reads and zone-map row-group
  skipping were proven with actual measured byte counts, not just
  claimed — e.g. a `WHERE year=2023` query against sorted data skips
  3 of 4 row groups (0 bytes read from any column in them), reading
  only the 1 row group that could possibly match.
- **Performance**: benchmarked against naive row-by-row Python,
  pandas, and DuckDB on 2,000,000 rows running the same query.
  DuckDB and pandas won clearly (as expected from mature, optimized
  engines); micro-olap roughly tied naive Python — traced to JSON
  being used as the on-disk chunk serialization format in Milestone
  3, which swallows most of the columnar design's theoretical
  advantage. A natural next step: replace that JSON serialization
  with the project's own Milestone 2 encoders.

## Roadmap

- [ ] Replace JSON chunk serialization with the project's own
      dictionary/bit-packing encoders, and re-benchmark
- [ ] Port the engine to C++ation
  with the project's own Milestone 2 encoders.

