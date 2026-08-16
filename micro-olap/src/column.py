"""
Milestone 1: Column storage core.

The whole point of columnar storage is: don't store rows.
Store one contiguous block of values PER COLUMN, plus a separate
"validity bitmap" that tracks which entries are null.

Why not just use `None` inside the values list to mark nulls?
Because real columnar engines want the values array to hold a
homogeneous, tightly-packed run of actual typed values (ints,
floats) with no None objects breaking that up -- None doesn't
fit inside a fixed-width slot the way a real int/float does, and
mixing it in kills cache-friendliness and compression. So instead,
nulls are tracked *out-of-band* in a separate bitmap, and the
values array just holds a placeholder (e.g. 0) at null positions.
"""

from __future__ import annotations
from typing import Any, List, Optional


class Column:
    """
    A single column's data: a flat list of values + a validity bitmap.

    validity[i] == True  -> values[i] is real data
    validity[i] == False -> values[i] is null (the actual stored value
                             at that index is meaningless/placeholder)
    """

    def __init__(self, name: str, dtype: type):
        self.name = name
        self.dtype = dtype
        self.values: List[Any] = []
        self.validity: List[bool] = []  # will become a real bitpacked
                                         # bitmap in Milestone 2

    def append(self, value: Optional[Any]) -> None:
        """Append one value. Pass None to append a null."""
        if value is None:
            self.validity.append(False)
            # placeholder -- 0 for numeric types, "" for strings
            self.values.append(self.dtype())
        else:
            self.validity.append(True)
            self.values.append(value)

    def __len__(self) -> int:
        return len(self.values)

    def __getitem__(self, i: int) -> Optional[Any]:
        """Random access, materializing nulls as None for convenience."""
        return self.values[i] if self.validity[i] else None

    def to_list(self) -> List[Optional[Any]]:
        """Materialize the whole column as a normal Python list (with
        None for nulls). Useful for debugging / tests, NOT something a
        real engine would do on a hot path."""
        return [self[i] for i in range(len(self))]

    @classmethod
    def from_pylist(cls, name: str, dtype: type, pylist: List[Optional[Any]]) -> "Column":
        col = cls(name, dtype)
        for v in pylist:
            col.append(v)
        return col

    def __repr__(self) -> str:
        return f"Column(name={self.name!r}, dtype={self.dtype.__name__}, len={len(self)})"


class Table:
    """
    A very thin wrapper: a table is just a dict of columns, all the
    same length. This is the columnar equivalent of a list-of-rows.
    """

    def __init__(self):
        self.columns: dict[str, Column] = {}

    def add_column(self, col: Column) -> None:
        if self.columns:
            existing_len = len(next(iter(self.columns.values())))
            if len(col) != existing_len:
                raise ValueError(
                    f"Column {col.name!r} has length {len(col)}, "
                    f"expected {existing_len} to match existing columns"
                )
        self.columns[col.name] = col

    def num_rows(self) -> int:
        if not self.columns:
            return 0
        return len(next(iter(self.columns.values())))

    def __repr__(self) -> str:
        cols = ", ".join(self.columns.keys())
        return f"Table(rows={self.num_rows()}, columns=[{cols}])"