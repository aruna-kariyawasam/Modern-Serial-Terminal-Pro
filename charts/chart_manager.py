"""Live chart: extracts numbers from received text and plots them with pyqtgraph."""

import json
import math
import re
from collections import deque

import numpy as np
import pyqtgraph as pg
import pyqtgraph.exporters
from PyQt5.QtCore import Qt

COLORS = ("#4CAF50", "#2196F3", "#FF9800", "#E91E63", "#00BCD4", "#9C27B0", "#FFC107", "#F44336")
MAX_LINE = 4096

_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_KEY_VALUE = re.compile(rf"([A-Za-z_][\w./-]*)\s*[=:]\s*({_NUMBER})(?![A-Za-z_]*\d|\.\d|[xX:])")
_PLAIN = re.compile(rf"{_NUMBER}(?:[\s,;]+{_NUMBER})*[\s,;]*")


def parse_values(line):
    """Return {channel: value} from JSON, 'name=value' pairs, or plain numbers."""
    line = line.strip()
    if line[:1] in ("{", "["):
        try:
            data = json.loads(line)
        except ValueError:
            data = None
        if isinstance(data, list):
            data = {f"Ch{i + 1}": v for i, v in enumerate(data)}
        if isinstance(data, dict):
            return {str(k): float(v) for k, v in data.items()
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)}
    if _PLAIN.fullmatch(line):
        values = {f"Ch{i + 1}": float(v) for i, v in enumerate(re.findall(_NUMBER, line))}
    else:
        values = {name: float(v) for name, v in _KEY_VALUE.findall(line)}
    return {k: v for k, v in values.items() if math.isfinite(v)}


class LineAssembler:
    """Rebuilds text lines from raw chunks, independent of the terminal view mode."""

    def __init__(self):
        self._rest = b""

    def feed(self, data):
        *lines, self._rest = (self._rest + data).split(b"\n")
        if len(self._rest) > MAX_LINE:
            self._rest = b""
        return [line.decode("utf-8", errors="replace") for line in lines]

    def clear(self):
        self._rest = b""


class ChartManager:

    def __init__(self, settings, parent=None):
        self.settings = settings
        self._data = {}        # channel -> deque of (sample, value)
        self._curves = {}
        self._sample = 0
        self._dirty = False
        self.widget = pg.PlotWidget(parent=parent)
        self._legend = self.widget.addLegend(offset=(-12, 12))
        self._v_line = pg.InfiniteLine(angle=90)
        self._h_line = pg.InfiniteLine(angle=0)
        for line in (self._v_line, self._h_line):
            self.widget.addItem(line, ignoreBounds=True)
        self._mouse = pg.SignalProxy(self.widget.scene().sigMouseMoved, rateLimit=60,
                                     slot=self._move_crosshair)

    @property
    def has_data(self):
        return any(self._data.values())

    def append(self, values):
        """Add one sample per channel. All values of one line share an x position."""
        if not values:
            return
        self._sample += 1
        for name, value in values.items():
            if name not in self._data:
                if len(self._data) >= self.settings.get("charts/visible_channels"):
                    continue
                self._data[name] = deque(maxlen=self.settings.get("charts/max_data_points"))
                self._add_curve(name)
            self._data[name].append((self._sample, value))
        self._dirty = True

    def refresh(self):
        """Redraw, but only if something changed since the last call."""
        if not self._dirty:
            return
        self._dirty = False
        kind = self.settings.get("charts/chart_type")
        for name, curve in self._curves.items():
            x, y = self.arrays(name)
            if kind == "Bar Chart" and len(x):
                curve.setData(np.append(x - 0.5, x[-1] + 0.5), y)
            else:
                curve.setData(x, y)

    def arrays(self, name):
        points = np.array(self._data[name], dtype=float).reshape(-1, 2)
        return points[:, 0], points[:, 1]

    def channels(self):
        return {name: self.arrays(name) for name, data in self._data.items() if data}

    def clear(self):
        for curve in self._curves.values():
            self.widget.removeItem(curve)
        self._data.clear()
        self._curves.clear()
        self._sample = 0
        self._dirty = False

    def reset_zoom(self):
        self.widget.getPlotItem().enableAutoRange()

    def apply_settings(self, dark, font_color):
        """Apply appearance settings in place; data and curves are kept."""
        get = self.settings.get
        plot = self.widget.getPlotItem()
        self.widget.setBackground("#0B0E13" if dark else "#FFFFFF")
        grid = get("charts/show_grid")
        plot.showGrid(x=grid, y=grid, alpha=get("charts/grid_opacity") / 100)
        for side, label in (("bottom", "Sample"), ("left", "Value")):
            axis = plot.getAxis(side)
            axis.setPen(font_color)
            axis.setTextPen(font_color)
            axis.setLabel(label, color=font_color)
            axis.showLabel(get("charts/show_axis_labels"))
        plot.enableAutoRange(x=get("charts/auto_scale_x"), y=get("charts/auto_scale_y"))
        for line in (self._v_line, self._h_line):
            line.setPen(pg.mkPen(font_color, style=Qt.DashLine))
            line.setVisible(get("charts/show_crosshair"))
        self._legend.setVisible(get("charts/show_legend"))
        self._legend.setLabelTextColor(font_color)

        limit, points = get("charts/visible_channels"), get("charts/max_data_points")
        self._data = {name: deque(data, maxlen=points)
                      for name, data in list(self._data.items())[:limit]}
        for curve in self._curves.values():
            self.widget.removeItem(curve)
        self._curves.clear()
        for name in self._data:
            self._add_curve(name)
        self._dirty = True
        self.refresh()

    def export_image(self, path, dpi):
        if path.lower().endswith(".svg"):
            exporter = pg.exporters.SVGExporter(self.widget.plotItem)
        else:
            exporter = pg.exporters.ImageExporter(self.widget.plotItem)
            exporter.parameters()["width"] = int(self.widget.width() * dpi / 96)
            exporter.parameters()["background"] = self.widget.backgroundBrush().color()
        exporter.export(path)

    def _add_curve(self, name):
        get = self.settings.get
        color = COLORS[len(self._curves) % len(COLORS)]
        kind = get("charts/chart_type")
        size = get("charts/marker_size")
        options = {"name": name if get("charts/show_channel_names") else f"Ch{len(self._curves) + 1}",
                   "antialias": get("perf/antialiasing"),
                   "pen": pg.mkPen(color, width=get("charts/line_thickness"))}
        if kind == "Bar Chart":
            fill = pg.mkColor(color)
            fill.setAlpha(110)
            options.update(stepMode="center", fillLevel=0, brush=fill)
        else:
            if kind == "Scatter Plot":
                options["pen"] = None
                size = max(size, 3)
            elif kind == "Step Plot":
                options["stepMode"] = "right"
            if size:
                options.update(symbol="o", symbolSize=size, symbolBrush=color, symbolPen=None)
        curve = pg.PlotDataItem(**options)
        self.widget.addItem(curve)
        self._curves[name] = curve

    def _move_crosshair(self, event):
        if self._v_line.isVisible() and self.widget.sceneBoundingRect().contains(event[0]):
            point = self.widget.getPlotItem().vb.mapSceneToView(event[0])
            self._v_line.setPos(point.x())
            self._h_line.setPos(point.y())
