import math
import struct
from dataclasses import dataclass


@dataclass(frozen=True)
class Sensor:
    name: str
    port: int
    layout: struct.Struct
    filename: str
    header: tuple[str, ...]

    @property
    def packet_size(self):
        return self.layout.size + 1

    def parse(self, packet):
        if len(packet) != self.packet_size:
            return None
        payload = packet[:-1]
        if sum(payload) % 256 != packet[-1]:
            return None
        return self.layout.unpack(payload)

    def key(self, data):
        # Считаем -0 и +0 одинаковыми. Все NaN тоже.
        if self.port == 5123:
            timestamp, temp, pressure = data
            if temp == 0:
                temp = 0.0
            elif math.isnan(temp):
                temp = math.nan
            data = (timestamp, temp, pressure)
        return self.layout.pack(*data)


TEMP_PRESSURE = Sensor(
    "server1",
    5123,
    struct.Struct(">Qfh"),
    "temp_pressure.csv",
    ("timestamp_us", "temperature", "pressure"),
)
ACCEL = Sensor(
    "server2",
    5124,
    struct.Struct(">Qiii"),
    "accel.csv",
    ("timestamp_us", "x", "y", "z"),
)
