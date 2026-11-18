# Flood Early Warning Station — Moore Machine Controller Simulator

A desktop simulation application of an automated flood response controller for a single river monitoring point based on Marikina River thresholds. The system is formalized as a deterministic Moore machine $M = (Q, \Sigma, \Delta, \delta, \lambda, q_0)$, driving seven physical hardware devices visibly in real time.

---

## 1. System Formal Definition

The system is defined as a 6-tuple Moore Machine:
$$M = (Q, \Sigma, \Delta, \delta, \lambda, q_0)$$

### 1.1 States $Q$ (9 states)
- `Normal` ($q_0$): River level below 15.0 m; normal baseline monitoring.
- `Prep`: River level reached 15.0 m gradually; responders alerted.
- `PrepClear`: Level fell below 15.0 m after Prep; steady/falling returns to Normal, rising holds advisory.
- `Surge`: Rapid rise ($\ge 0.5$ m/min) at or above 15.0 m; immediate flash flood evacuation.
- `Evac`: River level reached 16.0 m; mandatory evacuation order in effect.
- `Silenced`: 30-second warning siren/voice auto-silenced; evacuation order remains in force.
- `Forced`: Catastrophic flood level $\ge 18.0$ m; siren and announcement continuous with no timer.
- `Recovery`: Below 16.0 m with evacuation order still in force; re-entry to 16.0 m returns to Silenced without re-sounding.
- `Clearing`: First steady or falling reading below 15.0 m after an evacuation; second falling reading lifts the order back to Normal.

### 1.2 Input Alphabet $\Sigma$ (7 symbols)
Mapped to single-character tokens for verification and JFLAP:
| Symbol | JFLAP Char | Definition / Sensor Trigger Criteria |
| :---: | :---: | :--- |
| **L0** | `a` | $h < 15.0$ m and $h > prev$: Below prep level, rising |
| **L1** | `b` | $15.0 \le h < 16.0$ m: Preparation range |
| **L2** | `c` | $16.0 \le h < 18.0$ m: Critical range |
| **L3** | `d` | $h \ge 18.0$ m: Forced evacuation level |
| **R**  | `r` | $15.0 \le h < 18.0$ m and $(h - prev) \ge 0.5$ m/min: Rapid rise by rate |
| **D**  | `s` | $h < 15.0$ m and $h \le prev$: Below prep level, steady or falling |
| **T**  | `t` | Automatic 30-second timer expiration after entering Evac or Surge |

**Priority Rule:** When ranges overlap, precedence is strictly:
$$L3 > R > L2 > L1$$

### 1.3 Output Alphabet $\Delta$ and Function $\lambda: Q \to \Delta$
| State ($q$) | Output $\lambda(q)$ | Active Devices | Physical Behavior |
| :--- | :---: | :--- | :--- |
| `Normal` | `MONITOR` | display, logger | Beacon/Siren/Voice/SMS OFF |
| `Prep` | `ADVISE` | display, logger, beacon, sms_team | Beacon slow flash; SMS to responders |
| `PrepClear` | `ADVISE` | display, logger, beacon, sms_team | Beacon slow flash; no new SMS |
| `Surge` | `SURGE` | display, logger, beacon, sms_team, sms_public, siren, voice | Beacon fast flash; Siren ON; Voice loop; SMS team + public |
| `Evac` | `ALARM` | display, logger, beacon, sms_team, sms_public, siren, voice | Beacon fast flash; Siren ON; Voice loop; SMS team + public |
| `Silenced` | `SILENT` | display, logger, beacon, sms_team, sms_public | Beacon fast flash; Siren/Voice OFF; SMS team + public |
| `Forced` | `FORCED` | display, logger, beacon, sms_team, sms_public, siren, voice | Beacon fast flash; Siren ON; Voice loop; SMS team + public |
| `Recovery` | `HOLD` | display, logger, beacon, sms_public | Beacon slow flash; Siren/Voice OFF; SMS public only |
| `Clearing` | `HOLD` | display, logger, beacon, sms_public | Beacon slow flash; Siren/Voice OFF; no new SMS |

### 1.4 Complete Transition Matrix $\delta: Q \times \Sigma \to Q$ (Total & Deterministic)
All 63 pairs are explicitly defined:
| $\delta$ | L0 (`a`) | L1 (`b`) | L2 (`c`) | L3 (`d`) | R (`r`) | D (`s`) | T (`t`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Normal** | Normal | Prep | Evac | Forced | Surge | Normal | Normal |
| **Prep** | PrepClear | Prep | Evac | Forced | Surge | PrepClear | Prep |
| **PrepClear** | PrepClear | Prep | Evac | Forced | Surge | Normal | PrepClear |
| **Surge** | Surge | Surge | Surge | Forced | Surge | Surge | Silenced |
| **Evac** | Evac | Evac | Evac | Forced | Evac | Evac | Silenced |
| **Silenced** | Recovery | Recovery | Silenced | Forced | Surge | Recovery | Silenced |
| **Forced** | Recovery | Recovery | Silenced | Forced | Forced | Recovery | Forced |
| **Recovery** | Recovery | Recovery | Silenced | Forced | Surge | Clearing | Recovery |
| **Clearing** | Recovery | Recovery | Silenced | Forced | Surge | Normal | Clearing |

---

## 2. Unreachable Transitions via Physical Readings

While the machine is mathematically total ($9 \times 7 = 63$ transitions), certain transitions cannot be produced by continuous river-level readings alone due to the sensor priority rules and mathematical constraints:

1. **`Normal` + `L2` (`c`) $\to$ `Evac`:**
   In `Normal`, $prev < 15.0$ m. A reading in the $L2$ range ($16.0 \le h < 18.0$) requires an increase $\Delta h = h - prev > 16.0 - 15.0 = 1.0$ m. Because $\Delta h \ge 0.5$ m/min, the priority rule forces this to classify as `R` (Surge), not `L2`. Thus, `Evac` can only be reached from `Normal` by two consecutive readings (e.g. entering Prep first or via manual injection).
2. **`Prep` + `L0` (`a`) $\to$ `PrepClear`:**
   In `Prep`, $prev \ge 15.0$ m. A subsequent reading below $15.0$ m must satisfy $h < 15.0 \le prev \implies h < prev$. By definition, $h \le prev$ generates symbol `D`, never `L0` ($h > prev$). Thus, leaving `Prep` downward always generates `D`.
3. **`Surge` / `Evac` non-T transitions:**
   `Surge` and `Evac` automatically generate an internal 30-second timer event `T` before the next 1-minute water level reading occurs. Therefore, other transitions from `Surge`/`Evac` (such as `L3` or `R`) cannot occur via scheduled 1-minute readings; they are tested via direct manual symbol injection.

All 63 transitions are explicitly tested and verified in `tests/test_full_matrix.py` and can be tested live in the GUI via the **Inject Symbol** dropdown.

---

## 3. Project Architecture

The application strictly implements a **3-Layer Separation of Concerns**:

```
flood_fsm/
├── main.py                     # GUI bootstrap and startup validator
├── application/                # Pure Python logic (zero PySide6 imports, fully unit-testable)
│   ├── symbols.py              # Sensor reading validation & discrete symbol generation
│   ├── fsm.py                  # Moore machine engine & JFLAP XML export
│   ├── simulator.py            # Simulation controller, timer events, step history
│   └── devices.py              # DeviceController & pure-data DeviceSnapshot
├── data/                       # Data layer (JSON source of truth & validation)
│   ├── loader.py               # Loader and totality/determinism validator
│   ├── thresholds.json         # Boundaries, rate limits, limits, timer delays
│   ├── machine.json            # 9 states, 7 symbols, 63 expanded transitions, outputs, colors
│   ├── devices.json            # Device text templates, active mappings, scripts
│   └── scenarios.json          # 8 preset scenarios including the official run
├── presentation/               # PySide6 Presentation Layer (renders snapshots only)
│   ├── main_window.py          # Dashboard window, controls, tabs, logs
│   ├── device_panels.py        # All 7 visible hardware devices (LCD, Logger, Beacon, Siren, Voice, SMS)
│   ├── chart_widget.py         # Real-time QtCharts hydrograph with threshold lines
│   ├── fsm_view.py             # QGraphicsScene state diagram with real-time active highlighting
│   ├── audio.py                # Synthesized siren audio with fallback & mute
│   └── styles.py               # Modern Dark & Light CSS stylesheets
├── tests/                      # pytest test suites
│   ├── test_symbols.py         # Priority, boundaries, input validation
│   ├── test_fsm.py             # Totality, determinism, broken machine rejection
│   ├── test_full_matrix.py     # Independent verification of all 63 transitions
│   ├── test_devices.py         # Device snapshot & SMS suppression rules
│   └── test_scenarios.py       # Official sample run benchmark & 8 presets
├── flood_early_warning_machine.jff # Pre-built JFLAP Moore Machine XML file
├── requirements.txt
└── README.md
```

---

## 4. Installation & Setup

### Requirements
- Python 3.10+ (tested on Python 3.13)
- Windows, macOS, or Linux

### Setup Virtual Environment
```bash
# Create virtual environment
python -m venv venv

# Activate on Windows:
venv\Scripts\activate

# Or on macOS/Linux:
source venv/bin/activate

# Install dependencies:
pip install -r requirements.txt
```

---

## 5. Running the Application

Launch the desktop simulator:
```bash
python main.py
```
*(Alternatively: `python -m flood_fsm.main`)*

### Interactive GUI Features:
- **Submit Reading:** Enter level in meters and press `Enter` or click Submit.
- **Quick Adjust:** `+0.1`, `+0.5`, `+1.0`, `-0.1`, etc. buttons for rapid testing.
- **Scenarios:** Select any of the 8 preset scenarios, click **Load**, then **Step** (`Space` / `F6`) or **Auto-Play** with adjustable speed.
- **Simulated Hardware Panel:** Live animated Beacon (slow/fast flash), Siren horn with radiating soundwaves, Voice broadcast speaker with looping captions, LCD display, live SD card memory logger, and two GSM phone terminals (Responders & Affected Public).
- **Audio Siren:** Real synthesized looping siren tone with a one-click **Mute** toggle.
- **Totality Verification:** Click **Verify Machine** to view the full $9 \times 7$ table and formal verification report.
- **Export to JFLAP:** Generate a `.jff` Moore machine file at any time.

---

## 6. Running Unit Tests

Execute the full pytest suite:
```bash
python -m pytest flood_fsm/tests -v
```

All 25 tests pass:
- Sensor symbol classification & priority rules ($L3 > R > L2 > L1$)
- Rate calculation and exact $+0.5$ m/min threshold
- Totality and determinism validation (rejects incomplete or invalid machines)
- Full matrix walk across all 63 transitions against an independent specification table
- Device driver states and SMS suppression on unchanged output code
- Automatic 30s timer generation after entering `Surge` or `Evac` (and none for `Forced`)
- Complete official sample run reproducing the exact 12-step sequence

---

## 7. JFLAP Moore Machine Verification Guide

The application comes with an exported JFLAP Moore Machine file: `flood_early_warning_machine.jff`.

### Step-by-Step JFLAP Verification:
1. Open **JFLAP** (version 7 or 8).
2. Select **File $\to$ Open...** and choose `flood_early_warning_machine.jff`.
3. In JFLAP, select **Input $\to$ Multiple Run** or **Input $\to$ Step with State...**.
4. Enter the official single-character benchmark string:
   ```
   sabrtbcdcbss
   ```
5. Click **Step** or **Run**:
   - Starting state: `Normal` (output `MONITOR`)
   - The machine steps through:
     1. `s` $\to$ `Normal` (output `MONITOR`)
     2. `a` $\to$ `Normal` (output `MONITOR`)
     3. `b` $\to$ `Prep` (output `ADVISE`)
     4. `r` $\to$ `Surge` (output `SURGE`)
     5. `t` $\to$ `Silenced` (output `SILENT`)
     6. `b` $\to$ `Recovery` (output `HOLD`)
     7. `c` $\to$ `Silenced` (output `SILENT`)
     8. `d` $\to$ `Forced` (output `FORCED`)
     9. `c` $\to$ `Silenced` (output `SILENT`)
     10. `b` $\to$ `Recovery` (output `HOLD`)
     11. `s` $\to$ `Clearing` (output `HOLD`)
     12. `s` $\to$ `Normal` (output `MONITOR`)
6. Expected Output String:
   ```
   MONITOR MONITOR ADVISE SURGE SILENT HOLD SILENT FORCED SILENT HOLD HOLD MONITOR
   ```
   JFLAP confirms the exact sequence of outputs matching Section 3.5.

