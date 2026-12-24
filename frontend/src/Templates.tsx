import { useState } from 'react'
import { problemText, request } from './api'
import { Feedback, useCatalog, useData } from './controls'
import { download, Findings, type Finding } from './Monitoring'
import { Saved, type Config } from './SchemaPanel'

type Contract = { name: string; version: number; config: Config }
type Preview = { label?: string; config: Config | null; findings: Finding[]; sample: number }
const caption = (c: Contract) => c.name+' · v'+c.version

function Store({config, library, refresh, duplicate = false}: {
  config: Config; library: Contract[]; refresh: () => void; duplicate?: boolean
}) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const previous = library.find(c => c.name === name.trim())
  const path = useCatalog('/templates')
  const version = (previous?.version ?? 0)+1
  async function save() {
    setBusy(true)
    setMessage('')
    setError('')
    try {
      await request(path,'POST',undefined,{format:'rules-v1',name:name.trim(),version,config})
      setMessage('Saved '+name.trim()+' · v'+version)
      setName('')
      refresh()
    } catch (e) { setError(problemText(e)) } finally { setBusy(false) }
  }
  return <>
    <div className="tools">
      <label>{duplicate ? 'New copy name' : 'Template name'}
        <input value={name} maxLength={80} list={duplicate ? undefined : 'template-names'} disabled={busy}
          onKeyDown={e => { if (e.key === 'Enter') e.preventDefault() }}
          onChange={e => { setName(e.target.value); setMessage(''); setError('') }} /></label>
      {!duplicate && <datalist id="template-names">{Array.from(new Set(library.map(c => c.name))).map(n => <option key={n}>{n}</option>)}</datalist>}
      <button className="button" type="button" disabled={busy || !name.trim() || (duplicate && !!previous)} onClick={save}>
        {busy ? 'Saving…' : duplicate ? 'Duplicate' : previous ? 'Save new version v'+version : 'Save template'}</button>
    </div>
    {previous && <p>{duplicate ? 'Choose an unused name.' : 'Earlier versions and completed imports stay unchanged.'}</p>}
    {message && <p role="status">{message}</p>}
    {error && <Feedback message={error} />}
  </>
}

export function SaveRules({config}: {config: Config}) {
  const [open, setOpen] = useState(false)
  return <div className="monitor inset">
    <button className="text-link" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>Save rules as a template</button>
    {open && <SaveVersion config={config} />}
  </div>
}

function SaveVersion({config}: {config: Config}) {
  const {data, feedback, retry} = useData<Contract[]>(useCatalog('/templates'))
  return feedback ?? (data && <Store config={config} library={data} refresh={retry} />)
}

export function Templates() {
  const {data, feedback, retry} = useData<Contract[]>(useCatalog('/templates'))
  const path = useCatalog('/templates/import')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  async function load(file: File) {
    setError('')
    setMessage('')
    if (file.size > 131072) return setError('Choose a template under 128 KiB.')
    setBusy(true)
    try {
      await request(path,'POST',{file, key: crypto.randomUUID()})
      setMessage('Template saved to the library. Open a draft and choose Use a rule template, then Apply rules to draft.')
      retry()
    } catch (e) { setError(problemText(e)) } finally { setBusy(false) }
  }
  return <div className="monitor">
    <div className="heading"><div><h1>Rule templates</h1><p>Reuse reviewed rules across deliveries. Templates expire with this workspace.</p></div>
      <a className="button primary" href="#/new">New import</a></div>
    <section className="card">
      <h2>Template library</h2>
      <p className="support">Apply a template in Column settings. Edit there, save and review, then reuse its name to create a new version.
        Exports include column names, constraints and allowed values. Store them privately. Imported copies start at v1.</p>
      <label className="tools">Import template JSON<input type="file" accept=".json" disabled={busy}
        onChange={e => { const f=e.target.files?.[0]; if (f) void load(f); e.target.value='' }} /></label>
      {busy && <p role="status">Checking rules…</p>}
      {message && <p role="status">{message}</p>}
      {error && <Feedback message={error} />}
      {feedback}
      {data && !data.length && <p className="notice">No templates yet. Save reviewed rules from an import or load a template file.</p>}
      {data?.map(c => <details key={caption(c)}><summary>{caption(c)} · {c.config.columns.length} columns</summary>
        <Saved config={c.config} />
        <button className="button" onClick={() => download('rules.json',{...c,version:1})}>Export rules</button>
        <Store config={c.config} library={data} refresh={retry} duplicate />
      </details>)}
    </section>
  </div>
}

type Apply = (config: Config) => void
type CopyNotice = (label: string, config: Config) => void

function Check({url, apply, copied}: {url: string; apply?: Apply; copied?: CopyNotice}) {
  const {data, feedback} = useData<Preview>(url)
  if (!data || feedback) return feedback
  if (!data.label) return <p className="support">First delivery. No earlier completed schema to check.</p>
  const config = data.config
  return <div className="drift-check">
    <strong>{data.label}</strong>
    <p className="support">Headers and first {data.sample} rows. Declared changes use the last saved rules. Sample checks are advisory.</p>
    <Findings items={data.findings} />
    {config && apply ? <>
      <details><summary>Preview matching rules</summary><Saved config={config} /></details>
      <p className="support">Applying replaces the settings in this editor. Review before processing.</p>
      <button type="button" className="button primary" onClick={() => { apply(config); copied?.(data.label!,config) }}>Apply rules to draft</button>
    </> : !config && <p className="notice">Headers differ. Rules cannot be copied. Review the fields individually or correct the source.</p>}
  </div>
}

function SelectRules({path, apply, copied}: {path: string; apply: Apply; copied?: CopyNotice}) {
  const {data, feedback} = useData<Contract[]>(useCatalog('/templates'))
  const [index, setIndex] = useState('')
  if (!data || feedback) return feedback
  if (!data.length) return <p>No saved rules yet. <a className="text-link" href="#/templates">Open template library</a></p>
  const selected = index ? data[Number(index)] : undefined
  return <>
    <label>Rule template<select value={index} onChange={e => setIndex(e.target.value)}>
      <option value="">Select a version</option>
      {data.map((c,i) => <option key={i} value={i}>{caption(c)}</option>)}</select></label>
    {selected && <Check key={index} copied={copied} url={path+'/drift?'+new URLSearchParams({name:selected.name,version:String(selected.version)})} apply={apply} />}
  </>
}

export function RuleCheck({path, dataset, apply, copied}: {path: string; dataset?: string; apply?: Apply; copied?: CopyNotice}) {
  const [open, setOpen] = useState(false)
  return <div className="monitor inset">
    {apply && <button type="button" className="text-link" aria-expanded={open} onClick={() => setOpen(!open)}>
      {open ? 'Close template picker' : 'Use a rule template'}</button>}
    {open && apply ? <SelectRules path={path} apply={apply} copied={copied} /> :
      dataset && <Check url={path+'/drift'} apply={apply} copied={copied} />}
  </div>
}
