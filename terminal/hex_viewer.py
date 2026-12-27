"""Byte formatting for the terminal: hex dumps, text, binary, decimal and octal."""

import re

TEXT_MODES = ("Text", "ASCII", "UTF-16")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029]")
_ALIASES = {"UTF-8": "Text", "Text Only": "Text", "": "Text"}


def normalize_mode(mode):
    mode = str(mode or "").strip()
    return _ALIASES.get(mode, mode)


def to_text(data):
    """Decode as UTF-8 without losing anything: other bytes are shown as \\xNN."""
    text = data.decode("utf-8", errors="backslashreplace")
    return _CONTROL.sub(lambda m: f"\\x{ord(m.group()):02x}", text)


def to_hex(data, uppercase=True, leading_zeros=True):
    spec = ("02" if leading_zeros else "") + ("X" if uppercase else "x")
    return " ".join(format(b, spec) for b in data)


def to_ascii(data):
    return "".join(chr(b) if 32 <= b < 127 else "." for b in data)


def parse_hex(text):
    """Parse '01 03 FF', '0103FF' or '0x01, 0x03'. Raises ValueError when invalid."""
    tokens = re.sub(r"0[xX]", " ", text).replace(",", " ").split()
    if not tokens:
        raise ValueError("no hex digits")
    if len(tokens) > 1:
        tokens = [t.zfill(2) if len(t) == 1 else t for t in tokens]
    return bytes.fromhex("".join(tokens))


class HexViewer:
    """Formats frames according to the saved viewer settings."""

    def __init__(self, settings):
        self.settings = settings

    def format(self, data, mode=None):
        get = self.settings.get
        mode = normalize_mode(mode or get("hex/view_mode"))
        if mode == "HEX + ASCII":
            return self.dump(data)
        if mode in ("HEX", "Hex + Text"):
            text = to_hex(data, get("hex/uppercase"), get("hex/leading_zeros"))
            return f"{text}  |  {to_text(data)}" if mode == "Hex + Text" else text
        if mode == "ASCII":
            return to_ascii(data)
        if mode == "Binary":
            return " ".join(format(b, "08b") for b in data)
        if mode == "Decimal":
            return " ".join(str(b) for b in data)
        if mode == "Octal":
            return " ".join(format(b, "03o") for b in data)
        if mode == "UTF-16":
            text = data.decode("utf-16", errors="replace")
            return _CONTROL.sub(lambda m: f"\\x{ord(m.group()):02x}", text)
        return to_text(data)

    def dump(self, data):
        """Classic hex dump with the optional address/ASCII/binary/decimal columns."""
        get = self.settings.get
        width = max(1, get("hex/bytes_per_line"))
        digits = re.match(r"\d+", str(get("hex/byte_grouping")))
        group = int(digits.group()) if digits else 1
        upper, zeros = get("hex/uppercase"), get("hex/leading_zeros")

        def columns(chunk):
            cells = [to_hex(bytes([b]), upper, zeros).rjust(2) for b in chunk]
            if group == 1:
                return " ".join(cells)
            return "  ".join(" ".join(cells[i:i + group]) for i in range(0, len(cells), group))

        full = len(columns(bytes(width)))
        lines = []
        for offset in range(0, len(data), width):
            chunk = data[offset:offset + width]
            hex_part = columns(chunk)
            parts = []
            if get("hex/show_address"):
                spec = "08d" if get("hex/address_format") == "Decimal" else ("08X" if upper else "08x")
                parts.append(format(offset, spec))
            # Align the ASCII column only when the dump has several lines.
            parts.append(hex_part.ljust(full) if len(data) > width else hex_part)
            if get("hex/show_ascii"):
                parts.append(f"|{to_ascii(chunk)}|")
            if get("hex/show_binary"):
                parts.append(" ".join(format(b, "08b") for b in chunk))
            if get("hex/show_decimal"):
                parts.append(" ".join(str(b) for b in chunk))
            lines.append("  ".join(parts))
        return "\n".join(lines)
