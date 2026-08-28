import type { ActionRunResponse, DoctorResponse, RunDetail, RunSummary } from './types'

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url)
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.message ?? `${url} -> HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

async function postJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { method: 'POST' })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(body.message ?? `${url} -> HTTP ${res.status}`)
  }
  return body as T
}

export const api = {
  listRuns: () => getJson<RunSummary[]>('/api/runs'),
  getRun: (runId: string) => getJson<RunDetail>(`/api/runs/${encodeURIComponent(runId)}`),
  getEvidence: (runId: string, wallet: string) =>
    getJson<{ wallet: string; markdown: string }>(
      `/api/runs/${encodeURIComponent(runId)}/evidence/${encodeURIComponent(wallet)}`,
    ),
  getDoctor: () => getJson<DoctorResponse>('/api/doctor'),
  runFixture: () => postJson<ActionRunResponse>('/api/actions/run-fixture'),
}
