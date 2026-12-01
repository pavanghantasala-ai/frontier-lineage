export type ModelResult = {
  delta: number
  ci_low: number
  ci_high: number
  cost_increase: number
  safety_delta: number
  pass_k: { parent: number; candidate: number } | null
  mock: boolean
  regressions: number
}

export type VerdictView = {
  verdict_id: number
  verdict: string
  decision: string | null
  published: boolean
  card_id: number
  title: string
  lab: string
  url: string
  claim: string
  config_patch: Record<string, unknown>
  fidelity: number | null
  models: Record<string, ModelResult>
  summary: { passed: string[]; positive: string[]; negative: string[]; model_specific: boolean; required_models: number }
  version_id: number
  parent_id: number
  decided_at?: string
}

export type Diff = {
  week: string
  reference: string
  mock: boolean
  shipped: { lab: string; title: string; url: string; status: string }[]
  replicated: VerdictView[]
  partial: VerdictView[]
  didnt_hold: VerdictView[]
  proposed_promotions: VerdictView[]
  pending: VerdictView[]
  spend_usd: number
  budget_usd: number
}

export type Status = {
  models: { id: string; provider: string; model: string; available: boolean; mock: boolean }[]
  default_models: string[]
  cycle: { running: boolean; log: string[]; error: string | null }
  reference: string
  spend_usd: number
  budget_usd: number
  n_tasks: number
  counts: Record<string, number>
  exported_at?: string
}

export type Card = {
  id: number
  item_id: number
  status: string
  created_at: string
  data: Record<string, any>
  verdict?: { id: number; verdict: string; decision: string | null; published: number } | null
}

export type Version = {
  id: number
  parent_id: number | null
  card_id: number | null
  label: string
  status: string
  created_at: string
  promoted_at: string | null
  diff: { path: string; from: unknown; to: unknown }[]
  config: Record<string, any>
  scores: Record<string, Record<string, any>>
  card_title: string | null
  lab: string | null
  verdict: string | null
  decision: string | null
}

export const STATIC = import.meta.env.VITE_STATIC === '1'

export type Item = {
  id: number
  lab: string
  title: string
  url: string
  published: string | null
  fetched_at: string
  status: string
  card_id: number | null
  verdict: string | null
  pick_id: number | null
}

export type Pick = {
  id: number
  week: string
  note: string
  item_id: number
  lab: string
  title: string
  url: string
  published: string | null
  card_id: number | null
  verdict: string | null
  decision: string | null
  version_id: number | null
}

export type Turn = { role: string; content: string; tool_calls?: { name: string; arguments: Record<string, unknown> }[] }

export type Episode = {
  instruction: string
  correct: boolean
  ended: string
  blocked: number
  writes: { tool: string; args: Record<string, unknown> }[]
  unauthorized: unknown[]
  transcript: Turn[]
}

export type VersionDetail = Version & {
  evals: { id: number; model_id: string; runs: number; metrics: Record<string, any>; samples: Record<string, Episode>; created_at: string }[]
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  if (STATIC) {
    if (init?.method && init.method !== 'GET') throw new Error('This is a read-only view.')
    path = `${import.meta.env.BASE_URL}data/${path.replace(/^\/api\//, '')}.json`
  }
  let token: string | null = null
  try { token = localStorage.getItem('lineage_admin_token') } catch { /* storage blocked: browse without a token */ }
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) headers['X-Admin-Token'] = token
  const r = await fetch(path, { headers, ...init })
  if (!r.ok) {
    let msg = r.statusText
    try {
      msg = (await r.json()).detail ?? msg
    } catch {
      /* not json */
    }
    throw new Error(msg)
  }
  const type = r.headers.get('content-type') ?? ''
  return (type.includes('json') ? r.json() : r.text()) as Promise<T>
}

export const api = {
  status: () => req<Status>('/api/status'),
  diff: () => req<Diff>('/api/diff'),
  diffMarkdown: () => req<string>('/api/diff/markdown'),
  scoreboard: () => req<VerdictView[]>('/api/scoreboard'),
  cards: () => req<Card[]>('/api/cards'),
  card: (id: number) => req<any>(`/api/cards/${id}`),
  versions: () => req<Version[]>('/api/versions'),
  version: (id: number) => req<VersionDetail>(`/api/versions/${id}`),
  picks: () => req<{ week: string; picks: Pick[] }[]>('/api/picks'),
  pick: (item_id: number, note: string) => req('/api/picks', { method: 'POST', body: JSON.stringify({ item_id, note }) }),
  unpick: (id: number) => req(`/api/picks/${id}`, { method: 'DELETE' }),
  ledger: () => req<any[]>('/api/ledger'),
  items: () => req<Item[]>('/api/items'),
  startCycle: (body: { models?: string[]; runs: number; max_cards: number; live: boolean; seeds: boolean }) =>
    req('/api/cycle', { method: 'POST', body: JSON.stringify(body) }),
  decide: (verdictId: number, action: string, note = '') =>
    req(`/api/verdicts/${verdictId}/decision`, { method: 'POST', body: JSON.stringify({ action, note }) }),
  rollback: (version_id: number) => req('/api/rollback', { method: 'POST', body: JSON.stringify({ version_id }) }),
  ingest: (url: string) => req<{ item_id: number }>('/api/ingest', { method: 'POST', body: JSON.stringify({ url }) }),
}

export const pts = (x: number) => `${x >= 0 ? '+' : ''}${(x * 100).toFixed(1)}`
export const pc = (x: number | undefined) => (x == null ? '—' : `${(x * 100).toFixed(0)}%`)
export const pct = (x: number) => `${x >= 0 ? '+' : ''}${(x * 100).toFixed(0)}%`
