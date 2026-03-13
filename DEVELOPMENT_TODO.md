# Development TODO

## Current Status

The current project already supports:

- Tsingke task listing, detail retrieval, and authenticated download
- ZIP extraction and `.ab1` discovery
- `ab1 -> reaction -> primer` mapping
- EditR batch preparation and execution
- CPU-parallel EditR analysis
- Month-level pipeline entrypoints and machine-readable manifest output

## High Priority

### 1. QC tuning for PASS/WARN/FAIL

Goal:

- Make routine usable samples default to `PASS`
- Keep a small number of borderline samples as `WARN`
- Reserve `FAIL` for clearly poor chromatograms

Current state:

- QC now uses the `sgRNA` upstream/downstream flank window instead of guide-internal non-target bases
- `2026-02` currently trends to `WARN`, with `FAIL` already relaxed away for the tested batch

Next work:

- Tune `flank_purity_warn_count`
- Tune `flank_purity_warn_ratio`
- Re-test on existing month batches
- Add regression checks with 2 clearly bad `.ab1` samples to validate `FAIL`

### 2. EditR secondary-development interface integration

Goal:

- Define a stable handoff layer between this downloader/pipeline project and the future customized EditR-side program

Scope:

- Clarify what the downstream EditR-derived program should accept as input
- Decide whether the integration is:
  - file-based (`pipeline_manifest.json` as input)
  - CLI-based (invoke another command directly)
  - hybrid (manifest + command runner)

Recommended direction:

- Keep this project as orchestration layer
- Keep EditR or its secondary-development program as analysis engine
- Use a stable manifest-driven contract between the two

Pending work:

- Define downstream input schema
- Define required sample-level fields
- Define result return format
- Implement adapter/service layer for the downstream program

## Medium Priority

### 3. Better QC explainability

Improve output fields so manual review is easier:

- separate `noise_note` vs `hard_fail_reason`
- expose flank-window positions if needed
- produce a concise QC summary for each sample in the manifest

### 4. README refinement

Further documentation cleanup:

- add a dedicated QC section
- explain `PASS/WARN/FAIL` semantics more explicitly
- document the EditR parallel settings and tuning strategy

### 5. Manual-download reuse support

Current limitation:

- browser-downloaded ZIPs are not automatically reusable unless they were produced by this script and have matching `summary.json`

Possible enhancement:

- add an import command for manually downloaded archives

## Later

### 6. Final downstream submission command

Potential future commands:

- `submit-editr`
- `run-analysis-adapter`
- `handoff-month`

Purpose:

- let an agent complete download + analysis handoff in one command

### 7. QC regression fixtures

Create a small local fixture set:

- known-good `.ab1`
- borderline `.ab1`
- obvious-fail `.ab1`

So later tuning is reproducible.
