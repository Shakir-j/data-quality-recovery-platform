import { useEffect, useRef, useState } from 'react'
import { connect, ConnectionError, paused, revoke, workspaceChanged, type Problem, type Workspace } from './api'
import { Icon, type SymbolName } from './Icon'
import { History, ImportView, NewImport, Timestamp } from './Imports'
import { Datasets, Timeline } from './Monitoring'
import { Templates } from './Templates'
import { lazy, Suspense } from 'react'
import './monitoring.css'
import { Feedback as FeedbackBanner, WorkspaceScope } from './controls'

const Benchmark = lazy(() => import('./Benchmark').then(m => ({ default: m.Benchmark })))

const areas = [
  ['dashboard', 'Dashboard', 'dashboard'],
  ['new', 'New import', 'upload'],
  ['datasets', 'Datasets', 'database'],
  ['templates', 'Rule templates', 'book'],
  ['details', 'Import details', 'file'],
  ['recovery', 'Recovery & findings', 'shield'],
  ['results', 'Results & export', 'download'],
  ['operations', 'Operations', 'pulse'],
  ['benchmarks', 'Benchmarks', 'chart'],
] as const

const messages: Record<Problem, string> = {
  offline: 'The API is unreachable. Check the connection and try again.',
  storage: 'Workspace storage is unavailable. Wait for the database to reconnect, then try again.',
  expired: 'This session has expired or was revoked. Start a new workspace to continue.',
  changed: workspaceChanged,
  cookies: 'Allow cookies for this site, then try again to keep your workspace open.',
  unexpected: 'We could not verify this workspace. Please try again.',
}

function Navigation({ close, active }: { close: () => void; active: string }) {
  return <>
    <div className="brand"><img src="/mark.svg" width="37" height="37" alt="" />
      <div>Data Quality<span>Recovery Platform</span></div>
      <button type="button" className="mobile icon" aria-label="Close navigation" onClick={close}><Icon name="close" /></button>
    </div>
    <nav aria-label="Workspace">
      <p className="section-label">Workspace</p>
      {areas.slice(0,-2).map(([slug, label, icon]) => slug !== 'details' || active === 'details' ?
        <a key={slug} href={slug === 'details' ? location.hash : '#/' + slug} onClick={close} aria-current={active === slug ? 'page' : undefined}><Icon name={icon} />{label}</a> :
        null)}
      <p className="section-label">Insights</p>
      {areas.slice(-2).map(([slug,label,icon]) => <a key={slug} href={'#/'+slug} onClick={close}
        aria-current={active === slug ? 'page' : undefined}><Icon name={icon} />{label}</a>)}
    </nav>
    <div className="side-bottom">
      <a href={import.meta.env.PROD ? '/openapi.json' : 'http://127.0.0.1:8000/docs'} target="_blank" rel="noreferrer">
        <Icon name="book" />{import.meta.env.PROD ? 'API schema' : 'API documentation'}<Icon name="arrow" size={16} />
      </a>
      <div className="local"><span><Icon name="database" size={19} /></span>
        <div>{import.meta.env.PROD ? 'Hosted demo' : 'Local environment'}<small>PostgreSQL 18</small></div>
      </div>
    </div>
  </>
}

function Detail({ icon, title, children }: { icon: SymbolName; title: string; children: React.ReactNode }) {
  return <div className="detail">
    <span className="detail-icon"><Icon name={icon} size={19} /></span>
    <div><dt>{title}</dt><dd>{children}</dd></div>
  </div>
}

function WorkspaceInfo({ session, end }: { session: Workspace; end: () => void }) {
  const [copy, setCopy] = useState('')
  const dialog = useRef<HTMLDialogElement>(null)
  async function copyId() {
    try {
      await navigator.clipboard.writeText(session.id)
      setCopy('Copied')
    } catch {
      setCopy(session.id)
    }
  }
  useEffect(() => {
    if (!copy) return
    const t = setTimeout(() => setCopy(''), 5000)
    return () => clearTimeout(t)
  }, [copy])

  return <section className="card session" aria-labelledby="session-title">
    <div className="flex items-center justify-between gap-3">
      <h2 id="session-title">Workspace session</h2>
      <button className="end" onClick={() => dialog.current?.showModal()}><Icon name="exit" size={16} />End session</button>
    </div>
    <dl>
      <Detail icon="id" title="Workspace ID">
        <code title={session.id}>{session.id.slice(0, 8)}…{session.id.slice(-4)}</code>
        <button className="icon copy" aria-label="Copy workspace ID" title="Copy workspace ID" onClick={copyId}>
          <Icon name={copy === 'Copied' ? 'check' : 'copy'} size={15} /></button>
        <span role="status" className="copy-result">{copy}</span>
      </Detail>
      <Detail icon="calendar" title="Created"><Timestamp value={session.created_at} /></Detail>
      <Detail icon="clock" title="Expires"><Timestamp value={session.expires_at} /></Detail>
    </dl>
    <dialog ref={dialog} aria-labelledby="end-title">
      <h2 id="end-title">End this session?</h2>
      <p>This browser will lose access to the current workspace. A new session will have a different workspace ID.</p>
      <div className="flex justify-end gap-3">
        <button className="button" onClick={() => dialog.current?.close()}>Cancel</button>
        <button className="button danger" onClick={() => { dialog.current?.close(); end() }}>End session</button>
      </div>
    </dialog>
  </section>
}

export function App() {
  const [route, setRoute] = useState(location.hash)
  const previous = useRef(location.hash)
  const [revision, setRevision] = useState(0)
  const detailId = /^#\/imports\/([\da-f-]{36})$/.exec(route)?.[1]
  const dataset = /^#\/datasets\/([\da-f-]{36})$/.exec(route)?.[1]
  const destination = /^#\/new\/([\da-f-]{36})$/.exec(route)?.[1]
  const active = detailId ? 'details' : route === '#/new' || destination ? 'new' : route === '#/results' ? 'results'
    : dataset || route === '#/datasets' ? 'datasets' : route === '#/templates' ? 'templates'
    : route === '#/benchmarks' ? 'benchmarks' : route === '#/operations' ? 'operations'
    : route === '#/recovery' ? 'recovery' : 'dashboard'
  const title = areas.find(([name]) => active === name)?.[1]
  const [workspace, setWorkspace] = useState<Workspace>()
  const [problem, setProblem] = useState<Problem>()
  const [busy, setBusy] = useState(true)
  const [ended, setEnded] = useState(false)
  const [collapsed, setCollapsed] = useState(false)
  const drawer = useRef<HTMLDialogElement>(null)
  const pending = useRef(false)

  async function update(action: 'start' | 'refresh' | 'end', quiet = false) {
    if (pending.current) return
    pending.current = true
    if (!quiet) setBusy(true)
    try {
      if (action === 'end') {
        if (!workspace) return
        await revoke(workspace.id)
        setWorkspace(undefined)
        setEnded(true)
        location.hash = '/dashboard'
      } else {
        const next = await connect(action === 'refresh')
        if (workspace && workspace.id !== next.id) throw new ConnectionError('changed')
        setWorkspace(next)
        if (!quiet) setRevision(n => n + 1)
        setEnded(false)
      }
      setProblem(undefined)
    } catch (error) {
      const cause = error instanceof ConnectionError ? error.problem : 'unexpected'
      if (cause === 'expired' || cause === 'changed') setWorkspace(undefined)
      setProblem(cause)
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  useEffect(() => {
    void update('start')
    const navigate = () => {
      if (location.hash !== previous.current && document.querySelector('.repair-page[data-unsaved]') &&
        !window.confirm('Leave this import and discard unsaved repair selections and edits?')) {
        window.history.replaceState(null,'',location.pathname+location.search+previous.current)
        return
      }
      previous.current = location.hash
      setRoute(location.hash)
      window.scrollTo(0, 0)
      document.getElementById('main')?.focus({ preventScroll: true })
    }
    navigate()
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  useEffect(() => {
    document.title = title + ' · Data Quality and Recovery Platform'
  }, [title])

  useEffect(() => {
    if (!workspace || ended || problem === 'expired') return
    const check = () => {
        if (!paused()) void update('refresh', true)
    }
    const timer = window.setInterval(check, 30000)
    document.addEventListener('visibilitychange', check)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', check)
    }
  }, [workspace, ended, problem])

  const state = busy ? 'Checking connection' : problem === 'expired' || ended ? 'Session ended' :
    problem ? 'Disconnected' : 'Connected'
  const restart = ended || problem === 'expired'

  return <div className={collapsed ? 'shell collapsed' : 'shell'}>
    <a className="skip" href="#main" onClick={e => { e.preventDefault(); document.getElementById('main')?.focus() }}>Skip to content</a>
    <aside id="sidebar"><Navigation active={active} close={() => {}} /></aside>
    <dialog className="drawer" ref={drawer} aria-label="Navigation"
      onClick={e => { if (e.target === drawer.current) drawer.current.close() }}>
      <div><Navigation active={active} close={() => drawer.current?.close()} /></div>
    </dialog>
    <div className="page">
      <header className="topbar">
        <button className="icon desktop" aria-label="Toggle sidebar" aria-expanded={!collapsed} aria-controls="sidebar"
          onClick={() => setCollapsed(!collapsed)}><Icon name="panel" size={19} /></button>
        <button className="icon mobile" aria-label="Open navigation" onClick={() => drawer.current?.showModal()}>
          <Icon name="menu" size={21} /></button>
        <div className="crumb"><a href="#/dashboard">Workspace</a><Icon name="right" size={14} />{title}</div>
        <span role="status" className="connection" data-online={state === 'Connected'}>{state}</span>
      </header>
      <main id="main" tabIndex={-1}>
        <WorkspaceScope.Provider value={workspace?.id}>
        {active === 'dashboard' && <div className="heading">
          <div><h1>Dashboard</h1><p>Review current outcomes and prioritize imports that need attention.</p></div>
          {workspace && <div className="actions">
            <button className="button" disabled={busy} onClick={() => update('refresh')}>
              <Icon name="refresh" size={16} />Refresh</button>
            <a href="#/new" className="button primary"><Icon name="upload" size={16} />New import</a>
          </div>}
        </div>}
        {workspace && problem && <FeedbackBanner message={messages[problem]} />}
        {ended || !workspace ?
          <section className="card empty feedback" role={problem ? 'alert' : 'status'}>
            <Icon name={busy ? 'refresh' : restart ? 'shield' : 'alert'} size={30} />
            <h2>{busy ? 'Connecting to your workspace…' : restart ? 'Session ended' : 'Connection unavailable'}</h2>
            {!busy && <>
              <p>{problem ? messages[problem] : 'You can now start a separate temporary workspace.'}</p>
              {problem === 'changed' ?
                <button className="button primary" onClick={() => location.reload()}>Reload</button> :
                <button className="button primary" onClick={() => update(workspace ? 'refresh' : 'start')}>
                  {restart ? 'Start new session' : 'Try again'}
                </button>}
            </>}
          </section> :
          detailId ? <ImportView key={workspace.id + detailId} id={detailId} /> :
          active === 'new' ? <NewImport key={workspace.id + route} workspaceId={workspace.id} destination={destination} /> :
          dataset ? <Timeline key={workspace.id + dataset} id={dataset} /> :
          active === 'datasets' ? <Datasets key={workspace.id} /> :
          active === 'templates' ? <Templates key={workspace.id} /> :
          active === 'benchmarks' ? <>
            <div className="heading"><div><h1>Benchmarks</h1><p>Offline experiments · Public and synthetic data</p></div></div>
            <Suspense fallback={<p role="status" className="waiting">Loading evidence…</p>}><Benchmark expanded /></Suspense>
          </> : active === 'operations' ? <>
            <div className="heading"><div><h1>Operations</h1><p>Import processing and recovery in this workspace</p></div></div>
            <History key={'ops'+workspace.id} workspaceId={workspace.id} revision={revision} operations />
          </> : active === 'recovery' ? <>
            <div className="heading"><div><h1>Recovery &amp; findings</h1>
              <p>Review interruptions, retries, conflicts, invalid records and previous corrections.</p></div></div>
            <History key={'recovery' + workspace.id} workspaceId={workspace.id} revision={revision} recovery />
          </> : active === 'results' ? <>
            <div className="heading"><div><h1>Results &amp; export</h1>
              <p>Open a completed import to inspect its records and download results.</p></div></div>
            <History key={'results' + workspace.id} workspaceId={workspace.id} revision={revision} completed />
          </> : <>
            <History key={workspace.id} workspaceId={workspace.id} revision={revision} />
            <a className="offline-link text-link" href="#/benchmarks"><Icon name="chart"/>Benchmark evidence · Offline evaluation <Icon name="right" size={16}/></a>
            <WorkspaceInfo session={workspace} end={() => update('end')} />
          </>}
        </WorkspaceScope.Provider>
      </main>
    </div>
  </div>
}
