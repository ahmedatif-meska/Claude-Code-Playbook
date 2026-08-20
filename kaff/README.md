# Kaff (كفّ)

**Your hand is the mouse.**

Kaff turns any webcam into a full mouse replacement — move, click, double-click,
right-click, drag and scroll using nothing but hand gestures in the air. It runs
entirely offline on Windows, and no video ever leaves the machine.

---

## Gestures

| Gesture | Action |
|---|---|
| Point with your index finger | Move the cursor |
| Pinch thumb + index | Left click |
| Two quick pinches | Double click |
| Pinch thumb + middle | Right click |
| Hold the pinch and move | Drag; release to drop |
| Index + middle up, swipe vertically | Scroll |
| Open palm, held ~1s | Pause / resume tracking |
| `Ctrl + Alt + K` | Pause / resume from anywhere |

The hotkey and the tray icon always work, even when the camera is confused —
that is your guaranteed way back to a normal mouse.

## Privacy

Camera frames are processed in memory only.

- No video is ever written to disk.
- No video or landmark data is ever transmitted anywhere.
- Hand tracking runs entirely on this machine, offline. Kaff needs no network
  access at all.

The only files Kaff writes are `%APPDATA%\Kaff\config.json` and a rotating text
log in `%APPDATA%\Kaff\logs\` — events and errors, never images.

## Installing

Run `KaffSetup.exe`. It installs to Program Files, adds a Start Menu shortcut,
and offers a "Run Kaff when Windows starts" checkbox. No Python required.

To install per-user without an elevation prompt:

```bash
KaffSetup.exe /CURRENTUSER
```

On first launch Kaff opens the calibration wizard, which measures your own pinch
and palm against your camera and lighting. The cursor is locked while the wizard
is open, so nothing can move until you are ready.

## Running from source

```bash
python -m venv .venv && .venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m kaff.main
```

Useful flags:

| Flag | Effect |
|---|---|
| `--cli` | Headless: gestures and cursor, no tray or windows |
| `--calibrate` | Force the calibration wizard |
| `--reset-config` | Restore default settings |
| `--debug` | Verbose logging to stderr |

## Building

```bash
powershell -ExecutionPolicy Bypass -File tools\build.ps1
```

That renders the icon from `assets/logo.svg`, runs the tests, builds the app with
PyInstaller, and packs it into `installer\Output\KaffSetup.exe` with Inno Setup
(`winget install -e --id JRSoftware.InnoSetup`).

The app is built as a one-folder bundle rather than one-file: MediaPipe and Qt
together are a few hundred megabytes, and a one-file build re-extracts all of it
to a temp directory on every launch — poor for something that starts with Windows
and lives in the tray. The user still gets a single `KaffSetup.exe`.

> **Antivirus note:** unsigned PyInstaller executables are a well-known false
> positive. If `dist\Kaff\Kaff.exe` disappears moments after a successful build,
> your endpoint protection quarantined it — add an exclusion for the build folder
> or sign the executable.

## Architecture

```
Webcam ─▶ OpenCV frame ─▶ MediaPipe Hands (21 landmarks)
                                  │
                                  ▼
                     Gesture recogniser (rules engine)
                      fingertip → cursor, distances → pinches,
                      state machine → click / drag / scroll
                                  │
                                  ▼
                     Smoothing (One-Euro or EMA)
                                  │
                                  ▼
                     Mouse controller (pynput) ─▶ OS cursor
```

| Module | Responsibility |
|---|---|
| `capture.py` | Webcam lifecycle, frame grabbing, enumeration |
| `tracker.py` | MediaPipe Tasks HandLandmarker wrapper |
| `landmarks.py` | Landmark geometry: distances, hand scale, finger poses |
| `gestures.py` | Pure rules engine: landmarks in, semantic events out |
| `smoothing.py` | One-Euro and EMA cursor filters |
| `controller.py` | Semantic events → real OS mouse actions |
| `engine.py` | The capture→track→recognise→control loop, on its own thread |
| `config.py` | Typed schema, validation, JSON persistence |
| `tray.py` | System tray icon and menu |
| `hotkey.py` | Global pause shortcut |
| `autostart.py` | HKCU Run key management |
| `ui/` | Settings window, calibration wizard, HUD overlay |

Everything from `capture.py` down to `engine.py` is Qt-free, so the rules engine
is unit-testable without a camera and the app can run headless.

### Design notes

- **Thresholds are ratios, not pixels.** Every distance is divided by hand size
  (wrist → middle knuckle), so gestures behave the same near or far from the
  camera. Distances are aspect-corrected, so they hold when the hand rotates.
- **Gesture precedence.** Open palm beats scroll, scroll beats pinches, pinches
  beat plain movement. That is what stops a thumb folded during a scroll from
  registering as a click.
- **Never leave a button held.** Tracking loss, pause, camera disconnect, palm
  gesture and shutdown all release a held drag. The OS cursor can never get stuck
  mid-drag.
- **Pinch hysteresis.** The release threshold sits above the trigger threshold, so
  a borderline hand cannot chatter clicks.
- **Cheap while paused.** Detection drops to ~5 fps when paused — just enough to
  spot the open palm that resumes it.

## Testing

```bash
.venv\Scripts\python -m pytest -q
```

The gesture and smoothing suites run against synthetic landmark fixtures, so they
need no camera and no MediaPipe.

## License

MIT — see [LICENSE](LICENSE).
