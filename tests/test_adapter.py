import asyncio
import json
import sys

import pytest
from agentflow.config import Settings
from agentflow.devin import DevinAdapter, parse_json
from agentflow.models import AgentChange
from agentflow.process import execute


def test_parse_nested_result_without_selecting_an_inner_object():
    value = {"summary": "hello", "nested": {"id": "real"}}
    assert parse_json(json.dumps(value)) == value
    assert parse_json("CLI progress\n```json\n" + json.dumps(value) + "\n```\nDone") == value
    assert parse_json("CLI progress\n" + json.dumps(value) + "\nDone") == value
    with pytest.raises(ValueError):
        parse_json("No structured result")


def test_missing_devin_is_an_actionable_error_not_demo_data(tmp_path):
    adapter = DevinAdapter(Settings(data_dir=tmp_path, devin_bin="missing-devin-executable"))
    assert not adapter.health()["available"]
    with pytest.raises(ValueError, match="Install/authenticate"):
        asyncio.run(adapter.call("run1", "tests", "prompt", AgentChange, tmp_path))


def test_adapter_invokes_executable_with_files_and_saves_transcript(tmp_path):
    executable = tmp_path / "test-cli"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, sys\n"
        "args=sys.argv\n"
        "assert '--print' in args and '--prompt-file' in args\n"
        "config=json.loads(pathlib.Path(args[args.index('--config')+1]).read_text())\n"
        "assert 'exec' in config['permissions']['deny']\n"
        "assert 'edit' in config['permissions']['deny']\n"
        "assert config['subagents_enabled'] is False\n"
        "print(json.dumps({'summary':'Real child process', 'changes':['read only'], 'blockers':[]}))\n"
    )
    executable.chmod(0o755)
    adapter = DevinAdapter(Settings(data_dir=tmp_path / "data", devin_bin=str(executable)))
    result = asyncio.run(adapter.call("run1", "tests", "Read tests", AgentChange, tmp_path))
    assert result.summary == "Real child process"
    assert len(list((tmp_path / "data/runs/run1/calls").glob("*/transcript.json"))) == 1


def test_timeout_stops_the_child_process(tmp_path):
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(execute([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path, 0.05))
