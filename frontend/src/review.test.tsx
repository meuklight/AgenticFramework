// @vitest-environment jsdom
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, expect, test } from 'vitest';
import { A2uiSurface } from '@a2ui/react';
import { MessageProcessor, type ProcessableMessagePayload } from '@a2ui/web_core';
import { catalog } from './review';

afterEach(() => {document.body.innerHTML = '';});

test('real A2UI renders bound review content and dispatches the versioned approval', async () => {
  (globalThis as any).IS_REACT_ACT_ENVIRONMENT = true;
  let decision: any;
  const processor = new MessageProcessor([catalog], action => {decision = action;}, {version: '1.0'});
  const messages = [{version: '1.0', createSurface: {
    surfaceId: 'review-test', catalogId: 'urn:ticketflow:review:1',
    dataModel: {document: JSON.stringify({title: 'Reviewed feature', summary: 'A real bound artifact',
      acceptance_criteria: [], subtasks: [], architecture: {path: 'architecture.md', summary: 'Aligned'},
      assumptions: [], sources: [], open_questions: []})},
    components: [{id: 'root', component: 'ReviewDocument', stage: 'requirements', payload: {'@path': '/document'},
      version: 2, revision: 7, canApprove: true, approvalLabel: 'Approve requirements'}],
  }}] as ProcessableMessagePayload;
  await processor.processMessagesAsync(messages);
  const node = document.createElement('div'); document.body.append(node);
  const root = createRoot(node);
  await act(async () => {root.render(<A2uiSurface surface={processor.getSurface('review-test')!}/>);});
  expect(node.textContent).toContain('Reviewed feature');
  expect(node.textContent).toContain('A real bound artifact');
  await act(async () => {(node.querySelector('button') as HTMLButtonElement).click();});
  expect(decision.name).toBe('approve');
  expect(decision.context).toEqual({stage: 'requirements', version: 2, revision: 7});
  await act(async () => root.unmount());
  processor.dispose();
});
