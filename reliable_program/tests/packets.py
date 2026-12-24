import struct


def packet(fmt, *values):
    data = struct.pack(fmt, *values)
    return data + bytes([sum(data) % 256])
