# Staff wireframe validation

**Owner:** Abdullah Faruk Özbek. **Reviewer:** Hasan Yalçın Arıkanoğlu.
**Activity:** WBS-11.3, issue #32. **Date:** Updated 2 December 2026.
**Status:** Faruk approved commit, push and PR publication on 2 December. Hasan's review is pending. No release is claimed.

## Scope and inputs

Inputs are the Requirements Specification, the current API contract, the existing wireframe generator and the team message naming UI-08 and UI-09.
The supplied UI-09 desktop screenshot was reviewed for consistency after the local layouts were prepared.
The updated UI-08 and UI-09 report figures were reviewed in PR #107 on 29 November. Those report figures are separate from these reusable exports. The teacher tab and phone views in this branch still need teammate review.

## Recorded checks

- The generator produced 22 SVG files: the original 16 and six staff views.
- The six staff SVGs loaded in the in-app browser. DOM geometry checks found no text outside any SVG canvas.
- Teacher desktop and phone views and the assignment phone view were visually inspected.
- The prototype's phone selector changed the teacher image and its accessible description.
- All three new screen links loaded their desktop and phone images through the prototype controls.
- All 22 SVG files parsed as XML. Repeated generation produced identical SVG and manifest bytes.
- The original 16 SVG files are unchanged. `git diff --check` passed.

## Limits

These are annotated wireframes. Drawn controls do not save data, delete accounts or enforce access.
The checks do not establish backend authorization, screen-reader usability or a SUS score.
The mobile SVG width is 360 px. A real mobile application and native back navigation were not tested.
Report owners must select the reviewed exports for the released report. This directory is not a course submission.

Codex drafted the layouts and notes. Faruk approved publication after receiving the draft. Hasan's review is pending.

## Revalidation on 2 December

The generator produced 24 valid XML SVG files, including two account views. A second generation produced byte-identical SVG and manifest files.
The original 16 exports are unchanged. The new footer identifies Faruk and the update date.
The account view follows `GET /api/v1/me` and the logout behavior in `access-privacy.md`. It contains no editable profile or password-change proposal.
All 12 prototype links loaded their desktop and phone exports in the browser. The account phone view was visually inspected.
The keyboard skip link focused `main-content` and kept the selected `#account` route. Switching to phone and back to desktop then loaded the correct account images and accessible descriptions.
The preview tab became stale during the final check. A fresh tab loaded the local server and passed the keyboard and size-switch checks.
