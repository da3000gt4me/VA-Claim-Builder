# VA Claim Builder Version 4.2.0 RC7

RC7 is a user-acceptance correction and remains a release candidate.

## Changes

- Replaced horizontal workspace tabs with grouped left navigation.
- Added a contextual workflow task bar, Dashboard, and clickable status panel.
- Removed the aggregate hidden-page minimum-size constraint and added safe
  geometry/maximized-state persistence and layout reset.
- Added a provenance-aware, versioned claim field-value model in schema 12.
- Made pending extraction visible in actual claim forms with accept/reject,
  confidence, source, and conflict states.
- Added current-form loading and contextual pending-data panels for Claims,
  Timeline, Nexus, Buddy/Witness, and DBQ preparation.
- Preserved confirmed user values and review decisions across project reopen.
- Marked downstream rating, optimizer, and submission work stale after accepted
  field changes.
- Added packaged synthetic UI/population acceptance results for macOS and
  Windows release artifacts.

No live AI calls or real medical records are used by tests. Ratings, analyses,
and generated preparation materials remain advisory and provide no guarantee.

## Packaging

GitHub Actions publishes 30-day artifacts named
`VA-Claim-Builder-4.2.0-RC7-macOS-arm64` and
`VA-Claim-Builder-4.2.0-RC7-Windows-x64`. macOS is ad hoc signed and not
notarized. Windows is not commercially code signed.
