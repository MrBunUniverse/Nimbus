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
function actions(parent, j) {
  const act = (name) => () => post(url(j) + '/' + name)
  if (j.status === 'queued') {
    button(parent, '↑', () => post(url(j) + '/move', { by: -1 }), 'Move up')
    button(parent, '↓', () => post(url(j) + '/move', { by: 1 }), 'Move down')
    button(parent, '×', act('remove'), 'Remove from queue')
  } else if (!j.finished && !['done', 'failed', 'cancelled'].includes(j.status)) {
    button(parent, 'Cancel', () =>
      confirmAction(
        'Cancel “' + j.name + '”?',
        'Rendered frames will be kept.',
        'Cancel job',
        url(j) + '/cancel',
      ),
    )
  } else {
    if (j.status !== 'done') button(parent, 'Retry', act('retry')).className = 'primary'
    else if (j.kind === 'test') button(parent, 'Render full video', act('full')).className = 'primary'
    if (j.video)
      button(parent, 'Play video', () => {
        $('video').src = url(j) + '/video'
        $('#player').showModal()
        $('video')
          .play()
          .catch(() => {})
      }).classList.toggle('primary', j.kind === 'full' && j.status === 'done' && parent.id === 'actions')
    if (j.output_dir) button(parent, 'Show in Finder', act('reveal'))
    button(parent, 'Remove', () =>
      confirmAction(
        'Remove “' + j.name + '”?',
        'Files on disk will be kept.',
        'Remove',
        url(j) + '/remove',
      ),
    )
  }
}
function spec(j) {
  const s = j.settings
  return [
    j.kind === 'test' && '5-frame test',
    s.gpu,
    j.width && j.height ? j.width + ' × ' + j.height : s.height && s.height + 'p',
    s.samples && s.samples + ' samples',
    s.fps && s.fps + ' fps',
  ]
    .filter(Boolean)
    .map((value) => value.replaceAll(' ', '\u00a0'))
    .join('\u00a0· ')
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
        '<svg><use href="#cube"/></svg><div class="meta"><h3></h3><p></p><p></p></div><div class="controls"></div>'
      row.querySelector('h3').textContent = j.name
      row.querySelector('p').textContent = [labels[j.status], spec(j), estimate(j)]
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
    const note = row.querySelector('p:nth-of-type(2)')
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
  $('#gpu').className = g.state === 'off' ? '' : 'on'
  put('#balance', fmt(a.units) + ' units left' + (a.rate > 0 ? ' · ' + fmt(a.rate) + '/h' : ''))
  const active = jobs.find((j) => ['preparing', 'rendering', 'finishing'].includes(j.status))
  const queued = jobs.filter((j) => j.status === 'queued')
  const past = jobs
    .filter((j) => ['done', 'failed', 'cancelled'].includes(j.status))
    .sort((x, y) => y.finished - x.finished)
  const hero = active || past.shift()
  put(
    '#notes',
    [
      g.note || (g.state === 'error' && 'GPU error. Check Colab.'),
      !a.connected && 'Colab account disconnected.',
      a.units != null &&
        a.units <= prefs.reserve_units + (active?.units_left_est || a.rate || 0) &&
        'Low units. Stop limit is ' + prefs.reserve_units + '.',
      data.disk_free_gb != null &&
        data.disk_free_gb < 5 &&
        'Low disk space. ' + fmt(data.disk_free_gb) + ' GB free.',
      a.other_sessions > 0 && 'Another Colab session is running.',
    ]
      .filter(Boolean)
      .join('\n'),
  )
  $('#notes').className = g.state === 'error' || g.note ? 'failed' : ''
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
  $('#pause').className = data.queue_running ? '' : 'primary'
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
  $('#history').hidden = !past.length
  rows($('#past'), past)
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
const form = $('#settings')
$('#sceneName').onkeydown = (e) => {
  if (e.key === 'Enter' && !e.repeat) {
    e.preventDefault()
    form.requestSubmit(form.querySelector('[value="test"]'))
  }
}
const fields = form.elements
const bounceKeys = ['total', 'diffuse', 'glossy', 'transmission', 'transparent']
for (const key of bounceKeys) {
  const label = document.createElement('label')
  label.textContent = key[0].toUpperCase() + key.slice(1)
  const input = document.createElement('input')
  input.type = 'number'
  input.min = 0
  input.name = key
  label.append(input)
  $('#bounces').append(label)
}
function configure(file) {
  const s = file.scene
  form.reset()
  $('details').open = false
  put('#sceneName', file.name.replaceAll('_', '_\u200b'))
  put(
    '#scene',
    [
      s.width + ' × ' + s.height,
      s.samples + ' samples',
      s.fps + ' fps',
      'Frames ' + s.frame_start + '–' + s.frame_end,
    ]
      .map((value) => value.replaceAll(' ', '\u00a0'))
      .join('\u00a0· '),
  )
  put('#warnings', [...file.warnings, !s.camera && 'No scene camera found.'].filter(Boolean).join('\n'))
  fields.gpu.replaceChildren()
  for (const gpu of state.gpus) {
    const option = new Option(
      gpu.id + ' · ' + (gpu.rate == null ? 'Unknown rate' : gpu.rate + ' units/h'),
      gpu.id,
    )
    option.title = gpu.blurb
    fields.gpu.add(option)
    if (gpu.blurb === 'Recommended') option.selected = true
  }
  fields.height.options[0].textContent = 'As saved (' + s.height + 'p)'
  for (const key of ['samples', 'fps']) fields[key].placeholder = s[key]
  for (const key of bounceKeys) fields[key].placeholder = s.bounces?.[key] ?? 'As saved'
  fields.frame_start.value = s.frame_start
  fields.frame_end.value = s.frame_end
  fields.frame_end.min = s.frame_start
  fields.frame_start.oninput = () => (fields.frame_end.min = fields.frame_start.value)
  form.onsubmit = (e) => {
    e.preventDefault()
    const num = (key) => (fields[key].value === '' ? null : Number(fields[key].value))
    const settings = {
      gpu: fields.gpu.value,
      height: num('height'),
      samples: num('samples'),
      fps: num('fps'),
      frame_start: num('frame_start'),
      frame_end: num('frame_end'),
      video: fields.video.checked,
      bounces: Object.fromEntries(bounceKeys.map((k) => [k, num(k)])),
    }
    post(
      '/api/jobs',
      {
        file_id: file.file_id,
        name: file.name.replace(/\.blend$/i, ''),
        kind: e.submitter?.value || 'test',
        settings,
      },
      $('#new'),
    )
  }
  $('#new').showModal()
}
function upload(file) {
  if (!file || $('dialog[open]')) return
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
    else configure(xhr.response)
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
  if (!$('dialog[open]') && e.dataTransfer.types.includes('Files')) $('#drop').hidden = false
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
