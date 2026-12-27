"""Serial I/O worker. Lives in its own QThread and only ever handles raw bytes."""

import time

import serial
from PyQt5.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot

DATA_BITS = {"5": serial.FIVEBITS, "6": serial.SIXBITS,
             "7": serial.SEVENBITS, "8": serial.EIGHTBITS}
PARITY = {"None": serial.PARITY_NONE, "Even": serial.PARITY_EVEN, "Odd": serial.PARITY_ODD,
          "Mark": serial.PARITY_MARK, "Space": serial.PARITY_SPACE}
STOP_BITS = {"1": serial.STOPBITS_ONE, "1.5": serial.STOPBITS_ONE_POINT_FIVE,
             "2": serial.STOPBITS_TWO}

MAX_READ = 65536       # bytes taken from the driver per poll
MAX_LATENCY = 0.5      # seconds before an unbroken stream is shown anyway


class Framer:
    """Groups a byte stream into frames.

    Line mode splits on newline. In both modes a silent gap ends the frame, so
    prompts and binary replies without a newline are still delivered.
    """

    def __init__(self):
        self.line_mode = True
        self.idle = 0.05
        self.max_frame = 4096
        self.clear()

    def clear(self):
        self._buffer = bytearray()
        self._first = self._last = 0.0

    def feed(self, data, now):
        if not self._buffer:
            self._first = now
        self._last = now
        self._buffer += data

        frames = []
        if self.line_mode and b"\n" in data:
            *lines, rest = bytes(self._buffer).split(b"\n")
            frames = [line[:-1] if line.endswith(b"\r") else line for line in lines]
            self._buffer = bytearray(rest)
            self._first = now
        while len(self._buffer) >= self.max_frame:
            frames.append(bytes(self._buffer[:self.max_frame]))
            del self._buffer[:self.max_frame]
        return frames

    def poll(self, now):
        """Return the pending frame if the line went quiet or it waited too long."""
        if self._buffer and (now - self._last >= self.idle or now - self._first >= MAX_LATENCY):
            return self.flush()
        return []

    def flush(self):
        frames = [bytes(self._buffer)] if self._buffer else []
        self._buffer = bytearray()
        return frames


class SerialWorker(QObject):

    connected = pyqtSignal()
    disconnected = pyqtSignal()          # closed on request
    open_failed = pyqtSignal(str)
    connection_lost = pyqtSignal(str)    # unplugged or I/O error
    send_failed = pyqtSignal(str)        # the port is still open
    frames_received = pyqtSignal(list)   # list[bytes]
    data_received = pyqtSignal(bytes)    # raw chunk, before framing
    bytes_sent = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self._port = None
        self._timer = None
        self._interval = 10
        self._framer = Framer()

    @pyqtSlot(dict)
    def open_port(self, config):
        self._close()
        try:
            port = serial.Serial()
            port.port = config["port"]
            port.baudrate = int(config["baud"])
            port.bytesize = DATA_BITS[config["databits"]]
            port.parity = PARITY[config["parity"]]
            port.stopbits = STOP_BITS[config["stopbits"]]
            port.timeout = 0
            port.write_timeout = 2
            port.rtscts = config["flow"] == "RTS/CTS"
            port.xonxoff = config["flow"] == "XON/XOFF"
            port.dsrdtr = config["flow"] == "DSR/DTR"
            # Set before open(): otherwise the lines pulse and reset ESP32/Arduino boards.
            port.dtr = config["dtr"]
            port.rts = config["rts"]
            port.open()
            port.reset_input_buffer()
        except (serial.SerialException, OSError, ValueError, KeyError) as exc:
            self.open_failed.emit(str(exc))
            return

        self._port = port
        self._framer.clear()
        if self._timer is None:      # must be created in the worker thread
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._poll)
        self._timer.start(self._interval)
        self.connected.emit()

    @pyqtSlot()
    def close_port(self):
        self._deliver(self._framer.flush())
        self._close()
        self.disconnected.emit()

    @pyqtSlot()
    def shutdown(self):
        self._close()

    @pyqtSlot(bytes)
    def send(self, data):
        if self._port is None:
            return
        try:
            self._port.write(data)
        except serial.SerialTimeoutException:
            self.send_failed.emit("write timed out (is flow control holding the line?)")
        except (serial.SerialException, OSError) as exc:
            self._lost(exc)
        else:
            self.bytes_sent.emit(len(data))

    @pyqtSlot(bool)
    def set_dtr(self, state):
        self._set_line("dtr", state)

    @pyqtSlot(bool)
    def set_rts(self, state):
        self._set_line("rts", state)

    @pyqtSlot(dict)
    def configure(self, options):
        self._interval = max(1, options["interval"])
        if self._timer is not None:
            self._timer.setInterval(self._interval)
        self._framer.idle = options["idle_ms"] / 1000.0
        self._framer.max_frame = max(16, options["max_frame"])
        self._framer.line_mode = options["line_mode"]

    def _set_line(self, name, state):
        if self._port is None:
            return
        try:
            setattr(self._port, name, state)
        except (serial.SerialException, OSError) as exc:
            self.send_failed.emit(f"could not set {name.upper()}: {exc}")

    def _poll(self):
        if self._port is None:
            return
        now = time.monotonic()
        try:
            waiting = self._port.in_waiting
            data = self._port.read(min(waiting, MAX_READ)) if waiting else b""
        except (serial.SerialException, OSError) as exc:
            self._lost(exc)
            return
        if data:
            self.data_received.emit(data)
            self._deliver(self._framer.feed(data, now))
        else:
            self._deliver(self._framer.poll(now))

    def _deliver(self, frames):
        if frames:
            self.frames_received.emit(frames)

    def _lost(self, exc):
        self._deliver(self._framer.flush())
        self._close()
        self.connection_lost.emit(str(exc))

    def _close(self):
        if self._timer is not None:
            self._timer.stop()
        port, self._port = self._port, None
        if port is not None:
            try:
                port.close()
            except (serial.SerialException, OSError):
                pass    # the device is already gone
        self._framer.clear()
