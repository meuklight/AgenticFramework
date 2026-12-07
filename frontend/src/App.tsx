import { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, ArrowDown, ArrowRight, BookOpen, Check, ChevronRight, Circle, Command,
  ExternalLink, GitBranch, GitPullRequest, Layers3, Loader2, MessageSquare, Pause,
  Play, Plus, Send, Settings2, ShieldCheck, Terminal, X } from 'lucide-react';
import { api, type Health, type Run, type RunSummary, type Stage } from './types';
import { ReviewSurface } from './review';

const STAGES: {id: Stage; name: string; short: string}[] = [
  {id: 'requirements', name: 'Requirements & subtasks', short: 'Requirements'},
  {id: 'tests', name: 'Test cases', short: 'Tests'},
  {id: 'plan', name: 'Complete plan', short: 'Plan'},
  {id: 'execution', name: 'Sequential implementation', short: 'Implement'},
  {id: 'changes', name: 'Actual changes', short: 'Changes'},
  {id: 'done', name: 'Pull request', short: 'PR'},
];
const reviewStages = ['requirements', 'tests', 'plan'];

function Status({value}: {value: string}) {
  return <span className={`status status-${value}`}><span/>{value === 'review' ? 'Your review' : value.replace('_', ' ')}</span>;
}

export default function App() {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [run, setRun] = useState<Run | null>(null);
  const [runId, setRunId] = useState<string | null>(() => localStorage.getItem('ticketflow-run'));
  const [health, setHealth] = useState<Health>();
  const [newRun, setNewRun] = useState(false);
  const [setup, setSetup] = useState(false);
  const [error, setError] = useState('');
  const [selectedStage, setSelectedStage] = useState<Stage>('requirements');
  const [acting, setActing] = useState(false);
  const lastStage = useRef('');

  const refresh = useCallback(async () => {
    try {
      const [items, state] = await Promise.all([api<RunSummary[]>('/runs'), api<Health>('/health')]);
      setRuns(items); setHealth(state);
      if (runId) {
        const current = await api<Run>(`/runs/${runId}`);
        setRun(current);
        if (lastStage.current !== `${current.id}:${current.stage}`) {
          setSelectedStage(current.stage);
          lastStage.current = `${current.id}:${current.stage}`;
        }
      }
    } catch (e) { setError(String(e)); }
  }, [runId]);

  useEffect(() => {
    void refresh();
    const timer = setInterval(refresh, 1800);
    return () => clearInterval(timer);
  }, [refresh]);

  function select(id: string) {
    setRunId(id); setRun(null); setSetup(false); setError('');
    localStorage.setItem('ticketflow-run', id);
  }

  const action = async (name: string) => {
    if (!run) return;
    setActing(true); setError('');
    try {await api(`/runs/${run.id}/${name}`, {revision: run.revision}); await refresh();}
    catch (e) {setError(String(e));}
    finally {setActing(false);}
  };

  const stageIndex = STAGES.findIndex(s => s.id === run?.stage);
  const artifact = run?.artifacts[selectedStage];
  return <div className="app-shell">
    <aside className="sidebar">
      <button className="brand" onClick={() => {setSetup(false); setRunId(null); setRun(null); localStorage.removeItem('ticketflow-run');}} aria-label="TicketFlow home"><span className="brand-mark"><Layers3 size={21}/></span><span>ticketflow<span className="brand-dot">.</span></span></button>
      <div className="workspace-name"><span className="workspace-avatar">L</span><div>Local workspace<small>JIRA → PULL REQUEST</small></div><span className="local-indicator" title="Local storage"/></div>
      <button className="new-run" onClick={() => setNewRun(true)}><Plus size={17}/> New ticket run <span>＋</span></button>
      <div className="nav-label">WORKSPACE</div>
      <button className={`nav-item ${!setup ? 'active' : ''}`} onClick={() => setSetup(false)}><GitBranch size={17}/> Ticket runs <span>{runs.length}</span></button>
      <button className={`nav-item ${setup ? 'active' : ''}`} onClick={() => setSetup(true)}><Settings2 size={17}/> Local setup</button>
      <div className="nav-label recent-label">RECENT RUNS</div>
      <nav className="run-list" aria-label="Recent runs">{runs.length ? runs.map(item => <button key={item.id} className={`run-item ${runId === item.id && !setup ? 'selected' : ''}`} onClick={() => select(item.id)}><span className={`run-dot ${item.status}`}/><div><strong>{item.ticket.replace(/^.*\/browse\//, '')}</strong><span>{item.title}</span></div><ChevronRight size={14}/></button>) : <p className="sidebar-empty">Your ticket runs will appear here.</p>}</nav>
      <div className="sidebar-bottom"><div className="cli-status"><Terminal size={16}/><div>Devin CLI<small>{health?.devin.available ? 'Executable connected' : 'Setup required'}</small></div><span className={`connection-dot ${health?.devin.available ? 'connected' : ''}`}/></div><div className="sidebar-footnote"><ShieldCheck size={13}/> Local SQLite · Sequential execution</div></div>
    </aside>
    <main className="main-shell">
      <header className="topbar"><div className="breadcrumb">Workspace <ChevronRight size={13}/><span>{setup ? 'Local setup' : run ? run.ticket.replace(/^.*\/browse\//, '') : 'Ticket runs'}</span></div><div className="topbar-meta"><span className="connection-dot connected"/> Local workspace <span className="user-avatar">{run?.reviewer?.[0] || 'U'}</span></div></header>
      {error && <div className="global-error" role="alert">{error}<button onClick={() => setError('')} aria-label="Dismiss error"><X size={15}/></button></div>}
      {setup ? <Setup health={health}/> : run ? <>
        <div className="run-heading"><div><div className="eyebrow"><GitBranch size={14}/> TICKET RUN <span>{run.id}</span></div><h1>{run.title}</h1><p>{run.repo_path} <span>·</span> {run.architecture_path}</p></div><Status value={run.status}/></div>
        <nav className="stage-strip" aria-label="Workflow stages">{STAGES.map((stage, index) => {
          const available = !!run.artifacts[stage.id] || stage.id === run.stage || stage.id === 'execution' && run.checkpoints.length > 0;
          return <button key={stage.id} disabled={!available} className={`stage-item ${selectedStage === stage.id ? 'selected' : ''} ${index < stageIndex ? 'complete' : ''}`} onClick={() => setSelectedStage(stage.id)}><span className="stage-number">{index < stageIndex ? <Check size={12}/> : index + 1}</span><span>{stage.short}{index < 3 && <small>Approval {index + 1}</small>}</span></button>;
        })}</nav>
        {run.error && <div className="run-blocker" role="alert"><div><strong>{run.status === 'interrupted' ? 'Work interrupted' : 'This run needs attention'}</strong><p>{run.error}</p></div>{run.phase.startsWith('publish') ? <button onClick={() => action('publish')} disabled={acting}>Reconcile publication</button> : <button onClick={() => action('resume')} disabled={acting}>Inspect & resume <Play size={13}/></button>}</div>}
        <div className="workbench"><div className="document-pane">
          {selectedStage === 'execution' ? <Execution run={run} acting={acting} pause={() => action('pause')} resume={() => action('resume')}/> : selectedStage === 'done' && run.artifacts.publication ? <Publication run={run}/> : artifact ? <>
            <ReviewSurface runId={run.id} stage={selectedStage} revision={run.revision} onAction={refresh}/>
            {selectedStage === 'changes' && run.status === 'review' && <div className="publish-bar"><div><GitPullRequest size={20}/><p>Review the actual changes above.<small>The PR will be created as a draft; Jira receives the evidence and link.</small></p></div><button className="primary" onClick={() => action('publish')} disabled={acting}>Create PR & update Jira <ArrowRight size={16}/></button></div>}
            {selectedStage === 'changes' && <Evidence run={run}/>}
          </> : <div className="stage-wait"><div className="processing-icon"><Loader2 size={26}/></div><h2>{STAGES.find(s => s.id === run.stage)?.name}</h2><p>{run.status === 'busy' ? 'Devin is working on this stage. Results will appear here for review.' : 'This stage is waiting for the previous step.'}</p><div className="inline-activity">{run.events.at(-1)?.message}</div></div>}
        </div><Chat run={run} selectedStage={selectedStage} onSent={refresh} onError={setError}/></div>
      </> : !runId ? <EmptyState connected={!!health?.devin.available} start={() => setNewRun(true)} setup={() => setSetup(true)}/> : <div className="stage-wait"><Loader2 className="spin"/> Loading run…</div>}
      <footer className="app-footer"><span>TicketFlow</span><span>Requirements first. Tests first. Every change accounted for.</span><span>A2UI · Local Devin</span></footer>
    </main>
    {newRun && <NewRun close={() => setNewRun(false)} created={id => {setNewRun(false); select(id);}}/>}
  </div>;
}

function EmptyState({connected, start, setup}: {connected: boolean; start: () => void; setup: () => void}) {
  return <div className="empty-workspace"><div className="empty-kicker"><span/> YOUR DEVELOPMENT, WITH CLEAR CHECKPOINTS</div><h1>From ticket to PR.<br/><span>With you in control.</span></h1><p className="empty-description">Turn Jira context into reviewed requirements, a test-first plan, and changes you can trace. Devin executes one subtask at a time.</p><div className="empty-actions"><button className="primary" onClick={start}><Plus size={17}/> Start a ticket run</button><button className="text-button" onClick={setup}>Check local setup <ArrowRight size={16}/></button></div>
    <div className="flow-overview"><div className="flow-line"/>{[{icon: BookOpen, title: 'Understand & break down', text: 'Read Jira, code, and architecture.md.', gate: 'You approve the requirements'}, {icon: ShieldCheck, title: 'Design tests & plan', text: 'Acceptance criteria become test cases.', gate: 'You approve tests and execution'}, {icon: GitPullRequest, title: 'Implement & account for changes', text: 'Sequential TDD, real diffs, verified PR.', gate: 'You see what changed and why'}].map((item, i) => <div className="flow-stop" key={item.title}><div className="flow-stop-icon"><item.icon size={21}/></div><span className="flow-step">0{i+1}</span><h3>{item.title}</h3><p>{item.text}</p><small><Check size={12}/>{item.gate}</small></div>)}</div>
    <div className="connection-note"><Terminal size={19}/><div><strong>{connected ? 'Your local Devin CLI is available' : 'Connect your local Devin CLI to begin'}</strong><p>Uses your existing Atlassian, GitHub, and CI integrations. All run data stays in this workspace.</p></div><button onClick={setup} aria-label="Open local setup"><ArrowRight size={19}/></button></div>
  </div>;
}

function NewRun({close, created}: {close: () => void; created: (id: string) => void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  useEffect(() => {dialog.current?.showModal();}, []);
  return <dialog ref={dialog} className="new-dialog" onCancel={close}><form onSubmit={async event => {
    event.preventDefault(); setBusy(true); setError('');
    const form = new FormData(event.currentTarget);
    try {const run = await api<Run>('/runs', Object.fromEntries(form)); created(run.id);}
    catch (e) {setError(String(e)); setBusy(false);}
  }}><div className="dialog-heading"><span className="dialog-icon"><GitBranch size={22}/></span><button type="button" onClick={close} aria-label="Close new run"><X size={20}/></button></div><div className="eyebrow">NEW TICKET RUN</div><h2>Start with the full context.</h2><p>Devin reads the ticket and your checkout. You review the requirements before any implementation.</p>
    <label>Jira ticket URL or key<input name="ticket" placeholder="https://your-team.atlassian.net/browse/PROJ-123" required autoFocus/></label>
    <label>Local target repository<input name="repo_path" placeholder="/absolute/path/to/your-project" required/><small>A clean Git checkout with an existing commit, separate from TicketFlow.</small></label>
    <div className="form-pair"><label>Architecture document<input name="architecture_path" defaultValue="architecture.md" required/></label><label>Your name<input name="reviewer" defaultValue="Developer" required/></label></div>
    {error && <div className="error-box" role="alert">{error}</div>}
    <div className="dialog-footer"><button type="button" onClick={close}>Cancel</button><button className="primary" disabled={busy}>{busy ? 'Starting…' : 'Read ticket & requirements'}<ArrowRight size={16}/></button></div>
  </form></dialog>;
}

function Chat({run, selectedStage, onSent, onError}: {run: Run; selectedStage: Stage; onSent: () => void; onError: (s: string) => void}) {
  const [tab, setTab] = useState('chat'); const [text, setText] = useState(''); const [busy, setBusy] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const editable = reviewStages.includes(run.stage) && reviewStages.includes(selectedStage) && !!run.artifacts[selectedStage] && run.status !== 'busy';
  useEffect(() => {bottom.current?.scrollIntoView({block: 'nearest'});}, [run.messages.length]);
  return <aside className="chat-pane"><div className="chat-tabs"><button className={tab === 'chat' ? 'selected' : ''} onClick={() => setTab('chat')}><MessageSquare size={15}/> Discussion</button><button className={tab === 'activity' ? 'selected' : ''} onClick={() => setTab('activity')}><Activity size={15}/> Activity</button></div>
    {tab === 'chat' ? <><div className="chat-messages"><div className="chat-intro"><span className="mini-brand"><Command size={16}/></span><h3>Make the plan yours.</h3><p>Ask for a change to the document you’re viewing. Review the revised version before approving.</p></div>{run.messages.map((m, i) => <div className={`chat-message ${m.role}`} key={i}><div className="message-meta">{m.role === 'user' ? run.reviewer : 'TicketFlow'}<span>{m.stage}</span></div><p>{m.text}</p></div>)}{run.status === 'busy' && <div className="working-message"><Loader2 size={14} className="spin"/> Devin is working…</div>}<div ref={bottom}/></div>
    <form className="chat-form" onSubmit={async event => {event.preventDefault(); if (!editable || !text.trim()) return; setBusy(true); try {await api(`/runs/${run.id}/chat`, {revision: run.revision, stage: selectedStage, message: text}); setText(''); onSent();} catch (e) {onError(String(e));} finally {setBusy(false);}}}><label htmlFor="chat-input">{editable ? `Revise ${selectedStage}` : 'Discussion resumes at a review stage'}</label><div className="chat-input-wrap"><textarea id="chat-input" rows={3} value={text} onChange={e => setText(e.target.value)} disabled={!editable || busy} placeholder={editable ? 'Clarify a requirement or request a change…' : 'Waiting for a reviewable document…'}/><button className="send-button" disabled={!editable || busy || !text.trim()} aria-label="Send revision"><Send size={16}/></button></div><small>Changes renew affected downstream approvals.</small></form></> : <div className="activity-list">{[...run.events].reverse().map((event, i) => <div className="activity-event" key={i}><span className={`event-dot ${event.kind}`}/><div><p>{event.message}</p><small>{new Date(event.at).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}</small></div></div>)}<div className="approval-history"><h3>Approval history</h3>{run.approvals.length ? run.approvals.map((a, i) => <p key={i}><Check size={12}/>{a.stage} v{a.version}<small>{a.reviewer} · {a.valid ? 'Current' : 'Superseded'}</small></p>) : <p>No approvals yet.</p>}</div></div>}
  </aside>;
}

function Execution({run, acting, pause, resume}: {run: Run; acting: boolean; pause: () => void; resume: () => void}) {
  const tasks = run.artifacts.requirements?.content.subtasks || [];
  return <article className="execution-view"><div className="eyebrow"><GitBranch size={14}/> SEQUENTIAL EXECUTION</div><h2>One subtask. One checkpoint.</h2><p className="document-summary">Each task follows red → green → checkpoint. The backend runs the approved tests and records the actual changes.</p><div className="execution-toolbar"><span>{run.task_index} / {tasks.length} completed · {run.phase.replaceAll('_', ' ')}</span>{run.status === 'busy' ? <button disabled={acting || run.pause_requested} onClick={pause}><Pause size={14}/>{run.pause_requested ? 'Pausing after subtask…' : 'Pause after subtask'}</button> : run.status === 'paused' ? <button onClick={resume}><Play size={14}/> Resume</button> : null}</div>
  <div className="execution-tasks">{tasks.map((t: any, i: number) => <div className={`execution-task ${i < run.task_index ? 'completed' : i === run.task_index ? 'current' : ''}`} key={t.id}><span className="execution-task-icon">{i < run.task_index ? <Check size={17}/> : i === run.task_index && run.status === 'busy' ? <Loader2 size={17} className="spin"/> : <Circle size={17}/>}</span><div><small>{t.id}</small><h3>{t.title}</h3><p>{t.description}</p>{run.checkpoints[i] && <div className="checkpoint"><GitBranch size={12}/>{run.checkpoints[i].commit.slice(0, 8)} · {run.checkpoints[i].files.length} files <details><summary>Changes & reason</summary><p>{run.checkpoints[i].reason}</p>{run.checkpoints[i].files.map(f => <code key={f}>{f}</code>)}</details></div>}</div></div>)}</div>{run.workspace && <div className="workspace-path"><span>Isolated worktree</span><code>{run.workspace}</code></div>}<Evidence run={run}/></article>;
}

function Evidence({run}: {run: Run}) {
  if (!run.evidence.length) return null;
  return <section className="evidence-section"><h3>Test execution evidence</h3>{run.evidence.map(e => <details className="evidence-item" key={e.id}><summary><span className={`exit-badge ${e.exit_code === 0 ? 'pass' : 'fail'}`}>{e.exit_code === 0 ? 'PASS' : 'FAIL'}</span><span>{e.label}</span><code>{e.id}</code></summary><pre>{e.command.map(x => JSON.stringify(x)).join(' ')}</pre><pre>{e.stdout}{e.stderr}</pre></details>)}</section>;
}

function Publication({run}: {run: Run}) {
  const result = run.artifacts.publication.content;
  return <div className="publication-view"><div className="publication-check"><Check size={30}/></div><div className="eyebrow">READY FOR HUMAN CODE REVIEW</div><h2>Your ticket has a pull request.</h2><p>{result.summary}</p><div className="publication-links"><a href={result.pr_url} target="_blank" rel="noreferrer" className="primary"><GitPullRequest size={17}/> Open draft PR <ExternalLink size={15}/></a><a href={result.jira_url} target="_blank" rel="noreferrer">View Jira update <ExternalLink size={15}/></a></div><Evidence run={run}/></div>;
}

function Setup({health}: {health?: Health}) {
  return <div className="setup-view"><div className="eyebrow"><Terminal size={14}/> LOCAL CONNECTION</div><h1>Bring your Devin setup.</h1><p className="document-summary">TicketFlow uses the CLI authenticated on this machine, with your existing Atlassian and GitHub integrations.</p><div className="setup-status"><Terminal size={24}/><div><h3>{health?.devin.available ? 'Devin executable found' : 'Devin CLI is not available yet'}</h3><p>{health?.devin.message || 'Checking local configuration…'}</p>{health?.devin.executable && <code>{health.devin.executable}</code>}</div><Status value={health?.devin.available ? 'done' : 'blocked'}/></div>
  <div className="setup-steps"><section><span>01</span><div><h3>Authenticate the local CLI</h3><pre>devin auth login{`\n`}devin mcp list</pre><p>Open Devin once in your target checkout to establish workspace trust. Configure your existing Jira/Confluence and GitHub MCP connections there.</p></div></section><section><span>02</span><div><h3>Configure exact tool names</h3><p>Edit the repository’s <code>.env</code> and restart the backend. Read tools are available during planning. Publication tools become available when you create the verified PR.</p><pre>DEVIN_BIN=devin{`\n`}DEVIN_READ_TOOLS=[]{`\n`}DEVIN_PUBLISH_TOOLS=[]</pre><p>Copy actual names from your MCP tool catalog. The empty arrays intentionally grant no external tools.</p></div></section><section><span>03</span><div><h3>Point a run at your project</h3><p>Use a clean local Git checkout with an existing commit and an architecture document. Execution creates a separate worktree and a branch; your original checkout stays available.</p></div></section></div><div className="configured-tools"><h3>Configured read tools</h3>{health?.devin.read_tools.length ? health.devin.read_tools.map(t => <code key={t}>{t}</code>) : <p>None configured.</p>}<h3>Configured publication tools</h3>{health?.devin.publish_tools.length ? health.devin.publish_tools.map(t => <code key={t}>{t}</code>) : <p>None configured.</p>}</div>
  </div>;
}
