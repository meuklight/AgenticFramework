from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: ROOT / "data")
    devin_bin: str = "devin"
    model: str = ""
    devin_timeout: int = 900
    test_timeout: int = 600
    read_tools: list[str] = field(default_factory=list)
    publish_tools: list[str] = field(default_factory=list)

    @classmethod
    def from_env(cls):
        load_dotenv(ROOT / ".env")
        return cls(
            data_dir=Path(os.getenv("DATA_DIR", str(ROOT / "data"))).expanduser().resolve(),
            devin_bin=os.getenv("DEVIN_BIN", "devin"),
            model=os.getenv("DEVIN_MODEL", ""),
            devin_timeout=int(os.getenv("DEVIN_TIMEOUT_SECONDS", "900")),
            test_timeout=int(os.getenv("TEST_TIMEOUT_SECONDS", "600")),
            read_tools=cls.tools("DEVIN_READ_TOOLS"),
            publish_tools=cls.tools("DEVIN_PUBLISH_TOOLS"),
        )

    @staticmethod
    def tools(name):
        values = json.loads(os.getenv(name, "[]"))
        if not isinstance(values, list) or any(
            not isinstance(v, str) or not v.startswith("mcp__") or "*" in v for v in values
        ):
            raise ValueError(f"{name} must be a JSON array of exact mcp__server__tool names")
        return values
