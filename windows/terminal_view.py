"""Terminal output: ordered, batched, coloured text plus the find bar."""

import datetime
from collections import deque, namedtuple

from PyQt5.QtCore import QObject, QRegularExpression, QSize, QTimer, Qt
from PyQt5.QtGui import (QColor, QFont, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat)
from PyQt5.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QWidget

from styles.theme import terminal_color, terminal_font
from utils.icons import icon

Entry = namedtuple("Entry", "when type text raw")
MAX_HIGHLIGHTS = 500


class TerminalView(QObject):
    """Owns what is written to the terminal's QPlainTextEdit."""

    def __init__(self, editor, settings, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.settings = settings
        self.auto_scroll = True
        self.show_timestamp = False
        self.paused = False
        self.entries = deque()
        self._pending = deque()
        self._formats = {}
        self._matches = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)
        editor.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        editor.setUndoRedoEnabled(False)
        editor.cursorPositionChanged.connect(self._update_highlights)

    def apply_settings(self):
        get = self.settings.get
        limit = get("terminal/max_lines")
        self.entries = deque(self.entries, maxlen=limit)
        self._pending = deque(self._pending, maxlen=limit)
        self._timer.setInterval(get("perf/ui_refresh"))

        self._formats = {}
        for kind, key in (("RX", "rx"), ("TX", "tx"), ("ERROR", "error"), ("SYSTEM", "system")):
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(terminal_color(self.settings, key)))
            self._formats[kind] = fmt

        editor = self.editor
        editor.setMaximumBlockCount(limit)
        font = QFont(terminal_font(self.settings), get("terminal/font_size"))
        font.setStyleHint(QFont.Monospace)
        editor.setStyleSheet(
            f"#terminalOutput {{ background-color: {terminal_color(self.settings, 'bg')};"
            f" color: {terminal_color(self.settings, 'text')}; font-family: '{font.family()}';"
            f" font-size: {font.pointSize()}pt; }}")
        editor.setFont(font)
        editor.setLineWrapMode(editor.WidgetWidth if get("terminal/word_wrap") else editor.NoWrap)
        editor.setCursorWidth(get("terminal/cursor_width"))
        self._update_highlights()

    def add(self, kind, text, raw=None, when=None, display=None):
        """Queue one message. Everything uses the same queue, so the order is kept.

        display is the text to show when it differs from the text to export.
        """
        when = when or datetime.datetime.now()
        get = self.settings.get
        self.entries.append(Entry(when, kind, text, raw))
        if (kind == "SYSTEM" and not get("terminal/show_system_messages")
                or kind == "ERROR" and not get("terminal/show_error_messages")):
            return
        text = text if display is None else display
        prefix = f"[{when:%H:%M:%S}.{when.microsecond // 1000:03d}] " if self.show_timestamp else ""
        if kind in ("RX", "TX") and get(f"terminal/show_{kind.lower()}_prefix"):
            prefix += f"[{kind}] "
        if "\n" in text:
            text = text.replace("\n", "\n" + " " * len(prefix))
        self._pending.append((kind, prefix + text))
        if not self.paused and not self._timer.isActive():
            self._timer.start()

    def flush(self):
        if self.paused or not self._pending:
            return
        editor = self.editor
        bar = editor.verticalScrollBar()
        position = bar.value()
        cursor = QTextCursor(editor.document())     # separate cursor: keeps the user's selection
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.End)
        first = editor.document().isEmpty()
        run, run_kind = [], None
        for kind, text in [*self._pending, (None, "")]:
            if kind != run_kind and run:
                cursor.insertText(("" if first else "\n") + "\n".join(run), self._formats[run_kind])
                run, first = [], False
            run_kind = kind
            run.append(text)
        cursor.endEditBlock()
        self._pending.clear()
        bar.setValue(bar.maximum() if self.auto_scroll else position)

    def set_paused(self, paused):
        self.paused = paused
        self.flush()

    def set_auto_scroll(self, enabled):
        self.auto_scroll = enabled
        if enabled:
            self.editor.verticalScrollBar().setValue(self.editor.verticalScrollBar().maximum())

    def clear(self):
        self.entries.clear()
        self._pending.clear()
        self.set_matches([])
        self.editor.clear()

    def rows(self):
        """Everything still in memory, ready for DataExporter."""
        return [{"Timestamp": e.when.isoformat(sep=" ", timespec="milliseconds"),
                 "Type": e.type, "Data": e.text, "Raw": e.raw} for e in self.entries]

    def set_matches(self, cursors):
        self._matches = cursors
        self._update_highlights()

    def _update_highlights(self):
        selections = []
        if self.settings.get("terminal/highlight_line"):
            line = QTextEdit.ExtraSelection()
            background = QColor(terminal_color(self.settings, "bg"))
            line.format.setBackground(background.lighter(175) if background.lightness() < 128
                                      else background.darker(105))
            line.format.setProperty(QTextFormat.FullWidthSelection, True)
            line.cursor = self.editor.textCursor()
            line.cursor.clearSelection()
            selections.append(line)
        for cursor in self._matches:
            match = QTextEdit.ExtraSelection()
            match.format.setBackground(QColor("#F5C542"))
            match.format.setForeground(QColor("#101418"))
            match.cursor = cursor
            selections.append(match)
        self.editor.setExtraSelections(selections)


class FindBar(QWidget):

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self._view = view
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Find in terminal")
        self.edit.setClearButtonEnabled(True)
        self.case = QCheckBox("Match case")
        self.regex = QCheckBox("Regex")
        self.status = QLabel()
        self.status.setProperty("hint", True)
        self.status.setMinimumWidth(110)
        for widget in (self.edit, self.case, self.regex, self.status):
            layout.addWidget(widget)
        self._buttons = {}
        for name, text, tip, slot in (("up", "Previous", "Previous match", lambda: self.step(backward=True)),
                                ("down", "Next", "Next match (Enter)", lambda: self.step()),
                                ("close", "Close", "Close (Esc)", self.dismiss)):
            button = QPushButton(text)
            button.setIconSize(QSize(18, 18))
            button.setToolTip(tip)
            button.clicked.connect(slot)
            layout.addWidget(button)
            self._buttons[name] = button
        self.edit.textChanged.connect(self.search)
        self.case.toggled.connect(self.search)
        self.regex.toggled.connect(self.search)
        self.edit.returnPressed.connect(self.step)
        self.hide()

    def set_icon_color(self, color):
        for name, button in self._buttons.items():
            button.setIcon(icon(name, color))

    def open(self):
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()
        self.search()

    def dismiss(self):
        self.hide()
        self._view.set_matches([])
        self._view.editor.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(event)

    def _expression(self):
        text = self.edit.text()
        expression = QRegularExpression(text if self.regex.isChecked() else QRegularExpression.escape(text))
        if not self.case.isChecked():
            expression.setPatternOptions(QRegularExpression.CaseInsensitiveOption)
        return expression

    def search(self, *_):
        """Highlight all matches."""
        expression, matches = self._expression(), []
        if self.edit.text() and expression.isValid():
            document = self._view.editor.document()
            cursor = document.find(expression, 0)
            while not cursor.isNull() and len(matches) < MAX_HIGHLIGHTS:
                if cursor.hasSelection():
                    matches.append(cursor)
                    cursor = document.find(expression, cursor)
                else:       # zero-length match such as "a*"
                    cursor.movePosition(QTextCursor.NextCharacter)
                    if cursor.atEnd():
                        break
                    cursor = document.find(expression, cursor)
        self._view.set_matches(matches)
        if not self.edit.text():
            self.status.clear()
        elif not expression.isValid():
            self.status.setText("Invalid regex")
        else:
            more = "+" if len(matches) == MAX_HIGHLIGHTS else ""
            self.status.setText(f"{len(matches)}{more} found")

    def step(self, backward=False):
        self.search()
        expression = self._expression()
        if not self.edit.text() or not expression.isValid():
            return
        editor = self._view.editor
        flags = QTextDocument.FindFlags(QTextDocument.FindBackward if backward else 0)
        cursor = editor.document().find(expression, editor.textCursor(), flags)
        if cursor.isNull():     # wrap around
            start = QTextCursor(editor.document())
            if backward:
                start.movePosition(QTextCursor.End)
            cursor = editor.document().find(expression, start, flags)
        if not cursor.isNull():
            editor.setTextCursor(cursor)
            editor.ensureCursorVisible()
