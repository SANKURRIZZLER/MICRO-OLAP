"""
Run directly:
    python test/test_rle.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column_encodings import rle_encode, rle_decode, rle_encoded_size_estimate, Run


def test_roundtrip_basic():
    values = [2023, 2023, 2023, 2022, 2022, 2021]
    runs = rle_encode(values)

    print("runs:", runs)
    assert runs == [Run(2023, 3), Run(2022, 2), Run(2021, 1)]

    decoded = rle_decode(runs)
    assert decoded == values, f"Roundtrip failed: {decoded} != {values}"
    print("test_roundtrip_basic: PASS\n")


def test_no_repeats_no_win():
    # every value is different from its neighbor -- RLE produces
    # one run per value, i.e. NO compression at all. This is the
    # "RLE isn't always a win" case mentioned in the module docstring.
    values = [2023, 2022, 2023, 2021]
    runs = rle_encode(values)
    assert len(runs) == len(values)  # no runs collapsed
    assert rle_decode(runs) == values
    print("test_no_repeats_no_win: PASS\n")


def test_all_same_value():
    values = ["East"] * 1000
    runs = rle_encode(values)
    assert runs == [Run("East", 1000)]
    assert rle_decode(runs) == values
    print("test_all_same_value: PASS\n")


def test_empty():
    assert rle_encode([]) == []
    assert rle_decode([]) == []
    print("test_empty: PASS\n")


def demo_size_win_sorted_vs_unsorted():
    # SORTED: year column where each year appears in a long unbroken run
    sorted_years = [2020] * 250_000 + [2021] * 250_000 + [2022] * 250_000 + [2023] * 250_000

    # SHUFFLED: same exact values, same distinct count, just reordered
    # so repeats are no longer adjacent
    import random
    shuffled_years = sorted_years[:]
    random.seed(42)
    random.shuffle(shuffled_years)

    naive_bytes = sys.getsizeof(sorted_years)

    sorted_runs = rle_encode(sorted_years)
    shuffled_runs = rle_encode(shuffled_years)

    sorted_est = rle_encoded_size_estimate(sorted_runs)
    shuffled_est = rle_encoded_size_estimate(shuffled_runs)

    print("--- Same 1,000,000 values, sorted vs shuffled ---")
    print(f"naive python list:            {naive_bytes:,} bytes")
    print(f"RLE on SORTED data:  {len(sorted_runs):>10} runs, ~{sorted_est:,} bytes")
    print(f"RLE on SHUFFLED data:{len(shuffled_runs):>10} runs, ~{shuffled_est:,} bytes")
    print("\nSame data, same distinct-value count -- but order changes")
    print("everything for RLE. This is why RLE is usually paired with")
    print("sorting, or applied to columns that arrive naturally ordered.")

    assert rle_decode(sorted_runs) == sorted_years
    assert rle_decode(shuffled_runs) == shuffled_years
    print("\nroundtrip correctness (both cases): PASS")


if __name__ == "__main__":
    test_roundtrip_basic()
    test_no_repeats_no_win()
    test_all_same_value()
    test_empty()
    demo_size_win_sorted_vs_unsorted()