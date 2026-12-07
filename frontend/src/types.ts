export type Stage = 'requirements' | 'tests' | 'plan' | 'execution' | 'changes' | 'done';
export type Artifact = { version: number; content: Record<string, any>; created_at: string };
export type Run = {
  id: string; title: string; ticket: string; repo_path: string; architecture_path: string;
  stage: Stage; status: string; revision: number; artifacts: Record<string, Artifact>;
  approvals: {stage: string; version: number; reviewer: string; approved_at: string; valid: boolean}[];
  messages: {role: string; stage: string; text: string}[];
  events: {at: string; kind: string; message: string; details: Record<string, any>}[];
  checkpoints: {id: string; subtask_id: string; commit: string; files: string[]; reason: string}[];
  evidence: {id: string; label: string; command: string[]; exit_code: number; stdout: string; stderr: string}[];
  error: string | null; workspace: string | null; branch: string | null;
  phase: string; task_index: number; pause_requested: boolean; reviewer: string;
};
export type RunSummary = Pick<Run, 'id' | 'title' | 'ticket' | 'stage' | 'status'>;
export type Health = {devin: {available: boolean; executable: string | null; message: string; read_tools: string[]; publish_tools: string[]}};

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch('/api' + path, body === undefined ? undefined : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
  return data as T;
}
