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

export async function checkAvailability(signal, report, onReady, started = Date.now()) {
  const remaining = () => started + budget - Date.now()
  const active = () => !signal.aborted && remaining() > 0
  let delay = 2000
  while (active()) {
    report('Checking the application and worker…')
    if (await probe('live', signal, remaining()) && active()) {
      report('Checking database access…')
      if (await probe('ready', signal, remaining()) && active()) {
        onReady(application)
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
  if (!signal.aborted) report('We couldn’t confirm availability in two minutes. Retry when convenient. The demo still works.')
}

// This section is independent of the demo, including its filters, navigation and repairs.
export function setupAvailability(section, page) {
  const control = section.querySelector('#control')
  const status = section.querySelector('#status')
  const timer = section.querySelector('#timer')
  const elapsed = section.querySelector('#elapsed')
  const progress = section.querySelector('progress')
  const open = section.querySelector('#open-app')
  let current
  let expires = 0
  let expiryTimer

  function report(message) {
    status.textContent = message
  }

  function hideLink() {
    clearTimeout(expiryTimer)
    expires = 0
    if (section.ownerDocument.activeElement === open) control.focus({ preventScroll: true })
    open.hidden = true
    open.removeAttribute('href')
  }

  function expire() {
    hideLink()
    report('The last check has expired. Check again to open the live app.')
    control.textContent = 'Check availability'
  }

  function offer(url) {
    open.href = url
    open.hidden = false
    expires = Date.now() + 60_000
    expiryTimer = setTimeout(expire, 60_000)
    report('Service and database ready. The link opens a new tab and is available for one minute.')
  }

  function cancel() {
    if (!current) return
    current.abort()
    current = null
    timer.hidden = true
    report('Check cancelled. You can keep using the demo.')
    control.textContent = 'Check availability'
  }

  async function start() {
    hideLink()
    const attempt = new AbortController()
    current = attempt
    control.textContent = 'Cancel check'
    timer.hidden = false
    const started = Date.now()
    function tick() {
      progress.value = Math.min(120, Math.floor((Date.now() - started) / 1000))
      elapsed.textContent = progress.value + ' of 120 seconds elapsed'
    }
    tick()
    const clock = setInterval(tick, 1000)
    try {
      await checkAvailability(attempt.signal, report, offer, started)
    } finally {
      clearInterval(clock)
      if (current === attempt) {
        timer.hidden = true
        current = null
        control.textContent = open.hidden ? 'Retry' : 'Check again'
      }
    }
  }

  // Browser timers may pause while the visitor is in another tab.
  open.onclick = event => {
    if (Date.now() >= expires) {
      event.preventDefault()
      expire()
    }
  }
  section.ownerDocument.addEventListener('visibilitychange', () => {
    if (expires && Date.now() >= expires) expire()
  })
  page.addEventListener('pagehide', () => {
    cancel()
    if (expires) expire()
  })
  control.hidden = false
  control.onclick = () => current ? cancel() : start()
}

if (typeof document !== 'undefined') setupAvailability(document.querySelector('#guide'), window)
