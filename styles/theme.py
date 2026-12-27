"""Builds the application stylesheet from base.qss, a palette and the saved settings."""

import json
import re
import sys

from PyQt5.QtCore import QSettings
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPalette

from settings.default_settings import DEFAULT_SETTINGS
from utils.resources import get_resource_path

ACCENTS = {"Purple": "#7C4DFF", "Blue": "#2F7DF6", "Green": "#2E9E4F", "Orange": "#E07B00"}


# Terminal colours for the light theme, used while the colour is still the default one.
LIGHT_TERMINAL = {"bg": "#FFFFFF", "text": "#1F2937", "rx": "#157F43", "tx": "#1D4ED8",
                  "error": "#C02626", "system": "#9A5B00"}
OLD_TERMINAL_BACKGROUND = "#1E1E2E"     # default of earlier versions


def terminal_color(settings, name):
    """Colour of 'bg', 'text', 'rx', 'tx', 'error' or 'system'. Custom colours always win."""
    key = f"terminal/color_{name}"
    color, default = settings.get(key), DEFAULT_SETTINGS[key]
    if color.upper() not in (default.upper(), OLD_TERMINAL_BACKGROUND):
        return color
    return default if is_dark(settings.get("appearance/theme")) else LIGHT_TERMINAL[name]


# Known English fonts. A fixed list is needed because old non-Unicode fonts (many Sinhala ones,
# for example) claim to support English but draw other letters, so correct data looks corrupted.
TERMINAL_FONTS = ("Consolas", "Cascadia Mono", "Cascadia Code", "Courier New", "Lucida Console",
                  "Lucida Sans Typewriter", "JetBrains Mono", "Fira Code", "Fira Mono", "Source Code Pro",
                  "IBM Plex Mono", "Roboto Mono", "Ubuntu Mono", "Hack", "Inconsolata", "Menlo", "Monaco",
                  "DejaVu Sans Mono", "Liberation Mono")
UI_FONTS = ("Segoe UI", "Segoe UI Semibold", "Segoe UI Variable", "Bahnschrift", "Arial", "Calibri",
            "Candara", "Corbel", "Tahoma", "Trebuchet MS", "Verdana", "Franklin Gothic Medium", "Inter",
            "Roboto", "Open Sans", "Lato", "IBM Plex Sans", "Source Sans Pro", "Ubuntu", "Helvetica Neue",
            "DejaVu Sans", "Liberation Sans") + TERMINAL_FONTS


def available_fonts(names):
    """The fonts of a list that are installed, including variants such as 'Bahnschrift Condensed'."""
    result = []
    installed = QFontDatabase().families()
    for name in names:
        result += [f for f in installed if f == name or name == "Bahnschrift" and f.startswith(name + " ")]
    return result


def _english_font(saved, names):
    fonts = available_fonts(names)
    if saved in fonts:
        return saved
    return fonts[0] if fonts else QFontDatabase.systemFont(QFontDatabase.FixedFont).family()


def terminal_font(settings):
    """The chosen terminal font, or a safe one if it is not an English fixed-width font."""
    return _english_font(settings.get("terminal/font_family"), TERMINAL_FONTS)


def ui_font(settings):
    """The chosen interface font, or a safe one if it is not a known English font."""
    return _english_font(settings.get("appearance/font_family"), UI_FONTS)


def is_dark(choice):
    """Resolve 'Dark', 'Light' or 'System' to a boolean."""
    if choice != "System":
        return choice != "Light"
    if sys.platform != "win32":
        return True
    key = QSettings(r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                    QSettings.NativeFormat)
    return not int(key.value("AppsUseLightTheme", 1))


def text_on(color):
    """Black or white, whichever is readable on the given colour."""
    c = QColor(color)
    return "#FFFFFF" if 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue() < 160 else "#101418"


def accent_color(settings):
    name = settings.get("appearance/accent")
    return settings.get("appearance/custom_accent_color") if name == "Custom" else ACCENTS.get(name, ACCENTS["Blue"])


def font_size(settings):
    return max(6, round(settings.get("appearance/font_size") * settings.get("appearance/ui_scale") / 100))


def load_palette(settings):
    dark = is_dark(settings.get("appearance/theme"))
    with open(get_resource_path(f"styles/{'dark' if dark else 'light'}.json"), encoding="utf-8") as handle:
        palette = json.load(handle)
    accent = QColor(accent_color(settings))
    palette.update(dark=dark, accent=accent.name(), on_accent=text_on(accent),
                   accent_hover=accent.lighter(115).name(),
                   accent_text=accent.lighter(150).name() if dark else accent.darker(120).name())
    return palette


def apply_theme(app, settings):
    """Style the whole application and return the palette in use."""
    palette = load_palette(settings)
    values = dict(palette, font=ui_font(settings),
                  mono=terminal_font(settings), pt=f"{font_size(settings)}pt",
                  icons=get_resource_path("resources/icons").replace("\\", "/"))
    with open(get_resource_path("styles/base.qss"), encoding="utf-8") as handle:
        qss = handle.read()
    qss = re.sub(r"/\*.*?\*/", "", qss, flags=re.S)
    qss = re.sub(r"@([a-z_]+?)(?=\.svg|[^a-z_]|$)", lambda m: str(values[m.group(1)]), qss)

    app.setFont(QFont(values["font"], font_size(settings)))
    colors = app.palette()
    for role, name in ((QPalette.Highlight, "accent"), (QPalette.HighlightedText, "on_accent"),
                       (QPalette.Link, "accent"), (QPalette.Text, "text"), (QPalette.WindowText, "text"),
                       (QPalette.PlaceholderText, "text_muted")):
        colors.setColor(role, QColor(palette[name]))
    app.setPalette(colors)
    app.setStyleSheet(qss)
    return palette
