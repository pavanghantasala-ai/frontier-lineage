import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, pc, STATIC, type Pick, type Version } from '../api'
import { VerdictBadge } from './VerdictCard'

function Outcome({ p }: { p: Pick }) {
  if (p.decision === 'promote') return <span className="badge promoted">became the successor</span>
  if (p.verdict) return <><VerdictBadge v={p.verdict} /> <Link className="small" to={`/claims/${p.card_id}`}>evidence →</Link></>
  if (p.card_id) return <Link className="small" to={`/claims/${p.card_id}`}>experiment queued →</Link>
  return <span className="small muted">reading only</span>
}

export default function ThisWeek() {
  const [weeks, setWeeks] = useState<{ week: string; picks: Pick[] }[] | null>(null)
  const [vs, setVs] = useState<Version[]>([])
  const [err, setErr] = useState('')
  const load = () => api.picks().then(setWeeks).catch((e) => setErr(e.message))
  useEffect(() => { load(); api.versions().then(setVs).catch(() => {}) }, [])

  const champ = vs.find((v) => v.status === 'reference')
  const models = champ ? Object.keys(champ.scores).filter((m) => !champ.scores[m].fingerprint?.startsWith('mock')) : []
  const shown = models.length ? models : champ ? Object.keys(champ.scores) : []

  const remove = async (id: number) => {
    try { await api.unpick(id); load() } catch (e) { setErr((e as Error).message) }
  }

  return (
    <div>
      <section className="hero">
        <h1>Every week I read what the frontier labs ship, pick what matters, and breed it into my agent.</h1>
        <p className="sub">
          Each pick becomes an experiment: a challenger version of my airline support agent, run against the champion on the
          same simulated customer conversations. A challenger becomes the successor only if it wins by a margin set before
          the run, on more than one model, and I approve it.
        </p>
      </section>

      {champ && (
        <div className="card champ">
          <div className="row">
            <div className="grow">
              <span className="eyebrow">Current champion</span>
              <h2 style={{ margin: '2px 0 0' }}>{champ.label}</h2>
              <div className="small muted">{champ.card_title ? `Inherited from ${champ.lab}: ${champ.card_title}` : 'Base agent'}</div>
            </div>
            {shown.map((m) => (
              <div key={m} className="stat">
                <b>{pc(champ.scores[m].pass_k)}</b>
                <span>{m} pass^{champ.scores[m].runs} · {pc(champ.scores[m].accuracy)} per run</span>
              </div>
            ))}
            <Link to="/lineage"><button>See the lineage</button></Link>
          </div>
        </div>
      )}

      {err && <div className="error">{err}</div>}
      {!weeks ? <p className="muted">Loading…</p> : weeks.length === 0 ? (
        <p className="muted">No picks yet. {!STATIC && <>Pick posts from the <Link to="/feed">Frontier Feed</Link>.</>}</p>
      ) : weeks.map((w) => (
        <section key={w.week}>
          <h2>What I read · {w.week}</h2>
          {w.picks.map((p) => (
            <div key={p.id} className="card pick">
              <div className="row">
                <span className="lab">{p.lab}</span>
                <a className="grow" href={p.url} target="_blank" rel="noreferrer"><b>{p.title}</b> ↗</a>
                <Outcome p={p} />
                {!STATIC && <button className="small" onClick={() => remove(p.id)}>Unpick</button>}
              </div>
              {p.note && <p className="note">{p.note}</p>}
            </div>
          ))}
        </section>
      ))}
    </div>
  )
}
