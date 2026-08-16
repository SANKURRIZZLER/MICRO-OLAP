"""
Milestone 4: Vectorized execution engine.

Two ideas combine here:

1. VECTORIZED PROCESSING: instead of handling one row at a time (slow,
   poor CPU cache use, lots of Python per-row overhead), operators
   work on BATCHES of many rows at once -- here, one row group at a
   time (in a real engine this would be a few thousand rows, an
   Arrow-style "record batch"). Each Batch is arrays of raw values
   for each column, all the same length.

2. THE VOLCANO / ITERATOR MODEL: every operator has a `Next()` method
   that returns the next Batch, or None when it's exhausted. Operators
   chain together by each one calling `Next()` on the operator BELOW
   it and transforming what comes back -- exactly like Unix pipes
   (`cmd1 | cmd2 | cmd3`), except each "pipe" carries a whole batch of
   rows instead of a single line of text.

    Scan.Next() -> Batch -> Filter.Next() -> Batch -> Aggregate.Next() -> Batch

Nothing pulls MORE data than it needs to: if Aggregate never calls
Next() again after getting one batch, Scan never reads a second row
group. Data flows lazily, on demand, pulled from the top.
"""

from __future__ import annotations
from typing import Any, Callable, Dict, List, Optional
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from file_format import iter_row_groups


class Batch:
    """
    A batch of rows, stored column-by-column (staying consistent with
    everything so far). `columns` maps column name -> list of values,
    all lists the same length (`num_rows`).
    """

    def __init__(self, columns: Dict[str, List[Any]]):
        self.columns = columns
        lengths = {len(v) for v in columns.values()}
        assert len(lengths) <= 1, "all columns in a Batch must have the same length"
        self.num_rows = lengths.pop() if lengths else 0

    def __repr__(self) -> str:
        return f"Batch(rows={self.num_rows}, columns={list(self.columns.keys())})"


class Operator:
    """Base class: every operator implements Next() -> Optional[Batch]."""

    def next(self) -> Optional[Batch]:
        raise NotImplementedError


class ScanOperator(Operator):
    """
    The bottom of every operator tree: reads row groups from a file
    on disk (via Milestone 3's iter_row_groups), one at a time, and
    hands each one up as a Batch. This is where zone-map row-group
    skipping actually happens -- it's baked into iter_row_groups.
    """

    def __init__(
        self,
        path: str,
        column_names: List[str],
        filter_column: Optional[str] = None,
        filter_equals: Optional[Any] = None,
    ):
        self._row_group_iter = iter_row_groups(
            path, column_names, filter_column, filter_equals
        )

    def next(self) -> Optional[Batch]:
        try:
            columns_dict, _num_rows = next(self._row_group_iter)
        except StopIteration:
            return None
        return Batch(columns_dict)


class FilterOperator(Operator):
    """
    Pulls a batch from its child, applies a row-level predicate, and
    returns a new (usually smaller) batch containing only the rows
    that pass. This is the ROW-level filter mentioned at the end of
    Milestone 3 -- it runs AFTER zone-map row-group skipping, catching
    the rows within a surviving row group that still don't match.

    "Vectorized comparison producing a selection bitmap" (from your
    original project description) happens in two steps here:
    build a list of True/False (the "bitmap"), then compact every
    column down to just the rows where it's True.
    """

    def __init__(self, child: Operator, column: str, predicate: Callable[[Any], bool]):
        self.child = child
        self.column = column
        self.predicate = predicate

    def next(self) -> Optional[Batch]:
        while True:
            batch = self.child.next()
            if batch is None:
                return None  # child is exhausted, nothing left to filter

            # step 1: the selection bitmap -- one True/False per row
            selection = [self.predicate(v) for v in batch.columns[self.column]]

            # step 2: compact every column down to just the surviving rows
            filtered_columns = {
                name: [v for v, keep in zip(values, selection) if keep]
                for name, values in batch.columns.items()
            }
            filtered_batch = Batch(filtered_columns)

            if filtered_batch.num_rows > 0:
                return filtered_batch
            # this batch had zero surviving rows (e.g. the row group's
            # zone map let it through, but every individual row still
            # failed the predicate) -- loop around and pull the NEXT
            # batch from the child instead of returning an empty one
            continue


class ProjectOperator(Operator):
    """Keeps only the requested columns from each batch, in order."""

    def __init__(self, child: Operator, column_names: List[str]):
        self.child = child
        self.column_names = column_names

    def next(self) -> Optional[Batch]:
        batch = self.child.next()
        if batch is None:
            return None
        projected = {name: batch.columns[name] for name in self.column_names}
        return Batch(projected)


class HashAggregateOperator(Operator):
    """
    GROUP BY group_column, aggregating agg_column with agg_func
    (e.g. sum). This is the one operator that can't be purely
    "streaming" the way Filter/Project are -- it needs to see EVERY
    row before it can know the final total for any group, so on the
    first call to next(), it drains the ENTIRE child (calling
    child.next() in a loop until it returns None), maintaining a hash
    table keyed by group value the whole time. Only after that loop
    finishes does it emit one final Batch with the aggregated result.
    A second call to next() then returns None, since there's nothing
    left to give.
    """

    def __init__(
        self,
        child: Operator,
        group_column: str,
        agg_column: str,
        agg_func=sum,
        output_column_name: Optional[str] = None,
    ):
        self.child = child
        self.group_column = group_column
        self.agg_column = agg_column
        self.agg_func = agg_func
        # deriving a name from agg_func.__name__ breaks for functions
        # like Python's builtin `len` (used for COUNT), whose __name__
        # is "len" -- so callers that care about the exact output name
        # (like Milestone 5's parser) should pass one explicitly
        self.output_column_name = output_column_name or f"{agg_func.__name__}_{agg_column}"
        self._done = False

    def next(self) -> Optional[Batch]:
        if self._done:
            return None
        self._done = True

        # hash table: group value -> list of agg_column values seen
        # for that group so far (a real engine would keep a running
        # sum instead of a list, for O(1) memory per group -- this
        # keeps the full list so agg_func can be anything, not just sum)
        groups: Dict[Any, List[Any]] = {}

        while True:
            batch = self.child.next()
            if batch is None:
                break
            for group_val, agg_val in zip(
                batch.columns[self.group_column], batch.columns[self.agg_column]
            ):
                groups.setdefault(group_val, []).append(agg_val)

        result_group_col: List[Any] = []
        result_agg_col: List[Any] = []
        for group_val, values in groups.items():
            result_group_col.append(group_val)
            result_agg_col.append(self.agg_func(values))

        return Batch({
            self.group_column: result_group_col,
            self.output_column_name: result_agg_col,
        })


def run_to_completion(op: Operator) -> List[Batch]:
    """Convenience: pull every batch from an operator tree until exhausted."""
    batches = []
    while True:
        batch = op.next()
        if batch is None:
            break
        batches.append(batch)
    return batches