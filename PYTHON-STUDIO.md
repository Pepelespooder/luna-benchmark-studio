# LUNA Benchmark Studio

LUNA Benchmark Studio compiles builds, runs bench kits, and compares results on Windows and Linux.

## Screenshots

The packaged app on Linux, in the default Lunar Dark theme.

<table>
<tr>
<td><a href="docs/screenshots/home.png"><img src="docs/screenshots/home.png" alt="Home page with system specs and the run queue" width="300"></a><br><strong>Home page:</strong> system specs, run controls, and the run queue.</td>
<td><a href="docs/screenshots/builds.png"><img src="docs/screenshots/builds.png" alt="Builds page with build command and recent build logs" width="300"></a><br><strong>Builds page:</strong> build command, recent build logs, and build actions.</td>
</tr>
<tr>
<td><a href="docs/screenshots/results.png"><img src="docs/screenshots/results.png" alt="Results page with FairBench gates and session filters" width="300"></a><br><strong>Results page:</strong> FairBench gate verdicts, session and pass filters, and result tools.</td>
<td><a href="docs/screenshots/settings.png"><img src="docs/screenshots/settings.png" alt="Settings page with output folder and the kit file editor" width="300"></a><br><strong>Settings page:</strong> output folder, studio preferences, and the kit file editor.</td>
</tr>
</table>

## Download and run

Download a package for your platform from [GitHub Releases](https://github.com/ScikuVRC/luna-benchmark-studio/releases).
Packages include Python and the bundled kits; game and build prerequisites are still handled by each kit.

- On Windows, extract the ZIP and open `Benchmark Studio.exe` with the `_internal` folder beside it.
- On Linux, extract the `.tar.gz` archive when a release provides one, then run `./luna-benchmark-studio`
  from a graphical desktop session (see [Linux](docs/user-guide.md#linux)).

From source, double-click **Launch Benchmark Studio.cmd** on Windows or run `sh launch-linux.sh` on Linux
(see [From source](docs/user-guide.md#from-source)).

## Features

- Compile builds from local folders or HTTPS Git checkouts, and run the bundled kit or a
  custom kit.
- Queue builds with a per-row profile (Series S / Series X) and Test Kit, then run the
  queue.
- Compare runs in **Results**, with FairBench gate verdicts and session and pass filters.
- Switch themes live from the sidebar with no restart: **Lunar Dark** (default),
  **Vice City Nights**, **Lunar Studio**, **Crimson Macabre**, or your own JSON theme
  file (see [Themes](docs/user-guide.md#themes)).
- Verify SHA-256 hashes and scan with Windows Defender from **Builds**.

## Links

- [User guide](docs/user-guide.md)
- [Release notes](docs/release-notes.md)
- [Third-party licenses](THIRD_PARTY.md)
