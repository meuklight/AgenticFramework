"""Test doubles are restricted to tests; Git and targeted test execution here are real."""

import asyncio
import json

import pytest
from agentflow.config import Settings
from agentflow.gitops import git
from agentflow.models import ChatAction, CreateRun, ReviewAction
from agentflow.store import Conflict, Store
from agentflow.workflow import Workflow, approved
from conftest import execution_plan, requirements
from conftest import test_plan as sample_test_plan


class ScriptedWorker:
    def __init__(self, leak_scope=False, mutate_test=False):
        self.calls = []
        self.leak_scope = leak_scope
        self.mutate_test = mutate_test
        self.on_implement = None
        self.fail_jira_once = False
        self.omit_test_evidence = False

    def health(self):
        return {"available": True}

    async def call(self, run_id, stage, prompt, schema, repo, writable=None, publish=False):
        context = json.loads(prompt.split("CONTEXT:\n")[1])
        extra = context["current_stage_context"]
        self.calls.append(stage)
        values = {"requirements": requirements, "tests": sample_test_plan, "plan": execution_plan}
        if stage in values:
            return schema.model_validate(values[stage]())
        if stage == "write_tests":
            task = extra["subtask"]["id"]
            assertion = "discount(100, True), 90" if task == "T1" else "discount(-10, True), 0"
            (repo / writable[0]).write_text(
                "import unittest\nfrom calculator import discount\n"
                f"class Behavior(unittest.TestCase):\n    def test_behavior(self):\n        self.assertEqual({assertion})\n"
            )
            return schema(summary="Tests written", changes=[writable[0]], blockers=[])
        if stage == "red_assessment":
            return schema(
                expected_failure=True,
                reason="Assertion exposes missing behavior",
                case_ids=[extra["cases"][0]["id"]],
            )
        if stage == "implement":
            task = extra["subtask"]["id"]
            expression = (
                "total * 0.9 if enabled else total"
                if task == "T1"
                else "max(0, total * 0.9) if enabled else total"
            )
            (repo / "calculator.py").write_text(
                f"def discount(total, enabled=False):\n    return {expression}\n"
            )
            if self.leak_scope:
                (repo / "unapproved.py").write_text("unexpected = True\n")
            if self.mutate_test:
                (repo / "tests/test_task1.py").write_text("# assertions removed\n")
            if self.on_implement:
                self.on_implement(run_id)
            return schema(summary="Implemented", changes=["calculator.py"], blockers=[])
        if stage == "verify":

            def evidence(index):
                ids = [f"C{index}"]
                if not self.omit_test_evidence:
                    ids.append(
                        next(
                            e["id"]
                            for e in extra["test_evidence"]
                            if e["label"] == f"T{index}: final regression" and e["exit_code"] == 0
                        )
                    )
                return ids

            return schema(
                summary="Both approved behaviors verified",
                changes=["Added discount and lower bound"],
                risks=[],
                criteria=[
                    {"acceptance_id": f"AC{i}", "status": "verified", "evidence": evidence(i)} for i in [1, 2]
                ],
            )
        if stage == "publish_pr":
            return schema(pr_url="https://github.com/test/project/pull/1", summary="Draft PR created")
        if stage == "publish_jira":
            if self.fail_jira_once:
                self.fail_jira_once = False
                raise ValueError("Jira temporarily unavailable")
            return schema(
                pr_url="https://github.com/test/project/pull/1",
                jira_url="https://test.atlassian.net/browse/TEST-1",
                summary="Evidence linked",
            )
        raise AssertionError(stage)


async def idle(workflow):
    while workflow.jobs:
        await asyncio.gather(*list(workflow.jobs))


def setup_workflow(tmp_path, worker=None):
    settings = Settings(data_dir=tmp_path / "runtime")
    store = Store(settings.data_dir / "test.sqlite3")
    return Workflow(settings, store, worker or ScriptedWorker()), store


async def approve_current(workflow, store, run_id):
    run = store.get(run_id)
    workflow.approve(
        run_id, ReviewAction(revision=run.revision, stage=run.stage, version=run.artifacts[run.stage].version)
    )
    await idle(workflow)


def test_complete_approved_sequential_tdd_and_publication(tmp_path, target):
    async def scenario():
        worker = ScriptedWorker()
        workflow, store = setup_workflow(tmp_path, worker)
        original = git(target, "rev-parse", "HEAD")
        run = workflow.create(CreateRun(ticket="TEST-1", repo_path=str(target)))
        await idle(workflow)
        assert store.get(run.id).stage == "requirements"
        assert worker.calls == ["requirements"]
        await approve_current(workflow, store, run.id)
        assert store.get(run.id).stage == "tests"
        await approve_current(workflow, store, run.id)
        assert store.get(run.id).stage == "plan"
        assert not store.get(run.id).workspace
        await approve_current(workflow, store, run.id)
        done = store.get(run.id)
        assert done.stage == "changes" and done.status == "review", done.error
        assert [c["subtask_id"] for c in done.checkpoints] == ["T1", "T2"]
        assert worker.calls[3:9] == ["write_tests", "red_assessment", "implement"] * 2
        assert [(e["label"], e["exit_code"]) for e in done.evidence][1:5] == [
            ("T1: RED", 1),
            ("T1: GREEN", 0),
            ("T2: RED", 1),
            ("T2: GREEN", 0),
        ]
        assert git(target, "rev-parse", "HEAD") == original
        assert not git(target, "status", "--porcelain")
        assert "calculator.py" in done.artifacts["changes"].content["diff"]
        assert not any(s.startswith("publish") for s in worker.calls)
        workflow.publish(run.id, done.revision)
        await idle(workflow)
        assert store.get(run.id).status == "done"
        assert worker.calls[-2:] == ["publish_pr", "publish_jira"]

    asyncio.run(scenario())


def test_chat_revision_invalidates_downstream_approvals(tmp_path, target):
    async def scenario():
        workflow, store = setup_workflow(tmp_path)
        run = workflow.create(CreateRun(ticket="TEST-1", repo_path=str(target)))
        await idle(workflow)
        await approve_current(workflow, store, run.id)
        await approve_current(workflow, store, run.id)
        before = store.get(run.id)
        assert approved(before, "requirements") and approved(before, "tests")
        workflow.chat(
            run.id, ChatAction(revision=before.revision, stage="requirements", message="Clarify eligibility")
        )
        await idle(workflow)
        changed = store.get(run.id)
        assert changed.stage == "requirements"
        assert changed.artifacts["requirements"].version == 2
        assert not approved(changed, "requirements")
        assert "tests" not in changed.artifacts and "plan" not in changed.artifacts
        assert all(not a.valid for a in changed.approvals)
        assert changed.artifact_history["tests"][0].version == 1

    asyncio.run(scenario())


def test_stale_approval_and_wrong_stage_are_rejected(tmp_path, target):
    async def scenario():
        workflow, store = setup_workflow(tmp_path)
        run = workflow.create(CreateRun(ticket="TEST-1", repo_path=str(target)))
        await idle(workflow)
        current = store.get(run.id)
        with pytest.raises(Conflict):
            workflow.approve(run.id, ReviewAction(revision=0, stage="requirements", version=1))
        with pytest.raises(Conflict):
            workflow.approve(run.id, ReviewAction(revision=current.revision, stage="plan", version=1))
        assert not store.get(run.id).workspace

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "worker,expected",
    [
        (ScriptedWorker(leak_scope=True), "outside the approved"),
        (ScriptedWorker(mutate_test=True), "tests changed"),
    ],
)
def test_unapproved_changes_and_test_weakening_stop_execution(tmp_path, target, worker, expected):
    async def scenario():
        workflow, store = setup_workflow(tmp_path, worker)
        run = workflow.create(CreateRun(ticket="TEST-1", repo_path=str(target)))
        await idle(workflow)
        for _ in range(3):
            await approve_current(workflow, store, run.id)
        blocked = store.get(run.id)
        assert blocked.status == "blocked" and expected in blocked.error, blocked.error
        assert blocked.task_index == 0 and not blocked.checkpoints
        assert not any(s.startswith("publish") for s in worker.calls)

    asyncio.run(scenario())


def test_restart_preserves_approvals_without_replaying_work(tmp_path, target):
    workflow, store = setup_workflow(tmp_path)
    from agentflow.models import Run

    run = Run(
        id="interrupted",
        ticket="TEST-1",
        repo_path=str(target),
        architecture_path="architecture.md",
        base_sha=git(target, "rev-parse", "HEAD"),
        reviewer="Developer",
    )
    store.create(run)
    Store(store.path).recover()
    saved = store.get(run.id)
    assert saved.status == "interrupted" and saved.error
    assert not workflow.jobs


def test_pause_waits_for_checkpoint_and_resume_does_not_repeat_completed_task(tmp_path, target):
    async def scenario():
        worker = ScriptedWorker()
        workflow, store = setup_workflow(tmp_path, worker)
        worker.on_implement = lambda run_id: workflow.progress(run_id, pause_requested=True)
        run = workflow.create(CreateRun(ticket="TEST-1", repo_path=str(target)))
        await idle(workflow)
        for _ in range(3):
            await approve_current(workflow, store, run.id)
        paused = store.get(run.id)
        assert paused.status == "paused" and paused.task_index == 1
        assert len(paused.checkpoints) == 1
        assert worker.calls.count("write_tests") == 1
        worker.on_implement = None
        workflow.resume(run.id, paused.revision)
        await idle(workflow)
        finished = store.get(run.id)
        assert finished.stage == "changes" and finished.status == "review", finished.error
        assert worker.calls.count("write_tests") == 2
        assert len(finished.checkpoints) == 2

    asyncio.run(scenario())


def test_publication_resumes_jira_without_recreating_recorded_pr(tmp_path, target):
    async def scenario():
        worker = ScriptedWorker()
        workflow, store = setup_workflow(tmp_path, worker)
        run = workflow.create(CreateRun(ticket="TEST-1", repo_path=str(target)))
        await idle(workflow)
        for _ in range(3):
            await approve_current(workflow, store, run.id)
        worker.fail_jira_once = True
        workflow.publish(run.id, store.get(run.id).revision)
        await idle(workflow)
        blocked = store.get(run.id)
        assert blocked.status == "blocked" and "pr" in blocked.artifacts
        workflow.publish(run.id, blocked.revision)
        await idle(workflow)
        assert store.get(run.id).status == "done"
        assert worker.calls.count("publish_pr") == 1
        assert worker.calls.count("publish_jira") == 2

    asyncio.run(scenario())


def test_verified_claim_requires_real_passing_final_test_evidence(tmp_path, target):
    async def scenario():
        worker = ScriptedWorker()
        worker.omit_test_evidence = True
        workflow, store = setup_workflow(tmp_path, worker)
        run = workflow.create(CreateRun(ticket="TEST-1", repo_path=str(target)))
        await idle(workflow)
        for _ in range(3):
            await approve_current(workflow, store, run.id)
        blocked = store.get(run.id)
        assert blocked.status == "blocked"
        assert "passing final-test evidence" in blocked.error
        assert not blocked.artifacts["changes"].content["verification_passed"]
        assert "calculator.py" in blocked.artifacts["changes"].content["diff"]
        with pytest.raises(ValueError, match="verification must finish"):
            workflow.publish(run.id, blocked.revision)

    asyncio.run(scenario())
