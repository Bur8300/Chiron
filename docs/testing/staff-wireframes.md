# Staff wireframe validation

**Owner:** Abdullah Faruk Özbek. **Reviewer:** Hasan Yalçın Arıkanoğlu.
**Activity:** WBS-11.3, issue #32. **Date:** Updated 7 December 2026.
**Status:** Hasan approved the revised [PR #110](https://github.com/Bur8300/Chiron/pull/110). The team merged it on 16 December. The validation update below is a draft.

## Scope and inputs

Inputs are the Requirements Specification, the current API contract, the existing wireframe generator and the team message naming UI-08 and UI-09.
The supplied UI-09 desktop screenshot was reviewed for consistency after the local layouts were prepared.
The updated UI-08 and UI-09 report figures were reviewed in PR #107 on 29 November. Those report figures are separate from these reusable exports. PR #110 covers the teacher tab and phone views.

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

Codex drafted the layouts and notes. Faruk approved publication. Hasan reviewed the revised layouts.

## Revalidation on 2 December

The generator produced 24 valid XML SVG files, including two account views. A second generation produced byte-identical SVG and manifest files.
The original 16 exports are unchanged. The new footer identifies Faruk and the update date.
The account view follows `GET /api/v1/me` and the logout behavior in `access-privacy.md`. It contains no editable profile or password-change proposal.
All 12 prototype links loaded their desktop and phone exports in the browser. The account phone view was visually inspected.
The keyboard skip link focused `main-content` and kept the selected `#account` route. Switching to phone and back to desktop then loaded the correct account images and accessible descriptions.
The preview tab became stale during the final check. A fresh tab loaded the local server and passed the keyboard and size-switch checks.

## Review fix on 7 December

Hasan requested the contract's job status labels for portal imports in PR #110. The import note now uses `Bekliyor, çalışıyor, tamamlandı, yeni hesap yok ve başarısız`. These labels distinguish portal jobs from source processing.
The generator was run twice. Both runs produced identical SVG and manifest bytes. All 24 SVGs parsed as XML. Only `assignments-desktop.svg` and `assignments-phone.svg` changed. Both exports contain the requested labels and no longer contain `İşleniyor`.
This correction changes text only. The earlier browser checks are recorded above; no new browser check is claimed for this correction.
Faruk confirmed the personal AI checklist in PR #110.

## Prototype handoff for issue #32

The [prototype](../design/wireframes/index.html) links the 12 screens in the [manifest](../design/wireframes/screens.json).
Run `npm run test:browser -- wireframes.browser.ts` from `frontend/`.
The [browser test](../../tests/frontend/browser/wireframes.browser.ts) opened all 24 SVGs in Chrome on the draft based on `e82ae53`.
It checked the active link, image file, accessible name and page width at 1360 and 360 pixels.
This checks navigation and file loading. The drawings do not submit forms or call the API.
