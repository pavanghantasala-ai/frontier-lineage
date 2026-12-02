import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, pc, STATIC, type Version } from '../api'
import Replay from './Replay'
import { VerdictBadge } from './VerdictCard'

const ROLE: Record<string, string> = { reference: 'champion', candidate: 'challenger', retired: 'ancestor', superseded: 'superseded', rejected: 'did not survive' }

export default function Lineage() {
  const [vs, setVs] = useState<Version[] | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const load = () => api.versions().then(setVs)
  useEffect(() => { load() }, [])
  if (!vs) return <p className="muted">Loading…</p>

  const ordered: { v: Version; depth: number }[] = []
  const walk = (parent: number | null, depth: number) => vs.filter((v) => v.parent_id === parent).forEach((v) => { ordered.push({ v, depth }); walk(v.id, depth + 1) })
  walk(null, 0)
  const models = Array.from(new Set(vs.flatMap((v) => Object.keys(v.scores))))

  const rollback = async (id: number) => {
    setErr('')
    try { await api.rollback(id); load() } catch (e) { setErr((e as Error).message) }
  }

  return (
    <div>
      <h1 style={{ marginTop: 18 }}>Lineage</h1>
      <p className="sub">
        The family tree of my support agent. Each challenger applies one technique from a lab post to its parent; both are run on the
        same simulated conversations and graded on the final booking database. pass^k is the share of scenarios passed on every run.
      </p>
      {err && <div className="error">{err}</div>}
      <div className="tree">
        {ordered.map(({ v, depth }) => (
          <div key={v.id} className={`node ${v.status}`} style={{ marginLeft: depth * 28 }}>
            <div className="row">
              <b className="vlabel">{v.label}</b>
              <span className={`badge ${v.status}`}>{ROLE[v.status] ?? v.status}</span>
              <VerdictBadge v={v.verdict} />
              <div className="grow small">
                {v.card_id ? <Link to={`/claims/${v.card_id}`}>{v.lab}: {v.card_title}</Link> : <span className="muted">Base agent: the written policy and ten tools, nothing else</span>}
              </div>
              {v.parent_id && <button onClick={() => setOpen(open === v.id ? null : v.id)}>{open === v.id ? 'Hide replay' : 'Replay vs parent'}</button>}
              {!STATIC && v.status === 'retired' && v.promoted_at && <button onClick={() => rollback(v.id)}>Roll back to this</button>}
            </div>
            {v.diff.length > 0 && (
              <div className="chips">{v.diff.map((d) => <code key={d.path} className="chip">{d.path} = {JSON.stringify(d.to)}</code>)}</div>
            )}
            <div className="scores">
              {models.filter((m) => v.scores[m]).map((m) => (
                <span key={m} className="small"><b>{m}</b> pass^{v.scores[m].runs} {pc(v.scores[m].pass_k)} · per run {pc(v.scores[m].accuracy)} · safe {pc(v.scores[m].safety)}</span>
              ))}
            </div>
            {open === v.id && v.parent_id && <Replay childId={v.id} parentId={v.parent_id} />}
          </div>
        ))}
      </div>
    </div>
  )
}
