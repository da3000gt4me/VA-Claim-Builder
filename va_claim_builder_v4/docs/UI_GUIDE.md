# RC7 Desktop UI Guide

## Application shell

The left navigation chooses a workspace. It is grouped into Project, Claim
Development, Analysis, Output, and System. The selected item is highlighted;
the panel can be resized, collapsed, and used from the keyboard.

The top workflow task bar runs major actions: import, process, reprocess OCR,
extract and populate, load pending data into the current form, review, rebuild
timeline, refresh, validate, generate submission, and cancel. Actions are
disabled when their required project, selection, pending data, or active job is
not available.

The Workflow Status panel shows imported documents, OCR/extraction work,
pending fields and imports, evidence awaiting review, active work, and the last
completed task. Selecting an item opens its review location.

## Window layout

The main window is resizable and maximizable. Tables, forms, text areas, and
splitters consume available space. Geometry, maximized state, navigation width,
collapsed state, and splitter positions are persisted. Use **View > Reset
Window Layout** to discard invalid saved geometry.

## Field indicators

- **Confirmed user value**: highest priority; automation cannot overwrite it.
- **Accepted extracted value**: reviewed source-linked value.
- **Pending suggestion**: visible but not yet accepted.
- **Conflict**: multiple or incompatible candidates require review.
- **Low confidence / stale / missing**: explicit text status, not color alone.

The Claims Pending Data & Sources tab lists provenance and confidence. Other
preparation workspaces show contextual pending-data panels.
