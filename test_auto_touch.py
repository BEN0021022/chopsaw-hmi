"""Regression checks for AUTO / Automatic. No hardware or operator settings."""
import os
import tempfile
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QPoint, QSettings, Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
import main
from test_teensy_carriage import FakeSerial, ready, packet


def run():
    app = QApplication.instance() or QApplication([])
    with (tempfile.TemporaryDirectory() as folder,
          patch.object(main, 'get_app_dir', return_value=folder),
          patch.object(main.serial.tools.list_ports, 'comports', return_value=[]),
          patch.object(main.updater, 'check_for_update'),
          patch.object(main, 'QSettings', side_effect=lambda *a: QSettings(
              folder + '/test.ini', QSettings.Format.IniFormat))):
        w = main.MinimalHMI()
        w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        w.tabs.setCurrentWidget(w.auto_tab)
        w.load_cut_list_lines(['24 Bench', '36 Frame'])
        w.show()
        w.resize(1280, 640)
        for timer in w.findChildren(QTimer):
            timer.stop()
        app.processEvents()
        layout = w.automatic_layout
        assert layout.active and layout.toggle.isVisible()
        assert not w.auto_jog_input.isVisible()
        assert w.operator_cut_button.isHidden()
        assert w.start_cycle_button.height() >= 60 and w.cancel_cycle_button.height() >= 60
        start = w.start_cycle_button.geometry()
        stop = w.cancel_cycle_button.geometry()
        assert start.top() == stop.top() and start.right() < stop.left()
        assert w.auto_pause_button.y() < w.auto_home_button.y() < w.auto_clear_error.y()
        assert w.auto_release_clamps.geometry().bottom() < start.top()
        assert stop.bottom() == layout.grid.contentsRect().bottom()
        assert w.cut_list_display.width() >= 426
        assert w.cut_list_display.height() >= 150
        for control in (w.start_cycle_button, w.cancel_cycle_button, w.auto_release_clamps):
            assert control.isVisible() and control.visibleRegion().boundingRect() == control.rect()

        w.ser = wire = FakeSerial()
        w.set_controls_enabled(True)
        p = w.carriage_tab
        p.timer.stop()
        ready(p)
        p.consent.setChecked(True)
        packet(p, ARMED=1, ENA=0, CONFIGURED=1, POS_KNOWN=1, HOME_OFFSET=-14, HOME_STATE='DONE')
        w.refresh_teensy_tabs()
        before = wire.writes.copy()
        radio = w.board_size_radios[2][0]
        for tile in (radio, w.repeat_pattern):
            QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(tile.width() - 4, 4))
            assert tile.isChecked()
        assert not w.clear_at_list_end.isEnabled()
        w.repeat_pattern.click()
        for _ in range(2):
            layout.toggle.click()
            app.processEvents()
            assert w.auto_right_scroll.isVisible() and w.auto_jog_input.isVisible()
            assert not layout.active and radio.isChecked() and not radio.property('touchTile')
            assert w.operator_cut_button.isHidden()
            layout.toggle.click()
            assert layout.active and radio.isChecked()
            assert w.operator_cut_button.isHidden()
        for mode in (1, 2, 0):
            w.auto_modes.setCurrentIndex(mode)
            app.processEvents()
            assert layout.active == (mode == 0)
            assert layout.toggle.isVisible() == (mode == 0)
            assert w.auto_jog_input.isVisible() == (mode != 0)
        assert [cut[1] for cut in w.cut_list] == [24, 36]

        layout.dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        with patch.object(w.direct_controls, 'can_motion', return_value=True):
            w.refresh_teensy_tabs()
            layout.jog_button.click()
        app.processEvents()
        assert layout.dialog.isModal() and w.auto_jog_input.isVisible()
        assert layout.dialog.stop.isEnabled() and layout.dialog.position.text().endswith(w.auto_position_label.text())
        with patch.object(w, 'auto_jog') as jog:
            w.qjog_left_025.click()
            jog.assert_called_once_with(.25)
            w.qjog_right_025.click()
            jog.assert_called_with(-.25)
        assert wire.writes == before
        layout.dialog.stop.click()
        assert 'OFF' in wire.writes[len(before):]
        layout.dialog.reject()
        layout.toggle.click()
        w.close()
        reopened = main.MinimalHMI()
        assert not reopened.automatic_layout.active
        reopened.automatic_layout.toggle.click()
        assert reopened.automatic_layout.active
        reopened.close()
    print('AUTO touch layout, mode changes, tile taps, jog dialog, Stop and persistence passed.')


if __name__ == '__main__':
    run()
