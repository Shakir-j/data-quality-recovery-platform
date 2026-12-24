import { createContext, useContext, useEffect, useState } from 'react'
import { paused, problemText, request } from './api'

export const pages = (n: number) => n.toLocaleString('en-US')

export const WorkspaceScope = createContext<string | undefined>(undefined)

// A second tab can replace the session cookie while a reviewed template is still open.
export function useCatalog(path: string) {
  const id = useContext(WorkspaceScope)
  return id ? path + '?workspace_id=' + id : path
}

export function Feedback({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="notice problem" role="alert">{message}
    {retry && <button type="button" className="text-link" onClick={retry}>Try again</button>}</div>
}


export function Pager({ offset, total, limit, change }: {
  offset: number; total: number; limit: number; change: (next: number) => void
}) {
  if (total <= limit) return null
  return <div className="pager">
    <span>{pages(offset + 1)}–{pages(Math.min(offset + limit, total))} of {pages(total)}</span>
    <button className="button" disabled={!offset} onClick={() => change(offset - limit)}>Previous</button>
    <button className="button" disabled={offset + limit >= total} onClick={() => change(offset + limit)}>Next</button>
  </div>
}

export function useData<T>(path: string, revision = 0, poll?: (data: T) => boolean | number) {
  const [value, setValue] = useState<{ path: string; data: T }>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let live = true
    let timer: number | undefined
    let running = false
    let backoff = 3000
    function schedule(ms: number) {
      window.clearTimeout(timer)
      if (live && !document.hidden) timer = window.setTimeout(() => {
        if (paused()) schedule(5000)
        else void load()
      }, ms)
    }
    function visible() {
      window.clearTimeout(timer)
      if (!document.hidden) void load()
    }
    async function load() {
      if (running || !live) return
      running = true
      try {
        const data: T = await (await request(path)).json()
        if (!live) return
        setError('')
        setValue({ path, data })
        const delay = poll?.(data)
        backoff = 3000
        if (delay) schedule(typeof delay === 'number' ? delay : 1200)
        else document.removeEventListener('visibilitychange', visible)
      } catch (problem) {
        if (live) setError(problemText(problem))
        if (poll) {
          schedule(backoff)
          backoff = Math.min(30000,backoff*2)
        }
      } finally { running = false }
    }
    if (poll) document.addEventListener('visibilitychange', visible)
    void load()
    return () => {
      live = false
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', visible)
    }
  }, [path, revision, attempt, poll])
  const retry = () => setAttempt(n => n + 1)
  const data = value?.path === path ? value.data : undefined
  const feedback = error ? <Feedback message={error} retry={retry} /> :
    !data ? <p className="waiting" role="status">Loading…</p> : null
  return { data, feedback, retry }
}
