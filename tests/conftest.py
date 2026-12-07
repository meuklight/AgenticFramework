import sys

import pytest
from agentflow.gitops import git


@pytest.fixture
def target(tmp_path):
    repo = tmp_path / "target"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Workflow Tests")
    git(repo, "config", "user.email", "workflow-tests@example.invalid")
    (repo / "architecture.md").write_text(
        "Business rules live in calculator.py. Preserve existing defaults.\n"
    )
    (repo / ".gitignore").write_text("__pycache__/\n")
    (repo / "calculator.py").write_text("def discount(total, enabled=False):\n    return total\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_existing.py").write_text(
        "import unittest\nfrom calculator import discount\n"
        "class Existing(unittest.TestCase):\n"
        "    def test_default(self):\n        self.assertEqual(discount(100), 100)\n"
    )
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Existing behavior")
    return repo


def requirements():
    return {
        "title": "Flag-controlled discount",
        "summary": "Preserve defaults and apply the approved discount.",
        "acceptance_criteria": [
            {"id": "AC1", "description": "Enabled flag applies 10% discount", "sources": ["TEST-1"]},
            {
                "id": "AC2",
                "description": "Discounted total never falls below zero",
                "sources": ["TEST-1 comment"],
            },
        ],
        "sources": ["TEST-1"],
        "assumptions": [],
        "open_questions": [],
        "qa_test_cases": [],
        "architecture": {
            "path": "architecture.md",
            "summary": "Business logic in calculator.py",
            "constraints": ["Preserve defaults"],
            "discrepancies": [],
        },
        "subtasks": [
            {
                "id": "T1",
                "title": "Apply discount",
                "description": "Add flag-controlled discount",
                "acceptance_ids": ["AC1"],
                "files": ["calculator.py"],
                "depends_on": [],
            },
            {
                "id": "T2",
                "title": "Clamp negative totals",
                "description": "Prevent negative discounted totals",
                "acceptance_ids": ["AC2"],
                "files": ["calculator.py"],
                "depends_on": ["T1"],
            },
        ],
    }


def test_plan():
    return {
        "summary": "Cover flag behavior and lower bound",
        "open_questions": [],
        "cases": [
            {
                "id": "TC1",
                "subtask_id": "T1",
                "acceptance_id": "AC1",
                "scenario": "Flag enabled",
                "expected_result": "100 becomes 90",
                "source": "TEST-1",
            },
            {
                "id": "TC2",
                "subtask_id": "T2",
                "acceptance_id": "AC2",
                "scenario": "Negative total",
                "expected_result": "Returns zero",
                "source": "TEST-1 comment",
            },
        ],
        "tasks": [
            {
                "subtask_id": f"T{i}",
                "files": [f"tests/test_task{i}.py"],
                "command": [
                    sys.executable,
                    "-m",
                    "unittest",
                    "discover",
                    "-s",
                    "tests",
                    "-p",
                    f"test_task{i}.py",
                ],
                "changes": f"Add behavior assertions for AC{i}",
            }
            for i in [1, 2]
        ],
    }


def execution_plan():
    return {
        "summary": "Implement sequentially using TDD",
        "risks": [],
        "steps": [
            {"subtask_id": f"T{i}", "approach": f"Implement AC{i} in calculator.py", "risks": []}
            for i in [1, 2]
        ],
        "regression_commands": [[sys.executable, "-m", "unittest", "discover", "-s", "tests"]],
    }
