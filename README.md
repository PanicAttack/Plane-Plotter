[README.md](https://github.com/user-attachments/files/35738303/README.md)
# Rotating Plotter

A see-through aviation rotating plotter that floats over any chart on your screen. Use it to practice ground school flight planning on digital sectional charts: measure distances and read true courses as you would with a real plastic plotter.

![Windows](https://img.shields.io/badge/platform-Windows-blue) ![Python](https://img.shields.io/badge/python-3.9%2B-blue) ![Qt](https://img.shields.io/badge/UI-PySide6-green)

## Features

- **See-through plastic look.** A translucent ruler and rotating compass wheel sit on top of any app (a PDF chart, SkyVector, ForeFlight on the web, an image viewer…).
- **Dual-scale ruler.** Statute miles on the top edge and nautical miles on the bottom edge, 60 NM long.
- **Rotating compass wheel.** 360° markings, N/E/S/W, and a grid to line up with meridians.
- **Sliding wheel.** Drag the center pin to slide the wheel along the ruler, or pull it across the middle of the ruler to move it to the other edge.
- **Always-readable scales.** The ruler's numbers stay upright whichever way it points.
- **Heading lock.** Set the wheel's N to true north once and lock it. The wheel then keeps its orientation while you swing the ruler onto each course line, so you can read the course at the black index triangle.
- **Scale calibration.** Click two points 10 NM apart on your chart's scale bar, with a magnifier for precision, and the plotter matches the chart exactly.
- **Clicks go through.** Click anywhere outside the plastic and you're working on the chart underneath.
- **Smooth.** It draws from cached images while you drag and redraws crisp when you stop.
- **Remembers your setup.** Size, position, angle, lock and wheel position are restored the next time you open it.

## Download

Get **`Rotating Plotter.exe`** from the [Releases](../../releases) page and double-click it. You don't need to install anything, and you don't need Python.

> **Windows warning on first launch:** When you download and launch the app, a Windows warning window ("Windows protected your PC") pops up. This is because the `.exe` doesn't have a paid publisher license (code-signing certificate), not because of an actual security risk. Click **More info → Run anyway**. Because it's a single-file app, it takes a few seconds to start.

## How to use

### Mouse

| Where | Drag action |
|---|---|
| Ruler ends (grip lines) | Resize |
| Ruler long edges | Rotate the plotter |
| Wheel rim | Turn the wheel (rotates the plotter instead when locked) |
| Center pin | **Click** to lock or unlock the heading. **Drag** to slide the wheel along the ruler; pull it across the middle of the ruler to move it to the other edge |
| Anywhere else on the plastic | Move |

The cursor changes shape to show what each zone does.

**Mouse wheel**

- Over the wheel: turn the wheel (hold **Shift** for 0.1° steps)
- Over the ruler: rotate the plotter (hold **Shift** for 0.1° steps)
- **Ctrl** + scroll: resize

**Right-click** opens a menu with all the commands.

### Keyboard (click the plotter first)

| Key | Action |
|---|---|
| `L` | Lock / unlock heading |
| `C` | Calibrate scale |
| `N` | Point wheel north to screen up |
| `F` | Move the wheel to the other edge |
| `[` `]` | Rotate plotter |
| `,` `.` | Turn wheel |
| `+` `-` | Resize |
| Arrow keys | Nudge position (Shift: 10 px) |
| `Home` | Reset size and position |
| `Q` / `Esc` | Quit |

### Measuring a true course

1. Calibrate the scale (see below) so the ruler matches the chart.
2. Press `N` (or turn the wheel) so the wheel's **N** points to true north on the chart. On most sectionals that's straight up along a meridian.
3. Click the center pin (or press `L`) to **lock** the heading. The pin and rim turn red.
4. Lay the ruler edge along your course line. If the wheel is in the way, slide it along the ruler or press `F` to move it to the other edge.
5. Read the true course at the **black triangle** that points in your direction of flight.

### Calibrating the scale

1. Press `C` (or right-click → *Calibrate*).
2. The screen freezes and a magnifier appears.
3. Click two points that are exactly **10 NM apart** on the chart, for example 0 and 10 on the nautical mile scale bar.
4. The plotter resizes to match. Press `Esc` to cancel.

Recalibrate whenever you zoom the chart in or out.

## Run from source

Requires Python 3.9 or newer on Windows (macOS and Linux should also work).

```powershell
python plotter.py
```

On the first run it installs **PySide6** automatically. If `python` isn't on your PATH, use `py plotter.py`.

## Build the .exe yourself

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

This installs PyInstaller if needed and builds `dist\Rotating Plotter.exe` with the icon from `plotter.ico`. Close the app before rebuilding, because Windows locks a running `.exe`.

## Project files

| File | Purpose |
|---|---|
| `plotter.py` | The whole app |
| `plotter.ico` | App and window icon |
| `build.ps1` | Builds the standalone `.exe` with PyInstaller |

## Disclaimer

This is a **practice and study tool**, not certified navigation equipment. Don't use it for actual flight navigation. Always verify courses and distances with approved charts and instruments.
