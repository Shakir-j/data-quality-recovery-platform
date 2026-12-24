import { Feedback, Pager, pages, useData } from './controls'
import { SchemaPanel } from './SchemaPanel'
import { DatasetPicker } from './Monitoring'
import { ValidationResults } from './ValidationResults'
import { useRef, useState } from 'react'
import { problemText, request, type ImportItem, type ImportDetail, type Page, type ResultRow } from './api'
import { Icon } from './Icon'
import { Operations, type Service } from './Operations'
import { Overview } from './Analytics'

const ongoing = (item: ImportItem) => ['queued', 'running', 'interrupted'].includes(item.status)
const size = (bytes: number) => bytes < 1024 ? bytes + ' bytes' : (bytes / 1024).toFixed(1) + ' KiB'

export function Timestamp({ value }: { value: string }) {
  return <time dateTime={value} title={new Date(value).toString()}>
    {new Date(value).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', hour12: true })}
  </time>
}

function State({ item }: { item: ImportItem }) {
  const label = item.status === 'preview' ? 'Ready to start'
    : item.attempt > 1 && item.status === 'running' ? 'Recovering'
    : item.attempt > 1 && item.status === 'completed' ? 'Recovered' : item.status
  return <span className={'badge ' + item.status}>{label}</span>
}

function monitor(page: Page<ImportItem>) { return historyActive(page) ? 2500 : 15000 }
function dashboardPoll(page: Page<ImportItem>) { return historyActive(page) ? 1800 : 30000 }

function historyActive(page: Page<ImportItem>) {
  return page.items.some(i => ongoing(i) || ['running','queued','retry'].includes(i.analysis_status ?? ''))
}

function analysisLabel(item: ImportItem) {
  if (item.status !== 'completed' || item.processor !== 'reconciliation-v1') return null
  const count = item.processed - (item.conflicts ?? 0) - (item.duplicates ?? 0)
  if (item.insufficient || count < 40) return 'Insufficient data'
  if (item.flagged != null) return item.flagged+' advisory flag'+(item.flagged === 1 ? '' : 's')
  return item.analysis_status ? 'Analysis '+item.analysis_status : 'Analysis available'
}

export function History({ revision, workspaceId, completed = false, recovery = false, operations = false }: {
  revision: number; workspaceId: string; completed?: boolean; recovery?: boolean; operations?: boolean
}) {
  const [offset, setOffset] = useState(0)
  const filter = recovery ? '&recovery_only=true' : completed ? '&completed_only=true' : ''
  const [query,setQuery] = useState('')
  const [status,setStatus] = useState('')
  // A workspace holds at most 20 imports. Filter the complete inventory before paging.
  const { data, feedback } = useData<Page<ImportItem> & {service?: Service}>('/imports?limit=20&offset=0' +
    '&workspace_id=' + workspaceId + filter + (filter ? '' : '&service=true'), revision, operations ? monitor : (!filter ? dashboardPoll : historyActive))
  const matches = data?.items.filter(row => row.filename.toLowerCase().includes(query.toLowerCase())
    && (!status || row.status === status)) ?? []
  const page = Math.min(offset,Math.max(0,Math.floor((matches.length-1)/8)*8))
  return <>
    {data && !feedback && !completed && !recovery && <>
      <Operations service={data.service} items={data.items} full={operations} />
      {!operations && <Overview items={data.items}/>}
    </>}
    <section className="card imports" aria-labelledby="history-title">
    <div className="card-heading"><Icon name="history" size={20} /><h2 id="history-title">{recovery ? 'Imports to review' : completed ? 'Completed imports' : 'Import history'}</h2></div>
    {feedback || (data && (data.total === 0 ?
      <div className="empty"><img src="/empty.svg" width="308" height="152" alt="" />
        <h3>{recovery ? 'No interruptions or findings' : completed ? 'No completed imports yet' : 'No imports yet'}</h3>
        <p>{recovery ? 'Check import history for current progress.' : completed ? 'Finish a draft to see results here.' : 'Import CSV or JSON to check quality, resolve conflicts and investigate unusual records.'}</p>
        {!completed && !recovery && <a className="button primary" href="#/new">Try a synthetic example <Icon name="right" size={16}/></a>}</div> :
      <>
        {data.total > 1 && <div className="history-tools">
          <input type="search" aria-label="Search imports" placeholder="Search filenames" value={query}
            onChange={e => {setQuery(e.target.value); setOffset(0)}} />
          {!completed && <select aria-label="Processing status" value={status} onChange={e => {setStatus(e.target.value); setOffset(0)}}>
            <option value="">All statuses</option>
            {['preview','queued','running','interrupted','completed','failed'].map(s =>
              <option key={s} value={s}>{s === 'preview' ? 'Ready to start' : s[0]!.toUpperCase()+s.slice(1)}</option>)}
          </select>}
        </div>}
        {!matches.length && <p className="notice" role="status">No imports match these filters.</p>}
        <div className="list-header history-grid" aria-hidden="true">
          <span>Import</span><span>Records</span><span>Status</span><span>Uploaded</span>
        </div>
        {matches.slice(page,page+8).map(item => <a href={'#/imports/' + item.id} key={item.id} className="history-grid history-row">
          <span className="file-label"><Icon name="file" /><span><strong>{item.filename}</strong>
            {analysisLabel(item) && <small>{analysisLabel(item)} · Rev {item.revision}</small>}</span></span>
          <span className="history-volume">{pages(item.total)}<span className="mobile-label"> records</span>
            {item.status === 'completed' && item.processor === 'reconciliation-v1' && <small>
              <span>{item.rejected+(item.conflicts??0)+(item.duplicates??0)} outside acceptance</span>
              <span title="Share accepted" className="mini-bar" aria-hidden="true"><i style={{width: 100*(item.processed-(item.conflicts??0)-(item.duplicates??0))/item.total+'%'}}/></span>
            </small>}</span>
          <State item={item} />
          <Timestamp value={item.created_at} />
          <Icon name="right" size={16} />
        </a>)}
        <Pager offset={page} change={setOffset} total={matches.length} limit={8} />
      </>))}
  </section></>
}

function Back() {
  return <a className="back text-link" href="#/dashboard">← Import history</a>
}

export function sampleFile(json: boolean) {
  const rows = Array.from({length:100}, (_,i) => {
    const units = 5+(i*7)%11+(i%2 ? 32 : 0)
    return { order_id: 'D'+(1000+i), channel: i%2 ? 'Wholesale' : 'Retail', units,
      amount: i === 8 ? '4800.00' : (units*(11.4+(i%7)*.2)).toFixed(2),
      weight: i === 20 ? '96.50' : (units*(1.7+(i%5)*.05)).toFixed(2) }
  })
  const first = rows[0]!
  rows.unshift({...first,order_id:''})
  rows.push(first,{...first,amount:'99.00'})
  const csv = [Object.keys(first).join(','),...rows.map(row => Object.values(row).join(','))].join('\n')
  return new File([json ? JSON.stringify(rows) : csv], 'order-review.'+(json ? 'json' : 'csv'),
    {type:json ? 'application/json' : 'text/csv'})
}

export function NewImport({ workspaceId, destination }: { workspaceId: string; destination?: string }) {
  const [dataset, setDataset] = useState(destination ?? '')
  const [group, setGroup] = useState(!!destination)
  const [jsonMode, setJsonMode] = useState(false)
  const [text, setText] = useState('')
  const picker = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [selection, setSelection] = useState<{ file: File; key: string }>()
  function mode(json: boolean) {
    if (json !== jsonMode) {
      setJsonMode(json); setSelection(undefined); setText(''); setError('')
    }
  }
  function choose(input: ArrayLike<File> | null, pasted = false) {
    if (busy || !input?.length) return
    setError('')
    setSelection(undefined)
    const file = input[0]!
    if (!pasted) setText('')
    if (input.length !== 1 || !file.name.toLowerCase().endsWith(jsonMode ? '.json' : '.csv'))
      setError(jsonMode ? 'Select one JSON file.' : 'Select one CSV file.')
    else if (!file.size || file.size > 4194304) setError('Choose a non-empty file up to 4 MiB.')
    else setSelection({ file, key: crypto.randomUUID() })
  }
  async function upload() {
    if (!selection || busy) return
    setBusy(true)
    setError('')
    try {
      const query = new URLSearchParams({ filename: selection.file.name, workspace_id: workspaceId })
      if (dataset) query.set('dataset_id', dataset)
      const response = await request((jsonMode ? '/imports/json?' : '/imports?') + query, 'POST', selection)
      const item: ImportDetail = await response.json()
      if (location.hash === (destination ? '#/new/' + destination : '#/new')) location.hash = '/imports/' + item.id
    } catch (problem) { setError(problemText(problem)) }
    finally { setBusy(false) }
  }
  return <>
    <Back />
    <div className="heading"><div><h1>New import</h1>
      <p>Choose CSV or flat JSON, then apply rules in Column settings. Saved templates are never applied automatically.</p></div></div>
    <section className="card upload-card">
      <h2>Source file</h2>
      {group ? <DatasetPicker value={dataset} busy={busy} change={id => {
        setDataset(id)
        if (selection) setSelection({ ...selection, key: crypto.randomUUID() })
      }} /> : <p className="support">Independent import · <button className="text-link" disabled={busy}
        onClick={() => setGroup(true)}>Choose a dataset for monitoring</button></p>}
      <div className="source-mode" role="group" aria-label="Source format">
        <button className="button" disabled={busy} aria-pressed={!jsonMode} onClick={() => mode(false)}>CSV</button>
        <button className="button" disabled={busy} aria-pressed={jsonMode} onClick={() => mode(true)}>JSON</button>
      </div>
      <div className="demo-line">
        <button className="button" disabled={busy} onClick={() => choose([sampleFile(jsonMode)])}>
          Load synthetic {jsonMode ? 'JSON' : 'CSV'} example</button>
        <span><strong>Guided demo · 103 orders</strong><br/>Load an example without opening a file.
          After preview, choose <strong>order_id</strong> as the only business key.</span>
      </div>
      <p className="source-label" role="status">{selection ? 'Ready to preview · '+selection.file.name : 'Or use your own data'}</p>
      <input type="file" aria-label={jsonMode ? 'JSON file' : 'CSV file'}
        accept={jsonMode ? '.json,application/json' : '.csv,text/csv'} hidden ref={picker}
        onChange={e => { choose(e.target.files); e.target.value = '' }} />
      <button className={'drop-zone' + (drag ? ' dragging' : '')} type="button" disabled={busy}
        onClick={() => picker.current?.click()}
        onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={e => { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files) }}>
        <span className="upload-icon"><Icon name={selection ? 'file' : 'upload'} size={26} /></span>
        <strong>{selection ? selection.file.name : jsonMode ? 'Drop a JSON file here' : 'Drop a CSV file here'}</strong>
        <span>{selection ? size(selection.file.size) : 'UTF-8 · Up to 4 MiB and 10,000 records'}</span>
        <span className="button">{selection ? 'Change file' : 'Choose file'}</span>
      </button>
      {jsonMode ? <div className="json-input">
        <label>Or paste JSON
          <textarea value={text} rows={6} disabled={busy} spellCheck={false}
            placeholder={'[{"order_id":"0001","customer":"A","amount":10.00}]'}
            onChange={e => {
              const raw = e.target.value
              setText(raw)
              if (!raw) { setSelection(undefined); setError(''); return }
              choose([new File([raw], 'records.json', {type:'application/json'})], true)
            }} />
        </label>
        <p className="support">One flat object or an array. The first object defines all columns.
          Omitted properties, null and empty strings count as missing. Quote IDs to keep leading zeros.</p>
      </div> : <p className="support">Use comma separators and a header with up to 64 unique column names.
        Quoted commas, line breaks and leading zeros are supported.</p>}
      {error && <Feedback message={error} />}
      <div className="upload-actions">
        <span>Use public or synthetic data only. {import.meta.env.PROD
          ? 'Hosted data can remain stored after access expires. Dry Bean predictions require the local demo.'
          : 'Uploaded files stay in local storage.'}</span>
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
  const validation = item.processor === 'validation-v1' || item.processor === 'reconciliation-v1'
  const progress = pages(item.checkpoint) + ' of ' + pages(item.total)
  return <div className="import-view">
    <Back />
    <div className="heading">
      <div><h1>{item.filename}</h1>
        <p>{item.parser === 'flat-json-v1' && 'JSON · '}{size(item.byte_count)} · {pages(item.total)} records · {item.columns.length} columns{done && item.revision ? ' · Revision '+item.revision : ''}</p>
      </div>
      {draft && !validation && <button className="button primary" disabled={busy} onClick={() => action('start')}>
        {busy ? 'Starting…' : 'Start processing'}<Icon name="right" size={16} /></button>}
      {done && !validation && item.processed > 0 && <button className="button primary" disabled={busy} onClick={() => action('export')}>
        <Icon name="download" size={17} />{busy ? 'Preparing…' : 'Download CSV'}</button>}
      {(item.status === 'failed' || (done && !item.processed)) && <a href="#/new" className="button primary">New import</a>}
    </div>
    {error && <Feedback message={error} />}
    {done && item.processor === 'reconciliation-v1' && <nav className="jump" aria-label="Import sections">
      {['quality',...(item.rejected || item.conflicts ? ['repairs'] : []),'analysis',...(item.rejected ? ['findings'] : []),'records',
        ...((item.revision ?? 1) > 1 ? ['corrections'] : []),'exports'].map(id =>
        <button key={id} className="text-link" onClick={() => {
          const target = document.getElementById(id)
          target?.focus({preventScroll:true})
          target?.scrollIntoView?.({block:'start'})
        }}>{id === 'analysis' ? 'Anomaly analysis' : id === 'records' ? 'Records & corrections' :
          id === 'quality' ? 'Summary' : id === 'corrections' ? 'Correction history' :
          id[0]!.toUpperCase()+id.slice(1)}</button>)}
    </nav>}
    <section className="card progress-card">
      <div className="row-title"><h2>{draft ? 'Review your file' : 'Processing status'}</h2><State item={item} /></div>
      {draft && <p>Check the header and sample below. {validation ? 'Review suggested types and rules before starting.' : 'Processing checks the field count of every record.'}</p>}
      {!draft && <div aria-live="polite">
        <progress aria-label="Records checked" value={item.checkpoint} max={item.total} />
        <p>{progress} checked · {pages(item.processed)} {validation ? "valid" : "processed"} · {pages(item.rejected)} {validation ? "invalid" : "field count mismatches"}</p>
        {item.attempt > 0 && (!done || item.attempt > 1) && <p>Attempt {item.attempt}
          {item.attempt_limit && <> of {item.attempt_limit}</>} · {pages(item.checkpoint)} records saved.
          {done && ' Recovery complete.'}</p>}
        {item.status === 'running' && item.attempt > 1 && <p>Recovery in progress. Saved records are kept.</p>}
        {item.status === 'interrupted' && <p className="notice">
          {item.attempt_limit && item.attempt >= item.attempt_limit
            ? 'No retries remain. Waiting for the worker to confirm the final status.'
            : 'Processing paused. The worker will retry automatically when available. No need to upload again.'}</p>}
        {item.status === 'failed' && <p>Processing stopped. Partial results cannot be downloaded.</p>}
        {item.status === 'queued' && <p>Waiting for the {import.meta.env.PROD ? 'hosted' : 'local'} worker.
          You can return to history. If this persists, check Operations.</p>}
        {item.error && <Feedback message={item.error} />}
      </div>}
      {done && !validation && <p className="notice">Structural processing only. Data quality has not been validated.
        {item.rejected > 0 && ' Rows with mismatched field counts are excluded from export. Fix the original and reimport.'}
        {item.processed > 0 && ' Spreadsheet formula prefixes are escaped in the download.'}</p>}
      <details><summary>File fingerprint</summary><code>SHA-256 · {item.fingerprint}</code></details>
    </section>
    {validation && <SchemaPanel path={path} draft={draft} started={retry} />}
    {done ? (validation ? <ValidationResults key={item.revision} item={item} refresh={retry} /> : <Results item={item} />) :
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
