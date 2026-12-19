# Student courses and PDF sources

Abdullah Faruk Özbek owns this integration draft for [WBS-10.6](https://github.com/Bur8300/Chiron/issues/98).
It needs human review. It covers UC-03 and UC-04 in the
[Requirements Analysis](../RequirementsAnalysis.md). It follows the
[Requirements Specification](../RequirementsSpec.md), the
[API contract](../../contracts/openapi.yaml) and the [source design](sources.md).

## Browse a course (FR-10)

[CoursesPage](../../frontend/src/pages/CoursesPage.tsx) uses the signed-in student's course list.
The [courses API](../../backend/app/api/courses.py) reads teaching assignments for the student's class.
It checks access again for each course. It keeps the portal order of units and topics.
An empty unit stays visible. Students with no assignments see a prompt to contact the administrator.

The student selects a course to see its curriculum and personal sources.
The link to the source page carries the course ID in the query string.
The page accepts only IDs in the current list. It selects the first course by default.
Changing the course cancels pending requests and clears the file selection.

## Manage a source (FR-13, FR-15 to FR-17)

[CourseSources](../../frontend/src/pages/CourseSources.tsx) shows the file name and size before upload.
The student confirms the upload with a separate button.
The browser checks the PDF extension, the 32,000,000-byte limit and the 20-source limit per course.
The [source API](../../backend/app/api/sources.py) checks access, file content and limits.
The optional DOCX and PPTX formats in FR-14 are outside this draft.

The browser checks each processing source every two seconds while the list is open.
It stops when the worker reports success or failure. Text labels show each state.
The student can read the failure reason, download the file or confirm deletion.
If the upload response is lost, the page requests the list again before it allows another upload.
It does not automatically repeat the upload.

The deployed flow depends on portal data, a student session, storage and the worker.
See the [validation record](../testing/course-library.md) for the remaining checks.

## Router integration

The application imports the course module separately from the shared router list.
This keeps course registration independent of the dashboard import in [#137](https://github.com/Bur8300/Chiron/pull/137).
Both routers use the existing contract. The API still checks the role for each request.
