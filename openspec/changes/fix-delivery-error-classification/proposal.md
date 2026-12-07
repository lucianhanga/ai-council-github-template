# Proposal

## Why

A GitHub 403 with `Retry-After` is currently mislabeled as a generic error, while malformed project configuration becomes a generic dashboard delivery failure. Operators cannot reliably distinguish when to retry later from when to fix local configuration.

## What Changes

- Classify 403 responses carrying `Retry-After` as `rate-limited` and retain the retry hint without changing existing primary-quota or 429 behavior.
- Return sanitized `config-invalid` delivery state for malformed project JSON or a non-object `delivery` value, while retaining generic handling for runtime snapshot/attempt failures.
- Add real collector/API regressions for classification, retry hints, bounded diagnostics, no network, and no runtime mutation; close #41/#42 after review.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `delivery-visibility`: clarify secondary rate-limit and malformed-configuration presentation at existing collector/dashboard boundaries.

## Impact

Changes `tools/council_github.py`, `tools/council_dashboard.py`, focused tests, OpenSpec, and documentation. No dependency, credential, schema, browser-control, or external-write change.
