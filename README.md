# Luna Bench

Luna Bench is a Windows desktop app for comparing game builds. Queue benchmarks,
watch FPS and VRAM during a run, then compare average FPS, 1% lows and 0.1% lows
against a baseline.

[Launch](#launch) · [Run a benchmark](#run-a-benchmark) · [Themes](#themes) · [Develop Studio](#develop-studio) · [Python Studio](PYTHON-STUDIO.md)

## Screenshots

Luna Moonrise with sample benchmark data.

<table>
<tr>
  <td width="33%" align="center"><picture><img src="docs/screenshots/tauri/benchmarks.png" alt="Run queue and live console" width="100%"></picture><br>Benchmarks</td>
  <td width="33%" align="center"><picture><img src="docs/screenshots/tauri/builds.png" alt="Build catalog and build history" width="100%"></picture><br>Builds</td>
  <td width="33%" align="center"><picture><img src="docs/screenshots/tauri/results.png" alt="FPS chart comparing Demo C with Demo A" width="100%"></picture><br>Results</td>
</tr>
<tr>
  <td width="33%" align="center"><picture><img src="docs/screenshots/tauri/gates.png" alt="Verification checks and failed runs" width="100%"></picture><br>Gates &amp; Logs</td>
  <td width="33%" align="center"><picture><img src="docs/screenshots/tauri/director.png" alt="Recorded timelines and playback settings" width="100%"></picture><br>Director</td>
  <td width="33%" align="center"><picture><img src="docs/screenshots/tauri/settings.png" alt="Paths, capture settings and theme controls" width="100%"></picture><br>Settings</td>
</tr>
</table>

## Launch

Benchmark runs require **Windows 10 or 11** and **Microsoft Edge WebView2**.
PresentMon captures frame timing on NVIDIA, AMD and Intel GPUs. Windows may
ask for administrator access during capture.

If you have a packaged copy, open Luna Bench. To launch from source, install
Rust with Cargo, the Visual Studio C++ build tools and the Windows SDK.
Run this command from the repository root.

```powershell
cargo run --locked -p bench-studio
```

The desktop interface also runs on Linux for development. Benchmark capture
and process control depend on Windows.

For the legacy Tk application, see the [Python Studio guide](PYTHON-STUDIO.md#download-and-run).

## Run a benchmark

1. **Choose a kit.** Select a project in the sidebar or use **Add kit** to register
   a kit folder. Choose Standard or FairBench in **Benchmarks**.
2. **Find a build.** Open **Builds** to search the catalog or import a local
   executable or folder.
3. **Set up the queue.** In **Benchmarks**, use **Add build** to add the first entry to an
   empty queue. Reorder entries with **Up** and **Down**, or pause entries
   you want to skip. Use **Apply to selected** to set profiles and test kits
   for selected rows.
4. **Start the run.** Choose **Run Selected** or **Run Queue**. Follow the
   current scene, elapsed time and FPS in **Live Run Status**. The **Live
   Console** shows runner output.
5. **Compare results.** In **Results**, select a completed run and choose a
   **Baseline**. Use the same hardware, preset and capture settings for both
   runs so the comparison reflects the build change.

Luna Bench imports completed result archives automatically. Use **Import ZIP**
to add a saved result. Set a **ZIP output folder** to copy new archives to
a separate folder after each run. **Export CSV** saves the run history, and
**Save graph** saves the selected FPS comparison as a PNG. Both exports
are written to the app data folder under `exports/`. For a failed run
or an unexpected result, open **Gates & Logs** to review the runner output
and FairBench verification checks. Partial runs are kept under `failed_runs/`.

### FairBench and Director

FairBench runs four passes in order, from the prologue through two save
points to the city route. Use **Director** to record and manage playback
timelines. If Director is unavailable, the runner falls back to standard
input playback. See the [FairBench kit guide](assets/fairbench-kit/README.md)
and [Director guide](assets/fairbench-kit/director/README.md) for setup.

## Themes

Open **Settings → Appearance** to choose a theme. **Set as default** pins
the startup theme. **Clear default** returns to the last theme you used.

To install a pack, choose **Open Themes Folder**, copy the JSON file and its
artwork folder there, then click **Refresh**. The [theme pack guide](docs/tauri-themes.md)
covers page artwork, navigation icons, button states and loading screens.
The [Relay example](examples/themes/relay.json) includes [matching artwork](examples/themes/relay/).

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| Ctrl + 1 / 2 / 3 / 4 | Open Benchmarks, Builds, Results or Settings, respectively |
| Ctrl + F | Focus the catalog search in Builds |
| Ctrl + Shift + Page Up / Page Down | Switch to the previous or next theme |

## Files and settings

| Location | Contents |
| --- | --- |
| `%LOCALAPPDATA%\Benchmark Studio\` | Project settings in `projects.json`, imported results and backgrounds |
| `themes\` beside the executable | Installed theme packs |
| `~/.local/share/benchmark-studio/` | Development data on Linux when `LOCALAPPDATA` is unset |

## Develop Studio

The [Rust backend](src-tauri/src/lib.rs) manages projects, runs the queue
and streams telemetry to the [Tauri 2 frontend](ui/). The frontend uses
static HTML, CSS and JavaScript. Cargo stages bundled artwork from
[assets/themes/](assets/themes/) into `ui/studio-art/` during the build.
Edit the source artwork and keep generated copies out of Git.

[View the architecture diagram](docs/architecture.png)

### Checks

Run these from the repository root. The frontend checks require Node.js.
There is no npm build step.

```powershell
cargo check --locked -p bench-studio
cargo test --locked -p bench-studio
node --check ui/app.js
node --check ui/studio.js
node --test tests/studio-ui.test.cjs
```

### FairBench smoke test

To test the run workflow without requiring ETW capture, launch Luna Bench
from a PowerShell session with the following setting. The benchmark still
runs. Use normal capture for performance comparisons.

```powershell
$env:BENCH_ALLOW_NO_ETW = "1"
cargo run --locked -p bench-studio
Remove-Item Env:BENCH_ALLOW_NO_ETW
```

For a single project, set `"allow_no_etw": true` in its `projects.json`
entry. The runner also accepts `"dry_run": true` as an alias.

### Build a release

With the Tauri 2 CLI installed, use `cargo tauri dev` for development or
`cargo tauri build` to create a release package. The [Tauri configuration](src-tauri/tauri.conf.json)
defines the application name, windows and frontend location.
