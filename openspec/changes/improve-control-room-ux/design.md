# Design

## Context

See proposal.md and the `ui-lifecycle-control` delta. The current dashboard has independent view renderers and a lifecycle-job renderer that presents every attempt as an equivalent card. Bootstrap state and job diagnostics already exist, but they are rendered as internal identifiers and small diagnostic strings without operator guidance. The approved theme is dark navy surfaces, mint primary accents, amber attention states, compact cards, readable metadata, responsive layouts, visible focus, and text labels in addition to color.

## Goals / Non-Goals

**Goals:**

- Establish one reusable orientation hierarchy for every view without replacing its existing renderer.
- Give bootstrap a current-work panel with plain-language state, exact diagnostic, current stage, and recommended action.
- Separate the current attempt from older attempts while retaining bounded event history.
- Improve readable wrapping, spacing, responsive behavior, and meaningful status announcements.

**Non-Goals:**

- No new frontend framework, terminal emulator, backend authority, or persistent browser-only data store.
- No hiding of diagnostics, historical failures, stale state, or unavailable evidence.
- No automatic recovery, approval, publication, or merge.

## Decisions

### Add a small shared orientation renderer

Create `tools/dashboard/orientation.js` with a renderer that writes a view's purpose, current state, attention text, and next-action text into native labeled elements. Each existing view supplies text derived from its current model; the helper never invents health, approval, token usage, or completion.

The renderer updates only changed text nodes and uses a single polite status region. A newly observed failure uses the existing alert path; unchanged polling does not announce again or move focus. Add the module to the updater's managed files.

Alternative: duplicate the same layout in every view. Rejected because it would produce inconsistent wording and polling behavior.

### Add an explicit bootstrap current-work model

Derive a presentation model from the existing bootstrap state, current workflow manifest, and latest job. Map known failure evidence to plain-language cause and recommended action, while retaining the exact original diagnostic in a selectable wrapped block. Unknown errors receive a generic honest explanation and their original diagnostic; no error-specific claim is guessed.

The panel includes product name, current stage, status label, cause, next action, and the existing appropriate native button. A compact ordered stage list identifies discovery, architecture, independent review, human approval, and planning. Only the actual current stage is marked current/failed; future stages remain pending.

### Separate the current attempt from recent attempts

Render the latest relevant lifecycle job as the current attempt. Place older jobs under a native **Recent attempts** disclosure with their existing diagnostics and event history. Preserve the current bounded five-job limit, job identity, and focus behavior.

Alternative: remove older failures from the display. Rejected because operators need audit and recovery evidence.

### Apply the approved visual hierarchy everywhere

Add shared CSS for orientation panels, attention states, current-stage summaries, diagnostics, and recent-attempt disclosures. Use readable base text and wrapped anywhere for long identifiers. Amber marks attention with an explicit **Needs attention** label; mint marks ready/healthy with text. Native buttons, disclosures, headings, and focus indicators remain intact.

The layout must work at 320px and with keyboard-only navigation. Activity retains its separate cleaned plain-text terminal renderer and pause/follow behavior.

## Risks / Trade-offs

- A known error string may change → unknown diagnostics remain visible and receive only generic guidance; tests pin known mappings without hiding raw evidence.
- More orientation text could create polling announcement noise → update only meaningful changed text and preserve existing focus/drafts.
- A shared renderer could overwrite view-specific state → each view owns its model and the helper writes only dedicated orientation nodes.
- Adding a module requires update propagation → include it in managed files and test update preservation.

## Migration Plan

Land through a protected PR, update the existing Post-it Wall instance non-destructively, and inspect the revised UI in real Chrome at desktop and mobile sizes. Roll back through the protected repository without changing runtime or provider state.
