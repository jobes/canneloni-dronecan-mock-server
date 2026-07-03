class BitReader:
    """
    A utility class to decode a sequence of bits from little-endian bytes.
    Useful for DroneCAN DSDL deserialization which uses non-byte-aligned types.
    """
    def __init__(self, data: bytes) -> None:
        self.bit_string: str = "".join(f"{b:08b}" for b in data)
        self.offset: int = 0

    def read_unsigned(self, bits: int) -> int:
        """Reads an unsigned integer of a specific bit width."""
        val = 0
        num_bytes = (bits + 7) // 8
        for k in range(num_bytes):
            low = k * 8
            high = min(bits - 1, k * 8 + 7)
            num_bits = high - low + 1
            segment = self.bit_string[self.offset : self.offset + num_bits]
            self.offset += num_bits
            if not segment:
                break
            val_byte = int(segment, 2)
            val |= (val_byte << low)
        return val

    def read_signed(self, bits: int) -> int:
        """Reads a two's complement signed integer of a specific bit width."""
        val = self.read_unsigned(bits)
        if val & (1 << (bits - 1)):
            val -= (1 << bits)
        return val
