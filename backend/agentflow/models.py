from __future__ import annotations

from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def safe_path(value: str) -> str:
    path = PurePosixPath(value)
    if not value or not path.parts or path.is_absolute() or ".." in path.parts or "\\" in value:
        raise ValueError("Use repository-relative paths without traversal")
    if path.parts[0] in {".git", ".devin", ".claude", ".codex"} or path.name.startswith(".env"):
        raise ValueError("Agent configuration, Git internals, and credentials are outside task scope")
    if any(c in value for c in "*?[]\n\r"):
        raise ValueError("List concrete file paths, not globs")
    return path.as_posix()


class Criterion(StrictModel):
    id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    sources: list[str] = Field(min_length=1)


class Subtask(StrictModel):
    id: str
    title: str
    description: str
    acceptance_ids: list[str] = Field(min_length=1)
    files: list[str] = Field(min_length=1)
    depends_on: list[str] = []

    @field_validator("files")
    @classmethod
    def validate_paths(cls, values):
        return [safe_path(v) for v in values]


class Architecture(StrictModel):
    path: str
    summary: str
    constraints: list[str] = []
    discrepancies: list[str] = []


class Requirements(StrictModel):
    title: str
    summary: str
    acceptance_criteria: list[Criterion] = Field(min_length=1)
    assumptions: list[str] = []
    open_questions: list[str] = []
    sources: list[str] = Field(min_length=1)
    qa_test_cases: list[str] = []
    architecture: Architecture
    subtasks: list[Subtask] = Field(min_length=1)

    @model_validator(mode="after")
    def check_links(self):
        criteria = {c.id for c in self.acceptance_criteria}
        if len(criteria) != len(self.acceptance_criteria):
            raise ValueError("Acceptance criterion IDs must be unique")
        seen = set()
        covered = set()
        for task in self.subtasks:
            if task.id in seen or not set(task.depends_on) <= seen:
                raise ValueError("Subtasks need unique IDs and dependencies on earlier subtasks only")
            if not set(task.acceptance_ids) <= criteria:
                raise ValueError("Subtask references an unknown acceptance criterion")
            seen.add(task.id)
            covered.update(task.acceptance_ids)
        if covered != criteria:
            raise ValueError("Every acceptance criterion needs a subtask")
        return self


class TestCase(StrictModel):
    id: str
    subtask_id: str
    acceptance_id: str
    scenario: str
    expected_result: str
    source: str


class TaskTests(StrictModel):
    subtask_id: str
    files: list[str] = Field(min_length=1)
    command: list[str] = Field(min_length=1)
    changes: str

    @field_validator("files")
    @classmethod
    def validate_paths(cls, values):
        return [safe_path(v) for v in values]

    @field_validator("command")
    @classmethod
    def validate_command(cls, value):
        if any(not isinstance(x, str) or not x or "\x00" in x for x in value):
            raise ValueError("Commands are nonempty argv arrays")
        return value


class TestPlan(StrictModel):
    summary: str
    cases: list[TestCase] = Field(min_length=1)
    tasks: list[TaskTests] = Field(min_length=1)
    open_questions: list[str] = []


class PlanStep(StrictModel):
    subtask_id: str
    approach: str
    risks: list[str] = []


class ExecutionPlan(StrictModel):
    summary: str
    steps: list[PlanStep] = Field(min_length=1)
    regression_commands: list[list[str]] = Field(min_length=1)
    risks: list[str] = []

    @field_validator("regression_commands")
    @classmethod
    def commands_nonempty(cls, commands):
        if any(not command or any(not arg or "\x00" in arg for arg in command) for command in commands):
            raise ValueError("Each regression command must be a nonempty argv array")
        return commands


class AgentChange(StrictModel):
    summary: str
    changes: list[str] = Field(min_length=1)
    blockers: list[str] = []


class RedAssessment(StrictModel):
    expected_failure: bool
    reason: str
    case_ids: list[str]


class PullRequest(StrictModel):
    pr_url: str
    summary: str

    @field_validator("pr_url")
    @classmethod
    def valid_url(cls, value):
        if not value.startswith("https://"):
            raise ValueError("A real HTTPS PR URL is required")
        return value


class VerificationItem(StrictModel):
    acceptance_id: str
    status: Literal["verified", "failed", "manual_required"]
    evidence: list[str] = Field(min_length=1)


class Verification(StrictModel):
    summary: str
    criteria: list[VerificationItem] = Field(min_length=1)
    changes: list[str] = Field(min_length=1)
    risks: list[str] = []


class Publication(StrictModel):
    pr_url: str
    jira_url: str
    summary: str

    @field_validator("pr_url", "jira_url")
    @classmethod
    def valid_url(cls, value):
        if not value.startswith("https://"):
            raise ValueError("Publication must return real HTTPS result URLs")
        return value


class Artifact(StrictModel):
    version: int
    content: dict
    created_at: str = Field(default_factory=now)


class Approval(StrictModel):
    stage: str
    version: int
    digest: str
    reviewer: str
    approved_at: str = Field(default_factory=now)
    valid: bool = True


class Event(StrictModel):
    at: str = Field(default_factory=now)
    kind: str
    message: str
    details: dict = {}


class Run(StrictModel):
    id: str
    ticket: str
    repo_path: str
    architecture_path: str
    base_sha: str
    base_branch: str = "main"
    reviewer: str
    title: str = "Untitled ticket"
    stage: Literal["requirements", "tests", "plan", "execution", "changes", "done"] = "requirements"
    status: Literal["busy", "review", "blocked", "paused", "interrupted", "done"] = "busy"
    revision: int = 0
    artifacts: dict[str, Artifact] = {}
    artifact_history: dict[str, list[Artifact]] = {}
    approvals: list[Approval] = []
    events: list[Event] = []
    messages: list[dict] = []
    checkpoints: list[dict] = []
    evidence: list[dict] = []
    workspace: Optional[str] = None
    branch: Optional[str] = None
    task_index: int = 0
    phase: str = "baseline"
    test_digests: dict[str, str] = {}
    error: Optional[str] = None
    pause_requested: bool = False
    created_at: str = Field(default_factory=now)
    updated_at: str = Field(default_factory=now)


class CreateRun(StrictModel):
    ticket: str = Field(min_length=1, max_length=500)
    repo_path: str = Field(min_length=1)
    architecture_path: str = "architecture.md"
    reviewer: str = Field(default="Developer", min_length=1, max_length=100)


class ReviewAction(StrictModel):
    revision: int
    stage: Literal["requirements", "tests", "plan"]
    version: int


class ChatAction(StrictModel):
    revision: int
    stage: Literal["requirements", "tests", "plan"]
    message: str = Field(min_length=1, max_length=10000)


class RevisionAction(StrictModel):
    revision: int
