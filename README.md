# Modern Serial Terminal Pro

[![Windows build](https://github.com/aruna-kariyawasam/Modern-Serial-Terminal-Pro/actions/workflows/windows.yml/badge.svg)](https://github.com/aruna-kariyawasam/Modern-Serial-Terminal-Pro/actions/workflows/windows.yml)
![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB)
![PyQt5](https://img.shields.io/badge/GUI-PyQt5-41CD52)
[![MIT License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

A desktop serial terminal for embedded work. It talks to ESP32, Arduino, STM32 and any other board with a serial port,
handles text and binary protocols such as Modbus RTU, logs to file, and plots incoming values live.

![Live chart of three sensor channels](docs/screenshots/charts.png)

| Terminal | Modbus RTU in HEX + ASCII view |
|---|---|
| ![Terminal with coloured, time-stamped data](docs/screenshots/terminal.png) | ![Modbus requests and replies as a hex dump](docs/screenshots/modbus-hex.png) |

The light theme:

![Terminal in the light theme](docs/screenshots/terminal-light.png)

The pictures show generated example data.

## Features

- **Binary safe:** data stays as raw bytes from the port to the screen. HEX send puts exactly the bytes you typed on the wire.
- **Views:** Text, ASCII, HEX + ASCII dump, HEX, HEX + Text, binary, decimal, octal and UTF-16.
- **Framing:** text views split on newline. Byte views split on a silent gap, so a Modbus RTU reply stays in one piece. The gap is *Settings > Performance > RX Idle Timeout*.
- **Line control:** DTR and RTS are set before the port opens, so switching them off can keep ESP32 and Arduino boards from resetting on connect.
- **Live charts:** plots numbers found in JSON (`{"t": 21.5}`), `name=value` pairs, or comma-separated values. Export as PNG, JPEG, SVG or CSV.
- **Logging:** TXT, CSV, JSON or XML, with rotation, compression and clean-up. The Logs tab searches and filters saved files.
- **Macros:** record sent commands and replay them.
- **Appearance:** dark and light themes, accent colours, fonts and UI scale.

Pause freezes only the display. Data keeps arriving and is still logged and charted.

## Quick start

1. Plug in the board and choose its port and baud rate. Press *Refresh* if the port is missing.
2. Press *Connect*. Received data is green and sent data is blue.
3. Type a command, choose ASCII or HEX, and press *Send*.
4. To see a graph, open *Charts* and press *Live Chart*. A line such as `TEMP=25.4,HUM=60` is plotted by itself.

## Run

Python 3.9 or newer is needed.

```bash
pip install -r requirements.txt
python main.py
```

## Test and package

```bash
pip install -r requirements-dev.txt
python -m pytest tests
pyinstaller modern_serial_terminal_pro.spec --noconfirm
```

Tests that need a virtual serial port are skipped on Windows.

From source, logs and exports are stored in the project folder. The packaged app uses `Documents/Modern Serial Terminal Pro`. Internal errors are written to `logs/app/app.log`.

## Default shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+Shift+C` / `Ctrl+Shift+D` | Connect or disconnect / Disconnect |
| `Ctrl+Shift+R` | Refresh ports |
| `Ctrl+F` / `Ctrl+L` / `Ctrl+P` | Find / Clear / Pause |
| `Ctrl+Shift+L` / `Ctrl+Alt+L` | Start / Stop logging |
| `Ctrl+E` | Export CSV |
| `Ctrl+Shift+G` / `Ctrl+Alt+C` | Start / Stop chart |
| `Ctrl+Shift+S` / `Ctrl+0` | Save chart image / Reset zoom |
| `Ctrl+T` / `Ctrl+,` / `Ctrl+Q` | Theme / Settings / Exit |
| `Up` / `Down` | Command history |

## Structure

```
main.py                      Entry point, error reporting
serial_core/                 Port discovery, worker thread, CSV export
terminal/                    Byte formatting, log writer, log reader
charts/                      Value parsing and live chart
settings/                    Defaults and storage
styles/                      base.qss (one stylesheet), dark.json and light.json (colours), theme.py
windows/                     Main window, terminal view, log panel, settings dialog, frameless window
tools/                       Collects the licences for the packaged app
ui/                          Qt Designer files and the code generated from them
utils/                       Paths and icon tinting
resources/icons/             Icon set, drawn with currentColor and tinted at runtime
tests/                       Automated tests
```

After editing a `.ui` file, regenerate its code:

```bash
pyuic5 ui/settingsDialog.ui -o ui/ui_settingsDialog.py
pyuic5 ui/modernSerialTerminalPro.ui -o ui/ui_modernSerialTerminalPro.py
```

## Support

Open an [issue](https://github.com/aruna-kariyawasam/Modern-Serial-Terminal-Pro/issues), or use *Settings > About* in
the app.

## License

Copyright (c) 2026 AKSM. Released under the [MIT License](LICENSE).

The app uses PyQt5, which is licensed under the GPL v3. A packaged build contains PyQt5, so the build as a whole must be
shared under the GPL v3, together with its source code.
