import { useEffect, useState } from 'react'
import { api, type Episode, type Turn, type VersionDetail } from '../api'

function Transcript({ ep }: { ep?: Episode }) {
  if (!ep) return <p className="muted small">Not run on this model.</p>
  return (
    <div className="chat">
      <div className={`badge ${ep.correct ? 'Replicated' : 'Didnt'}`}>{ep.correct ? 'Passed: final database matches' : 'Failed: final database differs'}</div>
      {ep.blocked > 0 && <span className="badge candidate">{ep.blocked} write blocked by policy review</span>}
      {ep.transcript.map((t: Turn, i) => (
        t.role === 'tool' ? <pre key={i} className="tool-result">{t.content}</pre> : (
          <div key={i} className={`bubble ${t.role}`}>
            {t.content && <div>{t.content}</div>}
            {(t.tool_calls ?? []).map((c, j) => (
              <code key={j} className={`call ${c.name === 'think' ? 'think' : ''}`}>{c.name}({c.name === 'think' ? String(c.arguments.thought ?? '') : JSON.stringify(c.arguments)})</code>
            ))}
          </div>
        )
      ))}
    </div>
  )
}

export default function Replay({ childId, parentId }: { childId: number; parentId: number }) {
  const [a, setA] = useState<VersionDetail | null>(null)
  const [b, setB] = useState<VersionDetail | null>(null)
  const [model, setModel] = useState('')
  const [task, setTask] = useState('')
  useEffect(() => { api.version(parentId).then(setA); api.version(childId).then(setB) }, [childId, parentId])
  if (!a || !b) return <p className="muted small">Loading conversations…</p>

  const latest = (v: VersionDetail, m: string) => [...v.evals].reverse().find((e) => e.model_id === m)
  const models = b.evals.map((e) => e.model_id).filter((m, i, arr) => arr.indexOf(m) === i && latest(a, m))
  const m = model || models.find((x) => !x.startsWith('mock')) || models[0]
  if (!m) return <p className="muted small">No shared runs to replay yet.</p>
  const pa = latest(a, m)!.samples
  const pb = latest(b, m)!.samples
  const ids = Object.keys(pb).filter((id) => pa[id])
  const flipped = ids.filter((id) => pa[id].correct !== pb[id].correct)
  const t = task && ids.includes(task) ? task : flipped[0] ?? ids[0]

  return (
    <div className="replay">
      <div className="row">
        <label>Model <select value={m} onChange={(e) => setModel(e.target.value)}>{models.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label>Conversation <select value={t} onChange={(e) => setTask(e.target.value)}>
          {ids.map((id) => <option key={id} value={id}>{flipped.includes(id) ? '★ ' : ''}{id}</option>)}
        </select></label>
        <span className="small muted">★ = outcome differs between the two versions (first run of each)</span>
      </div>
      <p className="small muted" style={{ margin: '8px 0' }}><b>Customer's hidden goal:</b> {pb[t].instruction.split(" Don't volunteer")[0]}</p>
      <div className="grid2">
        <div><h3>{a.label} <span className="muted small">champion</span></h3><Transcript ep={pa[t]} /></div>
        <div><h3>{b.label} <span className="muted small">challenger</span></h3><Transcript ep={pb[t]} /></div>
      </div>
    </div>
  )
}
