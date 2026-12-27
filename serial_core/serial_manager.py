"""Serial port discovery."""

import re

import serial.tools.list_ports


def _natural_key(name):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]


class SerialManager:

    @staticmethod
    def get_ports():
        """Return [(device, description)], ordered so COM3 comes before COM10."""
        ports = serial.tools.list_ports.comports()
        return sorted(((p.device, p.description or p.device) for p in ports),
                      key=lambda item: _natural_key(item[0]))
