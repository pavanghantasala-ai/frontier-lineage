import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, STATIC, type Item } from '../api'
import { VerdictBadge } from './VerdictCard'

const STATUS: Record<string, string> = {
  new: 'queued',
  carded: 'experiment designed',
  not_technique: 'no testable technique',
}

export default function Research() {
  const [items, setItems] = useState<Item[] | null>(null)
  const [lab, setLab] = useState('All')
  const [noting, setNoting] = useState<number | null>(null)
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const load = () => api.items().then(setItems)
  useEffect(() => { load() }, [])
  if (!items) return <p className="muted">Loading…</p>
  const labs = ['All', ...Array.from(new Set(items.map((i) => i.lab)))]
  const shown = items.filter((i) => lab === 'All' || i.lab === lab)

  const save = async (id: number) => {
    setErr('')
    try { await api.pick(id, note); setNoting(null); setNote(''); load() } catch (e) { setErr((e as Error).message) }
  }

  return (
    <div>
      <h1 style={{ marginTop: 18 }}>Frontier Feed</h1>
      <p className="sub">Everything published by the labs I track, read automatically. {STATIC ? 'Starred posts made my weekly picks.' : 'Pick the few that matter; they go to This Week.'}</p>
      {err && <div className="error">{err}</div>}
      <div className="row" style={{ marginBottom: 12 }}>
        {labs.map((l) => (
          <button key={l} className={l === lab ? 'primary' : ''} onClick={() => setLab(l)}>{l}</button>
        ))}
      </div>
      <div className="card">
        <table>
          <thead><tr><th></th><th>Lab</th><th>Post</th><th>Experiment</th><th>Verdict</th></tr></thead>
          <tbody>
            {shown.map((i) => (
              <tr key={i.id}>
                <td>
                  {i.pick_id ? <span title="Picked" className="star">★</span> : !STATIC && (
                    <button className="small" onClick={() => { setNoting(i.id); setNote('') }}>Pick</button>
                  )}
                </td>
                <td className="small">{i.lab}</td>
                <td>
                  <a href={i.url} target="_blank" rel="noreferrer">{i.title || i.url}</a>
                  {i.published && <span className="small muted"> · {i.published.slice(0, 16)}</span>}
                  {noting === i.id && (
                    <div className="row" style={{ marginTop: 6 }}>
                      <input type="text" className="grow" placeholder="Why it matters (one line)" value={note} onChange={(e) => setNote(e.target.value)} />
                      <button className="primary" onClick={() => save(i.id)}>Add to This Week</button>
                      <button onClick={() => setNoting(null)}>Cancel</button>
                    </div>
                  )}
                </td>
                <td className="small muted">
                  {i.card_id ? <Link to={`/claims/${i.card_id}`}>{STATUS[i.status] ?? i.status}</Link> : STATUS[i.status] ?? i.status}
                </td>
                <td><VerdictBadge v={i.verdict} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
