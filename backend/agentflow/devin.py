"""Real Devin CLI integration. No application mock/demo transport."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel

from .config import Settings
from .process import execute


def parse_json(output: str) -> dict:
    candidates = [output.strip(), *reversed(re.findall(r"```(?:json)?\s*([\s\S]*?)```", output))]
    for candidate in candidates:
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue
    decoder = json.JSONDecoder()
    objects = []
    index = 0
    while index < len(output):
        if output[index] == "{":
            try:
                value, end = decoder.raw_decode(output[index:])
                if isinstance(value, dict):
                    objects.append(value)
                index += end
                continue
            except json.JSONDecodeError:
                pass
        index += 1
    if objects:
        return objects[-1]
    raise ValueError("Devin did not return a JSON object. Inspect the saved CLI transcript.")


class DevinAdapter:
    def __init__(self, settings: Settings):
        self.settings = settings

    def health(self):
        executable = shutil.which(self.settings.devin_bin)
        return {
            "available": bool(executable),
            "executable": executable,
            "read_tools": self.settings.read_tools,
            "publish_tools": self.settings.publish_tools,
            "message": "CLI found; authentication and tool access are checked on the first call."
            if executable
            else "Install/authenticate Devin CLI, or set DEVIN_BIN to its executable path.",
        }

    async def call(
        self,
        run_id: str,
        stage: str,
        prompt: str,
        schema: type[BaseModel],
        repo: Path,
        writable: list[str] | None = None,
        publish=False,
    ) -> BaseModel:
        if not self.health()["available"]:
            raise ValueError(self.health()["message"])
        if stage == "requirements" and not self.settings.read_tools:
            raise ValueError(
                "Configure DEVIN_READ_TOOLS with your actual Jira/Confluence read-only MCP tools."
            )
        if publish and not self.settings.publish_tools:
            raise ValueError("Configure DEVIN_PUBLISH_TOOLS before publishing a PR or posting to Jira.")
        folder = self.settings.data_dir / "runs" / run_id / "calls" / (stage + "-" + uuid4().hex[:8])
        folder.mkdir(parents=True)
        tools = self.settings.read_tools + (self.settings.publish_tools if publish else [])
        permissions = {"allow": ["read", "grep", "glob", *tools], "deny": [], "ask": ["mcp__*"]}
        if writable:
            permissions["allow"].extend(f"Write({repo / name})" for name in writable)
            # Explicitly protect all existing files outside this phase's approved set.
            from .gitops import git

            protected = set(git(repo, "ls-files").splitlines()) - set(writable)
            permissions["deny"].extend(f"Write({repo / name})" for name in sorted(protected))
            permissions["deny"].extend(
                ["exec", "Write(**/.git/**)", "Write(**/.devin/**)", "Write(**/.env*)"]
            )
        else:
            permissions["deny"].extend(["edit", "Write(**)"])
            if publish:
                permissions["ask"].append("exec")
                permissions["allow"].extend(
                    [
                        "Exec(git push)",
                        "Exec(git status)",
                        "Exec(git log)",
                        "Exec(git diff)",
                        "Exec(git rev-parse)",
                        "Exec(git remote)",
                    ]
                )
            else:
                permissions["deny"].append("exec")
        config_file = folder / "permissions.json"
        config_file.write_text(json.dumps({"permissions": permissions, "subagents_enabled": False}, indent=2))
        prompt_file = folder / "prompt.txt"
        prompt_file.write_text(
            prompt
            + "\n\nReturn ONLY one JSON object matching this schema:\n"
            + json.dumps(schema.model_json_schema(), indent=2)
        )
        command = [
            self.settings.devin_bin,
            "--print",
            "--prompt-file",
            str(prompt_file),
            "--config",
            str(config_file),
            "--permission-mode",
            "normal",
        ]
        if self.settings.model:
            command.extend(["--model", self.settings.model])
        # These are worktrees created by this application only after execution approval.
        if repo.is_relative_to(self.settings.data_dir / "workspaces"):
            command.extend(["--respect-workspace-trust", "false"])
        try:
            result = await execute(command, repo, self.settings.devin_timeout)
        except asyncio.TimeoutError as exc:
            (folder / "error.txt").write_text("CLI timed out; inspect workspace before retrying.")
            raise ValueError(f"Devin timed out after {self.settings.devin_timeout}s. Logs: {folder}") from exc
        (folder / "transcript.json").write_text(json.dumps(result, indent=2))
        if result["exit_code"]:
            raise ValueError(f"Devin exited {result['exit_code']}. {result['stderr'][-1500:]} Logs: {folder}")
        parsed = schema.model_validate(parse_json(result["stdout"]))
        (folder / "result.json").write_text(parsed.model_dump_json(indent=2))
        return parsed
