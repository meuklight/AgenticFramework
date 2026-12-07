# TicketFlow architecture

TicketFlow is a local single-user workflow for turning Jira requirements into a reviewed PR using the user's
existing Devin CLI integrations. It runs one Python service, one React UI and an embedded SQLite database.

## Boundaries

- `backend/agentflow/api.py`: loopback-only HTTP API and built frontend hosting. Validates review actions.
- `models.py`: versioned artifact, approval, subtask and evidence contracts. Every acceptance criterion maps to a task.
- `store.py`: SQLite persistence, optimistic run revisions, artifact history and restart recovery.
- `workflow.py`: three approval gates, one CLI worker, sequential TDD, test evidence and publication states.
- `devin.py`: actual noninteractive CLI calls using prompt/config files, timeouts, cancellation and validated JSON.
- `prompts.py`: stage-specific responsibilities, approved context and source-grounded outputs.
- `gitops.py`: clean-checkout checks, isolated worktrees, file-scope checks and checkpoint commits.
- `a2ui.py`: declarative A2UI v1 review messages, using the `urn:ticketflow:review:1` catalog.
- `frontend/src/review.tsx`: the official A2UI React renderer, message processor, data binding, custom review catalog
  and action round-trip. React owns navigation, chat, setup and execution evidence.

## Workflow invariants

1. The user approves requirements/subtasks, test cases, then the complete execution plan.
2. Approvals bind an artifact version and content digest. Upstream chat revisions invalidate dependent approvals.
3. Read stages inspect both the actual checkout and the selected architecture document; no implementation is requested.
4. Execution requires all three current approvals and an unchanged, clean source checkout.
5. One subtask is active. Tests are added first; the backend observes a behavioral RED failure, then runs GREEN.
6. Implementation cannot weaken the recorded RED tests. Changed files must belong to the active approved task.
7. Git checkpoints capture completed tasks. Final targeted and regression checks must pass and all criteria must be
   verified before publication. Expected historical RED failures remain visible as TDD evidence.
8. PR publication starts after the user inspects actual changes and clicks Create PR. PR result persistence precedes
   Jira posting. Reconciliation uses the branch and run-ID marker; interrupted publication is never replayed on startup.

## Local state and limitations

`data/ticketflow.sqlite3` stores runs, artifacts/history, conversations, approvals and evidence. `data/runs/` holds
CLI prompts, results and transcripts. `data/workspaces/` holds Git worktrees. These are gitignored and remain local.
Do not remove a worktree directory manually: first inspect it, then use `git worktree remove` from the target repository.

The backend and adapter run as the local authenticated Devin user. Start a single Uvicorn worker. A process-level
worker lock serializes calls; SQLite revisions reject stale actions. This is a hackathon/local tool, not a shared
authenticated service. A reviewer's entered name is an audit label, not identity verification.

Devin's generated tool permission profiles are defense in depth, not an OS sandbox. Review the CLI version's
permission behavior, configured read-tool list and existing organization settings before connecting a repository.
Planning denies local edits/exec; write stages request only approved paths and deny exec. Scope checks detect
unexpected files after the call; they cannot undo an external action performed by a misconfigured MCP tool.

CLI protocol/authentication, provider tool names, network access, project dependencies, Git identity and target test
commands are machine-specific. Failures remain visible and block advancement. Resume retries the current stage only
after explicit user action. A crash between a Git commit and checkpoint persistence is blocked for manual inspection.
Missing-behavior failures use exit code 1 plus a read-only semantic assessment; runners using another convention need
an adapter change. Unverified/manual-only acceptance criteria block PR publication in this first version.

User-wide MCP connections remain available in execution worktrees; uncommitted project-local MCP settings are not
copied. Configure those connections at user scope when they are needed for execution/publication.
