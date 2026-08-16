"""
Run directly:
    python test/test_delta.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column_encodings import delta_encode, delta_decode, delta_encoded_size_estimate, DeltaEncoded


def test_roundtrip_basic():
    values = [1000, 1001, 1002, 1005, 1006]
    encoded = delta_encode(values)

    print("first: ", encoded.first)
    print("deltas:", encoded.deltas)

    assert encoded.first == 1000
    assert encoded.deltas == [1, 1, 3, 1]

    decoded = delta_decode(encoded)
    assert decoded == values, f"Roundtrip failed: {decoded} != {values}"
    print("test_roundtrip_basic: PASS\n")


def test_decreasing_values():
    # delta encoding doesn't require increasing data -- deltas
    # can just go negative
    values = [500, 480, 460, 470]
    encoded = delta_encode(values)
    assert encoded.deltas == [-20, -20, 10]
    assert delta_decode(encoded) == values
    print("test_decreasing_values: PASS\n")


def test_empty():
    encoded = delta_encode([])
    assert encoded == DeltaEncoded(first=None, deltas=[])
    assert delta_decode(encoded) == []
    print("test_empty: PASS\n")


def test_single_value():
    values = [42]
    encoded = delta_encode(values)
    assert encoded.first == 42
    assert encoded.deltas == []
    assert delta_decode(encoded) == values
    print("test_single_value: PASS\n")


def demo_size_win_timestamps():
    # Simulate 1,000,000 sequential Unix timestamps, one per second,
    # starting from some large real-world timestamp. The absolute
    # numbers are huge, but consecutive values only differ by ~1.
    start = 1_755_000_000  # a real-ish Unix timestamp
    timestamps = [start + i for i in range(1_000_000)]

    naive_bytes = sys.getsizeof(timestamps)

    encoded = delta_encode(timestamps)
    encoded_est = delta_encoded_size_estimate(encoded)

    print("--- 1,000,000 sequential timestamps ---")
    print(f"naive python list:   {naive_bytes:,} bytes")
    print(f"delta-encoded (est): {encoded_est:,} bytes")
    print(f"reduction:           {naive_bytes / encoded_est:.1f}x smaller")
    print(f"\nfirst raw value:  {timestamps[0]:,} (needs many bytes)")
    print(f"typical delta:    {encoded.deltas[0]} (needs 1 byte)")

    assert delta_decode(encoded) == timestamps
    print("\nroundtrip correctness: PASS")


def demo_random_vs_sequential():
    # contrast: random (non-monotonic) numbers of similar magnitude
    # don't get nearly the same benefit, because deltas are just as
    # large and unpredictable as the original values
    import random
    random.seed(42)
    start = 1_755_000_000
    random_values = [start + random.randint(0, 10_000_000) for _ in range(100_000)]

    encoded = delta_encode(random_values)
    est = delta_encoded_size_estimate(encoded)
    naive = sys.getsizeof(random_values)

    print("\n--- 100,000 RANDOM (non-sequential) values, for contrast ---")
    print(f"naive python list:   {naive:,} bytes")
    print(f"delta-encoded (est): {est:,} bytes")
    print("Much less of a win here -- deltas between random jumps are")
    print("just as large/unpredictable as the raw values, so there's")
    print("little to compress. Delta encoding pays off on ordered data.")

    assert delta_decode(encoded) == random_values


if __name__ == "__main__":
    test_roundtrip_basic()
    test_decreasing_values()
    test_empty()
    test_single_value()
    demo_size_win_timestamps()
    demo_random_vs_sequential()