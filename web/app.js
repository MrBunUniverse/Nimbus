import { createInspector } from './inspector.js'
const $ = (selector) => document.querySelector(selector)
const put = (selector, value) => {
  const node = $(selector)
  if (node.textContent !== String(value)) node.textContent = value
}
const fmt = (n) => (n == null ? '—' : n.toLocaleString('en-US', { maximumFractionDigits: 2 }))
function time(seconds) {
  if (seconds == null) return '—'
  const s = Math.max(0, Math.round(seconds))
  if (s < 60) return s + 's'
  if (s < 3600) return Math.floor(s / 60) + 'm ' + (s % 60) + 's'
  return Math.floor(s / 3600) + 'h ' + (Math.floor(s / 60) % 60) + 'm'
}
const url = (j) => '/api/jobs/' + encodeURIComponent(j.id)
const frame = (j, n) => url(j) + '/frames/' + n + '.png'
const labels = {
  preparing: 'Preparing',
  rendering: 'Rendering',
  finishing: 'Finishing',
  done: 'Finished',
  failed: 'Failed',
  cancelled: 'Cancelled',
}
const past = (j) => ['done', 'failed', 'cancelled'].includes(j.status)
let state,
  revision = 0,
  polling = false,
  posting = false
function error(message) {
  put('#error p', message)
  $('#error').showModal()
}
async function request(path, options) {
  const response = await fetch(path, options)
  const data = await response.json()
  if (!response.ok) throw Error(data.error)
  return data
}
async function poll() {
  if (polling || posting) return
  polling = true
  const version = revision
  try {
    const data = await request('/api/state', { cache: 'no-store', signal: AbortSignal.timeout(7000) })
    if (version === revision) update(data)
  } catch {
    if (version === revision) $('#offline').hidden = false
  } finally {
    polling = false
  }
}
async function post(path, body = {}, sheet) {
  if (posting) return
  revision++
  posting = true
  try {
    const data = await request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    sheet?.close()
    update(data)
    return true
  } catch (e) {
    error(e.message)
  } finally {
    posting = false
  }
}
function confirmAction(title, reason, action, path) {
  put('#question', title)
  put('#reason', reason)
  put('#yes', action)
  $('#yes').onclick = () => post(path, {}, $('#confirm'))
  $('#confirm').showModal()
}
for (const button of document.querySelectorAll('.close'))
  button.onclick = () => button.closest('dialog').close()
$('#stop').onclick = () =>
  confirmAction(
    'Stop GPU now?',
    'The queue will pause. The current job will return to the queue.',
    'Stop GPU',
    '/api/gpu/stop',
  )
$('#pause').onclick = () => post('/api/queue', { running: !state.queue_running })
$('#player').onclose = () => {
  $('video').removeAttribute('src')
  $('video').load()
}
function button(parent, text, action, label) {
  const b = document.createElement('button')
  b.textContent = text
  b.onclick = action
  if (label) {
    b.title = label
    b.setAttribute('aria-label', label)
  }
  parent.append(b)
  return b
}
const menu = $('#menu')
let opener
menu.onkeydown = (e) => {
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key]
  if (!step) return
  e.preventDefault()
  const items = [...menu.children]
  items.at((items.indexOf(document.activeElement) + step) % items.length).focus()
}
let openedAt // a page still settling from a scroll must not close it
addEventListener('scroll', () => Math.abs(scrollY - openedAt) > 4 && menu.hidePopover())
addEventListener('resize', () => menu.hidePopover())
// items: [text, action, class]
function more(parent, j, items) {
  const b = button(parent, '⋯', null, 'More actions for ' + j.name)
  b.title = 'More'
  b.classList.add('more')
  b.setAttribute('aria-haspopup', 'menu')
  b.popoverTargetElement = menu // the browser opens and closes it after this click
  b.onclick = () => {
    if (opener !== b) menu.hidePopover()
    opener = b
    openedAt = scrollY
    menu.replaceChildren()
    for (const [text, run, name = ''] of items) {
      const item = button(menu, text, () => {
        menu.hidePopover()
        run()
      })
      item.className = name
      item.setAttribute('role', 'menuitem')
    }
    menu.firstElementChild.autofocus = true
    const at = b.getBoundingClientRect(),
      { clientWidth, clientHeight } = document.documentElement
    const above = at.bottom + 50 + 42 * items.length > clientHeight
    menu.style.right = Math.min(clientWidth - at.right, clientWidth - 182) + 'px' // 170px wide plus a margin
    menu.style.top = above ? 'auto' : at.bottom + 4 + 'px'
    menu.style.bottom = above ? clientHeight - at.top + 4 + 'px' : 'auto'
  }
}
const fullName = (j) => (j.settings.video === false ? 'Render all frames' : 'Render full video')
function play(j) {
  $('video').src = url(j) + '/video'
  $('#player').showModal()
  $('video')
    .play()
    .catch(() => {})
}
function actions(parent, j) {
  const act = (name) => () => post(url(j) + '/' + name)
  const hero = parent.id === 'actions'
  if (j.status === 'queued') {
    button(parent, '↑', () => post(url(j) + '/move', { by: -1 }), 'Move up')
    button(parent, '↓', () => post(url(j) + '/move', { by: 1 }), 'Move down')
    button(parent, '×', act('remove'), 'Remove from queue')
  } else if (!past(j)) {
    button(parent, 'Cancel', () =>
      confirmAction(
        'Cancel “' + j.name + '”?',
        'Rendered frames will be kept.',
        'Cancel job',
        url(j) + '/cancel',
      ),
    )
  } else {
    const items = []
    const main =
      j.status !== 'done'
        ? ['Retry', act('retry')]
        : j.kind === 'test'
          ? [fullName(j), act('full')]
          : j.video && ['Play video', () => play(j)]
    if (main) button(parent, ...main).classList.toggle('primary', hero)
    if (hero) button(parent, 'Edit settings', () => inspector.edit(j))
    else items.push(['Edit settings', () => inspector.edit(j)])
    if (j.output_dir) {
      if (main) items.push(['Show in Finder', act('reveal')])
      else button(parent, 'Show in Finder', act('reveal'))
    }
    items.push([
      'Remove…',
      () =>
        confirmAction(
          'Remove “' + j.name + '”?',
          'Files on disk will be kept.',
          'Remove',
          url(j) + '/remove',
        ),
      'failed',
    ])
    more(parent, j, items)
  }
}
function spec(j) {
  const s = j.settings
  const changes = Object.keys(s.changes || {}).length
  return [
    j.kind === 'test' && '5-frame test',
    s.gpu,
    j.width && j.height ? j.width + ' × ' + j.height : s.height && s.height + 'p',
    s.samples && s.samples + ' samples',
    s.fps && s.fps + ' fps',
    changes && changes + (changes === 1 ? ' change' : ' changes'),
  ]
    .filter(Boolean)
    .map((value) => value.replaceAll(' ', '\u00a0'))
    .join('\u00a0· ')
}
const clock = (date) => date.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })
function day(date) {
  const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const away = Math.round((start(date) - start(new Date())) / 864e5)
  return (
    { 0: 'Today', 1: 'Tomorrow', [-1]: 'Yesterday' }[away] ||
    date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
  )
}
function finished(j) {
  if (!j.finished) return ''
  const date = new Date(j.finished * 1000)
  return day(date) + ', ' + clock(date) + (j.seconds ? '\u00a0· took ' + time(j.seconds) : '')
}
// Rounded up to 5 minutes, because the estimate moves a little with every frame
function ready(j) {
  if (j.eta_s == null) return ''
  const date = new Date(Math.ceil((Date.now() + j.eta_s * 1000) / 3e5) * 3e5)
  const name = day(date)
  return 'Done around ' + (name === 'Today' ? '' : name + ', ') + clock(date)
}
const estimate = (j) =>
  j.estimate
    ? 'Full render ≈ ' +
      time(j.estimate.seconds) +
      (j.estimate.units == null ? '' : ' · ' + fmt(j.estimate.units) + ' units')
    : ''
const signature = (j) =>
  JSON.stringify([
    j.id,
    j.status,
    j.video,
    j.output_dir,
    j.status === 'done' ? j.frame_numbers : null,
    j.kind,
  ])
let selected, current, pending
function preview(src) {
  const img = $('#picture')
  if (!src || pending === src) return
  if (!src.startsWith('/api/jobs/')) return
  if (img.getAttribute('src') === src) {
    pending = null
    return
  }
  pending = src
  const next = new Image()
  next.onload = () => {
    if (pending !== src) return
    pending = null
    img.replaceWith(next)
    next.id = 'picture'
    next.alt = 'Rendered frame'
    $('#waiting').hidden = true
  }
  next.onerror = () => {
    if (pending === src) pending = null
  }
  next.src = src
}
function filmstrip(parent, j, choose) {
  for (const n of j.frame_numbers || []) {
    const b = button(
      parent,
      '',
      () => {
        choose(n)
        for (const sibling of parent.children) sibling.setAttribute('aria-pressed', sibling === b)
      },
      'Frame ' + n,
    )
    const img = new Image()
    img.alt = ''
    img.src = frame(j, n)
    b.append(img)
    b.setAttribute('aria-pressed', n === j.frame_numbers.at(-1))
  }
}
function feature(j) {
  const active = ['preparing', 'rendering', 'finishing'].includes(j.status)
  // Very tall pictures keep a wide frame, so the buttons stay on screen
  $('.stage').style.setProperty('--shape', Math.max(4 / 3, j.width / j.height || 16 / 9))
  if (current !== signature(j)) {
    const changedJob = !current || JSON.parse(current)[0] !== j.id
    current = signature(j)
    selected = pending = null
    if (changedJob || !j.latest) {
      $('#waiting').hidden = false
      $('#picture').hidden = true
      $('#picture').removeAttribute('src')
    }
    $('#film').replaceChildren()
    $('#actions').replaceChildren()
    actions($('#actions'), j)
    if (j.kind === 'test' && j.status === 'done')
      filmstrip($('#film'), j, (n) => {
        selected = frame(j, n)
        preview(selected)
      })
  }
  put(
    '#waiting',
    j.latest ? 'Loading frame…' : active ? 'Waiting for the first frame…' : 'No frame available',
  )
  preview(selected || j.latest)
  put('#status', labels[j.status])
  $('#status').className = active ? 'live' : j.status
  put('#title', j.name.replaceAll('_', '_\u200b'))
  put('#spec', spec(j))
  $('#progress').hidden = !active
  const pct = j.frames_total ? (100 * j.frames_done) / j.frames_total : 0
  put('#percent', Math.floor(pct) + '%')
  put('#eta', j.eta_s == null ? '' : time(j.eta_s) + ' left')
  put('#ready', ready(j))
  $('#meter').setAttribute('aria-valuenow', Math.floor(pct))
  $('#meter div').style.width = pct + '%'
  const tab =
    j.status === 'rendering' ? Math.floor(pct) + '%' : j.status === 'done' ? 'Done' : labels[j.status]
  put('title', tab + ' · ' + j.name)
  put('#count', fmt(j.frames_done) + ' of ' + fmt(j.frames_total) + ' frames')
  put('#speed', j.sec_per_frame == null ? '' : fmt(j.sec_per_frame) + ' s/frame')
  put(
    '#detail',
    j.error ||
      (active && j.status !== 'rendering' && j.note) ||
      [
        fmt(j.units_used) + ' units used',
        finished(j),
        active && j.units_left_est != null && '≈ ' + fmt(j.units_left_est) + ' more',
      ]
        .filter(Boolean)
        .join('\u00a0· '),
  )
  $('#detail').className = j.error ? 'failed' : ''
  put('#estimate', estimate(j))
}
function rows(parent, list) {
  const old = new Map([...parent.children].map((row) => [row.dataset.key, row]))
  list.forEach((j, i) => {
    const key = signature(j)
    let row = old.get(key)
    if (!row) {
      row = document.createElement('article')
      row.className = 'row'
      row.dataset.key = key
      row.innerHTML =
        '<svg><use href="#cube"/></svg><div class="meta"><h3></h3><p></p><p></p><p></p></div><div class="controls"></div>'
      row.querySelector('h3').textContent = j.name.replaceAll('_', '_\u200b')
      row.querySelector('p').textContent = [j.status !== 'done' && labels[j.status], spec(j)]
        .filter(Boolean)
        .join('\u00a0· ')
      actions(row.lastElementChild, j)
      if (j.kind === 'test' && j.status === 'done') {
        const strip = document.createElement('div')
        strip.className = 'strip'
        row.querySelector('.meta').append(strip)
        filmstrip(strip, j, (n) => {
          $('#still img').src = frame(j, n)
          $('#still').showModal()
        })
      }
    }
    old.delete(key)
    const thumb = row.querySelector('img.thumb')
    if (j.latest?.startsWith('/api/jobs/')) {
      const image = thumb || new Image()
      if (!thumb) {
        image.className = 'thumb'
        image.alt = ''
        row.prepend(image)
      }
      if (image.getAttribute('src') !== j.latest) image.src = j.latest
    } else thumb?.remove()
    const [, when, note] = row.querySelectorAll('p')
    const text = [finished(j), estimate(j).replaceAll(' ', '\u00a0')].filter(Boolean).join('\u00a0· ')
    if (when.textContent !== text) when.textContent = text
    note.textContent = j.error || (j.status === 'queued' && j.note) || ''
    note.className = j.error ? 'failed' : ''
    if (j.status === 'queued') {
      const buttons = row.querySelectorAll('button')
      buttons[0].disabled = i === 0
      buttons[1].disabled = i === list.length - 1
    }
    if (parent.children[i] !== row) {
      const focus = row.contains(document.activeElement) && document.activeElement
      parent.insertBefore(row, parent.children[i] || null)
      if (focus) focus.focus({ preventScroll: true })
    }
  })
  old.forEach((row) => row.remove())
}
let shown
function notes(list) {
  list = list.filter(Boolean)
  if (shown === (shown = JSON.stringify(list))) return
  $('#notes').replaceChildren(
    ...list.map(([level, text]) => {
      const note = document.createElement('div')
      note.className = 'note ' + level
      const p = document.createElement('p')
      p.textContent = text
      note.append(p)
      if (level === 'bad') {
        note.setAttribute('role', 'alert')
        const link = document.createElement('a')
        link.href = 'https://colab.research.google.com/'
        link.target = '_blank'
        link.rel = 'noopener'
        link.textContent = 'Open Colab'
        note.append(link)
      }
      return note
    }),
  )
}
// One blue button at a time: the page's own next step, or Test after a setting changes
function emphasis() {
  const job = $('#feature').hidden ? null : hero
  document.body.classList.toggle(
    'settled',
    $('#pause').className === 'primary' ||
      (!!job && !!$('#actions .primary') && inspector.matches(job)),
  )
  document.body.classList.toggle('resume', $('#pause').className === 'primary')
}
let hero
function update(data) {
  state = data
  const { account: a, gpu: g, jobs, prefs } = data
  $('#offline').hidden = true
  $('#mode').hidden = data.mode !== 'simulated'
  $('#stop').hidden = g.state === 'off'
  $('#stop').disabled = g.state === 'stopping'
  put(
    '#gpu',
    [g.type || 'GPU', g.state, g.since && '· ' + time(Date.now() / 1000 - g.since)]
      .filter(Boolean)
      .join(' '),
  )
  const trouble = g.note || (g.state === 'error' && 'GPU error. Check Colab.')
  $('#gpu').className = trouble ? 'bad' : g.state === 'off' ? '' : 'on'
  put('#balance', fmt(a.units) + ' units left' + (a.rate > 0 ? ' · ' + fmt(a.rate) + '/h' : ''))
  const active = jobs.find((j) => ['preparing', 'rendering', 'finishing'].includes(j.status))
  const queued = jobs.filter((j) => j.status === 'queued')
  inspector.sync()
  const history = jobs
    .filter(past)
    .sort((x, y) => y.finished - x.finished)
  hero = active || history.shift()
  notes([
    trouble && ['bad', trouble],
    !a.connected && ['warn', 'Colab account disconnected.'],
    a.units != null &&
      a.units <= prefs.reserve_units + (active?.units_left_est || a.rate || 0) && [
        'warn',
        fmt(a.units) + ' units left. The farm stops at ' + prefs.reserve_units + '.',
      ],
    data.disk_free_gb != null &&
      data.disk_free_gb < 5 && ['warn', 'Low disk space. ' + fmt(data.disk_free_gb) + ' GB free.'],
    a.other_sessions > 0 && ['warn', 'Another Colab session is running.'],
  ])
  $('#empty').hidden = !!hero
  $('#empty').classList.toggle('compact', queued.length > 0)
  $('#feature').hidden = !hero
  if (hero) feature(hero)
  else {
    current = pending = null
    put('title', 'Render Farm')
  }
  $('#queue').hidden = !jobs.length && data.queue_running
  put('#total', queued.length)
  put('#pause', data.queue_running ? 'Pause queue' : 'Resume queue')
  const enough = a.units == null || a.units > prefs.reserve_units
  $('#pause').className = !data.queue_running && queued.length && enough ? 'primary' : ''
  put(
    '#hint',
    !data.queue_running
      ? active
        ? 'The queue will pause after this job.'
        : 'Queue paused.'
      : queued.length
        ? ''
        : 'No jobs waiting. Drop a .blend file to add one.',
  )
  rows($('#jobs'), queued)
  $('#history').hidden = !history.length
  rows($('#past'), history)
  if (opener && !opener.isConnected) menu.hidePopover()
  emphasis()
}
const prefs = $('#prefs form')
$('#preferences').onclick = () => {
  if (!state) return error('Waiting for the local server.')
  for (const input of prefs.querySelectorAll('input')) input.value = state.prefs[input.name]
  $('#prefs').showModal()
}
prefs.onsubmit = (e) => {
  e.preventDefault()
  post(
    '/api/prefs',
    {
      reserve_units: prefs.elements.reserve_units.valueAsNumber,
      idle_minutes: prefs.elements.idle_minutes.valueAsNumber,
    },
    $('#prefs'),
  )
}
const inspector = createInspector({
  error,
  gpus: () => state.gpus,
  submit: (body) => post('/api/jobs', body),
  changed: emphasis,
})
function upload(file) {
  if (!file || $('dialog[open]:not(#inspector)')) return
  if (!state) return error('Waiting for the local server.')
  if (!/\.blend$/i.test(file.name)) return error('Choose a .blend file.')
  const dialog = $('#upload')
  const meter = $('#upload progress')
  meter.value = 0
  put('#phase', 'Uploading…')
  put('#filename', file.name)
  dialog.showModal()
  const xhr = new XMLHttpRequest()
  xhr.open('POST', '/api/files?name=' + encodeURIComponent(file.name))
  xhr.responseType = 'json'
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) meter.value = (e.loaded / e.total) * 100
  }
  xhr.upload.onload = () => {
    put('#phase', 'Reading scene…')
    meter.removeAttribute('value')
  }
  xhr.onload = () => {
    dialog.close()
    if (xhr.status >= 400 || !xhr.response) error(xhr.response?.error || 'Could not read this file.')
    else inspector.load(xhr.response)
  }
  xhr.onerror = () => {
    dialog.close()
    error('Upload failed. Check the local server.')
  }
  $('#abort').onclick = () => {
    xhr.abort()
    dialog.close()
  }
  dialog.oncancel = () => xhr.abort()
  xhr.send(file)
}
for (const pick of document.querySelectorAll('.pick')) pick.onclick = () => $('#file').click()
$('#file').onchange = (e) => {
  upload(e.target.files[0])
  e.target.value = ''
}
window.ondragover = (e) => {
  e.preventDefault()
  if (!$('dialog[open]:not(#inspector)') && e.dataTransfer.types.includes('Files'))
    $('#drop').hidden = false
}
window.ondragleave = (e) => {
  if (!e.relatedTarget) $('#drop').hidden = true
}
window.ondrop = (e) => {
  e.preventDefault()
  $('#drop').hidden = true
  upload(e.dataTransfer.files[0])
}
poll()
setInterval(poll, 1000)
