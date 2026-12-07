import { useEffect, useState } from 'react';
import { A2uiSurface, createComponentImplementation, useA2uiSurface, type ReactCatalogComponent } from '@a2ui/react';
import { Catalog, MessageProcessor, type SurfaceModel, type ProcessableMessagePayload } from '@a2ui/web_core';
import { dynamicString } from '@a2ui/web_core/v1_0';
import { z } from 'zod';
import { Check, ArrowRight, FileCode2, GitBranch, ShieldCheck } from 'lucide-react';
import { api } from './types';

const ReviewApi = {
  name: 'ReviewDocument',
  schema: z.object({
    stage: z.string(), payload: dynamicString(), version: z.number(), revision: z.number(),
    canApprove: z.boolean(), approvalLabel: z.string(),
  }),
};

function Lines({title, items}: {title: string; items?: string[]}) {
  if (!items?.length) return null;
  return <section className="doc-section"><h3>{title}</h3><ul className="plain-list">{items.map((item, i) => <li key={i}>{item}</li>)}</ul></section>;
}

const ReviewDocument = createComponentImplementation(ReviewApi, ({props}) => {
  const surface = useA2uiSurface();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const doc = JSON.parse(props.payload);
  const approve = async () => {
    setSubmitting(true); setError('');
    try {
      await surface?.dispatchAction({event: {name: 'approve', context: {
        stage: props.stage, version: props.version, revision: props.revision,
      }}}, 'root');
    } catch (e) {setError(String(e)); setSubmitting(false);}
  };
  return <article className="review-document">
    <div className="document-eyebrow"><span className="document-icon"><FileCode2 size={16}/></span> REVIEW DOCUMENT <span className="version">v{props.version}</span></div>
    <h2>{doc.title || ({tests: 'Tests before implementation', plan: 'The complete execution plan', changes: 'What changed, and why'} as Record<string, string>)[props.stage]}</h2>
    <p className="document-summary">{doc.summary}</p>
    {props.stage === 'requirements' && <>
      <section className="doc-section"><h3>Acceptance criteria</h3>{doc.acceptance_criteria.map((c: any) => <div className="criterion" key={c.id}><span className="id-tag">{c.id}</span><div><p>{c.description}</p><SourceList sources={c.sources}/></div></div>)}</section>
      <section className="doc-section"><h3><GitBranch size={16}/> Sequential subtasks</h3>{doc.subtasks.map((t: any, i: number) => <div className="subtask" key={t.id}><span className="task-number">{String(i + 1).padStart(2, '0')}</span><div><h4>{t.title}</h4><p>{t.description}</p><div className="file-tags">{t.files.map((f: string) => <code key={f}>{f}</code>)}</div><small>{t.acceptance_ids.join(' · ')}{t.depends_on.length > 0 && ` · After ${t.depends_on.join(', ')}`}</small></div></div>)}</section>
      <section className="doc-section"><h3>Architecture alignment</h3><code>{doc.architecture.path}</code><p>{doc.architecture.summary}</p><Lines title="Constraints" items={doc.architecture.constraints}/><Lines title="Discrepancies to review" items={doc.architecture.discrepancies}/></section>
      <Lines title="Assumptions" items={doc.assumptions}/><Lines title="QA cases from Jira" items={doc.qa_test_cases}/>
      <section className="doc-section"><h3>Sources</h3><SourceList sources={doc.sources}/></section>
    </>}
    {props.stage === 'tests' && <>
      <section className="doc-section"><h3>Acceptance coverage</h3>{doc.cases.map((c: any) => <div className="test-case" key={c.id}><div className="test-case-head"><span className="id-tag">{c.id}</span><small>{c.acceptance_id} → {c.subtask_id}</small></div><h4>{c.scenario}</h4><p><span className="muted">Expected:</span> {c.expected_result}</p><small>Source: {c.source}</small></div>)}</section>
      <section className="doc-section"><h3>Proposed test changes</h3>{doc.tasks.map((t: any) => <div className="test-command" key={t.subtask_id}><h4>{t.subtask_id}</h4><p>{t.changes}</p><div className="file-tags">{t.files.map((f: string) => <code key={f}>{f}</code>)}</div><pre>{t.command.map((a: string) => JSON.stringify(a)).join(' ')}</pre></div>)}</section>
    </>}
    {props.stage === 'plan' && <>
      <section className="doc-section"><h3>Implementation order</h3>{doc.steps.map((s: any) => <div className="plan-step" key={s.subtask_id}><span className="id-tag">{s.subtask_id}</span><div><p>{s.approach}</p><Lines title="Risks" items={s.risks}/></div></div>)}</section>
      <section className="doc-section"><h3>Baseline & final regression checks</h3>{doc.regression_commands.map((c: string[], i: number) => <pre key={i}>{c.map(a => JSON.stringify(a)).join(' ')}</pre>)}</section>
      <div className="scope-note"><ShieldCheck size={20}/><p>Approval authorizes sequential test and code changes in an isolated worktree, local checkpoint commits, and the verified PR/Jira workflow. You can pause between subtasks. Publishing remains a separate action after reviewing the actual changes.</p></div>
    </>}
    {props.stage === 'changes' && <>
      <Lines title="Actual changes and reasons" items={doc.changes}/>
      <section className="doc-section"><h3>Acceptance verification</h3>{doc.criteria.map((c: any) => <div className="criterion" key={c.acceptance_id}><span className={`verification-dot ${c.status}`}/><div><h4>{c.acceptance_id} · {c.status.replace('_', ' ')}</h4><p>Evidence: {c.evidence.join(', ')}</p></div></div>)}</section>
      <section className="doc-section"><h3>Git change summary</h3><pre>{doc.diffstat}</pre><details><summary>Inspect complete diff</summary><pre className="diff">{doc.diff}</pre></details></section>
    </>}
    <Lines title="Risks & remaining concerns" items={doc.risks}/>
    <Lines title="Questions to resolve before approval" items={doc.open_questions}/>
    {props.canApprove && <div className="approval-bar"><div><Check size={17}/><span>Review this version before continuing</span></div><button className="primary" onClick={approve} disabled={submitting || !!doc.open_questions?.length}>{submitting ? 'Continuing…' : props.approvalLabel}<ArrowRight size={16}/></button>{error && <p role="alert">{error}</p>}</div>}
  </article>;
});

function SourceList({sources}: {sources: string[]}) {
  return <div className="source-list">{sources?.map((source, i) => /^https:\/\//.test(source) ? <a href={source} target="_blank" rel="noreferrer" key={i}>{source}</a> : <span key={i}>{source}</span>)}</div>;
}

export const catalog = new Catalog<ReactCatalogComponent>('urn:ticketflow:review:1', '1.0', [ReviewDocument]);

export function ReviewSurface({runId, stage, revision, onAction}: {
  runId: string; stage: string; revision: number; onAction: () => void;
}) {
  const [surface, setSurface] = useState<SurfaceModel<ReactCatalogComponent>>();
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    const processor = new MessageProcessor<ReactCatalogComponent>([catalog], async action => {
      try {
        await api(`/runs/${runId}/actions`, {version: '1.0', action});
        onAction();
      } catch (e) {
        setError(String(e));
        onAction();
        throw e;
      }
    }, {version: '1.0'});
    setError(''); setSurface(undefined);
    api<ProcessableMessagePayload>(`/runs/${runId}/surface?stage=${stage}`)
      .then(async messages => {
        await processor.processMessagesAsync(messages);
        if (active) setSurface(Array.from(processor.getSurfaces().values())[0]);
      }).catch(e => active && setError(String(e)));
    return () => {active = false; processor.dispose();};
  }, [runId, stage, revision]);
  if (error) return <div className="error-box" role="alert">A2UI review could not render: {error}</div>;
  return surface ? <A2uiSurface surface={surface}/> : <div className="document-loading">Loading review document…</div>;
}
