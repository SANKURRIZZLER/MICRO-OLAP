"""
Milestone 3: File format.

Everything in Milestones 1-2 lived in memory. This is where we write
columns to an actual file on disk, laid out so a query can seek
directly to just the bytes it needs -- turning "read only what you
need" from a mental model into real, measurable seek/read behavior.

FILE LAYOUT (this is deliberately similar to how Parquet really works):

    [ row group 0: column chunk bytes, one after another ]
    [ row group 1: column chunk bytes, one after another ]
    ...
    [ FOOTER: JSON metadata -- for every row group, for every column,
              its byte offset, byte length, and min/max (zone map) ]
    [ FOOTER LENGTH: 8 raw bytes, a fixed-size integer telling the
              reader how many bytes to seek back from the end to find
              the start of the footer ]

Why put metadata at the END instead of the START (like a normal file
header)? Because when WRITING, you don't know each column chunk's
final byte length until after you've written it -- so you write data
first, track offsets/lengths as you go, and only write the footer
once everything else is already on disk. This "footer-based" layout
is exactly how real Parquet files work.

ROW GROUPS: instead of one giant column per file, data is split into
chunks of N rows each (a "row group"). This enables ZONE MAPS: each
row group stores the min/max value of each column *within that row
group*. If a query says `WHERE year = 2023` and a row group's max
year is 2020, the reader can skip that entire row group -- for every
column in it -- without reading a single byte of it.
"""

from __future__ import annotations
import json
import struct
from typing import Any, Dict, List, Optional, Sequence

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from column import Table, Column

MAGIC = b"MOLP1"          # simple file-type marker, written at the very start
FOOTER_LEN_SIZE = 8        # bytes reserved at the end of file for footer length


def _serialize_chunk(values: List[Any]) -> bytes:
    """
    Turn one column-chunk's worth of values into bytes.

    Using JSON here (not a real compact encoding) is a deliberate
    simplification for Milestone 3 -- the goal of this milestone is
    file LAYOUT (offsets, row groups, zone maps), not re-deriving the
    compact encodings you already built in Milestone 2. Wiring your
    dictionary/RLE/delta/bit-pack encoders in as the serialization
    step here is a great next exercise once this milestone works.
    """
    return json.dumps(values).encode("utf-8")


def _deserialize_chunk(data: bytes) -> List[Any]:
    return json.loads(data.decode("utf-8"))


def write_table(table: Table, path: str, row_group_size: int = 2) -> None:
    """
    Write a Table to disk, split into row groups, with a footer
    describing exactly where every column chunk lives (byte offset +
    length) and its min/max value (zone map).
    """
    footer: Dict[str, Any] = {"row_groups": []}
    column_names = list(table.columns.keys())
    total_rows = table.num_rows()

    with open(path, "wb") as f:
        f.write(MAGIC)

        start = 0
        while start < total_rows:
            end = min(start + row_group_size, total_rows)
            row_group_meta: Dict[str, Any] = {
                "num_rows": end - start,
                "columns": {},
            }

            for name in column_names:
                col = table.columns[name]
                chunk_values = [col[i] for i in range(start, end)]

                chunk_bytes = _serialize_chunk(chunk_values)
                offset = f.tell()          # WHERE in the file this chunk starts
                f.write(chunk_bytes)
                length = len(chunk_bytes)  # HOW MANY bytes it takes up

                # zone map: min/max ignoring nulls, so a predicate
                # like `year = 2023` can be checked against this
                # range without touching the actual chunk bytes
                non_null = [v for v in chunk_values if v is not None]
                col_min = min(non_null) if non_null else None
                col_max = max(non_null) if non_null else None

                row_group_meta["columns"][name] = {
                    "offset": offset,
                    "length": length,
                    "min": col_min,
                    "max": col_max,
                }

            footer["row_groups"].append(row_group_meta)
            start = end

        footer_bytes = json.dumps(footer).encode("utf-8")
        f.write(footer_bytes)
        # fixed-size trailer so the reader always knows exactly how
        # many bytes to step back from the end of the file
        f.write(struct.pack(">Q", len(footer_bytes)))  # ">Q" = big-endian 8-byte unsigned int


def read_footer(path: str) -> Dict[str, Any]:
    """Read just the footer metadata -- no column data touched at all."""
    with open(path, "rb") as f:
        f.seek(-FOOTER_LEN_SIZE, os.SEEK_END)
        footer_len_bytes = f.read(FOOTER_LEN_SIZE)
        (footer_len,) = struct.unpack(">Q", footer_len_bytes)

        f.seek(-FOOTER_LEN_SIZE - footer_len, os.SEEK_END)
        footer_bytes = f.read(footer_len)
        return json.loads(footer_bytes.decode("utf-8"))


class ReadStats:
    """Tracks how many bytes of actual COLUMN DATA were read, so we
    can prove -- not just claim -- that skipped columns/row groups
    really were never touched."""
    def __init__(self):
        self.column_bytes_read = 0
        self.row_groups_read = 0
        self.row_groups_skipped_by_zonemap = 0


def read_columns(
    path: str,
    column_names: Sequence[str],
    filter_column: Optional[str] = None,
    filter_equals: Optional[Any] = None,
) -> tuple[Dict[str, List[Any]], ReadStats]:
    """
    Read only the requested columns from disk.

    If filter_column/filter_equals are given, use each row group's
    zone map to SKIP entire row groups that can't possibly match --
    e.g. filter_column="year", filter_equals=2023 skips any row group
    whose max year is below 2023 or min year is above 2023, without
    reading a single byte of ANY column in that row group.
    """
    footer = read_footer(path)
    stats = ReadStats()
    result: Dict[str, List[Any]] = {name: [] for name in column_names}

    with open(path, "rb") as f:
        for rg in footer["row_groups"]:
            if filter_column is not None:
                zone = rg["columns"][filter_column]
                if zone["min"] is None or zone["max"] is None:
                    pass  # no data to judge by, don't skip
                elif not (zone["min"] <= filter_equals <= zone["max"]):
                    stats.row_groups_skipped_by_zonemap += 1
                    continue  # <-- the whole row group is skipped here

            stats.row_groups_read += 1
            for name in column_names:
                meta = rg["columns"][name]
                f.seek(meta["offset"])
                chunk_bytes = f.read(meta["length"])
                stats.column_bytes_read += len(chunk_bytes)
                result[name].extend(_deserialize_chunk(chunk_bytes))

    return result, stats


def iter_row_groups(
    path: str,
    column_names: Sequence[str],
    filter_column: Optional[str] = None,
    filter_equals: Optional[Any] = None,
):
    """
    Like read_columns, but a GENERATOR that yields one row group's
    worth of data at a time instead of reading the whole file up
    front. This is what lets the Milestone 4 execution engine pull
    data lazily, one batch at a time, instead of materializing an
    entire table in memory before doing any work -- exactly the
    Volcano/iterator model's `Next()` idea, just applied at the
    file-read layer.

    Yields: (columns_dict, num_rows) for each surviving row group,
    where columns_dict maps column_name -> list of values for just
    that row group.
    """
    footer = read_footer(path)

    with open(path, "rb") as f:
        for rg in footer["row_groups"]:
            if filter_column is not None:
                zone = rg["columns"][filter_column]
                if zone["min"] is not None and zone["max"] is not None:
                    if not (zone["min"] <= filter_equals <= zone["max"]):
                        continue  # zone map says this row group can't match -- skip it

            columns_dict: Dict[str, List[Any]] = {}
            for name in column_names:
                meta = rg["columns"][name]
                f.seek(meta["offset"])
                chunk_bytes = f.read(meta["length"])
                columns_dict[name] = _deserialize_chunk(chunk_bytes)

            yield columns_dict, rg["num_rows"]