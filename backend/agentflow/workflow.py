from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from . import gitops, prompts
from .config import Settings
from .devin import DevinAdapter
from .models import (
    AgentChange,
    Approval,
    Artifact,
    CreateRun,
    Event,
    ExecutionPlan,
    Publication,
    PullRequest,
    RedAssessment,
    Requirements,
    Run,
    TestPlan,
    Verification,
)
from .process import execute
from .store import Conflict, Store

REVIEW_STAGES = ["requirements", "tests", "plan"]
SCHEMAS = {"requirements": Requirements, "tests": TestPlan, "plan": ExecutionPlan}


def digest(content):
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def approved(run: Run, stage: str):
    artifact = run.artifacts.get(stage)
    return artifact and any(
        a.valid
        and a.stage == stage
        and a.version == artifact.version
        and a.digest == digest(artifact.content)
        for a in run.approvals
    )


def put_artifact(run, stage, content):
    previous = run.artifacts.get(stage)
    history = run.artifact_history.setdefault(stage, [])
    if previous:
        history.append(previous)
    version = max([a.version for a in history] + ([previous.version] if previous else [0])) + 1
    run.artifacts[stage] = Artifact(version=version, content=content)


def validate_test_links(run: Run, plan: TestPlan):
    requirements = Requirements.model_validate(run.artifacts["requirements"].content)
    tasks = {t.id: t for t in requirements.subtasks}
    if [t.subtask_id for t in plan.tasks] != [t.id for t in requirements.subtasks]:
        raise ValueError("Test plan must cover every approved subtask in the same order")
    ids = [c.id for c in plan.cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Test case IDs must be unique")
    covered = set()
    for case in plan.cases:
        if case.subtask_id not in tasks or case.acceptance_id not in tasks[case.subtask_id].acceptance_ids:
            raise ValueError("Each test case must map to a criterion in its approved subtask")
        covered.add(case.acceptance_id)
    if covered != {a.id for a in requirements.acceptance_criteria}:
        raise ValueError("Every acceptance criterion needs a test case")
    for task in plan.tasks:
        if set(task.files) & set(tasks[task.subtask_id].files):
            raise ValueError("Approved test paths must be separate from implementation paths")
        if not any(c.subtask_id == task.subtask_id for c in plan.cases):
            raise ValueError("Every subtask needs test cases")


class Workflow:
    def __init__(self, settings: Settings, store: Store, adapter=None):
        self.settings = settings
        self.store = store
        self.adapter = adapter or DevinAdapter(settings)
        self.jobs = set()
        self.worker = None  # Initialize on the application's running event loop (also supports Python 3.9).

    def launch(self, run_id, operation):
        async def guarded():
            if self.worker is None:
                self.worker = asyncio.Lock()  # One CLI worker; subtasks are always sequential.
            async with self.worker:
                try:
                    await operation()
                except asyncio.CancelledError:
                    self.fail(
                        run_id, "Work interrupted. Inspect the workspace before resuming.", "interrupted"
                    )
                    raise
                except Exception as exc:  # noqa: BLE001 -- persist a failed background job instead of losing it
                    self.fail(run_id, str(exc))

        job = asyncio.create_task(guarded())
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)

    async def close(self):
        for job in list(self.jobs):
            job.cancel()
        if self.jobs:
            await asyncio.gather(*list(self.jobs), return_exceptions=True)

    def fail(self, run_id, message, status="blocked"):
        def change(run):
            run.status = status
            run.error = message
            run.events.append(Event(kind=status, message=message))

        self.store.mutate(run_id, change)

    def create(self, request: CreateRun):
        repo, sha, architecture = gitops.validate_repo(request.repo_path, request.architecture_path)
        if self.settings.data_dir.is_relative_to(repo):
            raise ValueError("Use a target checkout separate from TicketFlow's data directory")
        branch = gitops.git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        if branch == "HEAD":
            raise ValueError("Check out the target base branch before creating a run")
        run = Run(
            id=uuid4().hex[:12],
            ticket=request.ticket,
            repo_path=str(repo),
            architecture_path=architecture,
            base_sha=sha,
            base_branch=branch,
            reviewer=request.reviewer,
        )
        run.events.append(Event(kind="created", message="Reading Jira, code and architecture document"))
        self.store.create(run)
        self.launch(run.id, lambda: self.generate(run.id, "requirements"))
        return run

    def check_review(self, run, stage, version=None):
        if run.status != "review" or run.stage != stage:
            raise Conflict("This stage is not waiting for approval")
        if version is not None and run.artifacts[stage].version != version:
            raise Conflict("The artifact changed; review the latest version")

    def approve(self, run_id, request):
        stage = request.stage

        def change(run):
            self.check_review(run, stage, request.version)
            content = run.artifacts[stage].content
            if content.get("open_questions"):
                raise ValueError("Resolve open questions through chat before approving")
            for prior in REVIEW_STAGES[: REVIEW_STAGES.index(stage)]:
                if not approved(run, prior):
                    raise Conflict(f"Current {prior} approval is required")
            if stage == "plan":
                if gitops.git(Path(run.repo_path), "rev-parse", "HEAD") != run.base_sha:
                    raise Conflict("Target HEAD changed; create a new run against the updated checkout")
                if gitops.git(Path(run.repo_path), "status", "--porcelain"):
                    raise Conflict("Target checkout changed; restore it before authorizing execution")
            artifact = run.artifacts[stage]
            run.approvals.append(
                Approval(stage=stage, version=artifact.version, digest=digest(content), reviewer=run.reviewer)
            )
            run.events.append(Event(kind="approved", message=f"{stage.title()} v{artifact.version} approved"))
            run.stage = {"requirements": "tests", "tests": "plan", "plan": "execution"}[stage]
            run.status = "busy"
            run.error = None

        run = self.store.mutate(run_id, change, expected=request.revision)
        if run.stage == "execution":
            self.launch(run_id, lambda: self.implement(run_id))
        else:
            self.launch(run_id, lambda: self.generate(run_id, run.stage))
        return run

    def chat(self, run_id, request):
        def change(run):
            if run.status == "busy" or run.stage not in REVIEW_STAGES:
                raise Conflict("Chat revisions are available while reviewing requirements, tests or plan")
            if request.stage not in run.artifacts:
                raise ValueError("That artifact is not available yet")
            for stage in REVIEW_STAGES[REVIEW_STAGES.index(request.stage) :]:
                if stage != request.stage and stage in run.artifacts:
                    run.artifact_history.setdefault(stage, []).append(run.artifacts.pop(stage))
                for approval in run.approvals:
                    if approval.stage == stage:
                        approval.valid = False
            run.messages.append({"role": "user", "stage": request.stage, "text": request.message})
            run.stage, run.status, run.error = request.stage, "busy", None
            run.events.append(
                Event(kind="revision", message=f"Revising {request.stage}; dependent approvals invalidated")
            )

        run = self.store.mutate(run_id, change, expected=request.revision)
        self.launch(run_id, lambda: self.generate(run_id, request.stage, request.message))
        return run

    async def generate(self, run_id, stage, feedback=""):
        run = self.store.get(run_id)
        repo = Path(run.repo_path)
        if gitops.git(repo, "rev-parse", "HEAD") != run.base_sha or gitops.changed_files(repo):
            raise ValueError(
                "Target checkout changed since intake; start a new run against its current state"
            )
        result = await self.adapter.call(
            run.id,
            stage,
            prompts.build(
                stage,
                run,
                gitops.context(repo, run.architecture_path),
                feedback,
            ),
            SCHEMAS[stage],
            repo,
        )
        if gitops.changed_files(repo):
            raise ValueError("Planning unexpectedly modified the checkout; inspect it before continuing")
        if stage == "requirements" and result.architecture.path != run.architecture_path:
            raise ValueError("Requirements must reference the selected architecture document")
        if stage == "tests":
            validate_test_links(run, result)
        if stage == "plan":
            expected = [t["id"] for t in run.artifacts["requirements"].content["subtasks"]]
            if [s.subtask_id for s in result.steps] != expected:
                raise ValueError("Execution plan changed the approved subtask order")

        def change(item):
            put_artifact(item, stage, result.model_dump())
            if stage == "requirements":
                item.title = result.title
            item.status = "review"
            item.error = None
            item.messages.append({"role": "assistant", "stage": stage, "text": result.summary})
            item.events.append(Event(kind="review", message=f"{stage.title()} ready for your review"))

        self.store.mutate(run_id, change)

    def pause(self, run_id, revision):
        def change(run):
            if run.stage != "execution" or run.status != "busy":
                raise Conflict("Only running implementation can be paused")
            run.pause_requested = True
            run.events.append(
                Event(kind="pause_requested", message="Will pause at the next subtask boundary")
            )

        return self.store.mutate(run_id, change, expected=revision)

    def resume(self, run_id, revision):
        def change(run):
            if run.status not in {"paused", "blocked", "interrupted"}:
                raise Conflict("This run is not paused or blocked")
            if run.phase.startswith("publish"):
                raise Conflict("Use Create PR to reconcile interrupted publication")
            if run.stage in {"execution", "changes"} and not all(approved(run, s) for s in REVIEW_STAGES):
                raise Conflict("All current approvals are required before resuming implementation")
            run.status, run.error, run.pause_requested = "busy", None, False
            run.events.append(Event(kind="resumed", message="Explicitly resumed by user"))

        run = self.store.mutate(run_id, change, expected=revision)
        if run.stage in REVIEW_STAGES:
            self.launch(run_id, lambda: self.generate(run_id, run.stage))
        else:
            self.launch(run_id, lambda: self.implement(run_id))
        return run

    def progress(self, run_id, **values):
        def change(run):
            for key, value in values.items():
                setattr(run, key, value)

        return self.store.mutate(run_id, change)

    async def command(self, run_id, argv, label):
        run = self.store.get(run_id)
        result = await execute(argv, Path(run.workspace), self.settings.test_timeout)
        result.update({"label": label, "id": f"E{len(run.evidence) + 1}"})

        def change(item):
            item.evidence.append(result)
            item.events.append(
                Event(
                    kind="test",
                    message=f"{label}: exit {result['exit_code']}",
                    details={"evidence_id": result["id"]},
                )
            )

        self.store.mutate(run_id, change)
        return result

    async def implement(self, run_id):
        run = self.store.get(run_id)
        if not all(approved(run, stage) for stage in REVIEW_STAGES):
            raise Conflict("Execution requires three current approvals")
        req = Requirements.model_validate(run.artifacts["requirements"].content)
        tests = TestPlan.model_validate(run.artifacts["tests"].content)
        plan = ExecutionPlan.model_validate(run.artifacts["plan"].content)
        if not run.workspace:
            repo = Path(run.repo_path)
            if gitops.git(repo, "rev-parse", "HEAD") != run.base_sha or gitops.changed_files(repo):
                raise ValueError("Target checkout changed before execution")
            workspace = self.settings.data_dir / "workspaces" / run.id
            workspace.parent.mkdir(parents=True, exist_ok=True)
            branch = "codex/" + run.id
            # Record identifiers before mutating Git so interrupted setup can be reconciled.
            self.progress(run_id, workspace=str(workspace), branch=branch)
            gitops.git(repo, "worktree", "add", "-b", branch, str(workspace), run.base_sha)
        run = self.store.get(run_id)
        workspace = Path(run.workspace)
        if not workspace.is_dir():
            raise ValueError(
                "Workspace setup was interrupted. Inspect git worktree list and create a new run."
            )
        expected_head = run.checkpoints[-1]["commit"] if run.checkpoints else run.base_sha
        if gitops.git(workspace, "rev-parse", "HEAD") != expected_head:
            raise ValueError("Workspace history changed outside TicketFlow; inspect it before continuing")
        if run.phase == "baseline":
            for command in plan.regression_commands:
                result = await self.command(run_id, command, "Existing test baseline")
                if result["exit_code"]:
                    raise ValueError(
                        "Existing test baseline failed. Resolve the environment/baseline before proceeding."
                    )
            self.progress(run_id, phase="write_tests")
        while self.store.get(run_id).task_index < len(req.subtasks):
            run = self.store.get(run_id)
            if run.pause_requested and run.phase == "write_tests":
                self.progress(run_id, status="paused")
                return
            task, task_tests = req.subtasks[run.task_index], tests.tasks[run.task_index]
            allowed = task.files + task_tests.files
            gitops.ensure_scope(workspace, allowed)
            extra = {
                "subtask": task.model_dump(),
                "approved_tests": task_tests.model_dump(),
                "cases": [c.model_dump() for c in tests.cases if c.subtask_id == task.id],
            }
            if run.phase == "write_tests":
                result = await self.adapter.call(
                    run_id,
                    "write_tests",
                    prompts.build("write_tests", run, extra),
                    AgentChange,
                    workspace,
                    writable=task_tests.files,
                )
                if result.blockers:
                    raise ValueError("; ".join(result.blockers))
                if not gitops.ensure_scope(workspace, task_tests.files):
                    raise ValueError(
                        "TDD requires an actual test addition/modification before implementation"
                    )
                self.progress(run_id, phase="red")
            if self.store.get(run_id).phase == "red":
                red = await self.command(run_id, task_tests.command, f"{task.id}: RED")
                if red["exit_code"] != 1:
                    raise ValueError(
                        "RED requires behavior-test failure (exit 1), not passing tests or runner errors"
                    )
                assessment = await self.adapter.call(
                    run_id,
                    "red_assessment",
                    prompts.build(
                        "red_assessment",
                        self.store.get(run_id),
                        {**extra, "actual_failure": red},
                    ),
                    RedAssessment,
                    workspace,
                )
                case_ids = {c.id for c in tests.cases if c.subtask_id == task.id}
                if (
                    not assessment.expected_failure
                    or not assessment.case_ids
                    or not set(assessment.case_ids) <= case_ids
                ):
                    raise ValueError("RED was not an approved missing-behavior failure: " + assessment.reason)
                self.progress(
                    run_id, phase="implement", test_digests=gitops.file_digests(workspace, task_tests.files)
                )
            if self.store.get(run_id).phase == "implement":
                result = await self.adapter.call(
                    run_id,
                    "implement",
                    prompts.build(
                        "implement",
                        self.store.get(run_id),
                        {**extra, "red_evidence": self.store.get(run_id).evidence[-1]},
                    ),
                    AgentChange,
                    workspace,
                    writable=task.files,
                )
                if result.blockers:
                    raise ValueError("; ".join(result.blockers))
                self.progress(run_id, phase="green")
            if self.store.get(run_id).phase == "green":
                run = self.store.get(run_id)
                gitops.ensure_scope(workspace, allowed)
                if gitops.file_digests(workspace, task_tests.files) != run.test_digests:
                    raise ValueError(
                        "Approved RED tests changed during implementation; review the diff before proceeding"
                    )
                green = await self.command(run_id, task_tests.command, f"{task.id}: GREEN")
                if green["exit_code"]:
                    self.progress(run_id, phase="implement")
                    raise ValueError(
                        "Targeted tests failed. Inspect evidence, then Resume to let Devin fix within scope."
                    )
                self.progress(run_id, phase="checkpoint")
            if self.store.get(run_id).phase == "checkpoint":
                changed = gitops.ensure_scope(workspace, allowed)
                if not changed:
                    raise ValueError("No task changes to checkpoint")
                gitops.git(workspace, "add", "--", *changed)
                gitops.git(workspace, "commit", "-m", f"{task.id}: {task.title}")
                sha = gitops.git(workspace, "rev-parse", "HEAD")
                checkpoint = {
                    "id": f"C{run.task_index + 1}",
                    "subtask_id": task.id,
                    "commit": sha,
                    "files": changed,
                    "reason": task.description,
                }

                def checkpoint_done(item, checkpoint=checkpoint, task=task):
                    item.checkpoints.append(checkpoint)
                    item.task_index += 1
                    item.phase = "write_tests"
                    item.events.append(
                        Event(kind="checkpoint", message=f"{task.id} completed", details=checkpoint)
                    )

                self.store.mutate(run_id, checkpoint_done)
        self.progress(run_id, phase="final")
        for task_tests in tests.tasks:
            result = await self.command(
                run_id, task_tests.command, f"{task_tests.subtask_id}: final regression"
            )
            if result["exit_code"]:
                raise ValueError(
                    "A completed subtask regressed. Inspect the workspace and revise the scope in a new run."
                )
        for command in plan.regression_commands:
            result = await self.command(run_id, command, "Complete regression suite")
            if result["exit_code"]:
                raise ValueError("Complete regression suite failed; PR creation is blocked")
        self.progress(run_id, phase="verify", stage="changes")
        run = self.store.get(run_id)
        if gitops.changed_files(workspace):
            raise ValueError(
                "Tests modified tracked/untracked files after checkpoint; inspect before verification"
            )
        diff = gitops.git(workspace, "diff", "--no-ext-diff", run.base_sha, "HEAD")
        actual = {
            "summary": "Implementation is complete; acceptance verification is pending.",
            "changes": [f"{c['subtask_id']}: {c['reason']}" for c in run.checkpoints],
            "criteria": [],
            "risks": [],
            "verification_passed": False,
            "diff": diff,
            "diffstat": gitops.git(workspace, "diff", "--stat", run.base_sha, "HEAD"),
            "head_sha": gitops.git(workspace, "rev-parse", "HEAD"),
        }
        self.store.mutate(run_id, lambda item: put_artifact(item, "changes", actual))
        run = self.store.get(run_id)
        verification = await self.adapter.call(
            run_id,
            "verify",
            prompts.build(
                "verify",
                run,
                {
                    "actual_diff": diff,
                    "checkpoints": run.checkpoints,
                    "test_evidence": run.evidence,
                },
            ),
            Verification,
            workspace,
        )
        ids = [v.acceptance_id for v in verification.criteria]
        if len(ids) != len(set(ids)) or set(ids) != {a.id for a in req.acceptance_criteria}:
            raise ValueError("Verification must assess every approved acceptance criterion exactly once")
        evidence_ids = {e["id"] for e in run.evidence} | {c["id"] for c in run.checkpoints}
        if any(not set(v.evidence) <= evidence_ids for v in verification.criteria):
            raise ValueError("Verification cited evidence that does not exist")
        for criterion in verification.criteria:
            if criterion.status != "verified":
                continue
            for task in req.subtasks:
                if criterion.acceptance_id not in task.acceptance_ids:
                    continue
                checkpoint_ids = {c["id"] for c in run.checkpoints if c["subtask_id"] == task.id}
                passing_ids = {
                    e["id"]
                    for e in run.evidence
                    if e["label"] == f"{task.id}: final regression" and e["exit_code"] == 0
                }
                cited = set(criterion.evidence)
                if not cited & checkpoint_ids or not cited & passing_ids:
                    raise ValueError(
                        f"{criterion.acceptance_id} needs checkpoint and passing final-test evidence for {task.id}"
                    )
        content = {
            **verification.model_dump(),
            "verification_passed": all(v.status == "verified" for v in verification.criteria),
            "diff": diff,
            "diffstat": gitops.git(workspace, "diff", "--stat", run.base_sha, "HEAD"),
            "head_sha": gitops.git(workspace, "rev-parse", "HEAD"),
        }

        def change(item):
            put_artifact(item, "changes", content)
            item.status = "review"
            item.events.append(
                Event(kind="verified", message="Actual changes and criterion evidence ready for review")
            )

        self.store.mutate(run_id, change)
        if any(v.status != "verified" for v in verification.criteria):
            raise ValueError(
                "Some acceptance criteria failed or require manual verification. PR creation is blocked."
            )

    def publish(self, run_id, revision):
        def change(run):
            if run.stage != "changes" or run.status == "busy" or "changes" not in run.artifacts:
                raise Conflict("Actual changes must be available for review before publication")
            if not all(approved(run, s) for s in REVIEW_STAGES):
                raise Conflict("All current approvals are required")
            report = run.artifacts["changes"].content
            if not report.get("verification_passed"):
                raise ValueError("Acceptance verification must finish successfully before publication")
            if any(c["status"] != "verified" for c in report["criteria"]):
                raise ValueError("All acceptance criteria must be verified")
            workspace = Path(run.workspace)
            if (
                gitops.changed_files(workspace)
                or gitops.git(workspace, "rev-parse", "HEAD") != report["head_sha"]
            ):
                raise Conflict("Workspace changed after verification; publication is blocked")
            run.status, run.error = "busy", None
            run.phase = "publish_pr" if "pr" not in run.artifacts else "publish_jira"

        run = self.store.mutate(run_id, change, expected=revision)
        self.launch(run_id, lambda: self.publish_work(run_id))
        return run

    async def publish_work(self, run_id):
        run = self.store.get(run_id)
        extra = {
            "branch": run.branch,
            "base_branch": run.base_branch,
            "idempotency_marker": f"ticketflow:{run.id}",
            "checkpoints": run.checkpoints,
            "test_evidence": run.evidence,
        }
        if "pr" not in run.artifacts:
            pr = await self.adapter.call(
                run_id,
                "publish_pr",
                prompts.build("publish_pr", run, extra),
                PullRequest,
                Path(run.workspace),
                publish=True,
            )
            self.store.mutate(run_id, lambda item: put_artifact(item, "pr", pr.model_dump()))
            self.progress(run_id, phase="publish_jira")
        run = self.store.get(run_id)
        result = await self.adapter.call(
            run_id,
            "publish_jira",
            prompts.build("publish_jira", run, extra),
            Publication,
            Path(run.workspace),
            publish=True,
        )
        if result.pr_url != run.artifacts["pr"].content["pr_url"]:
            raise ValueError("Jira publication returned a different PR URL")

        def done(item):
            put_artifact(item, "publication", result.model_dump())
            item.stage, item.status, item.phase = "done", "done", "done"
            item.events.append(
                Event(kind="published", message="PR created and Jira updated", details=result.model_dump())
            )

        self.store.mutate(run_id, done)
