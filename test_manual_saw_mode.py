"""Actual-sketch regression for Teensy 0.28.0 Manual Saw (Carriage Only) mode.

Verifies that with air OFF, front door OPEN, and saw position sensors changing
freely (UP, DOWN, BETWEEN, or CONFLICT), carriage motion (Home, Acquire, Feed,
Pause/Resume, and automatic Early Return to Load) is NEVER inhibited, while all
pneumatic outputs remain hard-locked OFF until exiting Manual Saw mode.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from PyQt6.QtCore import QSettings, QTimer
from PyQt6.QtWidgets import QApplication
import main
from controller_backends import TEENSY_CARRIAGE
from sequence_state import SequenceStage
from test_native_dry_run import Sketch

FORBIDDEN_PNEUMATIC_PREFIXES = (
    'DSET ', 'DCOMMIT ', 'DARM ', 'DMANUAL ', 'DCUT', 'DCLAMP', 'DOPCUT ', 'DDOWN', 'DTPRESS', 'DRETURN ',
)


def run_manual_saw_regression(exe):
    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as folder:
        main.QSettings = lambda *a, **k: QSettings(folder + '/settings.ini', QSettings.Format.IniFormat)
        main.get_app_dir = lambda: folder
        main.updater.check_for_update = lambda *a, **k: None
        wire = Sketch(exe)
        with patch('time.monotonic', lambda: wire.now):
            w = main.MinimalHMI()
            for timer in w.findChildren(QTimer):
                timer.stop()
            w.controller_combo.setCurrentIndex(w.controller_combo.findData(TEENSY_CARRIAGE))
            w.ser = wire
            w.set_controls_enabled(True)
            p = w.carriage_tab
            d = w.dry_run

            def records(lines):
                for line in lines:
                    w.update_message_log(line)

            def flush():
                for _ in range(100):
                    if not wire.commands:
                        return
                    records(wire.exchange(wire.commands.popleft()))
                raise AssertionError('Command loop')

            def tick(count=100):
                flush()
                records(wire.exchange(f'@TICK {count}'))
                p.tick()
                d.tick()
                flush()
                assert not p.local_fault and not d.local_fault, (p.local_fault, d.local_fault, d.message)

            def until(condition, seconds=180):
                for _ in range(seconds * 10):
                    if condition():
                        return
                    tick()
                raise AssertionError((d.message, p.x, d.data, wire.writes[-15:]))

            records(wire.initial)
            tick()
            assert p.manual_saw_supported and not p.manual_saw_active
            # Zero connect-time commands on default tab
            assert not wire.writes

            # Open front door and pull saw DOWN BEFORE switching to Manual Saw tab
            records(wire.exchange('@PIN 29 1'))  # FENCE_DOOR OPEN
            records(wire.exchange('@PIN 22 1'))  # SAW_UP inactive
            records(wire.exchange('@PIN 16 0'))  # SAW_DOWN active
            tick()
            # In normal mode, Homing is blocked while door is open and saw is down
            assert not w.direct_controls.can_motion('home')

            # Select the 3rd AUTO sub-tab: Manual Saw (Carriage Only)
            assert w.auto_modes.count() == 3
            assert w.auto_modes.tabText(2) == 'Manual Saw (Carriage Only)'
            w.auto_modes.setCurrentIndex(2)
            until(lambda: p.manual_saw_active, seconds=2)
            assert w.start_cycle_button.text() == 'Start Manual Saw'
            assert not w.operator_cut_button.isHidden()
            assert not w.operator_cut_button.isEnabled()
            # Pneumatics are locked OFF while in Manual Saw mode
            assert not d.can_enable_manual()
            assert not w.direct_controls.can_actuator('engage')
            assert w.auto_live_status.property('healthState') == 'healthy'

            # Home AND edit profiles WITH front door OPEN and saw DOWN!
            assert w.direct_controls.can_motion('home')
            assert w.home_motor()
            flush()
            until(lambda: p.x.get('POS_KNOWN') == '1')
            for profile, rate, accel in ((1, 1200, 1500), (2, 1500, 1500), (3, 2000, 1500)):
                assert p.edit_profile(profile, rate, accel)
                flush()
                tick()

            # Realistic main-clamp geometry (7.25" to 11.25") so a 7.0" piece proves
            # Manual Saw skips pneumatic clamp supervision while keeping blade keepout.
            w.kerf_input.setValue(0.125)
            sup = d.supervision
            for key, value in dict(
                main_near=7.25, main_far=11.25, front_offset=0.0, rear_extent=6.0,
                keepout=2.0, margin=0.25, max_clear_push=160.0,
            ).items():
                sup.fields[key].setValue(value)
            assert sup.save()

            # 2-board cut list including a short 7" chunk; front door stays OPEN throughout!
            lengths = [7.0, 50.0, 50.0, 50.0]
            w.load_cut_list_lines([f'{x} manual' for x in lengths])
            writes_start = len(wire.writes)

            def acquire():
                assert w.start_auto_cycle(), d.message
                flush()
                until(lambda: d.sequence and d.sequence.stage == SequenceStage.SEARCH)
                records(wire.exchange('@PIN 21 0'))
                until(lambda: d.sequence and d.sequence.stage == SequenceStage.WAIT_MANUAL_CUT)
                records(wire.exchange('@AUTO_SENSOR 1'))
                tick()

            # --- Board 1: Acquire & Truing (door OPEN, saw DOWN!) ---
            acquire()
            assert d.sequence.manual_saw is True
            assert d.sequence.index == -1
            assert w.operator_cut_button.text() == 'Truing Cut Complete — Advance'
            assert w.operator_cut_button.isEnabled()
            assert w.auto_live_status.property('healthState') == 'waiting'

            # Mid-cycle switching back to Automatic/Semi-Auto is blocked.
            w.auto_modes.setCurrentIndex(0)
            assert w.auto_modes.currentIndex() == 2

            # Toggle saw sensors across DOWN / CONFLICT / BETWEEN / UP while door stays OPEN:
            # button stays enabled and NO fault or cancellation occurs.
            for saw_up, saw_down in ((0, 0), (1, 1), (1, 0), (0, 1)):
                records(wire.exchange(f'@PIN 22 {saw_up}'))
                records(wire.exchange(f'@PIN 16 {saw_down}'))
                tick()
                assert d.sequence and d.sequence.stage == SequenceStage.WAIT_MANUAL_CUT
                assert w.operator_cut_button.isEnabled()
                assert w.auto_live_status.property('healthState') == 'waiting'

            # Leave saw DOWN while pressing Truing Cut Complete -> carriage STILL advances to Cut 1 (7.0")!
            records(wire.exchange('@PIN 22 1'))
            records(wire.exchange('@PIN 16 0'))
            tick()
            w.operator_cut_button.click()
            until(lambda: d.sequence and d.sequence.stage == SequenceStage.WAIT_MANUAL_CUT and d.sequence.index == 0)
            assert w.operator_cut_button.text() == 'Cut Complete — Advance'
            assert w.operator_cut_button.isEnabled()

            # Pause -> Resume during WAIT_MANUAL_CUT works with door OPEN and saw DOWN
            assert d.intervention.pause()
            until(lambda: d.sequence.stage == SequenceStage.PAUSED)
            assert not w.operator_cut_button.isEnabled()
            assert d.intervention.resume()
            until(lambda: d.sequence.stage == SequenceStage.WAIT_MANUAL_CUT and d.sequence.index == 0)
            assert w.operator_cut_button.isEnabled()

            # Complete Cut 1 (7.0") -> advances to Cut 2 (50.0")
            w.operator_cut_button.click()
            until(lambda: d.sequence and d.sequence.stage == SequenceStage.WAIT_MANUAL_CUT and d.sequence.index == 1)
            assert w.operator_cut_button.isEnabled()

            # Complete Cut 2 (50.0") -> Cut 3 (50.0") is last cut on Board 1 ->
            # automatically early-returns to Load Position EVEN WHILE saw is DOWN & door is OPEN!
            before_last_cut = len(wire.writes)
            w.operator_cut_button.click()
            until(lambda: d.sequence and d.sequence.stage == SequenceStage.WAIT_NEW_BOARD)
            assert d.sequence.next_index == 3, d.sequence
            assert not p.armed
            assert any(cmd.startswith('XLOAD ') for cmd in wire.writes[before_last_cut:]), wire.writes[before_last_cut:]
            assert w.start_cycle_button.text() == 'Continue cut list / next board'
            assert w.auto_live_status.property('healthState') == 'waiting'

            # Clear board detector -> start Board 2 with door STILL OPEN and saw STILL DOWN!
            records(wire.exchange('@AUTO_SENSOR 0'))
            records(wire.exchange('@PIN 21 1'))
            until(lambda: d.can_begin_auto(), seconds=2)

            # --- Board 2: Acquire, Truing, then Cut 4 (50.0", final cut of list) ---
            acquire()
            assert d.sequence.board == 2
            assert d.sequence.index == -1
            assert d.sequence.next_index == 3

            before_final = len(wire.writes)
            w.operator_cut_button.click()
            until(lambda: d.sequence is None)
            assert d.message.startswith('Cut list complete'), d.message
            assert any(cmd.startswith('XLOAD ') for cmd in wire.writes[before_final:]), wire.writes[before_final:]
            assert not p.armed and d.data['STATE'] == 'OFF'

            # Verify ZERO pneumatic commands or strokes happened during the entire run!
            sent = wire.writes[writes_start:]
            forbidden = [cmd for cmd in sent if cmd.startswith(FORBIDDEN_PNEUMATIC_PREFIXES)]
            assert not forbidden, f'Unexpected pneumatic commands in Manual Saw mode: {forbidden}'
            assert wire.strokes == 0, f'Expected 0 pneumatic strokes, got {wire.strokes}'

            # Switching back to Automatic (tab 0) exits XMANUAL 0 and immediately restores
            # door + saw interlocks!
            w.auto_modes.setCurrentIndex(0)
            until(lambda: not p.manual_saw_active, seconds=2)
            assert not w.direct_controls.can_motion('home')
            assert not d.can_begin_auto()

            w.close()
        wire.close()
    print('Manual Saw (Carriage Only) 0.28.0 open-door actual-sketch regression passed.')


if __name__ == '__main__':
    exe = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('tmp/firmware-tests/dry_run_server.exe')
    run_manual_saw_regression(exe)
