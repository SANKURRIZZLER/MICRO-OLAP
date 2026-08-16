"""
Run directly:
    python test/test_encodings.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column_encodings import dictionary_encode, dictionary_decode, dictionary_encoded_size_estimate


def test_roundtrip_small():
    values = ["East", "West", "East", "East", "West"]
    encoded = dictionary_encode(values)

    print("dictionary:", encoded.dictionary)
    print("codes:     ", encoded.codes)

    assert encoded.dictionary == ["East", "West"]
    assert encoded.codes == [0, 1, 0, 0, 1]

    decoded = dictionary_decode(encoded)
    assert decoded == values, f"Roundtrip failed: {decoded} != {values}"
    print("test_roundtrip_small: PASS\n")


def test_roundtrip_with_repeats_and_order():
    # order of first appearance matters for the dictionary indices,
    # but decode() must still reconstruct the exact original list
    values = ["North", "South", "North", "East", "South", "South"]
    encoded = dictionary_encode(values)
    decoded = dictionary_decode(encoded)
    assert decoded == values
    print("test_roundtrip_with_repeats_and_order: PASS\n")


def test_all_same_value():
    values = ["East"] * 1000
    encoded = dictionary_encode(values)
    assert encoded.dictionary == ["East"]
    assert encoded.codes == [0] * 1000
    assert dictionary_decode(encoded) == values
    print("test_all_same_value: PASS\n")


def demo_size_win():
    values = ["East", "West"] * 500_000  # 1,000,000 rows, 2 distinct values

    naive_bytes = sys.getsizeof(values)

    encoded = dictionary_encode(values)
    estimated_encoded_bytes = dictionary_encoded_size_estimate(encoded)

    print("--- 1,000,000-row region column, 2 distinct values ---")
    print(f"naive python list:          {naive_bytes:,} bytes")
    print(f"dictionary-encoded (est.):  {estimated_encoded_bytes:,} bytes")
    print(f"reduction:                  {naive_bytes / estimated_encoded_bytes:.1f}x smaller")

    # prove it's lossless even at this size
    decoded = dictionary_decode(encoded)
    assert decoded == values
    print("roundtrip correctness: PASS")


if __name__ == "__main__":
    test_roundtrip_small()
    test_roundtrip_with_repeats_and_order()
    test_all_same_value()
    demo_size_win()