# LUNA Benchmark Studio

LUNA Benchmark Studio is a desktop app for Windows and Linux for compiling builds, running bench kits, and comparing results.
It includes the supplied actiVIty FAIRkit (Windows) and supports custom kits that use UniversalFAIRkit's collector on both Windows and Linux.

## Screenshots

The packaged app on Linux, in the default Lunar Dark theme.

<table>
<tr>
<td><a href="docs/screenshots/home.png"><img src="docs/screenshots/home.png" alt="Home page with system specs and the run queue" width="100%"></a><br><strong>Home page:</strong> system specs, run controls, and the run queue.</td>
<td><a href="docs/screenshots/builds.png"><img src="docs/screenshots/builds.png" alt="Builds page with build command and recent build logs" width="100%"></a><br><strong>Builds page:</strong> build command, recent build logs, and build actions.</td>
</tr>
<tr>
<td><a href="docs/screenshots/results.png"><img src="docs/screenshots/results.png" alt="Results page with FairBench gates and session filters" width="100%"></a><br><strong>Results page:</strong> FairBench gate verdicts, session and pass filters, and result tools.</td>
<td><a href="docs/screenshots/settings.png"><img src="docs/screenshots/settings.png" alt="Settings page with output folder and the kit file editor" width="100%"></a><br><strong>Settings page:</strong> output folder, studio preferences, and the kit file editor.</td>
</tr>
</table>

## Launch

Download a package for your platform from [GitHub Releases](https://github.com/ScikuVRC/luna-benchmark-studio/releases).

- On Windows, extract the ZIP and open `Benchmark Studio.exe` with the `_internal` folder beside it.
- On Linux, extract the `.tar.gz` archive when a release provides one, then run `./luna-benchmark-studio` from a graphical desktop session (see [Linux](docs/user-guide.md#linux)).

The portable Linux build targets Ubuntu 22.04 or newer and compatible x86-64 distributions with glibc 2.35 or newer.
It keeps settings under `${XDG_DATA_HOME:-~/.local/share}/benchmark-studio`; Windows keeps settings and the kit library under `%LOCALAPPDATA%\Benchmark Studio`.

The packaged builds include Python, the original actiVIty kit, and the custom benchmark collector.
Game and build prerequisites are still handled by each kit.

For a source checkout, double-click **Launch Benchmark Studio.cmd** with Python 3.10 or newer on your PATH.
Run **Install Collector Support.cmd** once to enable custom benchmarks from the source checkout.
To rebuild the executable, install the collector dependencies and PyInstaller into a Windows Python environment, then run `python -m PyInstaller --noconfirm "Benchmark Studio.spec"` from the project folder.
The build writes `dist/Benchmark Studio/Benchmark Studio.exe`.

Studio checks GitHub Releases for updates and verifies the package against `SHA256SUMS.txt` before installing.
Each published release needs a package and checksum entry for every platform it supports.

Use **Settings → Animate launcher** to turn splash, Home, and navigation motion on or off.
Launcher motion pauses while a benchmark is running.

## Features

- Compile builds from local folders or HTTPS Git checkouts, and run the bundled kit or a custom kit.
- Queue builds with a per-row profile (Series S / Series X) and Test Kit, then run the queue.
- Verify SHA-256 hashes and scan with Windows Defender from **Builds**.
- Compare runs in **Results**, with FairBench gate verdicts and session and pass filters.
- Switch themes live from the sidebar (**Lunar Dark** default, **Vice City Nights**, **Lunar Studio**), with no restart (see [Themes](docs/user-guide.md#themes)).

FairBench highlights: [FairBench Kit, run queue and build management (0.1.9)](docs/release-notes.md#fairbench-kit-run-queue-and-build-management-019) and [FairBench Director + Results Screen (0.3.0)](docs/release-notes.md#fairbench-director--results-screen-030).

## Run a benchmark

1. On **Home**, pick a local build destination (a path without spaces works best) and your game executable. Choose the **Standard Kit** or **FairBench Kit**.
2. In **Builds**, add a local folder or HTTPS Git source, download and compile it, then click **Verify SHA**. Install Git, Rust, and the Visual Studio C++/Windows SDK prerequisites first.
3. In **Settings**, pick PresentMon and adjust the kit copy if needed. PresentMon needs administrator access or a Performance Log Users account.
4. On **Home**, choose **Run benchmark**, **Resume**, or **All queued builds**. Then compare runs in **Results**.

Full steps, including the review-list importer and the ZIP output folder, are in [Run the bundled kit](docs/user-guide.md#run-the-bundled-kit).
To use your own benchmark, see [Add a custom kit](docs/user-guide.md#add-a-custom-kit): import a kit ZIP or folder with **Add bench kit**, or create an editable `benchkit.json`.

## Develop Studio

Use Python 3.10 or newer with Tk and a graphical session.
From the repository root, run `python benchdesk.py` to open Studio and `python -m unittest discover -s tests` to run the regression suite.

On Linux, install Python 3.10 or newer with Tk (`python3-tk` on Ubuntu), create a virtual environment, install `requirements-linux.txt`, then run `sh launch-linux.sh`.
Full Linux notes are in [Linux](docs/user-guide.md#linux).

| Area | Where to work |
| --- | --- |
| Desktop entry point, pages, and job coordination | [`benchdesk.py`](benchdesk.py) |
| Project settings, build and run rules, and result handling | [`bench_core.py`](bench_core.py) |
| Theme artwork and scroll behavior | [`bench_art.py`](bench_art.py), [`bench_nebula.py`](bench_nebula.py), [`bench_scroll.py`](bench_scroll.py) |
| Bundled kits and artwork | [`assets/`](assets/), including the [FairBench kit](assets/fairbench-kit/README.md) |
| Launch and packaging | [`Launch Benchmark Studio.cmd`](Launch%20Benchmark%20Studio.cmd), [`launch-linux.sh`](launch-linux.sh), [`Benchmark Studio.spec`](Benchmark%20Studio.spec) |
| Regression tests | [`tests/`](tests/) |
| Scroll measurements and report | [`tools/`](tools/) and the [performance report](artifacts/SCROLL-PERFORMANCE.md) |
| Maintenance history | [`docs/history/`](docs/history/) |

For example, **Run queue** starts in `Studio.start_queue_runner`. It asks `bench_core.runnable_queue_items` to select eligible entries.

Studio then saves the queued status and starts each selected kit. It uses `Studio.poll` to handle completion.

Queue eligibility belongs in `bench_core.py`. The UI owns status transitions and when they are saved.

See the repository coding workflow before making changes.

Artwork: the Home banner (`assets/lunar-orbit.png`) was generated with the built-in ImageGen tool.
The prompt and asset-sheet details are in [LUNA artwork](docs/user-guide.md#luna-artwork).

## Contents

- [User guide](docs/user-guide.md): [Themes](docs/user-guide.md#themes), [Linux](docs/user-guide.md#linux), [Run the bundled kit](docs/user-guide.md#run-the-bundled-kit), [Add a custom kit](docs/user-guide.md#add-a-custom-kit), [LUNA artwork](docs/user-guide.md#luna-artwork)
- [Release notes](docs/release-notes.md): [0.1.9](docs/release-notes.md#fairbench-kit-run-queue-and-build-management-019), [0.3.0](docs/release-notes.md#fairbench-director--results-screen-030)
- [Third-party material](THIRD_PARTY.md)
