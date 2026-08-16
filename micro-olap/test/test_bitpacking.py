"""
Run directly:
    python test/test_bitpacking.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from column_encodings import (
    bits_needed_for_max_value,
    bit_pack,
    bit_unpack,
    dictionary_encode,
)


def test_bits_needed():
    assert bits_needed_for_max_value(1) == 1   # values 0-1
    assert bits_needed_for_max_value(3) == 2   # values 0-3
    assert bits_needed_for_max_value(7) == 3   # values 0-7
    assert bits_needed_for_max_value(255) == 8  # values 0-255
    print("test_bits_needed: PASS\n")


def test_roundtrip_2bit():
    values = [0, 1, 3, 2]
    packed = bit_pack(values, bit_width=2)

    print("original values (2 bits each):", values)
    print("packed bytes:", packed, f"-> {len(packed)} byte(s)")
    print(f"binary: {packed[0]:08b}")

    assert len(packed) == 1  # 4 values * 2 bits = 8 bits = exactly 1 byte
    assert packed[0] == 0b00011110  # matches the docstring example exactly

    unpacked = bit_unpack(packed, bit_width=2, count=len(values))
    assert unpacked == values, f"Roundtrip failed: {unpacked} != {values}"
    print("test_roundtrip_2bit: PASS\n")


def test_roundtrip_uneven_bits():
    # 5 values that need 3 bits each = 15 bits total = doesn't divide
    # evenly into bytes (needs 2 bytes, with 1 padding bit at the end)
    values = [5, 0, 7, 2, 6]
    packed = bit_pack(values, bit_width=3)
    print(f"5 values * 3 bits = 15 bits -> packed into {len(packed)} bytes (with padding)")

    unpacked = bit_unpack(packed, bit_width=3, count=len(values))
    assert unpacked == values
    print("test_roundtrip_uneven_bits: PASS\n")


def test_rejects_out_of_range():
    try:
        bit_pack([0, 1, 4], bit_width=2)  # 4 doesn't fit in 2 bits (max is 3)
        assert False, "should have raised ValueError"
    except ValueError as e:
        print(f"correctly rejected out-of-range value: {e}")
    print("test_rejects_out_of_range: PASS\n")


def demo_full_pipeline_dictionary_plus_bitpack():
    """
    This is the payoff: combine dictionary encoding (Milestone 2 part 1)
    with REAL bit-packing (not just an estimate) on the same
    1,000,000-row, 2-distinct-value region column we've been using
    throughout this milestone.
    """
    values = ["East", "West"] * 500_000

    naive_bytes = sys.getsizeof(values)

    encoded = dictionary_encode(values)
    max_code = len(encoded.dictionary) - 1
    bit_width = bits_needed_for_max_value(max_code)

    packed_codes = bit_pack(encoded.codes, bit_width=bit_width)
    dict_bytes = sum(len(s.encode()) for s in encoded.dictionary)  # actual UTF-8 bytes
    total_real_bytes = dict_bytes + len(packed_codes)

    print("--- Full pipeline: dictionary encode + REAL bit-pack ---")
    print(f"distinct values:      {len(encoded.dictionary)} -> needs {bit_width} bit(s)/code")
    print(f"naive python list:    {naive_bytes:,} bytes")
    print(f"dictionary (strings): {dict_bytes} bytes")
    print(f"bit-packed codes:     {len(packed_codes):,} bytes  (ACTUAL bytes, not an estimate)")
    print(f"total:                {total_real_bytes:,} bytes")
    print(f"reduction:            {naive_bytes / total_real_bytes:.1f}x smaller")

    # prove full correctness end to end: unpack codes, then look up
    # each code in the dictionary, and confirm we get the original list back
    unpacked_codes = bit_unpack(packed_codes, bit_width=bit_width, count=len(encoded.codes))
    reconstructed = [encoded.dictionary[c] for c in unpacked_codes]
    assert reconstructed == values
    print("\nfull roundtrip correctness (dictionary + bit-pack): PASS")


if __name__ == "__main__":
    test_bits_needed()
    test_roundtrip_2bit()
    test_roundtrip_uneven_bits()
    test_rejects_out_of_range()
    demo_full_pipeline_dictionary_plus_bitpack()