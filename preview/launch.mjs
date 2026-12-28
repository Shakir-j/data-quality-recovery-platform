const application = 'https://data-quality-recovery-platform.onrender.com/'
const budget = 120_000
const requestLimit = 12_000

async function probe(status, signal, remaining) {
  const request = new AbortController()
  const timeout = setTimeout(() => request.abort(), Math.min(requestLimit, remaining))
  try {
    const response = await fetch(application + 'api/v1/health/' + status, {
      mode: 'cors', credentials: 'omit', cache: 'no-store', redirect: 'error',
      referrerPolicy: 'no-referrer', headers: { Accept: 'application/json' },
      signal: AbortSignal.any([signal, request.signal])
    })
    if (response.type === 'opaque' || response.redirected || !response.ok ||
        response.status !== 200 || !/^application\/json(?:\s*;|$)/i.test(response.headers.get('content-type') || '')) {
      return false
    }
    const body = await response.json()
    return !request.signal.aborted && body?.status === status && Object.keys(body).length === 1
  } catch {
    // CORS can conceal an upstream error. A timeout or unreadable response is never proof of health.
    return false
  } finally {
    clearTimeout(timeout)
    request.abort()
  }
}

function pause(ms, signal) {
  return new Promise(resolve => {
    function finish() {
      clearTimeout(timer)
      signal.removeEventListener('abort', finish)
      resolve()
    }
    const timer = setTimeout(finish, ms)
    signal.addEventListener('abort', finish, { once: true })
  })
}

export async function launch(signal, report, navigate, started = Date.now()) {
  const remaining = () => started + budget - Date.now()
  const active = () => !signal.aborted && remaining() > 0
  let delay = 2000
  while (active()) {
    report('Checking the application and worker…')
    if (await probe('live', signal, remaining()) && active()) {
      report('Checking database access…')
      if (await probe('ready', signal, remaining()) && active()) {
        report('Checks passed. Opening the dashboard…')
        navigate(application)
        return
      }
    }
    if (!active()) break
    const left = remaining()
    const wait = left > 2000 ? Math.min(delay, left - 2000) : left
    report(wait < left ? 'Still waiting. Checking again in ' + Math.ceil(wait / 1000) + ' seconds.'
      : 'Finishing the availability check…')
    await pause(wait, signal)
    delay = Math.min(10_000, delay * 2)
  }
  if (!signal.aborted) report('We couldn’t confirm availability within two minutes. Retry or continue with the demo.')
}

function setup() {
  const control = document.querySelector('#control')
  const status = document.querySelector('#status')
  const elapsed = document.querySelector('#elapsed')
  const progress = document.querySelector('progress')
  let current
  const report = message => { status.textContent = message }

  function cancel() {
    if (!current) return
    current.abort()
    current = null
    report('Checks cancelled. No further requests will be sent.')
    control.textContent = 'Retry'
  }

  async function start() {
    if (current) return
    const attempt = new AbortController()
    current = attempt
    control.textContent = 'Cancel'
    const started = Date.now()
    function tick() {
      progress.value = Math.min(120, Math.floor((Date.now() - started) / 1000))
      elapsed.textContent = progress.value + ' of 120 seconds elapsed'
    }
    tick()
    const clock = setInterval(tick, 1000)
    try {
      await launch(attempt.signal, report, url => location.replace(url), started)
    } finally {
      clearInterval(clock)
      if (current === attempt) {
        tick()
        current = null
        control.textContent = 'Retry'
      }
    }
  }

  control.hidden = false
  control.onclick = () => current ? cancel() : start()
  document.querySelectorAll('a').forEach(link => link.addEventListener('click', cancel))
  addEventListener('pagehide', cancel)
  // Loading the dashboard preview, prefetching or opening the bare URL must not start checks.
  if (location.hash === '#start') {
    if (document.prerendering) document.addEventListener('prerenderingchange', start, { once:true })
    else start()
  }
}

if (typeof document !== 'undefined') setup()
