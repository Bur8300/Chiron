// Generated from contracts/openapi.yaml. Run npm run api:generate. Do not edit.
export interface paths {
    "/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Check that the API runs */
        get: operations["getHealth"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/activate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Activate an imported account and log in
         * @description The user sets a password on the first login with a single-use activation code (FR-02).
         *     The API gives the same error for an unknown portal ID, an invalid or expired code, and an account that is already active.
         *     This does not tell which portal IDs exist (FR-05).
         *     Password rules and rate limits: `docs/design/access-privacy.md`.
         */
        post: operations["activateAccount"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/reset-password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Reset password with a single-use reset code
         * @description The user sets a new password with a single-use reset code issued by a teacher or administrator.
         *     The API revokes all active refresh tokens of the user and logs the user in.
         *     The API gives the same error for an unknown portal ID and for an invalid or expired reset code (FR-05).
         */
        post: operations["resetPassword"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Log in with portal ID and password
         * @description A wrong portal ID and a wrong password give the same error (FR-05).
         *     For a student, the API reads the latest grades from the portal (FR-11).
         *     If the portal is not available, the login continues (UC-01 E3).
         *     Rate limits: `docs/design/access-privacy.md` section 4.
         */
        post: operations["login"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/refresh": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Get a new token pair with a refresh token
         * @description The API replaces the refresh token with a new one (rotation).
         *     The mobile applications use this to keep the user logged in (FR-40).
         *     The mobile applications send the refresh token in the body. The web application sends no body,
         *     and the browser sends the `chiron_refresh` cookie (see `TokenPair`).
         *     If a revoked refresh token of an active session is used again after 10 seconds, the API revokes all
         *     refresh tokens of the user (reuse detection, docs/design/sessions.md section 3.2).
         */
        post: operations["refreshTokens"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Log out
         * @description The API revokes the refresh token. After this, the session cannot get new access tokens (FR-04).
         *     The call needs only the refresh token, so a client can log out also after the access token expired.
         *     The API returns `204` also for an unknown or revoked refresh token. It does not tell which tokens exist.
         *     The web application sends no body. The API reads the `chiron_refresh` cookie and deletes it.
         */
        post: operations["logout"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get the logged-in user
         * @description The client uses the role to show only the pages of the role (FR-06).
         */
        get: operations["getMe"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me/token-usage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get the AI token usage and the monthly limit of the student
         * @description The student sees when the limit resets (FR-37).
         */
        get: operations["getMyTokenUsage"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me/study-preferences": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get the weekly study hour cap of the student
         * @description The saved choice of the student. The cap of the current plan can be different.
         */
        get: operations["getStudyPreferences"];
        /**
         * Update the weekly study hour cap of the student
         * @description Sets the weekly study hour cap (2 to 25 hours, default 10) used by the weekly planner.
         */
        put: operations["updateStudyPreferences"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List the courses of the student
         * @description Courses, units and topics come from the portal data (FR-10).
         */
        get: operations["listCourses"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /** Get a course with its units and topics */
        get: operations["getCourse"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/grades": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get the per-topic grades of the student
         * @description The grades are the ones read from the portal at the last login or weekly planning run (FR-11).
         *     `updated_at` shows when the API read them (UC-01 E3).
         */
        get: operations["getMyGrades"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}/sources": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /**
         * List the sources of the student in a course
         * @description The own sources, and the `ready` sources that a teacher shared with the student (`shared_by`).
         */
        get: operations["listSources"];
        put?: never;
        /**
         * Upload a source
         * @description Accepted formats: PDF (FR-13), DOCX and PPTX (FR-14). The file name must end in .pdf, .docx or .pptx, and the content must match the extension.
         *     Limits: 32 MB (32,000,000 bytes) for each file and 20 sources for each course (FR-13).
         *     A student splits a larger file into parts (team decision, 06.12.2026).
         *     The API stores the file and starts a processing job (FR-16).
         *     A file without readable text fails during processing, not here (UC-04 E2).
         */
        post: operations["uploadSource"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sources/{source_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: components["parameters"]["SourceId"];
            };
            cookie?: never;
        };
        /** Get a source and its processing status */
        get: operations["getSource"];
        put?: never;
        post?: never;
        /**
         * Delete a source
         * @description The API deletes the file and its passages. Answers, summaries and quizzes do not use it after this (FR-17).
         */
        delete: operations["deleteSource"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sources/{source_id}/file": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: components["parameters"]["SourceId"];
            };
            cookie?: never;
        };
        /**
         * Download the original file of a source
         * @description The client opens the file at the page or slide of a citation.
         */
        get: operations["downloadSourceFile"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/passages/{passage_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                passage_id: string;
            };
            cookie?: never;
        };
        /**
         * Get the passage of a citation
         * @description The student clicks a citation and reads the passage (FR-18, FR-23).
         */
        get: operations["getPassage"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}/questions": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /**
         * List earlier questions and answers in a course
         * @description Newest first (FR-20).
         */
        get: operations["listQuestions"];
        put?: never;
        /**
         * Ask a question about the selected sources
         * @description The API answers in Turkish only from the selected sources, with citations (FR-18, NFR-11).
         *     The answer is a server-sent event stream, so that it starts to appear early (NFR-09).
         *
         *     Events, in this order:
         *     - `answer.delta` (zero or more): `{"text": "..."}`, the next part of the answer.
         *     - `answer.citations` (one): `{"citations": [Citation]}`.
         *     - `answer.done` (one): the full `QuestionAnswer`. The API saves it in the history (FR-20).
         *     - `error` (instead of the events above, at any point): a `Problem`. It is the last event, and the API does not save the question.
         *       The codes are `ai_unavailable`, `token_limit_reached`, `source_not_found` (a selected source was deleted during the answer), `not_found` (the conversation was deleted during the answer) and `internal_error`.
         *
         *     If no passage fits the question, the stream has one `answer.done` event
         *     with `has_answer: false` and no LLM request is sent (FR-19).
         *     The API still embeds the question and reranks the passages to find this.
         *     These calls do not count for the monthly limit of the student (team decision, 06.12.2026).
         *
         *     The stream also has only this `answer.done` event, without `answer.citations`, in two other cases:
         *     the LLM finds no answer in the passages, or its answer has no valid citation (FR-18, FR-19).
         *
         *     The API checks the token limit before the stream starts (FR-37).
         */
        post: operations["askQuestion"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}/conversations": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /**
         * List Q&A conversations of the student in a course
         * @description Newest updated conversation first.
         */
        get: operations["listConversations"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/conversations/{conversation_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: components["parameters"]["ConversationId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete a conversation and its messages */
        delete: operations["deleteConversation"];
        options?: never;
        head?: never;
        /** Rename a conversation */
        patch: operations["renameConversation"];
        trace?: never;
    };
    "/api/v1/conversations/{conversation_id}/questions": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: components["parameters"]["ConversationId"];
            };
            cookie?: never;
        };
        /**
         * List questions and answers in a conversation
         * @description Ordered chronologically for the chat thread.
         */
        get: operations["listConversationQuestions"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/{job_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: components["parameters"]["JobId"];
            };
            cookie?: never;
        };
        /**
         * Get the status of a background job
         * @description The client polls this endpoint to show the status (FR-01).
         */
        get: operations["getJob"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/{job_id}/retry": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: components["parameters"]["JobId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Run a failed summary or quiz job again
         * @description The student tries again after a failure (FR-25).
         *     Only `summary` and `quiz` jobs can run again. To try a failed source again, the student deletes it and uploads it again (UC-04 E2).
         */
        post: operations["retryJob"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}/summaries": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /** List the summaries of the student in a course */
        get: operations["listSummaries"];
        put?: never;
        /**
         * Start a summary of the selected sources
         * @description The API starts a background job (FR-01, FR-21).
         */
        post: operations["createSummary"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/summaries/{summary_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                summary_id: components["parameters"]["SummaryId"];
            };
            cookie?: never;
        };
        /** Get a summary */
        get: operations["getSummary"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/summaries/{summary_id}/pdf": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                summary_id: components["parameters"]["SummaryId"];
            };
            cookie?: never;
        };
        /** Download the summary PDF */
        get: operations["downloadSummaryPdf"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}/quizzes": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /** List the quizzes of the student in a course */
        get: operations["listQuizzes"];
        put?: never;
        /**
         * Start a quiz from the selected sources
         * @description The API starts a background job that generates 5 to 10 multiple-choice questions (FR-01, FR-22).
         */
        post: operations["createQuiz"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/quizzes/{quiz_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        /**
         * Get a quiz
         * @description Before the submission, the API does not send the correct options.
         *     After the submission, the API also sends the result (FR-24).
         *     If the student deleted a cited source after the quiz was created (FR-17), that question's `citation` in `result` is `null`.
         */
        get: operations["getQuiz"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/quizzes/{quiz_id}/submission": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Submit the answers of a quiz
         * @description The API saves the answers and the score per topic (FR-24).
         *     It returns the score, the correct options and a citation for each question (FR-23).
         *     A student can submit a quiz only one time.
         */
        post: operations["submitQuiz"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/study-plans/current": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get the study plan of this week
         * @description The weekly planning run creates the plan on Monday morning (FR-30).
         */
        get: operations["getCurrentStudyPlan"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/study-plans": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List past and current weekly study plans of the student
         * @description Returns historical weekly plans with completion statistics and adherence metrics.
         */
        get: operations["listStudyPlans"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/study-plans/steps/{step_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                step_id: components["parameters"]["StepId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Mark a study plan step as completed or not completed */
        patch: operations["updateStudyPlanStep"];
        trace?: never;
    };
    "/api/v1/dashboard/students": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List the assigned students with per-topic success rates
         * @description A teacher gets only the assigned students, and only in the subject of the teacher (FR-07, FR-32).
         *     An administrator gets the assigned students in all subjects (FR-07, FR-33).
         */
        get: operations["listDashboardStudents"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/dashboard/students/{student_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        /**
         * Get one assigned student with per-topic success rates
         * @description The API refuses access to a student who is not assigned to the user (UC-09 E1).
         */
        get: operations["getDashboardStudent"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/dashboard/token-usage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get the AI token usage of the assigned students for a period
         * @description The period includes both dates (FR-34). A period with no usage gives zero totals (UC-10 A1).
         */
        get: operations["getDashboardTokenUsage"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/dashboard/token-analytics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get course-level and trend AI token analytics for assigned students
         * @description Returns total and average token consumption broken down by student, course and date.
         *     Anonymous global average is returned only when the cohort has at least 15 active students.
         *     Pass `format=csv` or `Accept: text/csv` to export the filtered report as CSV.
         */
        get: operations["getDashboardTokenAnalytics"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/courses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List the courses of the teacher
         * @description The courses of the subject of the teacher, with the classes of the assigned students.
         */
        get: operations["listTeacherCourses"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/courses/{course_id}/sources": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /** List the sources of the teacher in a course */
        get: operations["listTeacherSources"];
        put?: never;
        /**
         * Upload a teacher source and share it with assigned students or a class
         * @description The teacher uploads a PDF, DOCX or PPTX source for a course in the teacher's subject.
         *     Student personal sources remain private.
         *     A class means the assigned students of the teacher in this class.
         *     The limits are the same as for a student: 32,000,000 bytes for each file and 20 sources for each course.
         */
        post: operations["uploadTeacherSource"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/sources/{source_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: components["parameters"]["SourceId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Delete a source of the teacher
         * @description The API deletes the file, its passages and its shares. The students cannot select it after this (FR-17).
         */
        delete: operations["deleteTeacherSource"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/courses/{course_id}/summaries": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        /** List the summaries of the teacher in a course */
        get: operations["listTeacherSummaries"];
        put?: never;
        /**
         * Generate a summary from teacher sources and share it with assigned students
         * @description AI token usage is billed to the teacher.
         */
        post: operations["createTeacherSummary"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/summaries/{summary_id}/pdf": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                summary_id: components["parameters"]["SummaryId"];
            };
            cookie?: never;
        };
        /** Download a summary PDF of the teacher */
        get: operations["downloadTeacherSummaryPdf"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/courses/{course_id}/quizzes": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Generate a draft quiz from teacher sources for review before publishing
         * @description Starts a background job with the requested Bloom difficulty profile.
         *     The teacher reviews questions, removes unwanted ones, or regenerates the entire quiz before publishing.
         */
        post: operations["createTeacherQuiz"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/quizzes/{quiz_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        /**
         * Preview a teacher-owned draft or published quiz with correct options
         * @description Allows the teacher who created the quiz to review questions, difficulty tags and correct options
         *     before removing unwanted questions or publishing to students.
         */
        get: operations["getTeacherQuiz"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/quizzes/{quiz_id}/questions/{question_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
                question_id: components["parameters"]["QuestionId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Remove an unwanted question from an unpublished teacher quiz draft */
        delete: operations["removeTeacherQuizQuestion"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/quizzes/{quiz_id}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Publish a reviewed teacher quiz to assigned students or a class */
        post: operations["publishTeacherQuiz"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/quiz-assignments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List quizzes assigned by the teacher */
        get: operations["listTeacherQuizAssignments"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/quiz-assignments/{assignment_id}/results": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                assignment_id: components["parameters"]["AssignmentId"];
            };
            cookie?: never;
        };
        /**
         * Get student scores for a teacher-assigned quiz
         * @description Returns only attempts for this assigned quiz. Self-study quizzes remain private.
         */
        get: operations["getTeacherQuizAssignmentResults"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/teacher/students/{student_id}/study-plan-notes": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Add a subject-scoped mentor note to an assigned student's weekly study plan */
        post: operations["createStudyPlanNote"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/users/{user_id}/access-codes": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: components["parameters"]["UserId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Issue a single-use activation or password reset code for a user
         * @description Creates a 14-day single-use `XXXX-XXXX` code and returns the plaintext code once.
         *     Any previous active code of the same purpose for the user is invalidated.
         *     `activation` is for an account that is not active, `password_reset` for an active account.
         */
        post: operations["createAccessCode"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/users/access-codes/bulk": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Issue single-use activation or password reset codes for a list of assigned users
         * @description The answer has a code only for the users in the scope of the caller who can use it:
         *     `activation` for accounts that are not active, `password_reset` for active accounts.
         *     The API leaves out the other users without an error. The answer can be an empty list.
         */
        post: operations["createBulkAccessCodes"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/assignments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get the teachers and students assigned to the administrator
         * @description Each student of the administrator is in `students` of a teacher, in `unassigned_students`, or in both (FR-08).
         */
        get: operations["getAssignments"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/students/{student_id}/teacher": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        get?: never;
        /**
         * Move a student to another teacher
         * @description A teacher teaches one subject. The new teacher replaces the current teacher of the student in that subject (FR-08).
         *     The new teacher must be assigned to the same administrator (UC-02 E1).
         *     Later imports do not change this assignment (FR-12).
         */
        put: operations["setStudentTeacher"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/teachers/{teacher_id}/administrator": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                teacher_id: string;
            };
            cookie?: never;
        };
        get?: never;
        /**
         * Move a teacher to another administrator
         * @description UC-02 A3 (FR-08). The students of the teacher stay with their current administrator.
         *     To move a student too, use `PUT /api/v1/admin/students/{student_id}/administrator`.
         *     The teacher stays the teacher of the same students (`student_teachers` does not change).
         */
        put: operations["setTeacherAdministrator"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/students/{student_id}/administrator": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        get?: never;
        /**
         * Move a student to another administrator
         * @description FR-08, UC-02 A3 step 3. The administrator moves one of the administrator's students.
         *     The teachers of the student do not change.
         */
        put: operations["setStudentAdministrator"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Import new accounts from the portal
         * @description The API adds new accounts with their assignments. It does not change existing assignments (FR-12).
         *     The import runs as a background job.
         */
        post: operations["startImport"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Delete a user account
         * @description The API deletes the account, its sources, its files and its generated material (FR-09, NFR-06).
         *     The user cannot log in after this.
         *     The administrator can delete only students and teachers of the administrator's group.
         *     The API returns `403` for an administrator account, also for the administrator's own account.
         *     When a teacher is deleted, the students of the teacher have no teacher in that subject until an administrator assigns one (FR-08).
         */
        delete: operations["deleteUser"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** @description Error body (RFC 9457). `detail` is a Turkish message that the client can show to the user. */
        Problem: {
            /** @description A URI that identifies the error type. */
            type: string;
            title: string;
            status: number;
            detail?: string;
            /** @description A stable error code for the client, for example `token_limit_reached`. */
            code: string;
            /**
             * Format: date-time
             * @description Only for `token_limit_reached`.
             */
            resets_at?: string;
            /** @description Only for `validation_error`. */
            errors?: {
                field: string;
                message: string;
            }[];
        };
        /**
         * @description `web`: the API puts the refresh token in the `chiron_refresh` cookie and not in the body.
         *     `mobile`: the API puts the refresh token in the body. The application keeps it in secure storage (FR-40).
         * @default mobile
         * @enum {string}
         */
        ClientType: "web" | "mobile";
        ActivateRequest: {
            portal_id: string;
            /**
             * @description Single-use 8-character activation code (`XXXX-XXXX`) issued by a teacher or administrator.
             *     A portal ID alone does not activate an account (FR-02, v1.1).
             *     Lower case letters, spaces and a missing hyphen are accepted.
             */
            activation_code: string;
            /**
             * Format: password
             * @description 8 to 128 characters. The API refuses a common password and a password that is the same as
             *     the portal ID (`weak_password`). No other rules (docs/design/access-privacy.md section 2).
             */
            password: string;
            client?: components["schemas"]["ClientType"];
        };
        ResetPasswordRequest: {
            portal_id: string;
            /** @description Single-use 8-character password reset code (`XXXX-XXXX`). Lower case letters, spaces and a missing hyphen are accepted. */
            reset_code: string;
            /**
             * Format: password
             * @description 8 to 128 characters. Follows the same rules as `ActivateRequest.password`.
             */
            password: string;
            client?: components["schemas"]["ClientType"];
        };
        /** @enum {string} */
        AccessCodePurpose: "activation" | "password_reset";
        CreateAccessCodeRequest: {
            purpose: components["schemas"]["AccessCodePurpose"];
        };
        /** @description Give a class or a list of users. Give only one of them. */
        CreateBulkAccessCodesRequest: {
            purpose: components["schemas"]["AccessCodePurpose"];
            /** Format: uuid */
            class_id?: string;
            user_ids?: string[];
        } & (unknown | unknown);
        IssuedAccessCode: {
            /** Format: uuid */
            user_id: string;
            portal_id: string;
            full_name: string;
            purpose: components["schemas"]["AccessCodePurpose"];
            /** @description Shown once in plaintext (`XXXX-XXXX`). Only its hash is stored. */
            code: string;
            /** Format: date-time */
            expires_at: string;
        };
        LoginRequest: {
            portal_id: string;
            /** Format: password */
            password: string;
            client?: components["schemas"]["ClientType"];
        };
        /** @description Only for the mobile applications. The web application sends the cookie instead. */
        RefreshRequest: {
            refresh_token: string;
        };
        /**
         * @description For `client: web`, the body has no `refresh_token`. The API sets the `chiron_refresh` cookie instead.
         *     The web application keeps the access token only in memory.
         */
        TokenPair: {
            access_token: string;
            /** @description Only for `client: mobile`. Valid for 30 days after it is issued. */
            refresh_token?: string;
            /** @constant */
            token_type: "bearer";
            /** @description Lifetime of the access token in seconds. */
            expires_in: number;
        };
        /** @enum {string} */
        Role: "student" | "teacher" | "administrator";
        User: {
            /** Format: uuid */
            id: string;
            portal_id: string;
            full_name: string;
            role: components["schemas"]["Role"];
            /** @description Only for teachers. The subject that the teacher teaches. */
            subject?: components["schemas"]["Subject"];
        };
        TokenBudget: {
            used_tokens: number;
            limit_tokens: number;
            /** Format: date-time */
            resets_at: string;
        };
        StudyPreferencesRequest: {
            weekly_hour_cap: number;
        };
        StudyPreferences: {
            weekly_hour_cap: number;
        };
        Subject: {
            /** Format: uuid */
            id: string;
            name: string;
        };
        CourseSummary: {
            /** Format: uuid */
            id: string;
            /** @example Kimya 10 */
            name: string;
            subject: components["schemas"]["Subject"];
            /** @example 10-A */
            class_name: string;
        };
        Course: components["schemas"]["CourseSummary"] & {
            units: components["schemas"]["Unit"][];
        };
        Unit: {
            /** Format: uuid */
            id: string;
            name: string;
            topics: components["schemas"]["Topic"][];
        };
        Topic: {
            /** Format: uuid */
            id: string;
            name: string;
        };
        GradeList: {
            /**
             * Format: date-time
             * @description When the API read the grades from the portal. `null` if it never read them.
             */
            updated_at: string | null;
            grades: components["schemas"]["TopicGrade"][];
        };
        TopicGrade: {
            topic: components["schemas"]["Topic"];
            /** Format: uuid */
            course_id: string;
            /** @description Success rate in percent (FR-27). */
            success_rate: number;
        };
        /** @enum {string} */
        SourceFormat: "pdf" | "docx" | "pptx";
        Source: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            course_id: string;
            file_name: string;
            format: components["schemas"]["SourceFormat"];
            size_bytes: number;
            /** @enum {string} */
            status: "processing" | "ready" | "failed";
            /** @description Only when `status` is `failed`, for example `no_readable_text` (UC-04 E2). */
            failure_code?: string | null;
            failure_message?: string | null;
            /**
             * Format: uuid
             * @description The processing job.
             */
            job_id?: string;
            /**
             * @description The teacher that shared the source (`source_shares`). The student can select it, but cannot delete it or download its file.
             *     `null` for a source of the student.
             */
            shared_by?: components["schemas"]["TeacherRef"] | null;
            /** Format: date-time */
            created_at: string;
        };
        TeacherRef: {
            /** Format: uuid */
            id: string;
            full_name: string;
        };
        /** @description Where the passage is in the file (FR-18). One of the fields is set, as given by the format of the source. */
        Location: {
            /** @description Page number of a PDF (from 1). */
            page?: number;
            /** @description Slide number of a PPTX (from 1). */
            slide?: number;
            /** @description Nearest heading of a DOCX. */
            heading?: string;
        };
        Passage: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            source_id: string;
            /** @description The passage in its original language (NFR-11). */
            text: string;
            location: components["schemas"]["Location"];
        };
        Citation: {
            /** @description The number that the answer text uses for this citation, for example `[1]`. */
            marker: number;
            /** Format: uuid */
            passage_id: string;
            /** Format: uuid */
            source_id: string;
            source_file_name: string;
            location: components["schemas"]["Location"];
        };
        /**
         * @description Each source must be in the course of the path. It must belong to the logged-in user.
         *     For a student, a teacher can also share it with the student or with the class of the student (`source_shares`).
         *     For any other source, the API returns `404` (`source_not_found`).
         *     It does not tell which source IDs exist.
         */
        SourceSelection: {
            source_ids: string[];
        };
        QuestionRequest: components["schemas"]["SourceSelection"] & {
            question: string;
            /**
             * Format: uuid
             * @description Optional conversation ID. When omitted, the API creates a new conversation.
             */
            conversation_id?: string | null;
        };
        ConversationSummary: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            course_id: string;
            title: string;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
        };
        RenameConversationRequest: {
            title: string;
        };
        QuestionAnswer: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            conversation_id?: string | null;
            question: string;
            /** @description `false` if the selected sources do not contain an answer (FR-19). */
            has_answer: boolean;
            /** @description The answer in Turkish with citation markers. Empty if `has_answer` is `false`. */
            answer: string;
            citations: components["schemas"]["Citation"][];
            source_ids: string[];
            /** Format: date-time */
            created_at: string;
        };
        QuestionPage: {
            items: components["schemas"]["QuestionAnswer"][];
            next_cursor: string | null;
        };
        /**
         * @description A `source_processing`, `summary` or `quiz` job that runs longer than 2 minutes becomes `failed` (FR-01, NFR-18).
         *     The 2-minute limit does not apply to `portal_import`.
         * @enum {string}
         */
        JobStatus: "waiting" | "running" | "done" | "failed";
        Job: {
            /** Format: uuid */
            id: string;
            /** @enum {string} */
            type: "source_processing" | "summary" | "quiz" | "portal_import";
            status: components["schemas"]["JobStatus"];
            /** @description Only when `status` is `failed`, for example `pdf_compile_failed`, `invalid_ai_output`, `timeout`. */
            error_code?: string | null;
            /** @description A Turkish message that the client can show (FR-25). */
            error_message?: string | null;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
        };
        CreateSummaryRequest: components["schemas"]["SourceSelection"] & {
            /**
             * @description Topics of the course. The summary is only about these topics. An empty list means all topics.
             *     For a topic of another course, the API returns `404` (`topic_not_found`).
             *     If the sources have nothing about the topics, the job fails with `topics_not_found`.
             */
            topic_ids?: string[];
            /**
             * @description `quick_review`: at most 2 pages with short points. `detailed`: full explanations.
             *     `exam_prep`: definitions, comparison tables, common mistakes and exam questions.
             * @default detailed
             * @enum {string}
             */
            style: "quick_review" | "detailed" | "exam_prep";
            /**
             * @description A wish of the student about the focus or the wording (up to 800 characters). It cannot change the rules of the summary (NFR-07).
             *     The API removes spaces at both ends. An empty text is the same as `null`.
             */
            custom_prompt?: string | null;
        };
        CreateTeacherSummaryRequest: components["schemas"]["CreateSummaryRequest"] & ({
            /** Format: uuid */
            class_id?: string;
            student_ids?: string[];
        } & (unknown | unknown));
        Summary: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            course_id: string;
            source_ids: string[];
            topic_ids?: string[];
            /** @enum {string} */
            style?: "quick_review" | "detailed" | "exam_prep";
            custom_prompt?: string | null;
            /** @description `true` when shared by a teacher with the student. */
            is_shared?: boolean;
            job: components["schemas"]["Job"];
            /** Format: date-time */
            created_at: string;
        };
        /**
         * @default balanced
         * @enum {string}
         */
        DifficultyProfile: "balanced" | "easy" | "medium" | "hard";
        /** @enum {string} */
        QuestionDifficulty: "easy" | "medium" | "hard";
        CreateTeacherQuizRequest: components["schemas"]["SourceSelection"] & {
            difficulty_profile?: components["schemas"]["DifficultyProfile"];
            /** @default 10 */
            question_count: number;
        };
        /**
         * @description Publish the quiz to a class or to a list of assigned students. Give only one of them.
         *     Each student gets a copy of the quiz (`quiz_attempts`).
         */
        PublishTeacherQuizRequest: {
            title?: string | null;
            /** Format: uuid */
            class_id?: string;
            student_ids?: string[];
            /** Format: date-time */
            due_at?: string | null;
        } & (unknown | unknown);
        TeacherQuizOption: {
            /** Format: uuid */
            id: string;
            text: string;
            is_correct: boolean;
        };
        TeacherQuizQuestion: {
            /** Format: uuid */
            id: string;
            text: string;
            topic: components["schemas"]["Topic"];
            /** @description `null` for a question of v1.0. */
            difficulty?: components["schemas"]["QuestionDifficulty"] | null;
            options: components["schemas"]["TeacherQuizOption"][];
            /** @description The passage of the question. The teacher checks the question against the source. `null` if the source is deleted. */
            citation: components["schemas"]["Citation"] | null;
        };
        TeacherQuizDraft: components["schemas"]["QuizSummary"] & {
            questions: components["schemas"]["TeacherQuizQuestion"][];
        };
        QuizAssignmentSummary: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            quiz_id: string;
            /** Format: uuid */
            course_id: string;
            title?: string | null;
            /**
             * Format: uuid
             * @description The class, when the teacher published the quiz to a class.
             */
            class_id?: string | null;
            /** @description The students that got a copy of the quiz (`quiz_attempts`) and are still assigned to the teacher. For a class, its students at the time of publication. */
            student_ids: string[];
            /** Format: date-time */
            due_at?: string | null;
            /** Format: date-time */
            published_at: string;
        };
        QuizAssignmentResults: {
            assignment: components["schemas"]["QuizAssignmentSummary"];
            attempts: {
                student: components["schemas"]["StudentRef"];
                submitted: boolean;
                score: number | null;
                /** Format: date-time */
                submitted_at?: string | null;
            }[];
            /** @description Aggregated accuracy per topic across submitted attempts of currently assigned students (FR-44). */
            topic_results: {
                topic: components["schemas"]["Topic"];
                correct: number;
                total: number;
                accuracy: number | null;
            }[];
            /** @description Per-question accuracy across submitted attempts of currently assigned students (FR-44). */
            question_results: {
                position: number;
                text: string;
                topic: components["schemas"]["Topic"];
                difficulty: components["schemas"]["QuestionDifficulty"] | null;
                correct: number;
                total: number;
                accuracy: number | null;
            }[];
        };
        QuizSummary: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            course_id: string;
            source_ids: string[];
            difficulty_profile?: components["schemas"]["DifficultyProfile"];
            /** Format: uuid */
            assignment_id?: string | null;
            job: components["schemas"]["Job"];
            submitted: boolean;
            /** @description Score in percent. `null` before the submission. */
            score?: number | null;
            /**
             * Format: date-time
             * @description Due date of a published quiz. `null` if there is none.
             */
            due_at?: string | null;
            /** Format: date-time */
            created_at: string;
        };
        QuizOption: {
            /** Format: uuid */
            id: string;
            text: string;
        };
        QuizQuestion: {
            /** Format: uuid */
            id: string;
            text: string;
            topic: components["schemas"]["Topic"];
            /** @description `null` for a question of v1.0. */
            difficulty?: components["schemas"]["QuestionDifficulty"] | null;
            options: components["schemas"]["QuizOption"][];
        };
        Quiz: components["schemas"]["QuizSummary"] & {
            /** @description Empty until the job is `done`. 5 to 10 questions when it is `done` (FR-22). */
            questions: components["schemas"]["QuizQuestion"][];
            /** @description Only after the submission (FR-24). */
            result?: components["schemas"]["QuizResult"];
        };
        /**
         * @description The student can leave questions without an answer. A question without an answer counts as wrong,
         *     and the result shows its correct option and citation (FR-23).
         *     A question that is not in the quiz, or an option that is not an option of the question, gives `422`.
         */
        QuizSubmission: {
            answers: {
                /** Format: uuid */
                question_id: string;
                /** Format: uuid */
                option_id: string;
            }[];
        };
        QuizResult: {
            /** @description Score in percent. */
            score: number;
            questions: {
                /** Format: uuid */
                question_id: string;
                /** Format: uuid */
                selected_option_id: string | null;
                /** Format: uuid */
                correct_option_id: string;
                is_correct: boolean;
                /** @description `null` if the student deleted the cited source after the quiz was created (FR-17). */
                citation: components["schemas"]["Citation"] | null;
            }[];
            /** @description Score per topic (FR-24). */
            topic_scores: {
                topic: components["schemas"]["Topic"];
                correct: number;
                total: number;
            }[];
        };
        StudyPlan: {
            /**
             * Format: date
             * @description The Monday of the week (FR-30).
             */
            week_start: string;
            /**
             * @description `no_weak_topics`: UC-08 A1. `items` has the topics of the maintenance plan (`plan_mode: maintenance`), or is empty for a v1.0 plan.
             *     `no_grades`: UC-08 E1. `items` is empty.
             * @enum {string}
             */
            status: "ready" | "no_weak_topics" | "no_grades";
            /**
             * @description `remediation` for weak topics; `maintenance` for a 2 to 3 hour review plan when no weak topics exist.
             *     In `maintenance` mode, the items have `reason: maintenance` and `class_average: null`.
             * @enum {string}
             */
            plan_mode?: "remediation" | "maintenance";
            weekly_hour_cap?: number;
            /** @description Percentage of completed study steps in this plan. */
            adherence_rate?: number | null;
            items: components["schemas"]["StudyPlanItem"][];
            notes?: components["schemas"]["StudyPlanNote"][];
            /**
             * Format: date-time
             * @description When Chiron read the grades of this plan from the portal (UC-12 A1). A later grade read does not change it.
             *     `null`: Chiron has not read the grades of the student yet.
             */
            grades_read_at: string | null;
            /** Format: date-time */
            created_at: string;
        };
        StudyPlanPage: {
            items: components["schemas"]["StudyPlan"][];
            next_cursor: string | null;
        };
        StudyPlanItem: {
            topic: components["schemas"]["Topic"];
            /** Format: uuid */
            course_id: string;
            /**
             * @description Which rule of FR-28 put the topic in the plan.
             *     `maintenance`: the topic is not weak. The maintenance plan reviews it.
             * @enum {string}
             */
            reason: "below_threshold" | "below_class_average" | "maintenance";
            success_rate: number;
            /** @description Only when the class rule applies (FR-31). Otherwise `null`. */
            class_average: number | null;
            /** @description Study hours for the week (FR-29). */
            hours: number;
            /** @description `null` for a plan of v1.0. */
            priority_rank?: number | null;
            /** @description `true` when deferred to backlog because the weekly hour cap was reached. */
            is_deferred?: boolean;
            steps: components["schemas"]["StudyStep"][];
        };
        StudyStep: {
            /** Format: uuid */
            id?: string;
            /** @enum {string} */
            kind: "review_topic" | "practice_questions";
            /** @description The step in Turkish. The AI writes it (UC-12). */
            text: string;
            /** Format: date-time */
            completed_at?: string | null;
        };
        UpdateStudyStepRequest: {
            completed: boolean;
        };
        CreateStudyPlanNoteRequest: {
            /** Format: uuid */
            course_id: string;
            /** Format: uuid */
            topic_id?: string | null;
            /** Format: date */
            week_start: string;
            note_text: string;
        };
        StudyPlanNote: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            teacher_id: string;
            teacher_name: string;
            /** Format: uuid */
            course_id: string;
            /** Format: uuid */
            topic_id?: string | null;
            /** Format: date */
            week_start: string;
            note_text: string;
            /** Format: date-time */
            created_at: string;
        };
        TeacherCourse: {
            /** Format: uuid */
            id: string;
            /** @example Kimya 10 */
            name: string;
            subject: components["schemas"]["Subject"];
            /** @description The classes of the assigned students in this course. */
            classes: {
                /** Format: uuid */
                id: string;
                /** @example 10-A */
                name: string;
            }[];
        };
        StudentRef: {
            /** Format: uuid */
            id: string;
            full_name: string;
            class_name: string;
        };
        StudentPerformance: {
            student: components["schemas"]["StudentRef"];
            /** @description Average score across teacher-assigned quizzes in the visible subject(s). */
            assigned_quiz_average?: number | null;
            topics: {
                topic: components["schemas"]["Topic"];
                subject: components["schemas"]["Subject"];
                success_rate: number;
                /**
                 * @description Change compared to the previous grade snapshot.
                 * @enum {string}
                 */
                trend?: "up" | "down" | "flat";
            }[];
        };
        StudentTokenUsage: {
            student: components["schemas"]["StudentRef"];
            total_tokens: number;
            request_count: number;
        };
        TokenAnalyticsReport: {
            /** Format: date */
            from: string;
            /** Format: date */
            to: string;
            total_tokens: number;
            request_count: number;
            /** @description Anonymous platform-wide student average. Returned only when at least 15 active students exist. */
            global_average_tokens?: number | null;
            by_course: {
                /** Format: uuid */
                course_id: string | null;
                course_name: string;
                total_tokens: number;
                average_tokens: number;
                request_count: number;
            }[];
            /** @description The average token usage of the students of each class. */
            by_class: {
                /** Format: uuid */
                class_id: string;
                class_name: string;
                total_tokens: number;
                average_tokens: number;
                student_count: number;
            }[];
            by_student: {
                student: components["schemas"]["StudentRef"];
                total_tokens: number;
                request_count: number;
                /** @description Can be more than 100, because the gateway checks the limit before a request and not during it. */
                monthly_quota_percent: number;
                /** @description The course with the most tokens in the period. Null when the student has no usage with a course. */
                top_course_name: string | null;
            }[];
            /** @description The usage of each purpose with usage, in the order of the purpose enum. */
            by_purpose: {
                /** @enum {string} */
                purpose: "question" | "summary" | "quiz" | "study_plan" | "teacher_quiz" | "teacher_summary";
                total_tokens: number;
                request_count: number;
            }[];
            daily_series: {
                /** Format: date */
                date: string;
                total_tokens: number;
                request_count: number;
                /** @description The tokens of the day for each course, in the order of `by_course`. A null `course_id` is the usage without a course. */
                by_course: {
                    /** Format: uuid */
                    course_id: string | null;
                    total_tokens: number;
                }[];
            }[];
        };
        AssignmentTree: {
            /** @description The other administrators. The administrator can move a teacher or a student to them. */
            administrators: {
                /** Format: uuid */
                id: string;
                full_name: string;
            }[];
            teachers: {
                /** Format: uuid */
                id: string;
                full_name: string;
                subject: components["schemas"]["Subject"];
                /** @description Only the students of the administrator. The teacher can have other students. */
                students: components["schemas"]["StudentRef"][];
            }[];
            /**
             * @description Students of the administrator who have no teacher of this administrator in one or more subjects.
             *     A student with no class is also here. Then `subjects` is empty and `class_name` is an empty string.
             *     A student of a class with no courses is also here. Then `subjects` is empty.
             */
            unassigned_students: (components["schemas"]["StudentRef"] & {
                subjects: {
                    subject: components["schemas"]["Subject"];
                    /**
                     * @description The teacher of the student, if this teacher has another administrator. Not present if the student has no teacher.
                     *     If the subject has more than one course, this is the teacher of one of these courses.
                     */
                    teacher_name?: string;
                }[];
            })[];
        };
    };
    responses: {
        /** @description The access token is missing, is not valid or has expired (`unauthorized`). */
        Unauthorized: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description The role or the assignments of the user do not allow this (`forbidden`, FR-06, FR-07). */
        Forbidden: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description The resource does not exist (`not_found`). */
        NotFound: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description The request body or a parameter is not valid (`validation_error`). */
        ValidationError: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description The portal ID or the password is wrong (`login_failed`). The message is the same for both (FR-05). */
        LoginFailed: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description The portal ID is unknown, the code is wrong, used or expired, or the account is not in the correct state (`activation_failed`). The message is the same for all cases of one operation. */
        ActivationFailed: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /**
         * @description Too many failed attempts for this portal ID or from this IP address (`too_many_attempts`).
         *     The `Retry-After` header gives the seconds to wait. See `docs/design/access-privacy.md` section 4.
         */
        TooManyAttempts: {
            headers: {
                "Retry-After"?: number;
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description A selected source is not ready (`source_not_ready`, FR-16). */
        SourceNotReady: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description The file storage does not answer (`storage_unavailable`). The user can try again. */
        StorageUnavailable: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
        /** @description The student reached the monthly token limit (`token_limit_reached`, FR-37). `resets_at` shows when the limit resets. */
        TokenLimitReached: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/problem+json": components["schemas"]["Problem"];
            };
        };
    };
    parameters: {
        /**
         * @description Refresh token of the web application. The API sets it as an `HttpOnly`, `Secure`,
         *     `SameSite=Strict` cookie with the path `/api/v1/auth` (docs/design/access-privacy.md section 3).
         */
        RefreshCookie: string;
        CourseId: string;
        SourceId: string;
        JobId: string;
        SummaryId: string;
        QuizId: string;
        StudentId: string;
        UserId: string;
        ConversationId: string;
        StepId: string;
        AssignmentId: string;
        QuestionId: string;
        Limit: number;
        /** @description The `next_cursor` value of the previous page. */
        Cursor: string;
    };
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    getHealth: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The API runs. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        /** @constant */
                        status: "ok";
                    };
                };
            };
        };
    };
    activateAccount: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ActivateRequest"];
            };
        };
        responses: {
            /** @description The account is active. The user is logged in. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TokenPair"];
                };
            };
            400: components["responses"]["ActivationFailed"];
            /** @description The request is not valid (`validation_error`), or the password does not follow the password rules (`weak_password`). */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyAttempts"];
        };
    };
    resetPassword: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ResetPasswordRequest"];
            };
        };
        responses: {
            /** @description The password is updated. The user is logged in. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TokenPair"];
                };
            };
            400: components["responses"]["ActivationFailed"];
            /** @description The request is not valid (`validation_error`), or the password does not follow the password rules (`weak_password`). */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TooManyAttempts"];
        };
    };
    login: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LoginRequest"];
            };
        };
        responses: {
            /** @description The user is logged in. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TokenPair"];
                };
            };
            401: components["responses"]["LoginFailed"];
            422: components["responses"]["ValidationError"];
            429: components["responses"]["TooManyAttempts"];
        };
    };
    refreshTokens: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                /**
                 * @description Refresh token of the web application. The API sets it as an `HttpOnly`, `Secure`,
                 *     `SameSite=Strict` cookie with the path `/api/v1/auth` (docs/design/access-privacy.md section 3).
                 */
                chiron_refresh?: components["parameters"]["RefreshCookie"];
            };
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["RefreshRequest"];
            };
        };
        responses: {
            /** @description A new token pair. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TokenPair"];
                };
            };
            401: components["responses"]["Unauthorized"];
        };
    };
    logout: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                /**
                 * @description Refresh token of the web application. The API sets it as an `HttpOnly`, `Secure`,
                 *     `SameSite=Strict` cookie with the path `/api/v1/auth` (docs/design/access-privacy.md section 3).
                 */
                chiron_refresh?: components["parameters"]["RefreshCookie"];
            };
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["RefreshRequest"];
            };
        };
        responses: {
            /** @description The user is logged out. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            422: components["responses"]["ValidationError"];
        };
    };
    getMe: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The logged-in user. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["User"];
                };
            };
            401: components["responses"]["Unauthorized"];
        };
    };
    getMyTokenUsage: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Token usage of this month. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TokenBudget"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    getStudyPreferences: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The study preferences. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudyPreferences"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    updateStudyPreferences: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StudyPreferencesRequest"];
            };
        };
        responses: {
            /** @description The updated study preferences. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudyPreferences"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["ValidationError"];
        };
    };
    listCourses: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The courses of the student. The list is empty if the portal has no classes for the student (UC-03 A1). */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CourseSummary"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    getCourse: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The course. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Course"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    getMyGrades: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Per-topic grades. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GradeList"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    listSources: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The sources. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Source"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    uploadSource: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": {
                    file: Blob;
                };
            };
        };
        responses: {
            /** @description The API accepted the file. The source has the status `processing`. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Source"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The course has 20 sources (`source_limit_reached`, FR-15). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            /** @description The file is larger than 32,000,000 bytes (`file_too_large`, FR-15). The message tells the student to split the file. */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            /** @description The file format is not accepted (`unsupported_format`, FR-15). The message lists the accepted formats. */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            503: components["responses"]["StorageUnavailable"];
        };
    };
    getSource: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: components["parameters"]["SourceId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The source. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Source"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    deleteSource: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: components["parameters"]["SourceId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The source is deleted. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    downloadSourceFile: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: components["parameters"]["SourceId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The original file. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/octet-stream": Blob;
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            503: components["responses"]["StorageUnavailable"];
        };
    };
    getPassage: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                passage_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The passage. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Passage"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    listQuestions: {
        parameters: {
            query?: {
                limit?: components["parameters"]["Limit"];
                /** @description The `next_cursor` value of the previous page. */
                cursor?: components["parameters"]["Cursor"];
            };
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description A page of the question history. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuestionPage"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["ValidationError"];
        };
    };
    askQuestion: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuestionRequest"];
            };
        };
        responses: {
            /** @description The answer stream. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "text/event-stream": string;
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["SourceNotReady"];
            422: components["responses"]["ValidationError"];
            429: components["responses"]["TokenLimitReached"];
        };
    };
    listConversations: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The conversations. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConversationSummary"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    deleteConversation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: components["parameters"]["ConversationId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The conversation is deleted. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    renameConversation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: components["parameters"]["ConversationId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RenameConversationRequest"];
            };
        };
        responses: {
            /** @description The renamed conversation. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConversationSummary"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["ValidationError"];
        };
    };
    listConversationQuestions: {
        parameters: {
            query?: {
                limit?: components["parameters"]["Limit"];
                /** @description The `next_cursor` value of the previous page. */
                cursor?: components["parameters"]["Cursor"];
            };
            header?: never;
            path: {
                conversation_id: components["parameters"]["ConversationId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description A page of conversation messages. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuestionPage"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["ValidationError"];
        };
    };
    getJob: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: components["parameters"]["JobId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The job. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    retryJob: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: components["parameters"]["JobId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The job runs again with the status `waiting`. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /**
             * @description The job cannot run again:
             *     - `job_not_failed`: the job did not fail.
             *     - `job_not_retryable`: the job is not a `summary` or `quiz` job.
             *     - `source_not_ready`: a selected source of the job was deleted or is not ready (FR-16, FR-17).
             */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            429: components["responses"]["TokenLimitReached"];
        };
    };
    listSummaries: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The summaries. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Summary"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    createSummary: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateSummaryRequest"];
            };
        };
        responses: {
            /** @description The job started. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Summary"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["SourceNotReady"];
            422: components["responses"]["ValidationError"];
            429: components["responses"]["TokenLimitReached"];
        };
    };
    getSummary: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                summary_id: components["parameters"]["SummaryId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The summary. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Summary"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    downloadSummaryPdf: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                summary_id: components["parameters"]["SummaryId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The PDF. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/pdf": string;
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The summary is not ready (`summary_not_ready`). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
        };
    };
    listQuizzes: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The quizzes. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuizSummary"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    createQuiz: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SourceSelection"];
            };
        };
        responses: {
            /** @description The job started. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuizSummary"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["SourceNotReady"];
            422: components["responses"]["ValidationError"];
            429: components["responses"]["TokenLimitReached"];
        };
    };
    getQuiz: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The quiz. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Quiz"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    submitQuiz: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuizSubmission"];
            };
        };
        responses: {
            /** @description The result. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuizResult"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The quiz is not ready (`quiz_not_ready`) or is already submitted (`quiz_already_submitted`). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            422: components["responses"]["ValidationError"];
        };
    };
    getCurrentStudyPlan: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The plan of this week. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudyPlan"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            /** @description The weekly planning run has not created a plan for this student yet (`plan_not_created`). */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
        };
    };
    listStudyPlans: {
        parameters: {
            query?: {
                limit?: components["parameters"]["Limit"];
                /** @description The `next_cursor` value of the previous page. */
                cursor?: components["parameters"]["Cursor"];
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The weekly study plans, newest first. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudyPlanPage"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["ValidationError"];
        };
    };
    updateStudyPlanStep: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                step_id: components["parameters"]["StepId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["UpdateStudyStepRequest"];
            };
        };
        responses: {
            /** @description The updated study step. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudyStep"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["ValidationError"];
        };
    };
    listDashboardStudents: {
        parameters: {
            query?: {
                /** @description Only for administrators. Filter by subject (UC-10). */
                subject_id?: string;
                /** @description Filter by class (UC-10). */
                class_id?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The students. The list is empty if the user has no assigned students (UC-09 A1). */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudentPerformance"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    getDashboardStudent: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The student. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudentPerformance"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    getDashboardTokenUsage: {
        parameters: {
            query: {
                from: string;
                to: string;
                class_id?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Token totals for each assigned student. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudentTokenUsage"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["ValidationError"];
        };
    };
    getDashboardTokenAnalytics: {
        parameters: {
            query: {
                from: string;
                to: string;
                class_id?: string;
                course_id?: string;
                student_id?: string;
                purpose?: "question" | "summary" | "quiz" | "study_plan" | "teacher_quiz" | "teacher_summary";
                /** @description Only for an administrator. A teacher gets `403` with this filter. */
                role?: "student" | "teacher";
                format?: "json" | "csv";
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Token analytics report in JSON or CSV format. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TokenAnalyticsReport"];
                    "text/csv": string;
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["ValidationError"];
        };
    };
    listTeacherCourses: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The courses of the teacher. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeacherCourse"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    listTeacherSources: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The sources that the teacher uploaded. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Source"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    uploadTeacherSource: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": {
                    file: Blob;
                    /** Format: uuid */
                    class_id?: string;
                    student_ids?: string[];
                } & (unknown | unknown);
            };
        };
        responses: {
            /** @description The API accepted the file. The source has the status `processing`. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Source"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The teacher has 20 sources in the course (`source_limit_reached`). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            /** @description The file is larger than 32,000,000 bytes (`file_too_large`). */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            /** @description The file format is not accepted (`unsupported_format`). */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            422: components["responses"]["ValidationError"];
            503: components["responses"]["StorageUnavailable"];
        };
    };
    deleteTeacherSource: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: components["parameters"]["SourceId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The source is deleted. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    listTeacherSummaries: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The summaries that the teacher created. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Summary"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    createTeacherSummary: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateTeacherSummaryRequest"];
            };
        };
        responses: {
            /** @description The summary job started. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Summary"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["SourceNotReady"];
            422: components["responses"]["ValidationError"];
            429: components["responses"]["TokenLimitReached"];
        };
    };
    downloadTeacherSummaryPdf: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                summary_id: components["parameters"]["SummaryId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The PDF. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/pdf": string;
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The summary is not ready (`summary_not_ready`). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            503: components["responses"]["StorageUnavailable"];
        };
    };
    createTeacherQuiz: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: components["parameters"]["CourseId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateTeacherQuizRequest"];
            };
        };
        responses: {
            /** @description The draft quiz job started. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuizSummary"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["SourceNotReady"];
            422: components["responses"]["ValidationError"];
            429: components["responses"]["TokenLimitReached"];
        };
    };
    getTeacherQuiz: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The teacher quiz preview. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TeacherQuizDraft"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    removeTeacherQuizQuestion: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
                question_id: components["parameters"]["QuestionId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The question is removed from the draft quiz. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The quiz is already published or has too few remaining questions (`quiz_not_editable`). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
        };
    };
    publishTeacherQuiz: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quiz_id: components["parameters"]["QuizId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PublishTeacherQuizRequest"];
            };
        };
        responses: {
            /** @description The quiz is published and assigned. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuizAssignmentSummary"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The quiz is not ready or has already been published (`quiz_not_ready`). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            422: components["responses"]["ValidationError"];
        };
    };
    listTeacherQuizAssignments: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The quiz assignments of the teacher. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuizAssignmentSummary"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    getTeacherQuizAssignmentResults: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                assignment_id: components["parameters"]["AssignmentId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The assignment results. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuizAssignmentResults"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    createStudyPlanNote: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateStudyPlanNoteRequest"];
            };
        };
        responses: {
            /** @description The mentor note is saved. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StudyPlanNote"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["ValidationError"];
        };
    };
    createAccessCode: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: components["parameters"]["UserId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateAccessCodeRequest"];
            };
        };
        responses: {
            /** @description The single-use code is issued. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IssuedAccessCode"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /**
             * @description The user cannot use a code of this purpose:
             *     - `account_already_active`: an `activation` code for an active account.
             *     - `account_not_active`: a `password_reset` code for an account that is not active.
             */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
            422: components["responses"]["ValidationError"];
        };
    };
    createBulkAccessCodes: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateBulkAccessCodesRequest"];
            };
        };
        responses: {
            /** @description The issued single-use codes. */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IssuedAccessCode"][];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["ValidationError"];
        };
    };
    getAssignments: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The assignments. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AssignmentTree"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    setStudentTeacher: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    /** Format: uuid */
                    teacher_id: string;
                };
            };
        };
        responses: {
            /** @description The assignment is saved. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            /** @description The teacher is not assigned to this administrator (`teacher_not_in_group`). */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/problem+json": components["schemas"]["Problem"];
                };
            };
        };
    };
    setTeacherAdministrator: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                teacher_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    /** Format: uuid */
                    administrator_id: string;
                };
            };
        };
        responses: {
            /** @description The assignment is saved. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    setStudentAdministrator: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                student_id: components["parameters"]["StudentId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    /** Format: uuid */
                    administrator_id: string;
                };
            };
        };
        responses: {
            /** @description The assignment is saved. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    startImport: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The import job started. */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Job"];
                };
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
        };
    };
    deleteUser: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The account is deleted. */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["Unauthorized"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
}
