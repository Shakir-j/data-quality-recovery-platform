import { useEffect, useRef, useState } from 'react'
import { problemText, request, type ImportItem, type ImportDetail, type Page, type ResultRow } from './api'
import { Icon } from './Icon'

const ongoing = (item: ImportItem) => ['queued', 'running', 'interrupted'].includes(item.status)
const pages = (n: number) => n.toLocaleString('en-US')
const size = (bytes: number) => bytes < 1024 ? bytes + ' bytes' : (bytes / 1024).toFixed(1) + ' KiB'

export function Timestamp({ value }: { value: string }) {
  return <time dateTime={value} title={new Date(value).toString()}>
    {new Date(value).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', hour12: true })}
  </time>
}

function Feedback({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="notice problem" role="alert">{message}
    {retry && <button className="text-link" onClick={retry}>Try again</button>}</div>
}

function State({ item }: { item: ImportItem }) {
  return <span className={'badge ' + item.status}>{item.status === 'preview' ? 'Ready to start' : item.status}</span>
}

function Pager({ offset, total, limit, change }: {
  offset: number; total: number; limit: number; change: (next: number) => void
}) {
  if (total <= limit) return null
  return <div className="pager">
    <span>{pages(offset + 1)}–{pages(Math.min(offset + limit, total))} of {pages(total)}</span>
    <button className="button" disabled={!offset} onClick={() => change(offset - limit)}>Previous</button>
    <button className="button" disabled={offset + limit >= total} onClick={() => change(offset + limit)}>Next</button>
  </div>
}

function useData<T>(path: string, revision = 0, poll?: (data: T) => boolean) {
  const [value, setValue] = useState<{ path: string; data: T }>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let live = true
    let timer: number | undefined
    async function load() {
      setError('')
      try {
        const data: T = await (await request(path)).json()
        if (!live) return
        setValue({ path, data })
        if (poll?.(data)) timer = window.setTimeout(load, 1200)
      } catch (problem) {
        if (live) setError(problemText(problem))
      }
    }
    void load()
    return () => { live = false; window.clearTimeout(timer) }
  }, [path, revision, attempt, poll])
  const retry = () => setAttempt(n => n + 1)
  const data = value?.path === path ? value.data : undefined
  const feedback = error ? <Feedback message={error} retry={retry} /> :
    !data ? <p className="waiting" role="status">Loading…</p> : null
  return { data, feedback, retry }
}

function historyActive(page: Page<ImportItem>) {
  return page.items.some(ongoing)
}

export function History({ revision, workspaceId }: { revision: number; workspaceId: string }) {
  const [offset, setOffset] = useState(0)
  const { data, feedback } = useData<Page<ImportItem>>('/imports?limit=8&offset=' + offset +
    '&workspace_id=' + workspaceId, revision, historyActive)
  return <section className="card imports" aria-labelledby="history-title">
    <div className="card-heading"><Icon name="history" size={20} /><h2 id="history-title">Import history</h2></div>
    {feedback || (data && (data.total === 0 ?
      <div className="empty"><img src="/empty.svg" width="308" height="152" alt="" />
        <h3>No imports yet</h3><p>Start a new import to preview your first CSV file.</p></div> :
      <>
        <div className="list-header history-grid" aria-hidden="true">
          <span>File</span><span>Records</span><span>Status</span><span>Uploaded</span>
        </div>
        {data.items.map(item => <a href={'#/imports/' + item.id} key={item.id} className="history-grid history-row">
          <span className="file-label"><Icon name="file" /><strong>{item.filename}</strong></span>
          <span>{pages(item.total)}<span className="mobile-label"> records</span></span>
          <State item={item} />
          <Timestamp value={item.created_at} />
          <Icon name="right" size={16} />
        </a>)}
        <Pager offset={offset} change={setOffset} total={data.total} limit={8} />
      </>))}
  </section>
}

function Back() {
  return <a className="back text-link" href="#/dashboard">← Import history</a>
}

export function NewImport({ workspaceId }: { workspaceId: string }) {
  const picker = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [selection, setSelection] = useState<{ file: File; key: string }>()
  function choose(input: FileList | null) {
    if (busy || !input?.length) return
    setError('')
    setSelection(undefined)
    const file = input[0]!
    if (input.length !== 1 || !/\.csv$/i.test(file.name)) setError('Select one CSV file.')
    else if (!file.size || file.size > 4194304) setError('Choose a non-empty CSV up to 4 MiB.')
    else setSelection({ file, key: crypto.randomUUID() })
  }
  async function upload() {
    if (!selection || busy) return
    setBusy(true)
    setError('')
    try {
      const query = new URLSearchParams({ filename: selection.file.name, workspace_id: workspaceId })
      const response = await request('/imports?' + query, 'POST', selection)
      const item: ImportDetail = await response.json()
      if (location.hash === '#/new') location.hash = '/imports/' + item.id
    } catch (problem) { setError(problemText(problem)) }
    finally { setBusy(false) }
  }
  return <>
    <Back />
    <div className="heading"><div><h1>New import</h1>
      <p>Upload a CSV file and review its structure before processing.</p></div></div>
    <section className="card upload-card">
      <h2>Source file</h2>
      <input type="file" aria-label="CSV file" accept=".csv,text/csv" hidden ref={picker}
        onChange={e => { choose(e.target.files); e.target.value = '' }} />
      <button className={'drop-zone' + (drag ? ' dragging' : '')} type="button" disabled={busy}
        onClick={() => picker.current?.click()}
        onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={e => { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files) }}>
        <span className="upload-icon"><Icon name={selection ? 'file' : 'upload'} size={26} /></span>
        <strong>{selection ? selection.file.name : 'Drop a CSV file here'}</strong>
        <span>{selection ? size(selection.file.size) : 'UTF-8 · Up to 4 MiB and 10,000 records'}</span>
        <span className="button">{selection ? 'Change file' : 'Choose file'}</span>
      </button>
      <p className="support">Use comma separators and a header with up to 64 unique column names.
        Quoted commas, line breaks and leading zeros are supported.</p>
      {error && <Feedback message={error} />}
      <div className="upload-actions">
        <span>Use public or synthetic data. Uploaded files stay in local storage.</span>
        <button className="button primary" disabled={busy || !selection} onClick={upload}>
          {busy ? 'Uploading…' : 'Upload & preview'}<Icon name="right" size={16} /></button>
      </div>
    </section>
  </>
}

function Grid({ columns, rows, preview }: { columns: string[]; rows: ResultRow[]; preview?: boolean }) {
  const width = Math.max(columns.length, ...rows.map(row => row.fields.length))
  return <div className="scroll" tabIndex={0} role="region" aria-label={preview ? 'Preview rows' : 'Processed rows'}>
    <table><thead><tr><th>#</th>
      {Array.from({ length: width }, (_, i) => <th key={i}>{columns[i] ?? 'Extra field ' + (i + 1)}</th>)}
      {!preview && <><th>Structure</th><th>Empty fields</th></>}
    </tr></thead>
    <tbody>{rows.map(row => <tr key={row.ordinal} className={row.outcome === 'wrong_width' ? 'ragged' : ''}>
      <th scope="row">{row.ordinal}</th>
      {Array.from({ length: width }, (_, i) => <td key={i}>
        {row.fields[i] ?? (i < columns.length ? <em>Absent</em> : null)}
      </td>)}
      {!preview && <><td>{row.outcome === 'processed' ? 'Processed' : 'Field count mismatch'}</td><td>{row.empty_cells}</td></>}
    </tr>)}</tbody></table>
  </div>
}

function Results({ item }: { item: ImportDetail }) {
  const [offset, setOffset] = useState(0)
  const [rejected, setRejected] = useState(false)
  const { data, feedback } = useData<Page<ResultRow>>(
    '/imports/' + item.id + '/results?limit=20&offset=' + offset + '&rejected_only=' + rejected)
  return <section className="card">
    <div className="card-heading"><h2>Record results</h2>
      {item.rejected > 0 && <label><input type="checkbox" checked={rejected}
        onChange={e => { setRejected(e.target.checked); setOffset(0) }} /> Mismatches only</label>}
    </div>
    {feedback || (data && <>
      <Grid rows={data.items} columns={item.columns} />
      <Pager offset={offset} limit={20} total={data.total} change={setOffset} />
    </>)}
  </section>
}

export function ImportView({ id }: { id: string }) {
  const path = '/imports/' + id
  const { data: item, feedback, retry } = useData<ImportDetail>(path, 0, ongoing)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function action(kind: 'start' | 'export') {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      if (kind === 'start') {
        await request(path + '/start', 'POST')
        retry()
      } else {
        const blob = await (await request(path + '/export')).blob()
        const anchor = document.createElement('a')
        anchor.href = URL.createObjectURL(blob)
        anchor.download = 'processed-' + id + '.csv'
        anchor.click()
        window.setTimeout(() => URL.revokeObjectURL(anchor.href), 30000)
      }
    } catch (problem) { setError(problemText(problem)) }
    finally { setBusy(false) }
  }
  if (!item || feedback) return <><Back />{feedback}</>
  const done = item.status === 'completed'
  const draft = item.status === 'preview'
  const progress = pages(item.checkpoint) + ' of ' + pages(item.total)
  return <div className="import-view">
    <Back />
    <div className="heading">
      <div><h1>{item.filename}</h1>
        <p>{size(item.byte_count)} · {pages(item.total)} records · {item.columns.length} columns</p>
      </div>
      {draft && <button className="button primary" disabled={busy} onClick={() => action('start')}>
        {busy ? 'Starting…' : 'Start processing'}<Icon name="right" size={16} /></button>}
      {done && item.processed > 0 && <button className="button primary" disabled={busy} onClick={() => action('export')}>
        <Icon name="download" size={17} />{busy ? 'Preparing…' : 'Download CSV'}</button>}
      {(item.status === 'failed' || (done && !item.processed)) && <a href="#/new" className="button primary">New import</a>}
    </div>
    {error && <Feedback message={error} />}
    <section className="card progress-card">
      <div className="row-title"><h2>{draft ? 'Review your file' : 'Processing status'}</h2><State item={item} /></div>
      {draft && <p>Check the header and sample below. Processing checks the field count of every record.</p>}
      {!draft && <div aria-live="polite">
        <progress aria-label="Records checked" value={item.checkpoint} max={item.total} />
        <p>{progress} checked · {pages(item.processed)} processed · {pages(item.rejected)} field count mismatches</p>
        {item.attempt > 1 && <p>Processing attempt {item.attempt} · Resumed from the saved checkpoint.</p>}
        {item.status === 'interrupted' && <p>Interrupted. The worker will resume automatically when available.
          If this persists, restart the local launcher.</p>}
        {item.status === 'queued' && <p>Waiting for the local worker. You can return to history.
          If this persists, check the local launcher.</p>}
        {item.error && <Feedback message={item.error} />}
      </div>}
      {done && <p className="notice">Structural processing only. Data quality has not been validated.
        {item.rejected > 0 && ' Rows with mismatched field counts are excluded from export. Fix the original and reimport.'}
        {item.processed > 0 && ' Spreadsheet formula prefixes are escaped in the download.'}</p>}
      <details><summary>File fingerprint</summary><code>SHA-256 · {item.fingerprint}</code></details>
    </section>
    {done ? <Results item={item} /> :
      <section className="card">
        <div className="card-heading"><h2>File preview</h2><span>First {item.preview.length} records</span></div>
        <Grid columns={item.columns} preview rows={item.preview.map((fields, i) => ({
          ordinal: i + 1, fields, outcome: fields.length === item.columns.length ? '' : 'wrong_width', empty_cells: 0,
        }))} />
        {item.preview.some(row => row.length !== item.columns.length) &&
          <p className="notice">Highlighted rows have a different field count from the header.</p>}
      </section>}
  </div>
}
