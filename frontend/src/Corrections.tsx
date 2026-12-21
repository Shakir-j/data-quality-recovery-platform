import { useState } from 'react'
import { problemText, request } from './api'
import { Feedback, useData } from './controls'

type Change = {
  ordinal: number; revision: number; before: string[]; after: string[]
  previous: string; outcome: string; related_ordinal?: number
}
type Preview = Change & {
  preview_digest: string; issues: Record<string, { message: string; columns: number[] }>
  differences?: number[]; original?: string[]
}

function Comparison({ entry, names }: { entry: Change; names: string[] }) {
  return <>
    <p><strong>{entry.previous} → {entry.outcome}</strong>
      {entry.related_ordinal && ' · Accepted reference #' + entry.related_ordinal}</p>
    {entry.before.map((value, i) => value !== entry.after[i] &&
      <p key={i}>{names[i]} <code>{JSON.stringify(value)}</code> → <code>{JSON.stringify(entry.after[i])}</code></p>)}
  </>
}

export function CorrectionHistory({ path, names }: { path: string; names: string[] }) {
  const { data, feedback } = useData<(Change & { approved_at: string })[]>(path)
  return <section className="card validation-list" id="corrections" tabIndex={-1}>
    <div className="card-heading"><h2>Correction history</h2></div>
    {feedback || data?.map(entry => <details className="affected correction" key={entry.revision}>
      <summary>Revision {entry.revision} · Record {entry.ordinal} · {entry.outcome}</summary>
      <time dateTime={entry.approved_at}>{new Date(entry.approved_at).toLocaleString()}</time>
      <Comparison entry={entry} names={names} />
    </details>)}
  </section>
}

export function Correction({ path, names, fields, revision, ordinal, refresh }: {
  path: string; names: string[]; fields: string[]; revision: number; ordinal: number; refresh: () => void
}) {
  const [values, setValues] = useState<Record<number, string>>({})
  const [editing, setEditing] = useState(false)
  const [preview, setPreview] = useState<Preview>()
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [uncertain, setUncertain] = useState(false)
  const changes = Object.entries(values).map(([i, value]) => ({column: Number(i), value}))
    .filter(({column, value}) => fields[column] !== value)
  async function submit() {
    setBusy(true)
    setError('')
    const payload = { ordinal, revision, changes }
    try {
      if (!preview) {
        const response = await request(path + '/preview', 'POST', undefined, payload)
        setPreview(await response.json())
        setKey(crypto.randomUUID())
      } else {
        await request(path + '/approve', 'POST', undefined, {...payload, preview_digest: preview.preview_digest}, key)
        refresh()
        return
      }
    } catch (e) {
      if (preview) setUncertain(true)
      setError(problemText(e))
    }
    setBusy(false)
  }
  if (!editing) return <button className="button primary" onClick={() => setEditing(true)}>Correct record</button>
  return <section className="correction" aria-label="Correction editor">
    <h4>{preview ? 'Review correction' : 'Select fields to replace'}</h4>
    {preview ? <div aria-live="polite">
      <Comparison names={names} entry={preview} />
      {Object.entries(preview.issues).map(([id, rule]) =>
        <p key={id}>{rule.columns.map(i => names[i]).join(', ')} · {rule.message}</p>)}
      {preview.differences?.map(i => <p key={i}>{names[i]} differs from the accepted value
        {' '}<code>{JSON.stringify(preview.original?.[i])}</code></p>)}
      <p>Approval saves revision {revision + 1}. Uploaded values remain in history.</p>
    </div> : names.map((name, i) => <div key={i}>
      <label><input type="checkbox" disabled={busy} checked={values[i] !== undefined} onChange={e => {
        const next = {...values}
        if (e.target.checked) next[i] = fields[i]!
        else delete next[i]
        setValues(next)
      }} /> Change {name}</label>
      {values[i] !== undefined && <label>Replacement for {name}
        <textarea maxLength={4096} value={values[i]} disabled={busy}
          onChange={e => setValues({...values, [i]: e.target.value})} /></label>}
    </div>)}
    {error && <Feedback message={error} />}
    {uncertain && <p>Check the latest revision or retry the same approval safely.</p>}
    <div className="downloads">
      <button className="button primary" disabled={busy || !changes.length} onClick={submit}>
        {busy ? (preview ? 'Saving…' : 'Checking…') : preview ? (uncertain ? 'Retry approval' : 'Approve correction') : 'Preview correction'}
      </button>
      {preview && !uncertain && <button className="button" disabled={busy} onClick={() => setPreview(undefined)}>Edit proposal</button>}
      <button className="button" disabled={busy} onClick={() => {
        if (uncertain) { window.location.reload(); return }
        setEditing(false); setValues({}); setPreview(undefined); setError('')
      }}>{uncertain ? 'Reload import' : 'Discard'}</button>
    </div>
  </section>
}
