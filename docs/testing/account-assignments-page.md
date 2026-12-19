# Account management validation

Abdullah Faruk Özbek owns this draft for WBS-2.4 and UC-02.
Human review and deployed acceptance are pending.

The frontend suite passed 53 tests on this branch.
The new component tests check assignment IDs, named deletion confirmation,
cancellation and the teacher transfer warning.
Type checking, lint, production build and generated API checks passed.
The tests use simulated responses.

Run npm test, npm run typecheck:tests, npm run lint, npm run build and npm run api:check
from frontend. Run npm run test:browser with Chrome or Chromium.

Before acceptance, test teacher reassignment with a mock administrator.
Check the changed dashboard access.
Transfer a teacher and check that the students remain with the previous administrator.
Delete a mock account and verify login rejection and file cleanup.
Start an import after the deployed import service is available.
