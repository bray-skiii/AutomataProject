"""Quick siren regression test: 10 cycles, voice muted so we don't wait on TTS."""
import time
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from flood_fsm.data.loader import load_all_configs
from flood_fsm.application.simulator import FloodSimulator
from flood_fsm.presentation.main_window import MainWindow

app = QApplication([])
config = load_all_configs()
sim = FloodSimulator(config)
win = MainWindow(sim, config)

results = []
cycle = [0]

def do_cycle():
    c = cycle[0] + 1
    cycle[0] = c
    print(f"\n--- Cycle {c} ---")
    win._on_reset()
    win._on_load_scenario()
    # Mute voice so the 10 s ANNOUNCE_DURATION_MS fallback drives the hold
    win.voice_player.set_muted(True)
    for _ in range(4):
        win._on_step_scenario()
    # State should be Surge; siren should be on
    se = win.audio_player._sound_effect
    siren_on = se.isPlaying() if se else False
    print(f"  Siren isPlaying={siren_on}, _is_playing={win.audio_player._is_playing}, state={sim.fsm.current_state}")
    results.append((c, siren_on))
    if c < 10:
        QTimer.singleShot(11000, do_cycle)
    else:
        passed = sum(1 for _, v in results if v)
        print(f"\n=== {passed}/10 cycles had siren playing ===")
        for rc, rv in results:
            status = "OK" if rv else "SILENT"
            print(f"  Cycle {rc}: {status}")
        app.quit()

do_cycle()
QTimer.singleShot(130000, app.quit)
app.exec()
