# LUNA Benchmark Studio

Use the repository map and test command in [README.md](README.md#develop-studio).

- Follow the supplied CodingStandards workflow before editing. Use the short workflow for one low-risk local change. Use the large workflow for public contracts, changes across production modules, dependencies, persisted data, packaging, or other wider effects. Reassess if the task grows.
- Trace changes from the normal launcher or UI action through the owning code and its callers. Keep Tk state and job coordination in `benchdesk.py` and shared project, build, run, and results rules in `bench_core.py`. Preserve Windows and Linux launch and packaging paths when changing the layout.
- Put regression tests in `tests/`, manual performance tooling in `tools/`, and recorded measurements and their generated reports in `artifacts/`. Use `python -m unittest discover -s tests` with Python 3.10 or newer, Tk, and a graphical session. Run the nearest relevant check and report any gaps in verification.
- Keep historical maintenance notes in `docs/history/`. Follow the Contents in [README.md](README.md) and the detail docs in `docs/` ([user guide](docs/user-guide.md), [release notes](docs/release-notes.md), and the local coding standards record) for current instructions, and update them when users or maintainers need to do something differently.
- Preserve existing attribution. Confirm applicable terms before adopting third-party material, and leave project licensing decisions to the owner.
