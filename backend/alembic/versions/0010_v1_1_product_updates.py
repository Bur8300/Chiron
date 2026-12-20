"""Schema additions for v1.1 product updates (WBS-1.2, issue #182).

Adds activation_codes, source_shares, conversations, summary_topics, summary_shares,
quiz_assignments, quiz_attempts, study_plan_notes, and columns on users, questions,
summaries, quizzes, quiz_questions, study_plans, study_plan_items, study_plan_steps
and token_usage.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-20

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # users.weekly_hour_cap
    op.add_column(
        "users",
        sa.Column(
            "weekly_hour_cap", sa.SmallInteger(), server_default=sa.text("10"), nullable=False
        ),
    )
    op.create_check_constraint(
        op.f("ck_users_weekly_hour_cap_range"), "users", "weekly_hour_cap BETWEEN 2 AND 25"
    )

    # activation_codes
    op.create_table(
        "activation_codes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(length=128), nullable=False),
        sa.Column(
            "purpose",
            sa.Enum(
                "activation",
                "password_reset",
                name="activation_code_purpose",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_activation_codes_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_activation_codes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_activation_codes")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_activation_codes_code_hash")),
    )
    op.create_index(op.f("ix_activation_codes_created_by"), "activation_codes", ["created_by"])
    op.create_index(op.f("ix_activation_codes_user_id"), "activation_codes", ["user_id"])

    # source_shares
    op.create_table(
        "source_shares",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("shared_by", sa.Uuid(), nullable=False),
        sa.Column("class_id", sa.Uuid(), nullable=True),
        sa.Column("student_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(class_id IS NOT NULL) <> (student_id IS NOT NULL)",
            name=op.f("ck_source_shares_target_class_or_student"),
        ),
        sa.ForeignKeyConstraint(
            ["class_id"],
            ["classes.id"],
            name=op.f("fk_source_shares_class_id_classes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_source_shares_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["shared_by"],
            ["users.id"],
            name=op.f("fk_source_shares_shared_by_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_source_shares_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["users.id"],
            name=op.f("fk_source_shares_student_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_shares")),
    )
    op.create_index(op.f("ix_source_shares_class_id"), "source_shares", ["class_id"])
    op.create_index(op.f("ix_source_shares_course_id"), "source_shares", ["course_id"])
    op.create_index(op.f("ix_source_shares_shared_by"), "source_shares", ["shared_by"])
    op.create_index(op.f("ix_source_shares_source_id"), "source_shares", ["source_id"])
    op.create_index(op.f("ix_source_shares_student_id"), "source_shares", ["student_id"])
    op.create_index(
        "uq_source_shares_source_class",
        "source_shares",
        ["source_id", "class_id"],
        unique=True,
        postgresql_where=sa.text("class_id IS NOT NULL"),
    )
    op.create_index(
        "uq_source_shares_source_student",
        "source_shares",
        ["source_id", "student_id"],
        unique=True,
        postgresql_where=sa.text("student_id IS NOT NULL"),
    )

    # conversations & questions.conversation_id
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_conversations_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["users.id"],
            name=op.f("fk_conversations_student_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
    )
    op.create_index(
        op.f("ix_conversations_student_id_course_id_updated_at"),
        "conversations",
        ["student_id", "course_id", "updated_at"],
    )
    op.add_column("questions", sa.Column("conversation_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_questions_conversation_id"), "questions", ["conversation_id"])
    op.create_foreign_key(
        op.f("fk_questions_conversation_id_conversations"),
        "questions",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # summaries extensions + summary_topics + summary_shares
    op.add_column(
        "summaries",
        sa.Column(
            "style",
            sa.Enum(
                "quick_review",
                "detailed",
                "exam_prep",
                name="summary_style",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default=sa.text("'detailed'"),
            nullable=False,
        ),
    )
    op.add_column("summaries", sa.Column("custom_prompt", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_summaries_custom_prompt_limit"),
        "summaries",
        "custom_prompt IS NULL OR char_length(custom_prompt) <= 800",
    )
    op.create_table(
        "summary_topics",
        sa.Column("summary_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["summary_id"],
            ["summaries.id"],
            name=op.f("fk_summary_topics_summary_id_summaries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name=op.f("fk_summary_topics_topic_id_topics"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("summary_id", "topic_id", name=op.f("pk_summary_topics")),
    )
    op.create_table(
        "summary_shares",
        sa.Column("summary_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("shared_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["shared_by"],
            ["users.id"],
            name=op.f("fk_summary_shares_shared_by_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["users.id"],
            name=op.f("fk_summary_shares_student_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["summary_id"],
            ["summaries.id"],
            name=op.f("fk_summary_shares_summary_id_summaries"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("summary_id", "student_id", name=op.f("pk_summary_shares")),
    )
    op.create_index(op.f("ix_summary_shares_shared_by"), "summary_shares", ["shared_by"])

    # quizzes & quiz_questions extensions + quiz_assignments + quiz_attempts
    op.add_column(
        "quizzes",
        sa.Column(
            "difficulty_profile",
            sa.Enum(
                "balanced",
                "easy",
                "medium",
                "hard",
                name="quiz_difficulty_profile",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default=sa.text("'balanced'"),
            nullable=False,
        ),
    )
    op.add_column(
        "quiz_questions",
        sa.Column(
            "difficulty",
            sa.Enum(
                "easy",
                "medium",
                "hard",
                name="question_difficulty",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=True,
        ),
    )
    op.create_table(
        "quiz_assignments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("teacher_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("class_id", sa.Uuid(), nullable=True),
        sa.Column("source_quiz_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["class_id"],
            ["classes.id"],
            name=op.f("fk_quiz_assignments_class_id_classes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_quiz_assignments_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_quiz_id"],
            ["quizzes.id"],
            name=op.f("fk_quiz_assignments_source_quiz_id_quizzes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["teacher_id"],
            ["users.id"],
            name=op.f("fk_quiz_assignments_teacher_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quiz_assignments")),
        sa.UniqueConstraint("source_quiz_id", name=op.f("uq_quiz_assignments_source_quiz_id")),
    )
    op.create_index(op.f("ix_quiz_assignments_class_id"), "quiz_assignments", ["class_id"])
    op.create_index(op.f("ix_quiz_assignments_course_id"), "quiz_assignments", ["course_id"])
    op.create_index(op.f("ix_quiz_assignments_teacher_id"), "quiz_assignments", ["teacher_id"])
    op.create_table(
        "quiz_attempts",
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("quiz_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["quiz_assignments.id"],
            name=op.f("fk_quiz_attempts_assignment_id_quiz_assignments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quiz_id"],
            ["quizzes.id"],
            name=op.f("fk_quiz_attempts_quiz_id_quizzes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["users.id"],
            name=op.f("fk_quiz_attempts_student_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("assignment_id", "student_id", name=op.f("pk_quiz_attempts")),
        sa.UniqueConstraint("quiz_id", name=op.f("uq_quiz_attempts_quiz_id")),
    )

    # study_plans, study_plan_items, study_plan_steps + study_plan_notes
    op.add_column(
        "study_plans",
        sa.Column(
            "plan_mode",
            sa.Enum(
                "remediation",
                "maintenance",
                name="study_plan_mode",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default=sa.text("'remediation'"),
            nullable=False,
        ),
    )
    op.add_column(
        "study_plans",
        sa.Column(
            "weekly_hour_cap", sa.SmallInteger(), server_default=sa.text("10"), nullable=False
        ),
    )
    op.create_check_constraint(
        op.f("ck_study_plans_weekly_hour_cap_range"),
        "study_plans",
        "weekly_hour_cap BETWEEN 2 AND 25",
    )
    # A strong topic of a maintenance plan has its own reason (review of #200).
    op.drop_constraint(
        op.f("ck_study_plan_items_study_plan_reason"), "study_plan_items", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_study_plan_items_study_plan_reason"),
        "study_plan_items",
        "reason IN ('below_threshold', 'below_class_average', 'maintenance')",
    )
    op.add_column("study_plan_items", sa.Column("priority_rank", sa.SmallInteger(), nullable=True))
    op.add_column(
        "study_plan_items",
        sa.Column("is_deferred", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "study_plan_steps", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "study_plan_notes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("teacher_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=True),
        sa.Column("note_text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_study_plan_notes_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["study_plans.id"],
            name=op.f("fk_study_plan_notes_plan_id_study_plans"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["teacher_id"],
            ["users.id"],
            name=op.f("fk_study_plan_notes_teacher_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name=op.f("fk_study_plan_notes_topic_id_topics"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_study_plan_notes")),
    )
    op.create_index(op.f("ix_study_plan_notes_course_id"), "study_plan_notes", ["course_id"])
    op.create_index(op.f("ix_study_plan_notes_plan_id"), "study_plan_notes", ["plan_id"])
    op.create_index(op.f("ix_study_plan_notes_teacher_id"), "study_plan_notes", ["teacher_id"])

    # token_usage.course_id + expanded token_purpose
    op.add_column("token_usage", sa.Column("course_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_token_usage_course_id_courses"),
        "token_usage",
        "courses",
        ["course_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_token_usage_course_id_created_at"), "token_usage", ["course_id", "created_at"]
    )
    op.drop_constraint(op.f("ck_token_usage_token_purpose"), "token_usage", type_="check")
    op.create_check_constraint(
        op.f("ck_token_usage_token_purpose"),
        "token_usage",
        "purpose IN ('question', 'summary', 'quiz', 'study_plan', "
        "'teacher_quiz', 'teacher_summary')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    # The v1.0 CHECK constraints do not accept the v1.1 values. Keep the rows with the
    # nearest v1.0 value: the token counts of teachers stay in the totals.
    op.execute("UPDATE token_usage SET purpose = 'quiz' WHERE purpose = 'teacher_quiz'")
    op.execute("UPDATE token_usage SET purpose = 'summary' WHERE purpose = 'teacher_summary'")
    op.drop_constraint(op.f("ck_token_usage_token_purpose"), "token_usage", type_="check")
    op.create_check_constraint(
        op.f("ck_token_usage_token_purpose"),
        "token_usage",
        "purpose IN ('question', 'summary', 'quiz', 'study_plan')",
    )
    op.drop_index(op.f("ix_token_usage_course_id_created_at"), table_name="token_usage")
    op.drop_constraint(op.f("fk_token_usage_course_id_courses"), "token_usage", type_="foreignkey")
    op.drop_column("token_usage", "course_id")

    op.drop_table("study_plan_notes")
    op.drop_column("study_plan_steps", "completed_at")
    op.drop_column("study_plan_items", "is_deferred")
    op.drop_column("study_plan_items", "priority_rank")
    op.execute(
        "UPDATE study_plan_items SET reason = 'below_class_average' WHERE reason = 'maintenance'"
    )
    op.drop_constraint(
        op.f("ck_study_plan_items_study_plan_reason"), "study_plan_items", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_study_plan_items_study_plan_reason"),
        "study_plan_items",
        "reason IN ('below_threshold', 'below_class_average')",
    )
    op.drop_constraint(op.f("ck_study_plans_weekly_hour_cap_range"), "study_plans", type_="check")
    op.drop_column("study_plans", "weekly_hour_cap")
    op.drop_column("study_plans", "plan_mode")

    op.drop_table("quiz_attempts")
    op.drop_table("quiz_assignments")
    op.drop_column("quiz_questions", "difficulty")
    op.drop_column("quizzes", "difficulty_profile")

    op.drop_table("summary_shares")
    op.drop_table("summary_topics")
    op.drop_constraint(op.f("ck_summaries_custom_prompt_limit"), "summaries", type_="check")
    op.drop_column("summaries", "custom_prompt")
    op.drop_column("summaries", "style")

    op.drop_constraint(
        op.f("fk_questions_conversation_id_conversations"), "questions", type_="foreignkey"
    )
    op.drop_index(op.f("ix_questions_conversation_id"), table_name="questions")
    op.drop_column("questions", "conversation_id")
    op.drop_table("conversations")

    op.drop_table("source_shares")
    op.drop_table("activation_codes")

    op.drop_constraint(op.f("ck_users_weekly_hour_cap_range"), "users", type_="check")
    op.drop_column("users", "weekly_hour_cap")
