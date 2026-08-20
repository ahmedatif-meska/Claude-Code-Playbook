# Kaff (كفّ) — Hand-Gesture Virtual Mouse
### "Your hand is the mouse."

> This document is a complete product & engineering spec, written to be handed directly to **Claude Code** as a build brief. It contains the product vision, feature list, architecture, file structure, and phased implementation plan. Follow it top-to-bottom; each phase ends with a concrete, testable deliverable.

---

## 1. Product Overview

**Name:** Kaff (from Arabic كَفّ — "palm of the hand"). Short, brandable, works in both Arabic and English contexts.

**Tagline:** "Your hand is the mouse."

**One-line pitch:** Kaff turns any webcam into a full mouse replacement — move, click, double-click, right-click, drag, and scroll using nothing but hand gestures in the air, running entirely offline on Windows.

**Why it's worth building:**
- Genuinely useful for presentations, kiosk-style screens, accessibility scenarios, and just as a hands-on personal tech project.
- 100% local / offline — no video ever leaves the machine, which matters for a privacy-conscious IT professional.
- A good showcase piece for AI-adoption work (computer vision + real-time control), consistent with hands-on experimentation with n8n / Ollama / local models.

**Target platform:** Windows 10/11 desktop, packaged as a standalone installable app (no Python installation required by the end user).

---

## 2. Core Concept

A webcam feed is processed in real time to detect a hand skeleton (21 landmark points). The position of the index fingertip drives the OS cursor. Specific finger configurations ("pinches" and holds) are mapped to standard mouse actions. Everything runs locally; nothing is uploaded or recorded by default.

---

## 3. Feature List

### 3.1 Core (MVP — must ship)
| Feature | Description |
|---|---|
| Cursor movement | Index fingertip position maps to screen cursor, smoothed to remove jitter |
| Left click | Quick pinch of thumb + index finger |
| Double click | Two quick pinches within ~400ms |
| Right click | Pinch of thumb + middle finger |
| Drag & drop | Hold pinch (thumb+index) and move hand; release to drop |
| Scroll | Two-finger (index+middle) vertical swipe gesture |
| Pause / resume | Dedicated gesture (open palm held 1s) or global hotkey, so the app doesn't hijack the mouse while typing or in meetings |
| System tray app | Runs quietly in the tray; left-click tray icon to toggle pause; right-click for menu (Settings, Calibrate, Quit) |
| Autostart with Windows | Optional toggle in settings, implemented via registry Run key or Startup folder shortcut |
| Camera selection | Dropdown to pick which webcam to use when multiple are available |

### 3.2 v1.1 (quality-of-life)
| Feature | Description |
|---|---|
| Sensitivity / smoothing sliders | Adjust cursor speed, dead-zone, and smoothing factor |
| On-screen HUD overlay (optional) | Small translucent overlay showing the detected hand skeleton + current gesture, for calibration and demos — toggleable, off by default |
| Gesture calibration wizard | First-run walkthrough: "show your open palm," "now pinch," etc., to confirm detection works with the user's lighting/camera |
| Left/right hand preference | Auto-detect or manually pin to left or right hand |
| Multi-monitor support | Correct cursor mapping across monitor bounds |
| Click sound / haptic-style feedback | Optional short click sound on left/right click for confidence |

### 3.3 v2 (stretch goals)
| Feature | Description |
|---|---|
| Custom gesture mapping | Let the user remap gestures to actions (e.g., swap right-click gesture) |
| Zoom gesture | Pinch-spread with two hands maps to Ctrl+Scroll (zoom in apps) |
| Profiles | Different gesture sensitivity per app (e.g., more precise for design tools) |
| Gesture macros | Trigger a keyboard shortcut or launch an app via a custom gesture |
| Low-light auto-boost | Auto brightness/contrast correction on the camera feed for poor lighting |

**Explicitly out of scope for v1:** cloud sync, mobile app, video recording/storage, face tracking, voice control.

---

## 4. Non-Functional Requirements

- **Latency:** end-to-end gesture-to-cursor latency under ~50ms on a mid-range CPU (no dedicated GPU required for MVP).
- **CPU usage:** should idle under ~10–15% CPU on a typical office laptop when actively tracking; near-zero when paused.
- **Privacy:** camera frames are processed in memory only, never written to disk, never transmitted. This must be stated explicitly in the app and in Settings.
- **Reliability:** if the camera disconnects or hand tracking is lost, the app must NOT leave the OS cursor stuck mid-drag — always release any held mouse button on tracking loss.
- **Accessibility:** pause hotkey must be a safe, easily-reachable global shortcut (e.g., `Ctrl+Alt+K`) so the user can always regain normal mouse control instantly.

---

## 5. Tech Architecture

### 5.1 Stack
- **Language:** Python 3.11+
- **Hand tracking:** MediaPipe Hands (Google) — 21-point landmark model, CPU-friendly, works well at 720p/30fps
- **Camera capture:** OpenCV (`cv2.VideoCapture`)
- **Mouse control:** `pynput` (preferred over `pyautogui` for finer click/drag control and lower overhead)
- **GUI (settings window + calibration wizard):** PyQt6 (clean look, native feel, good for a small polished settings panel + tray icon support via `QSystemTrayIcon`)
- **Packaging:** PyInstaller → single `.exe`
- **Installer:** Inno Setup script → signed installer with autostart registry entry and Start Menu shortcut
- **Config storage:** local JSON file in `%APPDATA%\Kaff\config.json`
- **Logging:** rotating local log file in `%APPDATA%\Kaff\logs\` for troubleshooting only (no video, just events/errors)

### 5.2 High-level data flow
```
Webcam ──▶ OpenCV frame ──▶ MediaPipe Hands (landmarks)
                                     │
                                     ▼
                         Gesture Recognizer (rules engine)
                          - fingertip position → cursor coords
                          - landmark distances → pinch detection
                          - state machine → click / drag / scroll
                                     │
                                     ▼
                         Smoothing / filtering layer
                          (EMA or one-euro filter on cursor coords)
                                     │
                                     ▼
                         Mouse Controller (pynput)
                          - move, click, press/release, scroll
                                     │
                                     ▼
                              OS Cursor / Events
```

### 5.3 Module breakdown
- `capture.py` — webcam lifecycle, frame grabbing, camera enumeration
- `tracker.py` — wraps MediaPipe Hands, returns normalized landmark sets
- `gestures.py` — pure functions/state machine turning landmarks into semantic events (`move`, `click_left`, `click_right`, `double_click`, `drag_start`, `drag_end`, `scroll`, `pause_toggle`)
- `smoothing.py` — cursor coordinate filtering (start with exponential moving average; upgrade path to a One-Euro filter for v1.1)
- `controller.py` — translates gesture events into real OS mouse actions via `pynput`
- `config.py` — load/save settings JSON, defaults, schema validation
- `tray.py` — system tray icon, context menu, pause/resume
- `ui/settings_window.py` — PyQt6 settings panel (sensitivity, camera picker, autostart toggle, HUD toggle)
- `ui/calibration_wizard.py` — first-run onboarding flow
- `main.py` — app entrypoint, wires everything together, runs the capture/inference loop in a background thread separate from the Qt event loop

### 5.4 Suggested project structure
```
kaff/
├── src/
│   └── kaff/
│       ├── __init__.py
│       ├── main.py
│       ├── capture.py
│       ├── tracker.py
│       ├── gestures.py
│       ├── smoothing.py
│       ├── controller.py
│       ├── config.py
│       ├── tray.py
│       └── ui/
│           ├── settings_window.py
│           └── calibration_wizard.py
├── assets/
│   ├── icon.ico
│   ├── logo.svg
│   └── sounds/
├── tests/
│   ├── test_gestures.py
│   ├── test_smoothing.py
│   └── test_config.py
├── installer/
│   └── kaff_setup.iss        # Inno Setup script
├── requirements.txt
├── pyproject.toml
├── README.md
└── LICENSE
```

---

## 6. Gesture Recognition Details

Using MediaPipe's 21 hand landmarks (0 = wrist, 4 = thumb tip, 8 = index tip, 12 = middle tip, 16 = ring tip, 20 = pinky tip):

- **Cursor position:** landmark 8 (index fingertip), normalized to screen resolution, with a configurable "active zone" (e.g., the inner 80% of the camera frame maps to 100% of the screen, so the user doesn't need to reach the frame edges).
- **Pinch detection (left click):** Euclidean distance between landmark 4 and landmark 8 drops below a calibrated threshold (relative to hand size, not absolute pixels, so it works at different distances from the camera).
- **Right-click pinch:** distance between landmark 4 and landmark 12 (thumb + middle).
- **Double click:** two left-click pinch events within a 400ms window.
- **Drag:** pinch held for >200ms without release → enter drag state → release pinch → drop.
- **Scroll:** index+middle fingers extended together (a "peace-sign-closed" pose) moving vertically; vertical delta maps to scroll ticks.
- **Pause gesture:** open palm (all 5 fingertips extended and spread) held for 1 second — toggles tracking on/off, in addition to the global hotkey.

All thresholds must be exposed in `config.json` and adjustable via the Settings UI — hand size, camera distance, and lighting vary enough between users that hardcoded thresholds will feel wrong for many people.

---

## 7. UX / UI Notes

- **First run:** calibration wizard — detect camera, show live preview with hand skeleton overlay, walk through each gesture once, save a personalized threshold profile.
- **Tray icon states:** three simple icon states — active/tracking, paused, and error (no camera found).
- **Settings window sections:** General (autostart, camera), Sensitivity (cursor speed, smoothing, pinch threshold), Gestures (enable/disable individual gestures), Privacy (explicit "no video is ever saved or sent" statement), About.
- **HUD overlay (optional):** a small always-on-top translucent window in a corner showing the hand skeleton + current recognized gesture label — great for demos, off by default to avoid distraction in daily use.

---

## 8. Packaging & Distribution

1. `pyinstaller --onefile --windowed --icon=assets/icon.ico src/kaff/main.py`
2. Wrap the resulting `.exe` with an Inno Setup script (`installer/kaff_setup.iss`) that:
   - Installs to `Program Files\Kaff`
   - Creates a Start Menu shortcut
   - Offers an "Run Kaff at Windows startup" checkbox during install (writes to `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`)
   - Registers an uninstaller
3. Output: a single `KaffSetup.exe` the user double-clicks — no Python, no pip, no manual dependency install.

---

## 9. Branding

- **Name:** **Kaff** (كفّ) — "palm."
- **Alternate name options considered:** AeroPalm, GestureFlow, TouchAir. *Kaff* was chosen for being short, easy to say in both Arabic and English, and directly meaning "the hand" — which is literally the product.
- **Logo concept:** a minimal, flat geometric palm — four fingers and a thumb built from simple rounded bars — with the index finger highlighted in a teal accent color and a small glowing dot at its tip representing the cursor/click point, echoed by a faint dashed "click ring." Dark charcoal palm on a near-black circular badge, so it reads well both as a full logo and as a small system-tray/app icon.
- **Palette:**
  - Background / badge: `#0B0F14`
  - Palm base (gradient): `#1F2937` → `#111827`
  - Accent (index finger / cursor point): `#14B8A6` → `#2DD4BF`
- **Typography (for any UI/marketing use):** a clean geometric sans for the wordmark (e.g., Inter or Poppins, semi-bold) — nothing decorative; the product is precision tooling, not a lifestyle app.
- A ready-to-use `logo.svg` is provided alongside this document — use it directly as the source for `assets/icon.ico` (convert via any SVG→ICO tool at build time) and as the tray icon base.

---

## 10. Build Plan for Claude Code (phased)

**Phase 0 — Environment**
- Set up `pyproject.toml`, `requirements.txt` (mediapipe, opencv-python, pynput, PyQt6, pyinstaller).
- Verify webcam capture + MediaPipe hand landmark detection with a throwaway debug script that draws the skeleton on the live feed.

**Phase 1 — Core gesture engine (headless, no GUI yet)**
- Implement `tracker.py`, `gestures.py`, `smoothing.py`, `controller.py`.
- Ship a CLI-only version: cursor moves with the hand, pinch left-clicks. Test manually.
- Write unit tests for `gestures.py` using synthetic landmark fixtures (no camera needed).

**Phase 2 — Full gesture set + safety**
- Add right-click, double-click, drag, scroll, pause gesture, and the global pause hotkey.
- Add the "release any held button if tracking is lost" safety behavior.

**Phase 3 — Config + persistence**
- Implement `config.py`, JSON schema, default thresholds, load/save to `%APPDATA%\Kaff\config.json`.

**Phase 4 — Tray app + Settings UI**
- Build `tray.py` (QSystemTrayIcon) and `ui/settings_window.py` (PyQt6).
- Wire sliders/toggles to live-update the running gesture engine.

**Phase 5 — Calibration wizard**
- Build `ui/calibration_wizard.py`, shown on first run, saving a personalized threshold profile.

**Phase 6 — Packaging**
- PyInstaller one-file build.
- Inno Setup installer script with autostart checkbox.
- Smoke-test the installed `.exe` on a clean Windows profile.

**Acceptance criteria for v1.0:** a user can install `KaffSetup.exe`, go through the calibration wizard once, and immediately move the cursor, left-click, right-click, double-click, drag a file, and scroll a webpage — all using only their hand in front of the webcam, with the ability to instantly pause via hotkey or tray icon.

---

## 11. Risks / Things to Watch

- **False clicks:** pinch threshold too loose → accidental clicks while typing or resting hands near the camera. Mitigate with the pause gesture/hotkey and a "minimum hand-in-frame confidence" gate before any gesture is evaluated.
- **Jitter:** raw landmark coordinates are noisy frame-to-frame; smoothing is not optional — ship it in Phase 1, not as an afterthought.
- **Lighting sensitivity:** MediaPipe Hands degrades in poor lighting; the calibration wizard should warn if hand-detection confidence is consistently low.
- **CPU load on older laptops:** keep the inference loop lightweight; avoid running detection at full camera resolution — downscale the frame before feeding MediaPipe.

---

*Prepared as a build brief for implementation with Claude Code. Assets: `kaff-logo.svg` (logo/icon source).*
