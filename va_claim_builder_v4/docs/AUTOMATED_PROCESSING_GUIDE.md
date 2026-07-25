# RC7 Automated Processing Guide

## Processing flow

Import creates immutable source records. With automatic processing enabled, the
application queues text extraction or OCR, classification, structured local
extraction, claim matching, source-linked field suggestions, timeline
candidates, draft evidence, and supported nexus or buddy-statement imports.
Changed workspaces refresh when processing completes.

**Process New Documents** skips unchanged completed documents and runs only
required stages. **Extract and Populate Data** orchestrates eligible sources and
makes its results visible in affected forms. **Reprocess OCR** is for failed,
low-quality, rotated, or explicitly selected material and never silently
replaces user-corrected OCR.

## Review and field precedence

For automatically populated fields the persisted model stores state,
provenance, confidence, extraction method, timestamps, and conflicts. The form
uses this order:

1. Confirmed user value
2. Accepted extracted value
3. Pending extracted suggestion, displayed as a suggestion

Use **Load Pending Data Into Current Form** to preview relevant values and
conflicts. Loading is selective and skips confirmed fields. Accepted and
rejected decisions persist across reopen.

## Downstream updates

Acceptance updates claim context and marks Rating Strategy, Claim Optimizer, and
Submission Builder results stale. Timeline, Nexus, Buddy/Witness, Evidence, and
DBQ preparation pages refresh their relevant context. Stale marking prevents an
older analysis from appearing current; rerunning analysis remains an explicit
user choice.

All normal import processing is local. Cloud enhancement requires explicit
configuration and remains subject to local-only and redact-before-cloud
settings.
