
# Troubleshooting

## Window opens too large, too small, or off screen

Choose **View > Reset Window Layout**. RC7 validates restored geometry against
the connected screens and falls back to a usable centered window. The left
navigation can be resized or collapsed.

## Extracted information is not in a form

Confirm processing completed in the Workflow Status panel. Open the relevant
claim and inspect its Pending Data & Sources tab. Choose **Load Pending Data Into
Current Form**. Conflicts and confirmed user fields are skipped until explicitly
resolved. Rejected suggestions remain rejected after reopen.

## Scanned page has no text

Inspect the page failure reason. Install Tesseract if missing. For rotated/faint
pages choose 90/180/270 degrees and retry. Failed pages remain reviewable.

## Highlighted row was not deleted

Bulk actions intentionally use checked rows, not row highlighting.

- If a project will not open, preserve it and run project validation on a copy or restore a verified backup.
- For missing files, reconnect the drive or restore the original source; repair never deletes evidence records.
- If a job was interrupted, reopen the project; active states are converted to interrupted/failed states with retry context.
- For PDF failures, verify the file is readable and not password protected.
- For permission or disk-space failures, select a writable local destination with adequate free space.
- Export a sanitized diagnostic bundle from the Project menu when reporting a defect.
- A Gatekeeper warning is expected for the unnotarized macOS RC; verify the checksum, then use Control-click > Open.
- Failed packaging retains logs under `dist/release/build-logs` without replacing the last valid release.
- If a build is missing, open the completed Actions run and inspect both platform jobs. Failed jobs intentionally upload no release artifact.
# Automatic intake

- If import appears empty, open Automation Review and select **Analyze All
  Unprocessed**.
- For **No text detected**, install Tesseract for image OCR, unlock encrypted
  PDFs, or repair the file, then use **Reanalyze Failed**.
- Use **Resume Interrupted** after reopening. Partial valid output is preserved.
- Local extraction still runs when cloud providers are unavailable.
- Reject, defer, or mark an unexpected suggestion not claim-related; reanalysis
  preserves the decision.
