# Assignments and Account Deletion (WBS-2.3, part 2)

| Field | Details |
|---|---|
| WBS activity | WBS-2.3 Authentication and role-based access (task T-02, issue #55) |
| Owner | Burak Emre Polat |
| Reviewer | Metin Furkan Amarat |
| Depends on | [Sessions note](sessions.md), [access and privacy design](access-privacy.md), [database design](database.md), [API contract](../../contracts/openapi.yaml) |
| Status | Draft, 14.12.2026. The code and the tests are in the same PR. |

Requirements: FR-07, FR-08, FR-09, NFR-03, NFR-06, UC-02.

**In this part:** `getAssignments`, `setStudentTeacher`, `setTeacherAdministrator`, `setStudentAdministrator` and `deleteUser`.

**Not in this part:** `startImport` (WBS-3.3) and the job that deletes the files (WBS-4.3).

The code is in `backend/app/api/admin.py`, `backend/app/services/assignments.py` and `backend/app/services/deletion.py`.

## 1. Contract change

The assignments page (UI-09) needs data that `getAssignments` did not have.
Burak approved this change on 14.12.2026.

| Problem | Change |
|---|---|
| The page cannot show the administrators to move a person to. | New list `administrators` |
| After a teacher moves to another administrator (UC-02 A3), the students of the teacher are in no list. | These students are in `unassigned_students`, with `teacher_name`. |
| `unassigned_students` does not tell the subject. | New list `subjects` for each student |

Each student of the administrator is now in one list or more. A student with no class is in `unassigned_students` with no subjects.

## 2. Rules

- The administrator sees and changes only the own group. A person outside the group gives `404` (access and privacy design, section 6.1).
- **Student to another teacher.** The new teacher must be in the group of the administrator. Otherwise the API returns `409 teacher_not_in_group`. The teacher takes the student in all courses of the subject. If the student has no course in the subject, the API returns `404`.
- **Teacher or student to another administrator.** Only this one assignment changes. The target must be an administrator. Otherwise the API returns `404`.
- **Delete an account.** Only a student or a teacher of the group. An administrator account gives `403`.

## 3. Files of a deleted account

The database deletes the rows of the user, but not the files in Cloud Storage.

| Approach | Result |
|---|---|
| A table `storage_deletions` with the keys of the files to delete | **Chosen.** The keys and the deletion of the user are in one transaction. If the storage does not answer, the row stays, and the next run tries again. |
| A job for each deletion, with the keys in the job | Refused. This was the plan in the access and privacy design. A failed job does not run again by itself, and the `jobs` table has no column for the keys. |

Steps of `deleteUser`:

1. Lock the assignment of the user, the jobs of the user in the order of their IDs, and then the user row. A new upload of this user then waits, and fails after the deletion.
2. Write the keys of the sources and of the summary PDFs to `storage_deletions`.
3. Delete the user. The database deletes all other rows (database design, section 3).

Migration `0005` adds the table. It has only the key and the time.

### 3.1 Rules for other activities

**Order of the locks.** Each transaction that locks more than one of these rows uses this order: jobs (by ID), user, sources, summaries. Otherwise two transactions can wait for each other, and PostgreSQL stops one of them.

**Portal import (WBS-3.3).** Each teacher needs a subject (migration `0006`). `users.json` does not have it. The import takes it from the courses in `teaching`.

**Cleanup job (WBS-4.3).** The job deletes each file of the table from Cloud Storage and then deletes the row.

- A file that does not exist counts as deleted.
- If a deletion fails, the row stays and the log has the error.
- The job must not take new rows, because an upload can be active (see below). **Proposal:** skip rows that are less than 1 hour old. WBS-4.3 decides the value.

**Upload (WBS-4.3).** This order leaves no file without a row, also if the API stops in the middle:

1. Write the key with `record_files` of `deletion.py` and commit.
2. Upload the file to Cloud Storage.
3. In one transaction, add the `sources` row and the job, and delete the key from `storage_deletions`.

If step 2 or step 3 fails, the row stays and the cleanup job deletes the file.

**Storage keys.** Each upload uses a new key, for example a UUID. Do not use a key again. A key must not have a name, a file name or a portal ID.

**Source deletion (WBS-4.3).** `deleteSource` uses `record_files` in the transaction that deletes the source.

**Jobs that store a file (WBS-4.3, WBS-5.3).** A job can store a file after the deletion of its user. If the row of the source or the summary does not exist at the end of the job, the job writes the key to `storage_deletions`.

## 4. Tests

`tests/backend/db/test_admin_api.py` covers each rule of section 2 and the deletion in section 3. WBS-2.2 tests the full access matrix.
