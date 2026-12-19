"""Touch layout for AUTO / Automatic. All machine actions use the original controls."""
from PyQt6.QtCore import QMargins, Qt
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QPushButton, QRadioButton, QScrollArea, QScroller, QSizePolicy, QVBoxLayout,
)

from controller_backends import TEENSY_CARRIAGE


class _Tile:
    """Qt normally accepts clicks only on the indicator and text."""
    def hitButton(self, point):
        if self.property('touchTile'):
            return self.rect().contains(point)
        return super().hitButton(point)


class TouchRadioButton(_Tile, QRadioButton):
    pass


class TouchCheckBox(_Tile, QCheckBox):
    pass


TOUCH_STYLE = """
    QGroupBox#touchCycle { font-size:15px; padding:4px; }
    QPushButton {
        min-width:0; min-height:42px; padding:3px; font-size:17px;
        border:1px solid #475569; background:#213149; color:#f1f5f9;
    }
    QPushButton:disabled { background:#152034; border-color:#2a394e; color:#8294ab; }
    QPushButton:pressed { background:#315883; border-color:#7dd3fc; }
    QPushButton[primary="start"] { background:#15803d; border:1px solid #22c55e; }
    QPushButton[primary="start"]:disabled { background:#12382f; color:#72b79b; border-color:#225748; }
    QPushButton[primary="stop"] { background:#c62432; border:1px solid #fb7185; }
    QPushButton[primary="stop"]:disabled { background:#461f2b; color:#e79ea8; border-color:#783442; }
    QPushButton[primary="start"]:pressed { background:#065f46; }
    QPushButton[primary="stop"]:pressed { background:#881337; }
    QPushButton[primary="start"], QPushButton[primary="stop"] {
        min-height:60px; font-size:21px; font-weight:bold; padding:3px;
    }
    QRadioButton, QCheckBox {
        background:#162238; color:#e2e8f0; font-size:14px; font-weight:600;
        padding:3px 5px; border:1px solid #3b4b62; border-radius:8px; spacing:6px;
    }
    QRadioButton:checked, QCheckBox:checked {
        background:#123659; color:#e0f2fe; border-color:#38bdf8;
    }
    QRadioButton:disabled, QCheckBox:disabled { color:#94a3b8; border-color:#334155; }
    QRadioButton::indicator, QCheckBox::indicator { width:18px; height:18px; }
    QRadioButton::indicator:checked {
        background:#38bdf8; border:3px solid #123659; border-radius:9px;
        width:12px; height:12px;
    }
    QLabel[heading="true"] { color:#93c5fd; font-weight:600; font-size:14px; }
"""


class JogDialog(QDialog):
    """Window-modal so the operator can still interrupt a move from the popup."""
    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle('Jog carriage')
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setStyleSheet("""
            QDialog { background:#0b1222; }
            QGroupBox { font-size:16px; }
            QPushButton, QPushButton[role="small"] {
                min-height:52px; font-size:18px; padding:5px 10px;
            }
            QPushButton:disabled { color:#8393a9; background:#162238; }
            QDoubleSpinBox { font-size:23px; min-height:50px; }
            QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width:46px; }
        """)
        self.setMinimumWidth(620)
        box = QVBoxLayout(self)
        self.position = QLabel()
        self.position.setStyleSheet('font-size:24px; font-weight:bold; color:#7dd3fc;')
        self.health = QLabel()
        self.health.setWordWrap(True)
        box.addWidget(self.position)
        box.addWidget(self.health)
        actions = QHBoxLayout()
        close = QPushButton('Close')
        close.clicked.connect(self.reject)
        self.stop = QPushButton('STOP / DISARM')
        self.stop.setStyleSheet('background:#b91c1c; color:white; font-weight:bold;')
        self.stop.clicked.connect(w.cancel_cycle_button.click)
        for button in (close, self.stop):
            button.setAutoDefault(False)
            actions.addWidget(button)
        box.addLayout(actions)

    def refresh(self, w):
        self.position.setText('Position (in)    ' + w.auto_position_label.text())
        self.health.setText(w.live_health_label.text())
        self.stop.setEnabled(w.cancel_cycle_button.isEnabled())


class AutomaticLayout:
    """Move the shared widgets between layouts without copying state or signals."""
    def __init__(self, w, row, left, jog, live, entry, classic):
        self.w = w
        self.row, self.jog = row, jog
        self.live, self.entry = live, entry
        self.active = False
        self.classic = classic
        self.restore = []
        self.toggle = QPushButton()
        self.toggle.setStyleSheet('min-height:30px; padding:2px 14px; font-size:14px;')
        w.auto_modes.setCornerWidget(self.toggle)
        self.touch = w.settings.value('auto/touch_layout', True, type=bool)
        self.toggle.clicked.connect(self.switch)

        self.dialog = JogDialog(w)
        self.jog_button = QPushButton('Jog…')
        self.jog_button.clicked.connect(self.open_jog)
        self.group = QGroupBox('Cycle Control')
        self.group.setObjectName('touchCycle')
        self.group.setMinimumWidth(450)
        self.group.setStyleSheet(TOUCH_STYLE)
        self.grid = QGridLayout(self.group)
        self.grid.setContentsMargins(9, 10, 9, 9)
        self.grid.setSpacing(8)
        self.group.hide()
        row.addWidget(self.group)
        for col in range(3):
            self.grid.setColumnStretch(col, 1)
        self.grid.addWidget(self.jog_button, 1, 2)
        for index, title in ((2, 'Board length  /  load position'), (4, 'Cut list options')):
            label = QLabel(title)
            label.setProperty('heading', True)
            self.grid.addWidget(label, index, 0, 1, 3)
        self.sizes = QHBoxLayout()
        self.options = QHBoxLayout()
        self.grid.addLayout(self.sizes, 3, 0, 1, 3)
        self.grid.addLayout(self.options, 5, 0, 1, 3)
        self.recovery = QHBoxLayout()
        self.grid.addLayout(self.recovery, 6, 0, 1, 3)
        self.run = QHBoxLayout()
        self.grid.addLayout(self.run, 7, 0, 1, 3)
        for index, weight in ((0, 5), (1, 5), (3, 4), (5, 4), (6, 4), (7, 6)):
            self.grid.setRowStretch(index, weight)
        self.messages = QScrollArea()
        self.messages.setWidgetResizable(True)
        QScroller.grabGesture(self.messages.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        self.messages.setStyleSheet('QScrollArea { border:0; background:#0b1222; }')
        self.messages.setMinimumHeight(64)
        self.messages.hide()
        left.addWidget(self.messages, 1)
        self.fill_row = QHBoxLayout()
        w.tabs.currentChanged.connect(self.fit_page)

    def fit_page(self):
        # Qt includes hidden tabs in the minimum window height. In particular,
        # the hidden Full Auto machine drawing otherwise forces a 705px window.
        w = self.w
        fit = self.active and w.tabs.currentWidget() is w.auto_tab
        policy = w.full_auto_tab.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Policy.Ignored if fit else QSizePolicy.Policy.Preferred)
        w.full_auto_tab.setSizePolicy(policy)

    def switch(self):
        self.touch = not self.touch
        self.w.settings.setValue('auto/touch_layout', self.touch)
        self.sync()

    def sync(self):
        w = self.w
        available = w.auto_modes.currentIndex() == 0 and w.active_controller().key == TEENSY_CARRIAGE
        self.toggle.setVisible(available)
        self.toggle.setText('Classic layout' if self.touch else 'Touch layout')
        active = available and self.touch
        if active == self.active:
            return
        self.active = active
        self.fit_page()
        w.cut_length_keypad.hide()
        w.auto_right_scroll.setVisible(not active)
        self.group.setVisible(active)
        self.messages.setVisible(active)
        if active:
            self.enter()
        else:
            self.dialog.reject()
            self.messages.takeWidget()
            for undo in reversed(self.restore):
                undo()
            self.restore.clear()
            w.start_cycle_button.show()
            w.auto_status_label.setAutoFillBackground(False)
        for i, stretch in enumerate((21, 37, 0, 42) if active else (0, 0, 0, 0)):
            self.row.setStretch(i, stretch)

    def move(self, widget, destination, *args):
        """Save the exact original slot before Qt reparents a shared control."""
        layout = next(layout for layout in self.classic if layout.indexOf(widget) >= 0)
        index = layout.indexOf(widget)
        if isinstance(layout, QGridLayout):
            slot = layout.getItemPosition(index)
            self.restore.append(lambda: layout.addWidget(widget, *slot))
        else:
            self.restore.append(lambda: layout.insertWidget(index, widget))
        if isinstance(destination, QScrollArea):
            destination.setWidget(widget)
        else:
            destination.addWidget(widget, *args)
        # In particular, moving the approval button must never reveal it.
        if widget is not self.w.operator_cut_button or self.approval_visible:
            widget.show()

    def change(self, setter, old, new):
        self.restore.append(lambda: setter(old))
        setter(new)

    def enter(self):
        w = self.w
        self.approval_visible = not w.operator_cut_button.isHidden()
        self.change(self.row.setContentsMargins, self.row.contentsMargins(), QMargins())
        self.move(self.jog, self.dialog.layout())
        self.dialog.layout().insertWidget(2, self.jog)
        self.change(self.jog.setMaximumHeight, self.jog.maximumHeight(), 400)
        self.change(self.jog.setTitle, self.jog.title(), 'Jog distance (in)     •     Left toward Home     /     Right toward saw')
        for button in self.jog.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.move(w.auto_status_label, self.messages)
        self.change(w.auto_status_label.setStyleSheet, w.auto_status_label.styleSheet(),
                    'background:#111e32; padding:8px; color:#e2e8f0; font-size:14px; font-weight:600;')
        self.change(w.auto_status_label.setAlignment, w.auto_status_label.alignment(),
                    Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.change(w.auto_live_status.setSizePolicy, w.auto_live_status.sizePolicy(),
                    QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum))
        self.change(self.live.setHorizontalSpacing, self.live.horizontalSpacing(), 6)
        captions = ('Position (in)', 'Home', 'Board', 'Main clamp', 'Guard door',
                    'Saw up', 'Saw down', 'Driver', 'Outfeed')
        for row, text in enumerate(captions):
            caption = self.live.itemAtPosition(row, 0).widget()
            self.change(caption.setText, caption.text(), text)
            self.change(caption.setStyleSheet, caption.styleSheet(), 'font-size:13px; color:#cbd5e1;')
            if row:
                pill = self.live.itemAtPosition(row, 1).widget()
                self.change(pill.setMinimumHeight, pill.minimumHeight(), 25)
                self.change(pill.setMaximumHeight, pill.maximumHeight(), 30)
        self.change(w.auto_live_status.parentWidget().setStyleSheet,
                    w.auto_live_status.parentWidget().styleSheet(), 'QGroupBox#autoLiveStatus QLabel { font-size:13px; }')
        self.arrange_cut_list()
        self.arrange_cycle()

    def arrange_cut_list(self):
        w = self.w
        # Keep the original list viewport and use one row for entry and Add.
        caption = self.entry.itemAtPosition(0, 0).widget()
        caption.hide()
        self.restore.append(caption.show)
        setup = self.entry.parentWidget()
        self.change(setup.setTitle, setup.title(), 'Cut Length (in)')
        self.entry.addWidget(w.cut_length_input, 0, 0)
        self.entry.addWidget(w.cut_length_keypad_checkbox, 0, 1)
        self.entry.addWidget(w.add_cut_button, 0, 2)
        self.restore.append(lambda: self.entry.addWidget(w.cut_length_keypad_checkbox, 0, 1, Qt.AlignmentFlag.AlignRight))
        self.restore.append(lambda: self.entry.addWidget(w.cut_length_input, 1, 0, 1, 2))
        self.restore.append(lambda: self.entry.addWidget(w.add_cut_button, 2, 0, 1, 2))
        self.change(w.add_cut_button.setStyleSheet, w.add_cut_button.styleSheet(),
                    'font-size:17px; padding:3px; min-height:46px; background:#0369a1; color:white;')
        self.change(self.entry.setContentsMargins, self.entry.contentsMargins(), QMargins(5, 3, 5, 3))
        cut_group = w.cut_list_display.parentWidget()
        center = cut_group.parentWidget().layout()
        self.change(center.setContentsMargins, center.contentsMargins(), QMargins(9, 0, 9, 0))
        cut_layout = cut_group.layout()
        self.change(cut_layout.setContentsMargins, cut_layout.contentsMargins(), QMargins(5, 3, 5, 3))
        cut_layout.insertLayout(0, self.fill_row)
        self.fill_row.addWidget(w.board_fill_label)
        self.fill_row.addWidget(w.board_fill_bar, 1)
        self.restore.append(lambda: cut_layout.removeItem(self.fill_row))
        self.restore.append(lambda: cut_layout.insertWidget(0, w.board_fill_bar))
        self.restore.append(lambda: cut_layout.insertWidget(0, w.board_fill_label))
        # Match the original list width at 1280 logical pixels, even with Undo hidden.
        self.change(w.cut_list_display.setMinimumWidth, w.cut_list_display.minimumWidth(), 426)
        self.change(cut_group.setStyleSheet, cut_group.styleSheet(),
                    'QPushButton { min-width:0; padding:8px 5px; }')
        self.change(w.cut_length_keypad.layout().setSpacing, w.cut_length_keypad.layout().spacing(), 4)
        self.change(w.cut_length_keypad.setStyleSheet, w.cut_length_keypad.styleSheet(),
                    w.cut_length_keypad.styleSheet() + 'QFrame#cutLengthKeypad QPushButton { min-height:44px; }')

    def arrange_cycle(self):
        w = self.w
        self.change(w.auto_pause_button.setStyleSheet, w.auto_pause_button.styleSheet(), '')
        for button, key in ((w.start_cycle_button, 'start'), (w.cancel_cycle_button, 'stop')):
            self.change(button.setStyleSheet, button.styleSheet(), '')
            self.change(lambda value, b=button: b.setProperty('primary', value), None, key)
        self.change(w.load_button.setStyleSheet, w.load_button.styleSheet(), '')
        self.change(w.load_button.setText, w.load_button.text(), 'Load Position')
        self.move(w.start_cycle_button, self.run, 3)
        self.move(w.operator_cut_button, self.run, 3)
        self.move(w.cancel_cycle_button, self.run, 2)
        for i, button in enumerate((w.auto_pause_button, w.auto_resume_button, w.auto_cancel_button,
                                    w.auto_home_button, w.load_button)):
            self.move(button, self.grid, i // 3, i % 3)
        for button in (w.auto_clear_error, w.auto_release_clamps):
            self.move(button, self.recovery, 1)
        for button in (w.start_cycle_button, w.operator_cut_button, w.cancel_cycle_button,
                       w.auto_pause_button, w.auto_resume_button, w.auto_cancel_button,
                       w.auto_home_button, w.load_button, self.jog_button, w.auto_clear_error, w.auto_release_clamps):
            self.change(button.setSizePolicy, button.sizePolicy(),
                        QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding))
        for radio, length, target in w.board_size_radios:
            position = 'Home' if target is None else f'{target:g}"'
            caption = f'{length / 12:g} ft\n{position}'
            self.tile(radio, caption, self.sizes)
        for box, text in (
            (w.repeat_pattern, 'Repeat\ncut list'),
            (w.clear_between_boards, 'Clear sensor\nbetween boards'),
            (w.clear_at_list_end, 'Clear sensor\nat list end'),
        ):
            self.tile(box, text, self.options)
        self.refresh(self.approval_visible)

    def tile(self, button, text, layout):
        self.change(button.setText, button.text(), text)
        self.change(button.setStyleSheet, button.styleSheet(), '')
        self.change(lambda value: button.setProperty('touchTile', value), False, True)
        self.change(button.setMinimumHeight, button.minimumHeight(), 48)
        self.change(button.setSizePolicy, button.sizePolicy(),
                    QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding))
        self.move(button, layout, 1)

    def open_jog(self):
        self.w.cut_length_keypad.hide()
        self.dialog.refresh(self.w)
        self.dialog.open()

    def refresh(self, waiting):
        w = self.w
        w.start_cycle_button.setVisible(not waiting)
        for button, compact in ((w.start_cycle_button, w.dry_run.waiting_for_board()),
                                (w.auto_pause_button, w.dry_run.intervention.after_cut)):
            style = 'font-size:15px;' if compact else ''
            if button.styleSheet() != style:
                button.setStyleSheet(style)

    def refresh_controls(self):
        w = self.w
        self.toggle.setEnabled(w.auto_modes.tabBar().isEnabled())
        if not self.active:
            return
        self.jog_button.setEnabled(w.auto_jog_left_btn.isEnabled() or not w.carriage_tab.connected)
        if w.dry_run.sequence or w.dry_run.auto_start:
            w.cut_length_keypad.hide()
        if self.dialog.isVisible():
            self.dialog.refresh(w)
