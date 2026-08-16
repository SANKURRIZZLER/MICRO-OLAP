"""
Milestone 2, part 1: Dictionary encoding.

Use case: a column with few distinct values repeated many times
(e.g. `region` with only "East"/"West"/"North"/"South").

Instead of storing the same string object reference over and over
(the ~8MB-of-pointers problem from Milestone 1), we store:

  1. A `dictionary`: the list of UNIQUE values, each appearing once,
     in the order they were first seen.
  2. `codes`: one small integer per row, telling you WHICH index
     into the dictionary that row's real value is.

Example:
    values:      ["East", "West", "East", "East", "West"]
    dictionary:  ["East", "West"]          <- 2 unique values, stored once
    codes:       [0, 1, 0, 0, 1]           <- indices into dictionary

To decode: codes[i] tells you the index, dictionary[index] gives
you the real value back. No information is lost -- decode(encode(x))
must always equal x exactly.
"""

from __future__ import annotations
from typing import Any, List, NamedTuple


class DictionaryEncoded(NamedTuple):
    dictionary: List[Any]   # unique values, in first-seen order
    codes: List[int]        # one index per original row


def dictionary_encode(values: List[Any]) -> DictionaryEncoded:
    """
    Build a dictionary of unique values + a codes array of indices.

    We use a dict (value -> index) while building, because dict
    lookups are O(1), so this whole function is O(n) even though
    we're checking "have we seen this value before?" for every row.
    """
    value_to_index: dict[Any, int] = {}
    dictionary: List[Any] = []
    codes: List[int] = []

    for v in values:
        if v not in value_to_index:
            # first time seeing this value -- give it the next index
            value_to_index[v] = len(dictionary)
            dictionary.append(v)
        codes.append(value_to_index[v])

    return DictionaryEncoded(dictionary=dictionary, codes=codes)


def dictionary_decode(encoded: DictionaryEncoded) -> List[Any]:
    """Reconstruct the original values list from dictionary + codes."""
    return [encoded.dictionary[code] for code in encoded.codes]


def dictionary_encoded_size_estimate(encoded: DictionaryEncoded) -> int:
    """
    A rough, deliberately simple byte-size estimate for comparison
    purposes (NOT a precise memory measurement like sys.getsizeof).

    Assumes:
      - each dictionary entry costs ~ its string length + fixed overhead
      - each code costs a fixed number of bytes based on how many
        distinct values exist (this previews why bit-packing matters:
        with N distinct values you only need ceil(log2(N)) bits/code,
        but here we just use whole bytes for simplicity -- we'll get
        precise with the bit-packing milestone)
    """
    import math

    n_distinct = len(encoded.dictionary)
    if n_distinct <= 1:
        bytes_per_code = 1
    else:
        bits_needed = max(1, math.ceil(math.log2(n_distinct)))
        bytes_per_code = math.ceil(bits_needed / 8)

    dict_bytes = sum(len(str(v)) + 8 for v in encoded.dictionary)  # rough
    codes_bytes = len(encoded.codes) * bytes_per_code
    return dict_bytes + codes_bytes


# ---------------------------------------------------------------------
# Run-Length Encoding (RLE)
# ---------------------------------------------------------------------
"""
Use case: consecutive REPEATED values -- especially common after
sorting, or for columns like `year` where the same value tends to
show up in a long unbroken stretch.

Unlike dictionary encoding (which cares about how many DISTINCT
values exist), RLE cares about how many CONSECUTIVE repeats there
are. A column can have many distinct values and still compress
great with RLE, as long as each value shows up in long runs.

Example:
    values: [2023, 2023, 2023, 2022, 2022, 2021]
    runs:   [(2023, 3), (2022, 2), (2021, 1)]
            each pair is (value, how_many_times_in_a_row)

Important: RLE is order-sensitive and only catches ADJACENT repeats.
    [2023, 2022, 2023] -> [(2023,1), (2022,1), (2023,1)]  -- NO win here,
    because the repeats aren't consecutive. This is why RLE is often
    applied to columns that are sorted, or naturally arrive in sorted
    chunks (like a `year` column in a time-ordered log).
"""


class Run(NamedTuple):
    value: Any
    count: int


def rle_encode(values: List[Any]) -> List[Run]:
    """Compress consecutive repeated values into (value, count) runs."""
    if not values:
        return []

    runs: List[Run] = []
    current_value = values[0]
    current_count = 1

    for v in values[1:]:
        if v == current_value:
            current_count += 1
        else:
            runs.append(Run(current_value, current_count))
            current_value = v
            current_count = 1

    runs.append(Run(current_value, current_count))  # flush the last run
    return runs


def rle_decode(runs: List[Run]) -> List[Any]:
    """Expand (value, count) runs back into the original flat list."""
    values: List[Any] = []
    for run in runs:
        values.extend([run.value] * run.count)
    return values


def rle_encoded_size_estimate(runs: List[Run]) -> int:
    """
    Rough byte estimate: each run costs (value_size + count_size),
    vs the naive list costing one full value per original row.
    Deliberately simple, same spirit as the dictionary estimate.
    """
    return sum(len(str(r.value)) + 8 + 8 for r in runs)  # value + count (~8 bytes)


# ---------------------------------------------------------------------
# Delta encoding
# ---------------------------------------------------------------------
"""
Use case: numeric columns that increase steadily -- timestamps,
auto-incrementing IDs, sorted sensor readings. Consecutive values
tend to be CLOSE to each other even when the absolute numbers are
huge.

Instead of storing the full number every time, store the FIRST
value in full, then store how much each next value differs from
the one before it (the "delta"). Deltas are usually small numbers,
even when the values themselves are enormous -- and small numbers
take fewer bits to represent (this sets up bit-packing later).

Example:
    values: [1000, 1001, 1002, 1005, 1006]
    first:  1000
    deltas: [1, 1, 3, 1]     <- each is (this value - previous value)

To decode: start at `first`, then keep adding each delta to
reconstruct the running value.

Important: delta encoding doesn't require the data to be strictly
increasing -- deltas can be negative if values go down. It just
works best (smallest deltas) when consecutive values are close
together, which sorted/monotonic data naturally gives you.
"""


class DeltaEncoded(NamedTuple):
    first: Any             # the first value, stored in full
    deltas: List[Any]      # values[i] - values[i-1], for i = 1..n-1


def delta_encode(values: List[Any]) -> DeltaEncoded:
    """Store the first value in full, then successive differences."""
    if not values:
        return DeltaEncoded(first=None, deltas=[])

    first = values[0]
    deltas = [values[i] - values[i - 1] for i in range(1, len(values))]
    return DeltaEncoded(first=first, deltas=deltas)


def delta_decode(encoded: DeltaEncoded) -> List[Any]:
    """Reconstruct the original values by accumulating deltas."""
    if encoded.first is None and not encoded.deltas:
        return []

    values = [encoded.first]
    running = encoded.first
    for d in encoded.deltas:
        running = running + d
        values.append(running)
    return values


def delta_encoded_size_estimate(encoded: DeltaEncoded) -> int:
    """
    Rough byte estimate. Key idea: a delta's byte cost should scale
    with how BIG the delta number is, not always a fixed 8 bytes --
    small deltas (like 1) need far fewer bytes than the full original
    value (like 1,700,000,000 for a timestamp) would.

    This is a simplified stand-in for real variable-length integer
    encoding; bit-packing will make this precise.
    """
    def bytes_needed(n: int) -> int:
        n = abs(n)
        if n == 0:
            return 1
        return max(1, (n.bit_length() + 7) // 8)

    first_bytes = bytes_needed(encoded.first) if encoded.first else 1
    delta_bytes = sum(bytes_needed(d) for d in encoded.deltas)
    return first_bytes + delta_bytes
#     ---------------------------------------------------------------------
# Bit-packing
# ---------------------------------------------------------------------
"""
Use case: a list of small non-negative integers (e.g. dictionary
codes, booleans, small deltas) where each value fits in far fewer
bits than a full machine word.
 
Everything so far (dictionary_encoded_size_estimate,
rle_encoded_size_estimate, delta_encoded_size_estimate) has been
an ESTIMATE -- we reasoned about how many bytes something "would"
take without actually building compact binary data. Bit-packing is
where we stop estimating and actually produce real packed bytes.
 
The idea: if every value in a list is guaranteed to fit in, say,
2 bits (values 0-3), don't spend a whole 8-bit byte (let alone a
64-bit Python int) storing each one. Pack them edge-to-edge into a
single stream of bits, so 4 two-bit values fit into a single byte:
 
    values (2 bits each): [0, 1, 3, 2]
    binary:                00 01 11 10
    packed into 1 byte:    00011110   <- one single byte holds all 4!
 
We build this bit-by-bit using a "bit buffer": an integer accumulator
that we shift bits into, and every time we've accumulated 8 bits we
peel off a full byte and emit it. This is genuinely how real columnar
formats (and Arrow's boolean/bitmap arrays) pack data at the byte
level.
"""
 
 
def bits_needed_for_max_value(max_value: int) -> int:
    """
    How many bits are needed to represent all integers from 0 up to
    and including max_value? E.g. max_value=3 (values 0,1,2,3) needs
    2 bits (2**2 = 4 possible values, covers 0-3).
    """
    if max_value <= 0:
        return 1
    return max_value.bit_length()
 
 
def bit_pack(values: List[int], bit_width: int) -> bytes:
    """
    Pack a list of small non-negative integers into a compact byte
    string, using exactly `bit_width` bits per value.
 
    Every value must satisfy: 0 <= value < 2**bit_width
    (the caller is responsible for choosing a big-enough bit_width,
    typically via bits_needed_for_max_value on the actual data).
    """
    max_allowed = (1 << bit_width) - 1
    for v in values:
        if not (0 <= v <= max_allowed):
            raise ValueError(
                f"value {v} doesn't fit in {bit_width} bits "
                f"(max allowed is {max_allowed})"
            )
 
    bit_buffer = 0     # accumulates bits as we go
    bits_in_buffer = 0  # how many bits are currently sitting in bit_buffer
    out = bytearray()
 
    for v in values:
        # shift the existing buffer left to make room, then OR in the
        # new value's bits at the bottom
        bit_buffer = (bit_buffer << bit_width) | v
        bits_in_buffer += bit_width
 
        # peel off as many full bytes as we now have available
        while bits_in_buffer >= 8:
            bits_in_buffer -= 8
            byte = (bit_buffer >> bits_in_buffer) & 0xFF
            out.append(byte)
 
    # any leftover bits that don't fill a whole byte get padded and
    # flushed out as one final partial byte
    if bits_in_buffer > 0:
        byte = (bit_buffer << (8 - bits_in_buffer)) & 0xFF
        out.append(byte)
 
    return bytes(out)
 
 
def bit_unpack(packed: bytes, bit_width: int, count: int) -> List[int]:
    """
    Reverse of bit_pack: given the packed bytes, the bit_width used,
    and how many original values there were (needed because the last
    byte may contain padding bits we must ignore), reconstruct the
    original list of integers exactly.
    """
    bit_buffer = 0
    bits_in_buffer = 0
    values: List[int] = []
    mask = (1 << bit_width) - 1
 
    for byte in packed:
        bit_buffer = (bit_buffer << 8) | byte
        bits_in_buffer += 8
 
        # pull out as many complete bit_width-sized values as we can
        while bits_in_buffer >= bit_width and len(values) < count:
            bits_in_buffer -= bit_width
            value = (bit_buffer >> bits_in_buffer) & mask
            values.append(value)
 
    return values