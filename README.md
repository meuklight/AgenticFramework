# TicketFlow

An interactive Jira-to-PR agent using your **real local Devin CLI**, its existing Atlassian/GitHub integrations,
React + **A2UI**, and repository-local SQLite. All subtasks execute sequentially.

```text
Jira + code + architecture.md
  → requirements & subtasks → YOUR APPROVAL
  → test cases             → YOUR APPROVAL
  → complete plan          → YOUR EXECUTION APPROVAL
  → sequential TDD → actual changes + reasons + evidence
  → Create PR → Jira update
```

You review all three gates yourself. There is no separate QA account in this version. Existing QA cases from Jira
are inputs to test design when the configured integration can access them. This application has no demo/mock mode.

## Quick start on your Devin machine

Requirements: Python 3.9+ (3.12 recommended), Node 22.12 / 24+ (Node 24 recommended), npm, Git, and an authenticated Devin CLI on PATH.
The target project must have its own dependencies/test environment available on the host.

```bash
git clone https://github.com/meuklight/AgenticFramework.git
cd AgenticFramework
cp .env.example .env
make setup
```

Authenticate/configure Devin using your existing setup:

```bash
devin auth login
devin mcp list
```

1. Edit `.env`: set `DEVIN_BIN` if needed, and **exact** read-only and publication MCP tool names.
2. Open Devin interactively once in your target repository to establish workspace trust and confirm tool access.
3. Ensure Git `user.name` / `user.email` are configured for local checkpoint commits.
4. Start TicketFlow:

```bash
make dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).
For a built frontend served by Python on port 8000, use `make start` instead.

Start a run with a Jira key/URL, a **clean target Git checkout with an existing commit**, and the path to its
architecture document (default `architecture.md`). The target checkout must be separate from TicketFlow's data tree.
TicketFlow reads the code/document, prepares reviewable artifacts, and waits at each gate. Chat revises the selected
document and invalidates dependent approvals. After execution, inspect the full diff, task checkpoints, test logs and
criterion evidence before clicking **Create PR & update Jira**. PRs are drafts; the agent never merges/deploys.

## Connect your actual tools

Tool names vary by MCP server and installation. Do not paste example tool names as if they were verified. Inspect
the tool catalog available to your authenticated Devin CLI and copy its exact `mcp__server__tool` names into `.env`:

```dotenv
DEVIN_BIN=devin
DEVIN_READ_TOOLS=["mcp__your_server__actual_read_tool"]
DEVIN_PUBLISH_TOOLS=["mcp__your_server__actual_pr_tool","mcp__your_server__actual_jira_comment_tool"]
```

Those names illustrate the format only. Configure all required read/search/discovery tools for Jira, comments,
Confluence/attachments and GitHub PR lookup. For deferred-tool catalogs, include the necessary **read-only** discovery
and execution functions. Keep write/create/update tools out of `DEVIN_READ_TOOLS`. Publication needs tools for
finding/creating the PR and finding/adding/updating the Jira comment. Existing MCP server/auth settings stay with Devin.
Empty tool arrays intentionally grant no external integration access and block intake/publication with setup guidance.

Use user-wide MCP connections (`~/.config/devin/mcp_config.json`) when possible so the same integrations are
available in the execution worktree. Committed project MCP settings travel with Git; gitignored project-local
settings do not. Move those connection definitions to user scope before a run if publication needs them. TicketFlow
does not copy credential files into worktrees.

The adapter invokes documented `--print`, `--prompt-file`, `--config`, `--permission-mode normal` and optional `--model`.
It requests a schema-shaped JSON response and validates it; there is no assumed `--output-format`/JSON-schema CLI flag.
Your installed CLI must support these flags. Configuration and prompts live under `data/runs/<id>/calls/`; CLI errors,
authentication problems, invalid output and permission prompts are reported rather than replaced with invented results.
Noninteractive permission prompts may fail; adjust exact tool grants and retry after inspecting the transcript.
Application-created execution worktrees use `--respect-workspace-trust false` only after execution approval.

## TDD and change control

- The backend runs approved commands as argument arrays, without shell interpolation.
- Existing regression tests establish the baseline before changes. Resolve baseline/environment failures first.
- For each task: Devin writes approved test files → backend runs RED → checks the failure demonstrates missing
  behavior → Devin changes approved source files → backend runs GREEN → local Git checkpoint.
- RED tests are frozen during implementation. Out-of-scope files or changed assertions block progress.
- Execution stops on failure. **Inspect & resume** retries the current phase; it does not silently skip a failed task.
- **Pause after subtask** saves the checkpoint boundary. Server restarts mark in-flight work interrupted and require
  explicit resume. Scope changes during execution require a new reviewed run; completed/partial worktrees are retained.
- After all tasks, every targeted command and the regression suite run again. Verification maps each criterion to
  recorded evidence. Manual-required/failed criteria block PR creation.
- Publishing checks verified HEAD and a clean worktree. PR and Jira calls are separate, persisted stages. If interrupted,
  inspect external systems and use **Reconcile publication**; prompts instruct branch/run-marker lookup before writes.

## Local data and Docker

SQLite is embedded; it needs no database server/container. Everything is in gitignored `data/`: database, CLI logs
and worktrees. Keep that directory private: ticket content and source context may appear in transcripts.

Run the Python backend/adapter on the host so it can use the locally installed Devin binary, authentication and
project environments. An optional Docker Compose setup runs just the UI:

```bash
# Terminal 1: host API, reachable by the optional UI container
.venv/bin/python -m uvicorn agentflow.api:create_app --factory --host 0.0.0.0 --port 8000
# Terminal 2
docker compose up --build
```

Open port 5173 on localhost. Use this optional host bind on a trusted development machine; the default `make dev`
binds both services to loopback. Containerizing a macOS host CLI by mounting its executable into Linux will not work;
there is no hidden CLI proxy or extra database service. The normal host setup is the simplest option.

## Checks

```bash
make test
make lint
make build
```

Backend tests exercise real temporary Git worktrees and real test-command failures/passes, with scripted worker
responses confined to the test suite. The frontend test uses the actual A2UI message processor/React renderer and
checks data binding plus versioned approval dispatch. Live Devin/Jira/GitHub access must be smoke-tested on the
authenticated machine; those integrations cannot be verified where Devin is not installed.

Known dependency limitation: the pinned official A2UI packages currently depend on Zod 3, which npm reports under
GHSA-mrhx-c7xc-m3w5 (oversized collection validation). No compatible upstream fix was offered during setup. The
application uses a small fixed local review catalog, but this advisory still remains in `npm audit`; review upstream
updates before exposing the service beyond a local development machine.

See [architecture.md](architecture.md) for module boundaries and recovery/permission limitations. Official references:
[A2UI client integration](https://a2ui.org/guides/client-integration/),
[Devin commands](https://docs.devin.ai/cli/reference/commands),
[Devin permissions](https://docs.devin.ai/cli/reference/permissions).
