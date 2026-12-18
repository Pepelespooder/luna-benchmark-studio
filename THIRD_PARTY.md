# Third-party material — inventory

This file lists third-party material shipped by the packaged build and the Linux requirements.

## Rules for this file

- Source means the name as it appears in this repository's own files.
- A license identifier is recorded only when a repository file states one.
- Otherwise the license is `UNKNOWN - owner decision required`.
- No license is chosen or asserted here for this project or for any third-party item.
- Confirm applicable terms with the owner before redistributing any item below.

## actiVIty bench kit (ZIP)

- Repository source: `assets/activity-bench-kit.zip`, named the supplied actiVIty FAIRkit in `README.md`. `bench_core.py` loads it as `BUNDLE`.
- Packaged by: `Benchmark Studio.spec` `datas` (line 62).
- Includes: the original actiVIty kit and the UniversalFAIRkit collector used by custom kits on Windows and Linux.
- License: UNKNOWN - owner decision required.

## FairBench kit

- Repository source: `assets/fairbench-kit/`, described in `assets/fairbench-kit/README.md`.
- Packaged by: `Benchmark Studio.spec` `datas` (line 63).
- Used for: the 4-pass FairBench suite, gate auditing, telemetry collection, saves, timelines, and the director companion.
- License: UNKNOWN - owner decision required.

## Intel PresentMon 2.6.1

- Repository source: `tools\PresentMon.exe` in `assets/fairbench-kit/`, named "Intel PresentMon 2.6.1" in `assets/fairbench-kit/README.md`.
- Packaged by: shipped inside the FairBench kit above (`Benchmark Studio.spec` line 63).
- Used for: ETW frame capture and frametime/stutter metrics. Studio verifies it against a pinned Intel PresentMon SHA-256 in `bench_core.py`.
- License: UNKNOWN - owner decision required.

## psutil

- Repository source: `psutil>=5.9` in `requirements-linux.txt`.
- Packaged by: `Benchmark Studio.spec` `hiddenimports` (line 69).
- Used for: declared collector/runtime dependency. `benchdesk.py` probes for it with `importlib.util.find_spec` before a run.
- License: UNKNOWN - owner decision required.

## pynput

- Repository source: `pynput>=1.7` in `requirements-linux.txt`.
- Packaged by: `Benchmark Studio.spec` `hiddenimports` (line 69), including the platform keyboard and mouse backends (`_win32` on Windows, `_xorg` on Linux).
- Used for: declared collector/runtime dependency for input injection and capture.
- License: UNKNOWN - owner decision required.

## mss

- Repository source: `mss>=9.0` in `requirements-linux.txt`.
- Packaged by: `Benchmark Studio.spec` `hiddenimports` (line 70, including `mss.tools`).
- Used for: declared collector/runtime dependency for screenshot capture.
- License: UNKNOWN - owner decision required.

## Pillow (PIL)

- Repository source: `Pillow>=10.0` in `requirements-linux.txt`.
- Packaged by: `Benchmark Studio.spec` `hiddenimports` (line 70).
- Used for: imported directly by `bench_art.py`, `bench_nebula.py`, and `benchdesk.py`. The spec also uses it to build the Windows icon.
- License: UNKNOWN - owner decision required.

## PyInstaller (build tooling)

- Repository source: named in `README.md` build instructions; it runs `Benchmark Studio.spec`.
- Packaged by: not shipped in the app. It is a build-time tool only and is not listed in `requirements-linux.txt`.
- Used for: freezing `benchdesk.py` into the distributable executable and folder.
- License: UNKNOWN - owner decision required.
