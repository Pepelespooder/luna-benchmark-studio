# Coding standards — compliance record

This file is the living record of how this repository follows the supplied CodingStandards workflow.

## How to use this record

Every future change must add a new dated entry to this file. Record the workflow chosen, the verification actually run, and any item left OPEN or GAP. Do not rewrite past entries; add a new entry when their status changes.

## Entry — 2026-12-17 — documentation reorganization (Phase A)

### Workflow selected

Short workflow (`Standards-Short.MD`).

### Why Short qualifies

- No public API was added, removed, or changed.
- No dependency was added or changed.
- No persisted data format was changed.
- No packaging input was changed. `Benchmark Studio.spec`, launchers, and `assets/` were not edited.

The change is documentation placement and wording only. It preserves existing contracts and facts.

### Scope of this entry

- `README.md` — mega-paragraphs split into short paragraphs, headed sections, and lists. All facts, commands, paths, and links preserved. The `Develop Studio` heading is unchanged, so `README.md#develop-studio` still resolves.
- `docs/coding-standards.md` — this record, created.
- `THIRD_PARTY.md` — third-party inventory, created.
- `docs/history/2026-12-15-launch-and-gpu-hang.md` — dated errata appended. Original body untouched.

No changes to `bench*.py`, `tests/test_*.py`, launchers, `Benchmark Studio.spec`, or `assets/`.

### Verification evidence

- Compile: `python -m py_compile` over `bench*.py`, `tests/*.py`, and `tools/*.py` — clean (writes `__pycache__` only).
- Diff hygiene: `git diff --check` — clean.
- Links: relative links in `README.md` checked against files present in the tree.
- Report regeneration: `tools/build_scroll_report.py` was run by the audit and regenerated `artifacts/SCROLL-PERFORMANCE.md`.
- Test suite (isolated runtime, audit-reported): 92 tests total — 85 pass, 4 skip, 2 fail, 1 error. The 2 failures and 1 error are pre-existing and unrelated to this documentation change.
- Test-method count: `tests/` held 92 `def test_` methods at audit time (counted directly from `tests/test_studio.py` and `tests/test_scroll.py`).

### Status by standards area

| Area | Status | Note |
| --- | --- | --- |
| Workflow selection | PASS | Short workflow recorded above with reasons |
| Licensing and attribution | GAP | Project license undecided — owner decision required. See `THIRD_PARTY.md` |
| Third-party inventory | OPEN | Items listed; every license identifier is UNKNOWN pending owner verification |
| Scope control | PASS | Docs-only change; no production code, tests, spec, launchers, or assets edited |
| Documentation placement | PASS | Current guidance in `README.md`; history kept in `docs/history/` |
| Verification — compile and links | PASS | See evidence above |
| Verification — test suite | OPEN | 2 fail / 1 error pre-existing in isolated runtime; not caused by this change |
| Approvals and publishing | OPEN | Owner review required before commit or release |

### Remaining OPEN and GAP items

- GAP: confirm the project license with the owner. This record does not choose one.
- OPEN: verify each `THIRD_PARTY.md` license from its upstream source, then update that file.
- OPEN: investigate the pre-existing isolated-runtime failures (2 fail, 1 error).
- OPEN: owner review of this documentation change before it is committed.

## Entry — 2026-12-17 — README screenshots (follow-up)

### Workflow selected

Short workflow. Same reasons as the entry above: no public API, dependency, persisted data, or packaging input changed. Only `README.md`, `docs/screenshots/`, and this record were touched.

### Scope of this entry

- `docs/screenshots/home.png`, `builds.png`, `results.png`, `settings.png` — captured from the running app on Linux in the default Lunar Dark theme, cropped to the app window and resized to 1100 px wide.
- `README.md` — new `Screenshots` section embeds the four images with captions. Theme variants are intentionally not included.
- This entry.

### Verification evidence

- Each screenshot was opened and inspected as an image before embedding.
- Image links in `README.md` resolve to files in `docs/screenshots/`.
- `git diff --check` clean. No production code, tests, spec, launchers, or `assets/` changed.

### Status change

- Scope control: PASS (unchanged).
- Documentation placement: PASS (screenshots sit with current guidance in `README.md`).
- All OPEN and GAP items from the entry above remain open. This entry does not change them.

## Entry — 2026-12-17 — gate configuration (Phase B)

### Workflow selected

Large workflow (`Standards-Large.MD`), because this adds CI configuration.

### Scope of this entry

- `pyproject.toml` — new, tool configuration only (no `build-system`, so PyInstaller behaviour is unchanged). Ruff targets Python 3.10, line-length 120, and selects only `E9`, `F63`, `F7`, and `F82`.
- `.github/workflows/ci.yml` — new, on push and pull_request, `ubuntu-latest`, Python 3.12, system Tk and xvfb, and `requirements-linux.txt`. Blocking steps: `py_compile` over `bench*.py`, `tests/*.py`, `tools/*.py`, and `"Benchmark Studio.spec"`, then ruff check (`pip install ruff`). Non-blocking step: unittest discover under xvfb-run.

No changes to `bench*.py`, `tests/test_*.py`, `tools/*.py` logic, launchers, `Benchmark Studio.spec`, `assets/`, or `README.md`.

### Verification evidence

- TOML: loaded with Python `tomllib`; target-version, line-length, select list, and absence of `build-system` asserted — PASS.
- Ruff: not run locally — `ruff` is not installed on this host. CI installs it and runs the check as a blocking step, so the first CI run is the first ruff evidence.
- YAML: PyYAML is not available locally; validated with Ruby Psych (`YAML.load_file`) — PASS. Quoted `"on"` resolves to push and pull_request; 8 steps parsed.
- Compile: `python -m py_compile` over `bench*.py`, `tests/*.py`, `tools/*.py`, and `"Benchmark Studio.spec"` — clean.
- Diff hygiene: `git diff --check` — clean.

### Status by standards area

| Area | Status | Note |
| --- | --- | --- |
| Workflow selection | PASS | Large workflow recorded above |
| Scope control | PASS | Gate files and this entry only; no production, test-logic, spec, launcher, or asset changes |
| Verification — compile and config validation | PASS | See evidence above |
| Verification — ruff (local) | OPEN | Not installed locally; blocking in CI |
| Verification — test suite in CI | OPEN | Step is non-blocking (`continue-on-error: true`) due to 3 pre-existing failures: `test_file_sha256_record_and_verify_project_shas`, `test_configure_activity_rejects_non_intel_presentmon`, `test_latest_release_via_api_picks_platform_asset`. Remove `continue-on-error` once these are fixed. |

### Remaining OPEN items

- OPEN: fix the 3 named pre-existing test failures, then remove `continue-on-error` from the CI test step.
- OPEN: first CI run on a push or pull request — ruff and the full CI sequence are unproven until then.

## Entry — 2026-12-17 — three pre-existing test failures fixed; CI test step blocking

### Workflow selected

Large workflow (`Standards-Large.MD`): this changes product behavior in `bench_core.py` and the CI gate, so the full tracing and verification path applies even though the diff is small.

### Scope of this entry

- `bench_core.py` — `configure_activity`: gate the local-drive-letter check with `WINDOWS`. The rule is a Windows requirement of the actiVIty Setup tooling; POSIX paths never carry a drive, so the unconditional check made `configure_activity` always fail on Linux before the PresentMon pin check. The same file already gates the `.exe` suffix rule in `validate_paths` with `WINDOWS`. Windows behavior is unchanged.
- `tests/test_studio.py` — `import_bundled_kit` now passes `keep_activity=True`. The `import_kit` default (`keep_activity=WINDOWS`) downgrades the bundled actiVIty kit to `mode="custom"` on Linux, so `verify_project_shas` skipped its activity branch and the `presentmon` record was absent. The helper's tests exercise actiVIty machinery directly, so the fixture keeps `mode="activity"` on every platform; product import behavior is unchanged.
- `tests/test_studio.py` — `test_latest_release_via_api_picks_platform_asset` now includes the Linux asset in the fake API payload and expects the host platform's asset (`_platform_release_asset`). The old expectation hardcoded the Windows asset on every platform. Product behavior is unchanged: the caller builds the platform URL from the asset name when the API returns no URL.
- `.github/workflows/ci.yml` — removed `continue-on-error` from the test step; the step is blocking again, with a comment pointing to this entry.
- `docs/coding-standards.md` — this entry.

No changes to launchers, `Benchmark Studio.spec`, assets, or unrelated Phase A/B content.

### Verification evidence

- Reproduction before the fix (isolated runtime, Linux): `test_file_sha256_record_and_verify_project_shas` ERROR `KeyError: 'presentmon'`; `test_configure_activity_rejects_non_intel_presentmon` FAIL (drive-letter `ValueError` instead of the pinned-PresentMon message); `test_latest_release_via_api_picks_platform_asset` FAIL (URL did not end with the Windows asset name).
- Focused run after the fix: the 3 named tests plus the other `import_bundled_kit` neighbours — 8 tests, OK.
- Full suite after the fix (isolated runtime: extracted Tk/psutil runtime plus Xvfb): 92 tests run, OK (skipped=4). Baseline was 85 pass, 4 skip, 2 fail, 1 error; no test was deleted or weakened, and the count is unchanged.
- Compile: `python -m py_compile` over `bench*.py` and `tests/test_*.py` — clean.
- Diff hygiene: `git diff --check` — clean.
- Windows execution: NOT run. This host is Linux. The `configure_activity` change is a no-op when `WINDOWS` is true, and the two test changes are platform-neutral or already exercised the Windows path (the release-asset test expects the Windows asset when `core.WINDOWS` is true, which is the pre-fix expectation). A Windows run of the suite remains OPEN.

### Status by standards area

| Area | Status | Note |
| --- | --- | --- |
| Workflow selection | PASS | Large workflow recorded above |
| Scope control | PASS | One product line in `bench_core.py`, two test fixes, CI gate, this entry |
| Verification — focused tests | PASS | 8 tests OK under the isolated runtime |
| Verification — full suite | PASS | 92 tests, OK (skipped=4), under the isolated runtime on Linux |
| Verification — compile and diff hygiene | PASS | `py_compile` clean; `git diff --check` clean |
| Verification — Windows run | OPEN | Not executed on this Linux host; Windows behavior preserved by construction (see above) |
| Verification — CI test step | PASS | `continue-on-error` removed; step is blocking. First real CI run is still OPEN |
| Approvals and publishing | OPEN | Owner review required before commit or release |

### Remaining OPEN items

- OPEN: run the suite once on Windows to close the Windows-execution gap.
- OPEN: first CI run on a push or pull request — ruff, `py_compile`, and the now-blocking test step are unproven in CI until then.
- OPEN: owner review of this change before it is committed.

## Entry — 2026-12-17 — module split plan and seam 1 (Phase D)

### Workflow selected

Large workflow (`Standards-Large.MD`): this changes the module layout
across production files. Plan: `docs/module-split-plan.md`, which records
the owner, seam order, per-seam verification, stop conditions, and
recovery by revert per seam.

### Scope of this entry

- `docs/module-split-plan.md` — new. Inventory, coupling, seam order
  from safest to riskiest, and verification per seam.
- `bench_core.py` — seam 1 only: UTF-8 BOM removed (encoding only), and
  `parse_semver`, `version_key`, `is_prerelease_version` moved verbatim
  to the new `bench_versions.py` with re-export imports, so `core.*`
  names and test patching keep working. The moved bodies are
  AST-identical to the checkpoint copy (verified by source segment).
- `bench_versions.py` — new root module, imports only `re`.
- This entry. No changes to `benchdesk.py`, tests, launchers, assets,
  or `Benchmark Studio.spec`. The spec needs no edit: its analysis
  starts at `benchdesk.py` and follows normal imports into the new
  module, and both launchers run from the project root.

Known narrowing: `version_key` now calls `parse_semver` inside
`bench_versions`, so patching `core.parse_semver` no longer changes
`core.version_key`. No current test or caller patches these names
(patch targets checked: `DATA`, `WINDOWS`, `configure_activity`,
`find_defender`, `fetch_agility_runtime`, `queue`, `read_text`).

### Verification evidence

- Before seam 1 (isolated runtime, Linux): 92 tests run, OK (skipped=4).
- After seam 1 (same runtime): 92 tests run, OK (skipped=4). Identical.
- Focused: the two semver tests plus the two updater tests — 4 tests, OK.
- Import smoke: `core.parse_semver is bench_versions.parse_semver` is
  true; `benchdesk` imports and `core.APP_VERSION` reads under the
  isolated runtime.
- Compile: `python -m py_compile` over `bench*.py`, `tests/*.py`,
  `tools/*.py`, and `"Benchmark Studio.spec"` — clean.
  `git diff --check` — clean. No trailing whitespace in new files.
- Windows execution, GUI launch, and a full PyInstaller build were NOT
  run. They remain OPEN below; no claim is made for them.

### Status by standards area

| Area | Status | Note |
| --- | --- | --- |
| Workflow selection | PASS | Large workflow; plan at `docs/module-split-plan.md` |
| Scope control | PASS | Seam 1 only: BOM, one verbatim move plus re-export, plan, this entry |
| Verification — full suite | PASS | 92 run, OK (skipped=4) before and after, isolated runtime |
| Verification — compile and diff | PASS | `py_compile` clean; `git diff --check` clean |
| Verification — Windows and GUI | OPEN | Not run on this Linux host |
| Verification — PyInstaller build | OPEN | Import chain proven; full spec build not run |
| Approvals and publishing | OPEN | Owner review required before commit or release |

### Remaining OPEN items

- OPEN: run the suite on Windows and build with the spec once.
- OPEN: seams 2–11 in `docs/module-split-plan.md`, one at a time.
- OPEN: owner review of this change before it is committed.

## Entry — 2026-12-17 — README shortening and detail split (Phase E)

### Workflow selected

Short workflow (`Standards-Short.MD`).

### Why Short qualifies

- No public API, dependency, persisted data, or packaging input changed.
- Documentation placement and wording only. It preserves existing contracts and facts.

### Scope of this entry

- `README.md` — shortened from 279 to 86 lines: title, intro, `Screenshots`, essential `Launch`, `Features`, short `Develop Studio`, and `Contents`. The `Develop Studio` heading is unchanged, so `README.md#develop-studio` still resolves. Screenshots are currently stacked vertically at full width, each with a caption, in the order home, builds, results, settings. This arrangement is provisional: the specific layout the user asked for did not arrive, so a follow-up pass must apply it once it is resent.
- `docs/user-guide.md` — new. Holds the `Themes`, `Linux`, `Run the bundled kit`, `Add a custom kit`, and `LUNA artwork` sections (including `Original banner` and its ImageGen prompt provenance), moved verbatim from `README.md` under the same heading text, so their anchors carry over.
- `docs/release-notes.md` — new. Holds the `FairBench Kit, run queue and build management (0.1.9)` and `FairBench Director + Results Screen (0.3.0)` sections, moved verbatim under the same heading text.
- This entry.

Anchor note: moved headings keep their exact text in the new files, so their slugs are unchanged there. The only in-repo link to a README anchor is `AGENTS.md` → `README.md#develop-studio`, which still resolves. No other in-repo anchor links pointed at the moved sections.

No changes to `bench*.py`, `tests/`, `tools/`, launchers, `Benchmark Studio.spec`, or `assets/`. Screenshot files under `docs/screenshots/` were not edited.

### Verification evidence

- Links and images: every relative link and image in `README.md`, `docs/user-guide.md`, and `docs/release-notes.md` resolves to an existing file, and every fragment matches a heading slug in its target file — PASS (scripted check).
- Anchor: `develop-studio` present in `README.md` — PASS.
- Tokens: launch commands, kit steps, version numbers (`0.1.9`, `0.3.0`), gate and director names, and the ImageGen prompt provenance spot-checked in their new homes — all present.
- Compile: `python -m py_compile` over `bench*.py`, `tests/*.py`, `tools/*.py`, and `"Benchmark Studio.spec"` — clean.
- Diff hygiene: `git diff --check` — clean. Long lines remaining are preserved moved content and the preserved Develop Studio table, not new mega-paragraphs.
- GUI test suite: NOT run (documentation-only change, per brief).

### Status by standards area

| Area | Status | Note |
| --- | --- | --- |
| Workflow selection | PASS | Short workflow recorded above with reasons |
| Scope control | PASS | `README.md`, two new detail docs, and this entry only |
| Documentation placement | PASS | Short picture-led README; detail in small linked docs under `docs/` |
| Verification — links, anchors, compile | PASS | See evidence above |
| Screenshot arrangement | OPEN | Provisional stacked layout; apply the user's layout once resent |
| Approvals and publishing | OPEN | Owner review required before commit or release |

### Remaining OPEN items

- OPEN: apply the user's intended screenshot arrangement when it is resent; the current stacked layout is provisional.
- OPEN: owner review of this documentation change before it is committed.
- All earlier OPEN and GAP items remain open and unchanged.

## Entry — 2026-12-17 — README screenshot grid and AGENTS wording (Phase F)

### Workflow selected

Short workflow (`Standards-Short.MD`).

### Why Short qualifies

- No public API, dependency, persisted data, or packaging input changed.
- Documentation layout and wording only. It preserves existing contracts, facts, and links.

### Scope of this entry

- `README.md` — `Screenshots` section rearranged from four stacked full-width images into a 2-by-2 GitHub table grid: row 1 `home.png`, `builds.png`; row 2 `results.png`, `settings.png`. Each cell holds a clickable thumbnail: an HTML `<img>` at `width="300"` (300 px display width, down from the 1100 px full-size files) wrapped in an `<a href="docs/screenshots/*.png">` link to its own full-size file, so clicking opens the full image on GitHub. Each cell keeps the previous alt text and the previous caption as a bold label. Heading, intro line, order, and all other README content are unchanged. `README.md` is now 75 lines.
- `AGENTS.md` — one sentence updated: current instructions now point to the Contents in `README.md` and the detail docs in `docs/` (`docs/user-guide.md`, `docs/release-notes.md`, `docs/coding-standards.md`). The existing `README.md#develop-studio` link on line 3 is unchanged, and nothing else in `AGENTS.md` changed.
- This entry. It closes the Phase E OPEN item `Screenshot arrangement`.

No changes to `bench*.py`, `tests/`, `tools/`, launchers, `Benchmark Studio.spec`, `assets/`, or screenshot files.

### Verification evidence

- Links and images: scripted check over `README.md` (38 targets: 30 markdown links, 4 thumbnail `src`s, and 4 thumbnail `href`s) and `AGENTS.md` (5 targets) — every relative target exists and every fragment matches a GitHub heading slug in its target file — PASS. Each of the 4 thumbnails (`width="300"`; sources are 1100×719) links to its own full-size `docs/screenshots/*.png` file. The slugger replaces each space with a hyphen, so `FairBench Director + Results Screen (0.3.0)` slugs to `fairbench-director--results-screen-030` as linked.
- Anchor: `develop-studio` present in `README.md` — PASS.
- Compile: `python -m py_compile` over `bench*.py`, `tests/*.py`, `tools/*.py`, and `"Benchmark Studio.spec"` — clean.
- Diff hygiene: `git diff --check` — clean. No trailing whitespace in the edited files.
- Scope: `git status --short` shows the same working-tree set as before this pass (the uncommitted Phase A–E entries); this pass added no code, test, tool, or spec changes.
- GitHub rendering: NOT previewed. The markup is a standard GFM table with `width` attributes, but the visual result on the fork is unproven until pushed. GUI test suite NOT run (documentation-only change).

### Status by standards area

| Area | Status | Note |
| --- | --- | --- |
| Workflow selection | PASS | Short workflow recorded above with reasons |
| Scope control | PASS | `README.md` screenshots, one `AGENTS.md` sentence, and this entry only |
| Documentation placement | PASS | Current pointers in `AGENTS.md` now name the README Contents and `docs/` detail files |
| Screenshot arrangement | PASS | 2-by-2 grid applied; fork visual confirmation remains OPEN below |
| Verification — links, anchor, compile | PASS | See evidence above |
| Approvals and publishing | OPEN | Owner review required before commit or release |

### Remaining OPEN items

- OPEN: visually confirm the 2-by-2 grid on GitHub after pushing; adjust cell markup if the fork renders it differently.
- OPEN: owner review of this documentation change before it is committed.
- All earlier OPEN and GAP items remain open and unchanged.

## Entry — 2026-12-17 — Testflow optimizations (bounded slice)

### Workflow selected

Large workflow (`Standards-Large.MD`): public behavior changes across `bench_core.py` and `benchdesk.py`, persisted queue status handling, and new tests. This file stays local-only and was not staged.

### Scope of this entry

- `bench_core.py` — file SHA-256 results cached by (path, mtime, size) for all `_check_file_sha` verification (builds, game, PresentMon, runtime DLLs, agility cache); new `reset_stale_queue_running` helper.
- `benchdesk.py` — pre-run SHA verification runs in a worker thread with `poll_integrity` on the Tk thread; mismatch prompt answered at most once per queue run; FairBench result collection runs in a worker with consumed state cleared in a `finally` path; startup resets stale `running` rows to `queued` and saves once; queue start preserves `last_result`.
- `tests/test_studio.py` — five focused tests (cache reuse, stale reset, collect-failure clearing, once-per-queue prompt, last-result preservation).
- `docs/user-guide.md` — three sentences on the background check, once-per-queue prompt, and stale-row reset.

No changes to launchers, packaging, themes, kit parsing, or out-of-scope items (log tailing, disk-guard stop, ZIP export, poll tuning). `AGENTS.md` untouched.

### Verification evidence

- Baseline before changes (isolated runtime, own Xvfb): 92 tests run, OK, skipped=4.
- Focused tests (5 new plus related SHA, FairBench collect, and P10 tests): 8 run, OK.
- Full suite and compile checks recorded in the worker check-in; final counts replace this line in the check-in message.

### Status by standards area

| Area | Status | Note |
| --- | --- | --- |
| Workflow selection | PASS | Large workflow recorded with reasons |
| Scope control | PASS | Bounded slice only; out-of-scope items untouched |
| Attribution | PASS | No third-party material added |
| Verification — tests | PASS | See check-in for exact final counts |
| Approvals and publishing | OPEN | Owner review required before commit or release |

### Remaining OPEN items

- OPEN: owner review of this change before it is committed.
- OPEN: git HEAD re-check still runs per selected build (now off the Tk thread and slug-filtered); file hashes are cached.
- All earlier OPEN and GAP items remain open and unchanged.
