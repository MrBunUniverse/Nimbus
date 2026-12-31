import { createInspector } from './inspector.js'
const engineName = (id) => ({ EEVEE: 'EEVEE', WORKBENCH: 'Workbench' })[id] || 'Cycles'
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
  queued: 'Waiting',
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
const compact = matchMedia('(max-width: 899px)')
function library(open) {
  $('#library').hidden = !open
  $('#libraryToggle').setAttribute('aria-expanded', open)
}
function restoreLibrary() {
  let closed = false
  try { closed = localStorage.getItem('farm:library') === 'closed' } catch {}
  library(!compact.matches && !closed)
}
restoreLibrary()
compact.onchange = restoreLibrary
// Side panels: drag the edge or use the arrow keys, double-click to reset. Never more than a third of the window
for (const grip of document.querySelectorAll('.grip')) {
  const id = grip.dataset.panel,
    left = id === 'library',
    panel = $('#' + id),
    key = 'farm:width:' + id
  const size = (width) => {
    if (width) document.documentElement.style.setProperty('--' + id + '-w', `min(${Math.max(left ? 200 : 300, Math.round(width))}px, 35vw)`)
    else document.documentElement.style.removeProperty('--' + id + '-w')
  }
  const keep = (width) => {
    size(width)
    try { width ? localStorage.setItem(key, panel.offsetWidth) : localStorage.removeItem(key) } catch {}
  }
  try { size(Number(localStorage.getItem(key))) } catch {}
  grip.onpointerdown = (e) => {
    e.preventDefault()
    grip.setPointerCapture(e.pointerId)
    const from = e.clientX,
      width = panel.offsetWidth
    grip.onpointermove = (e) => size(width + (left ? 1 : -1) * (e.clientX - from))
    grip.onlostpointercapture = () => {
      grip.onpointermove = null
      if (panel.offsetWidth !== width) keep(panel.offsetWidth)
    }
  }
  grip.ondblclick = () => keep(0)
  grip.onkeydown = (e) => {
    const step = { ArrowLeft: -16, ArrowRight: 16 }[e.key]
    if (!step) return
    e.preventDefault()
    keep(panel.offsetWidth + (left ? step : -step))
  }
}
$('#libraryToggle').onclick = () => {
  const open = $('#library').hidden
  if (compact.matches && open) inspector.hide()
  library(open)
  if (!compact.matches) {
    try { localStorage.setItem('farm:library', open ? 'open' : 'closed') } catch {}
  }
}
$('#views').onclick = () => { library(false); inspector.hide() }
addEventListener('click', () => $('#views').setAttribute('aria-pressed', $('#library').hidden && !$('#inspector').open))
function dock(panel) {
  const trigger = document.activeElement // before the view switch moves focus
  if (compact.matches) $('#views').click() // forms and errors live in the main view
  for (const other of document.querySelectorAll('#tools dialog[open]'))
    if (other !== panel && other.id !== 'upload' && panel.id !== 'error') other.close()
  if (!panel.open) {
    panel.addEventListener('close', () => {
      if (trigger.isConnected && document.activeElement === document.body) trigger.focus({ preventScroll: true })
    }, { once: true })
    panel.show()
  }
  panel.scrollIntoView({ block: 'nearest' })
}
addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || $('#menu:popover-open, #changed:popover-open')) return
  const panel = $('#error[open]') || $('#prefs[open]') || $('#tools dialog[open]:not(#upload)') || $('#upload[open]')
  if (panel?.id === 'upload') $('#abort').click()
  else panel?.close()
})
function error(message) {
  put('#error p', message)
  dock($('#error'))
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
    if (path === '/api/jobs' || /\/(retry|full)$/.test(path)) {
      picked = null
      endVideo()
      if (compact.matches) library(false)
      $('main').scrollTop = 0
    }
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
  dock($('#confirm'))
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
// The picture or video alone on the screen; Esc leaves too
for (const b of document.querySelectorAll('.stage > .full'))
  b.onclick = () => (document.fullscreenElement ? document.exitFullscreen() : b.parentElement.requestFullscreen())
document.addEventListener('fullscreenchange', () => {
  for (const b of document.querySelectorAll('.stage > .full'))
    b.textContent = document.fullscreenElement ? 'Exit full screen' : 'Full screen'
})
// Loop: the choice is remembered
function loop(on) {
  $('video').loop = on
  $('#loop').setAttribute('aria-pressed', on)
  try { localStorage.setItem('farm:loop', on ? '1' : '') } catch {}
}
try { loop(!!localStorage.getItem('farm:loop')) } catch {}
$('#loop').onclick = () => loop(!$('video').loop)
// Pictures zoom where the pointer is: scroll or pinch, drag to move, double-click to reset.
// The zoom lives on the stage, so it stays while frames change under it
const zooms = [...document.querySelectorAll('.stage')].map((stage) => {
  let z = 1, x = 0, y = 0
  const to = (nz, nx, ny) => {
    z = Math.max(1, Math.min(8, nz))
    x = Math.max(stage.clientWidth * (1 - z), Math.min(0, nx))
    y = Math.max(stage.clientHeight * (1 - z), Math.min(0, ny))
    stage.classList.toggle('zoomed', z > 1)
    stage.style.setProperty('--zoom', `translate(${x}px, ${y}px) scale(${z})`)
  }
  const picture = (e) => e.target.tagName === 'IMG'
  stage.addEventListener('wheel', (e) => {
    if (!picture(e) || (z === 1 && e.deltaY >= 0)) return // not zoomed: scrolling out still scrolls the page
    e.preventDefault()
    const box = stage.getBoundingClientRect(),
      cx = e.clientX - box.left - stage.clientLeft,
      cy = e.clientY - box.top - stage.clientTop,
      nz = Math.max(1, Math.min(8, z * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.002))))
    to(nz, cx - ((cx - x) * nz) / z, cy - ((cy - y) * nz) / z)
  }, { passive: false })
  stage.addEventListener('pointerdown', (e) => {
    if (!picture(e) || z === 1) return
    e.preventDefault()
    e.target.setPointerCapture(e.pointerId)
    let px = e.clientX, py = e.clientY
    const image = e.target
    image.onpointermove = (m) => {
      to(z, x + m.clientX - px, y + m.clientY - py)
      px = m.clientX
      py = m.clientY
    }
    image.onlostpointercapture = () => (image.onpointermove = null)
  })
  stage.addEventListener('dblclick', (e) => picture(e) && to(z > 1 ? 1 : 2, -e.offsetX / z, -e.offsetY / z))
  return () => to(1, 0, 0)
})
const unzoom = () => zooms.forEach((reset) => reset())
document.addEventListener('fullscreenchange', unzoom) // the offsets belong to the old size
function endVideo() {
  const video = $('video')
  if (video.hidden) return
  video.pause()
  video.removeAttribute('src')
  video.load()
  video.hidden = $('#endVideo').hidden = true
}
$('#endVideo').onclick = endVideo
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
menu.onkeydown = (e) => {
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key]
  if (!step) return
  e.preventDefault()
  const items = [...menu.children]
  items.at((items.indexOf(document.activeElement) + step) % items.length).focus()
}
const bubbles = [menu, $('#changed')]
let openedAt // a page still settling from a scroll must not close it
addEventListener('scroll', () => Math.abs(scrollY - openedAt) > 4 && bubbles.forEach((x) => x.hidePopover()))
addEventListener('resize', () => bubbles.forEach((x) => x.hidePopover()))
for (const pane of [$('main'), $('#library')])
  pane.addEventListener('scroll', () => bubbles.forEach((x) => x.hidePopover()))
// `b` opens `pop`. The browser opens and closes it, after this click.
function opens(b, pop, width, rows, fill) {
  b.popoverTargetElement = pop
  b.onclick = () => {
    if (pop.opener !== b) pop.hidePopover()
    pop.opener = b
    openedAt = scrollY
    pop.replaceChildren()
    fill()
    const at = b.getBoundingClientRect(),
      { clientWidth, clientHeight } = document.documentElement
    const above = at.bottom + 50 + rows > clientHeight && at.top > rows
    pop.style.right = Math.min(clientWidth - at.right, clientWidth - width - 12) + 'px'
    pop.style.top = above ? 'auto' : at.bottom + 4 + 'px'
    pop.style.bottom = above ? clientHeight - at.top + 4 + 'px' : 'auto'
  }
}
// items: [text, action, class]
function more(parent, j, items) {
  const b = button(parent, '⋯', null, 'More actions for ' + j.name)
  b.title = 'More'
  b.classList.add('more')
  b.setAttribute('aria-haspopup', 'menu')
  opens(b, menu, 170, 42 * items.length, () => {
    for (const [text, run, name = ''] of items) {
      const item = button(menu, text, () => {
        menu.hidePopover()
        run()
      })
      item.className = name
      item.setAttribute('role', 'menuitem')
    }
    menu.firstElementChild.autofocus = true
  })
}
function changes(parent, j) {
  if (!j.diff?.length) return
  const b = button(parent, j.diff.length + (j.diff.length === 1 ? ' change' : ' changes'))
  b.className = 'diff'
  opens(b, $('#changed'), 300, 28 * j.diff.length, () => {
    for (const [what, before, after] of j.diff) {
      const row = document.createElement('p')
      const name = document.createElement('span')
      name.textContent = String(what).replaceAll('_', '_\u200b')
      const value = document.createElement('b')
      value.textContent = before + ' → ' + after
      row.append(name, value)
      $('#changed').append(row)
    }
  })
}
let toastTimer
function toast(text, undo) {
  const box = $('#toast'),
    b = box.querySelector('button')
  box.querySelector('span').textContent = text
  b.hidden = !undo
  b.onclick = () => {
    box.hidePopover()
    undo()
  }
  box.hidePopover()
  box.showPopover()
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => box.hidePopover(), undo ? 12000 : 5000)
}
function rename(j) {
  const input = $('#rename input')
  input.value = j.name
  $('#rename form').onsubmit = (e) => {
    e.preventDefault()
    post(url(j) + '/rename', { name: input.value }, $('#rename'))
  }
  dock($('#rename'))
  input.select()
}
async function remove(j) {
  if (await post(url(j) + '/remove')) toast('Removed “' + j.name + '”.', () => post(url(j) + '/restore'))
}
// The same picture settings, whatever the frame range
const look = ({ file_id, settings: s }) =>
  JSON.stringify([file_id, s.engine || 'CYCLES', s.gpu, s.height, s.samples, s.fps, Object.entries(s.changes || {}).sort()])
// Asks before hours of paid work. `run` gets the job name; resolves to false when nothing was started.
let pendingLaunch
function launch(plan, run, test) {
  pendingLaunch?.(false)
  const { settings: s, frames } = plan
  // The test this was started from, or else the newest one that looks the same
  const tested =
    plan.sec_per_frame ||
    state.jobs.findLast((j) => j.kind === 'test' && j.status === 'done' && j.sec_per_frame && look(j) === look(plan))?.sec_per_frame
  const rate = state.gpus.find((g) => g.id === s.gpu)?.rate
  const seconds = tested && tested * (s.half ? Math.floor(frames / 2) + 1 : frames)
  const units = seconds && rate && (seconds * rate) / 3600
  const left = state.account.units == null || !units ? null : state.account.units - units
  put('#lt', s.video === false ? 'Render all frames?' : 'Render the full video?')
  put('#lspec', [test ? 'Current settings' : 'Saved test settings', fmt(frames) + ' frames' + (s.half ? ' (half interpolated)' : ''), engineName(s.engine), s.gpu, plan.width + ' × ' + plan.height, plan.samples && plan.samples + ' samples'].filter(Boolean).join(' · '))
  put('#lcost', tested ? 'About ' + time(seconds) + (units ? ' and ' + fmt(Math.round(units * 10) / 10) + ' units.' : '.') + (left > 0 ? ' You would have about ' + fmt(Math.round(left)) + ' left.' : '') : '')
  put(
    '#lwarn',
    !tested
      ? 'These settings are not tested yet, so the time and cost are unknown.'
      : left != null && left < state.prefs.reserve_units
        ? 'You do not have enough units. It would stop at your limit of ' + state.prefs.reserve_units + '.'
        : '',
  )
  put('#lfull', tested ? (s.video === false ? 'Render all frames' : 'Render full video') : 'Render anyway')
  $('#ltest').hidden = !!tested || !test
  $('#ltest').type = $('#ltest').hidden ? 'button' : 'submit' // Enter must not press a hidden button
  $('#ltest').className = tested ? '' : 'primary'
  $('#lfull').className = tested || !test ? 'primary' : ''
  const box = $('#launch'),
    form = box.querySelector('form')
  form.elements.name.value = plan.name
  return new Promise((done) => {
    pendingLaunch = done
    box.onclose = () => {
      // Close events are asynchronous. Another plan may already be on screen.
      if (!box.open && pendingLaunch === done) {
        pendingLaunch = null
        done(false)
      }
    }
    form.onsubmit = async (e) => {
      e.preventDefault()
      const kind = e.submitter?.value // Enter uses the first visible button, so never the expensive one untested
      if (!box.open || pendingLaunch !== done) return
      pendingLaunch = null
      box.close()
      done(await (kind === 'test' ? test : run)(form.elements.name.value.trim() || plan.name))
    }
    dock(box)
    $('#lt').focus({ preventScroll: true })
  })
}
const fullName = (j) => (j.settings.video === false ? 'Render all frames from this test' : 'Render video from this test')
function play(j) {
  selectJob(j.id)
  $('video').src = url(j) + '/video'
  $('video').hidden = $('#endVideo').hidden = false
  $('video').play().catch(() => {})
}
function actions(parent, j) {
  const act = (name) => () => post(url(j) + '/' + name)
  const hero = parent.id === 'actions'
  if (j.status === 'queued') {
    const items = [
      ['Rename…', () => rename(j)],
      ['Remove', () => remove(j), 'failed'],
    ]
    const other = j.wait && state.gpus.find((g) => g.id !== j.settings.gpu && g.rate)
    const swap = other && ['Use ' + other.id + ' instead', () => post(url(j) + '/update', { settings: { ...j.settings, gpu: other.id } })]
    const edit = ['Edit settings', () => inspector.edit(j)]
    if (hero) {
      if (!state.queue_running) button(parent, 'Resume queue', () => post('/api/queue', { running: true })).className = 'primary'
      if (swap) button(parent, ...swap)
      button(parent, ...edit)
    } else {
      button(parent, '↑', () => post(url(j) + '/move', { by: -1 }), 'Move up')
      button(parent, '↓', () => post(url(j) + '/move', { by: 1 }), 'Move down')
      items.unshift(...[edit, swap].filter(Boolean))
    }
    more(parent, j, items)
  } else if (!past(j)) {
    if (hero && j.status !== 'finishing')
      button(parent, 'Cancel and adjust…', () => adjust(j))
    if (hero) button(parent, 'Open frames folder', act('reveal'))
    button(parent, 'Cancel render', () =>
      confirmAction(
        'Cancel “' + j.name + '”?',
        'Rendered frames will be kept.',
        'Yes, cancel render',
        url(j) + '/cancel',
      ),
    ).className = 'danger'
  } else {
    const items = []
    const main =
      j.status !== 'done'
        ? ['Retry', act('retry')]
        : j.kind === 'test'
          ? [fullName(j), () => launch({ ...j, frames: j.output_total, samples: j.settings.samples }, (name) => post(url(j) + '/full', { name }))]
          : j.video && ['Play video', () => play(j)]
    if (main) button(parent, ...main).classList.toggle('primary', hero)
    if (hero) button(parent, 'Use these settings', () => inspector.edit(j))
    else items.push(['Edit settings', () => inspector.edit(j)])
    if (j.output_dir) {
      if (hero) button(parent, 'Open frames folder', act('reveal'))
      else items.push(['Open frames folder', act('reveal')])
    }
    items.push(['Rename…', () => rename(j)])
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
  return [
    j.kind === 'test' && j.frames_total + '-frame test',
    j.kind === 'frame' && 'Frame ' + j.frame,
    engineName(s.engine),
    s.gpu,
    j.width && j.height ? j.width + ' × ' + j.height : s.height && s.height + 'p',
    s.samples && s.samples + ' samples',
    s.fps && s.fps + ' fps',
  ]
    .filter(Boolean)
    .map((value) => value.replaceAll(' ', '\u00a0'))
    .join('\u00a0· ')
}
const clock = (date) => date.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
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
    j.name,
    j.settings,
    j.wait,
    j.status === 'queued' && state.queue_running,
  ])
let selected, current, pending
function preview(src) {
  const img = $('#picture')
  if (!src || pending === src) return
  if (!src.startsWith('/api/jobs/') && !src.startsWith('data:image/jpeg;base64,')) return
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
    const caption = document.createElement('span')
    caption.textContent = n
    b.append(caption)
    b.setAttribute('aria-pressed', n === j.frame_numbers.at(-1))
  }
}
const STEPS = ['Get a GPU', 'Install Blender', 'Upload the file', 'Load the scene']
// One segment per step of getting ready, as wide as it usually takes (H3 Studio's run panel)
function steps(j) {
  const box = $('#steps')
  box.hidden = !j
  if (!j) return
  const bar = box.querySelector('.segbar'),
    list = box.querySelector('ol')
  if (!list.children.length)
    for (const text of STEPS) {
      bar.append(document.createElement('div'))
      bar.lastChild.append(document.createElement('div'))
      const li = document.createElement('li')
      li.append(text, document.createElement('em'))
      list.append(li)
    }
  const now = Date.now() / 1000,
    marks = j.marks || {},
    usual = state.usual || [40, 90, 30, 20] // a server started before an update does not send it, while the page is already new
  STEPS.forEach((text, i) => {
    const li = list.children[i],
      part = bar.children[i]
    const at = i === j.step ? 'now' : i < j.step ? 'past' : ''
    const next = Object.keys(marks).map(Number).filter((k) => k > i).sort((a, b) => a - b)[0]
    const took = marks[i] && next != null ? marks[next] - marks[i] : 0
    li.className = part.className = at
    part.style.flexGrow = usual[i]
    // the last few percent wait for the real thing
    part.firstChild.style.width = at === 'past' ? '100%' : at ? Math.max(6, Math.min(92, (100 * (now - marks[i])) / usual[i] || 0)) + '%' : '0'
    li.lastChild.textContent = at === 'past' ? (took >= 1 ? time(took) : 'ready') : at ? time(now - (marks[i] || now)) : '~' + time(usual[i])
    if (at === 'now') li.setAttribute('aria-current', 'step')
    else li.removeAttribute('aria-current')
  })
  put('#stepName', STEPS[j.step])
  const left = usual.slice(j.step).reduce((a, b) => a + b, 0) - (now - (marks[j.step] || now))
  put('#stepTime', time(now - (marks[0] || now)) + ' elapsed' + (left > 0 ? ' · ~' + time(left) + ' left' : ''))
  bar.setAttribute('aria-valuetext', STEPS[j.step] + ', step ' + (j.step + 1) + ' of ' + STEPS.length)
}
function feature(j) {
  const active = ['preparing', 'rendering', 'finishing'].includes(j.status)
  // Very tall pictures keep a wide frame, so the buttons stay on screen
  $('.stage').style.setProperty('--shape', Math.max(4 / 3, j.width / j.height || 16 / 9))
  const waiting = j.status === 'queued'
  if (current !== signature(j)) {
    const changedJob = !current || JSON.parse(current)[0] !== j.id
    endVideo()
    current = signature(j)
    selected = pending = null
    if (changedJob) unzoom()
    if (changedJob || !j.latest) {
      $('#waiting').hidden = false
      $('#picture').hidden = true
      $('#picture').removeAttribute('src')
    }
    $('#film').replaceChildren()
    $('#actions').replaceChildren()
    actions($('#actions'), j)
    $('#spec').replaceChildren(spec(j) + (j.diff?.length ? '\u00a0· ' : ''))
    changes($('#spec'), j)
    if (j.kind === 'test' && j.status === 'done')
      filmstrip($('#film'), j, (n) => {
        endVideo()
        selected = frame(j, n)
        put('#liveCaption', 'Frame ' + n)
        preview(selected)
      })
  }
  put(
    '#waiting',
    j.latest ? 'Loading frame…' : active ? 'Waiting for the first frame…' : waiting ? 'Not started yet' : 'No frame available',
  )
  const perf = active ? state.performance || {} : {}
  const draft = !j.latest && perf.jpeg
  const src = selected || j.latest
  preview(src || (draft && 'data:image/jpeg;base64,' + perf.jpeg))
  put('#liveCaption', draft ? 'Draft · ' + perf.draft + (perf.draft === 1 ? ' sample' : ' samples') :
    src ? 'Frame ' + Number(src.split('/').pop().split('.')[0]) : '')
  const p = perf.progress
  put('#sample', p ? 'Rendering frame ' + p.frame + (p.draft ? ' · Draft' : '') +
    (p.total ? ' · Sample ' + p.current + ' / ' + p.total : '') : '')
  put('#status', waiting ? (state.queue_running ? 'Waiting' : 'Paused') : p ? 'Rendering' : labels[j.status])
  $('#status').className = active ? 'live' : j.status
  put('#title', j.name.replaceAll('_', '_\u200b'))
  const preparing = j.status === 'preparing' && !p
  $('#progress').hidden = !active || preparing
  steps(preparing && j.note !== 'Stopping' ? j : null)
  const pct = j.frames_total ? (100 * j.frames_done) / j.frames_total : 0
  put('#percent', Math.floor(pct) + '%')
  put('#eta', j.eta_s == null ? '' : time(j.eta_s) + ' left')
  put('#ready', ready(j))
  $('#meter').setAttribute('aria-valuenow', Math.floor(pct))
  // a half job renders first and interpolates after, so it gets a bar for each
  const split = j.kind === 'full' && j.settings.half && !j.warning?.startsWith('Every frame')
  const made = j.generated || 0
  const drawn = j.frames_done - made
  // frames too fast to interpolate are rendered, which moves them from the second bar to the first
  const toDraw = split ? Math.max(drawn, Math.floor(j.frames_total / 2) + 1) : j.frames_total
  const parts = [[drawn, toDraw], [made, j.frames_total - toDraw]]
  if (!split) parts[0][0] = j.frames_done
  $('#meter').querySelectorAll('span').forEach((bar, i) => {
    const [done, of] = parts[i]
    bar.hidden = i === 1 && (!split || of <= 0)
    bar.style.flexGrow = of
    bar.firstChild.style.width = (of > 0 ? (100 * done) / of : 0) + '%'
  })
  const tab =
    j.status === 'rendering' ? Math.floor(pct) + '%' : j.status === 'done' ? 'Done' : waiting ? 'Waiting' : labels[j.status]
  put('title', tab + ' · ' + j.name + ' · Nimbus')
  put('#count', split
    ? 'Rendering ' + fmt(drawn) + ' of ' + fmt(toDraw) + ' · Interpolating ' + fmt(made) + ' of ' + fmt(j.frames_total - toDraw)
    : fmt(j.frames_done) + ' of ' + fmt(j.frames_total) + ' frames')
  put('#speed', j.sec_per_frame == null ? '' : fmt(j.sec_per_frame) + ' s/frame')
  // while getting ready, the step bar says it all
  $('#detail').hidden = preparing && !j.error && j.note !== 'Stopping'
  put(
    '#detail',
    j.error ||
      ((waiting || j.note === 'Stopping' || j.status === 'finishing') && j.note) ||
      [
        fmt(j.units_used) + ' units used',
        j.reused && fmt(j.reused) + ' frames reused',
        !split && j.generated && fmt(j.generated) + ' frames interpolated',
        j.warning,
        finished(j),
        active && j.units_left_est != null && '≈ ' + fmt(j.units_left_est) + ' more',
      ]
        .filter(Boolean)
        .join('\u00a0· '),
  )
  $('#detail').className = j.error ? 'failed' : ''
  put('#estimate', estimate(j))
}
let picked
function selectJob(id) {
  for (const panel of document.querySelectorAll('#tools dialog[open]:not(#upload)')) panel.close()
  picked = id
  inspector.closePreview()
  endVideo()
  if (compact.matches) library(false)
  update(state)
  $('main').scrollTop = 0
  if (compact.matches) inspector.hide()
}
function rows(parent, list) {
  const old = new Map([...parent.children].map((row) => [row.dataset.key, row]))
  list.forEach((j, i) => {
    const key = signature(j)
    let row = old.get(key)
    if (!row) {
      row = document.createElement('article')
      row.className = 'jobRow'
      row.dataset.key = key
      const pick = button(row, '', () => selectJob(j.id))
      pick.className = 'jobPick'
      pick.innerHTML = '<svg><use href="#cube"/></svg><span><strong></strong><small></small><small></small></span>'
      pick.title = j.name
      pick.querySelector('strong').textContent = j.name
      const lines = pick.querySelectorAll('small')
      lines[0].textContent = [{ test: 'Test', frame: 'Frame ' + j.frame }[j.kind] || 'Full', engineName(j.settings.engine), j.settings.gpu].join(' · ')
      lines[1].textContent = j.status === 'done' ? finished(j).split('\u00a0·')[0] : labels[j.status]
      if (j.status === 'queued') {
        const controls = document.createElement('div')
        controls.className = 'controls'
        actions(controls, j)
        row.append(controls)
      }
    }
    old.delete(key)
    const pick = row.firstElementChild
    pick.setAttribute('aria-pressed', j.id === hero?.id)
    if (j.latest?.startsWith('/api/jobs/')) {
      const img = pick.querySelector('img') || new Image()
      img.alt = ''
      img.loading = 'lazy'
      if (!img.parentNode) pick.prepend(img)
      // a finished test ends on the last frame, often a fade to white: show the middle one
      const middle = j.kind === 'test' && j.status === 'done' && j.frame_numbers?.[j.frame_numbers.length >> 1]
      const src = middle ? j.latest.replace(/\d+\.png$/, middle + '.png') : j.latest
      if (img.getAttribute('src') !== src) img.src = src
    }
    if (j.status === 'queued') {
      const note = j.note || 'Waiting'
      const label = pick.querySelector('small:last-child')
      if (label.textContent !== note) label.textContent = note
      label.classList.add('reason')
      const buttons = row.querySelectorAll('.controls button')
      buttons[0].disabled = i === 0
      buttons[1].disabled = i === list.length - 1
    }
    if (parent.children[i] !== row) {
      const focused = row.contains(document.activeElement) && document.activeElement
      parent.insertBefore(row, parent.children[i] || null)
      if (focused) focused.focus({ preventScroll: true })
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
// Keep the primary action with the settings it will use.
function emphasis() {
  const job = $('#feature').hidden ? null : hero
  start()
  document.body.classList.toggle(
    'settled',
    !inspector.editing() &&
      ($('#pause').className === 'primary' ||
        (!!job && !!$('#actions .primary') && (job.status === 'queued' || inspector.matches(job)))),
  )
  document.body.classList.toggle('resume', $('#pause').className === 'primary')
  forecast()
}
// What the settings on screen would cost, next to the button that spends it
function forecast() {
  const plan = state && inspector.plan()
  $('#forecast').hidden = !plan || inspector.editing()
  if (!plan) return
  const test = state.jobs.findLast((j) => j.kind === 'test' && j.status === 'done' && j.sec_per_frame && inspector.matches(j, true))
  const seconds = test && test.sec_per_frame * plan.frames
  const rate = test && state.gpus.find((g) => g.id === test.settings.gpu)?.rate
  put('#forecast', test
    ? 'Full render ≈ ' + time(seconds) + (rate ? ' · ' + fmt(Math.round((seconds * rate) / 360) / 10) + ' units' : '')
    : 'Test 5 frames to see time and cost.')
  $('#forecast').classList.toggle('unknown', !test)
}
let hero
// What the page says before there is a job
function start() {
  const file = inspector.file()
  put('#ask', file ? file.name.replaceAll('_', '_\u200b') + ' is ready' : 'Drop a .blend file here')
  put('#askmore', file ? 'Check the settings, then test 5 frames. The test shows the look, the time and the cost.' : 'Check five frames before rendering the whole scene.')
  put('#empty .pick', file ? 'Choose another file' : 'Choose file')
}
const sensors = { gpu: 'GPU', vram: 'VRAM', cpu: 'CPU', ram: 'RAM', disk: 'Disk' }
for (const [key, label] of Object.entries(sensors)) {
  const box = document.createElement('div')
  box.id = 'meter-' + key
  box.append(document.createElement('span'), label)
  const meter = document.createElement('meter')
  meter.max = 100
  meter.setAttribute('aria-label', label)
  box.append(meter)
  $('#sensors').append(box)
}
$('#watch').onclick = () => selectJob(null)
function adjust(job) {
  confirmAction('Cancel this render?', 'Completed frames will be kept. The next queued job can start while you adjust settings.', 'Cancel and adjust', url(job) + '/cancel')
  $('#yes').onclick = async () => {
    if (await post(url(job) + '/cancel', {}, $('#confirm'))) inspector.edit(job)
  }
}
function monitor(data, active) {
  const perf = data.performance || {}
  const visible = active && active.status !== 'finishing' && data.mode === 'colab'
  $('#monitor').hidden = !visible
  $('#watch').hidden = !active || hero?.id === active.id
  if (!visible) return
  const age = perf.sampled && Math.max(0, Date.now() / 1000 - perf.sampled)
  put('#age', age == null ? 'Waiting for readings…' : 'Updated ' + time(age) + ' ago')
  const r = perf.resources || {}
  const gib = (n) => (n / 2 ** 30).toFixed(1)
  for (const key of Object.keys(sensors)) {
    const box = '#meter-' + key
    const used = r[key + '_used'], total = r[key + '_total']
    const value = total ? 100 * used / total : r[key]
    put(box + ' span', value == null ? '—' : total ? gib(used) + ' / ' + gib(total) + ' GiB' : Math.round(value) + '%')
    $(box + ' meter').value = value ?? 0
    $(box + ' meter').style.setProperty('--load', (value ?? 0) + '%')
  }
  put('#traffic', [
    r.read_MBps != null && 'Blender disk read ' + fmt(r.read_MBps) + ' MB/s · write ' + fmt(r.write_MBps) + ' MB/s',
    perf.upload_MBps != null && 'Upload ' + fmt(perf.upload_MBps) + ' MB/s',
    perf.download_MBps != null && 'Last download ' + fmt(perf.download_MBps) + ' MB/s',
    perf.receiving ? 'Receiving ' + perf.receiving : perf.batch && 'Last batch ' + perf.batch + (perf.batch === 1 ? ' frame' : ' frames') + (perf.inline ? ' inline' : ''),
    perf.pending != null && perf.pending + ' waiting to transfer',
  ].filter(Boolean).join(' · '))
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
  const trouble = g.note || (g.state === 'error' && 'GPU error. Check Colab.')
  $('#gpu').className = trouble ? 'bad' : g.state === 'off' ? '' : 'on'
  put('#balance', fmt(a.units) + ' units left' + (a.rate > 0 ? ' · ' + fmt(a.rate) + '/h' : ''))
  const active = jobs.find((j) => ['preparing', 'rendering', 'finishing'].includes(j.status))
  const queued = jobs.filter((j) => j.status === 'queued')
  const history = jobs
    .filter(past)
    .sort((x, y) => y.finished - x.finished)
  const next = !active && queued[0]?.note ? queued[0] : null // waiting for a GPU or paused: say so at the top
  if (picked && !jobs.some((j) => j.id === picked)) picked = null
  const draft = inspector.file()
  const fresh = draft && !jobs.some((j) => j.file_id === draft.file_id)
  hero = jobs.find((j) => j.id === picked) || active || next || (!fresh && (queued[0] || history[0]))
  inspector.sync(hero?.file_id)
  monitor(data, active)
  rows($('#running'), active ? [active] : [])
  notes([
    trouble && ['bad', trouble],
    !a.connected && ['warn', 'Colab account disconnected.'],
    a.units != null &&
      a.units <= prefs.reserve_units + (active?.units_left_est || a.rate || 0) && [
        'warn',
        fmt(a.units) + ' units left. Nimbus stops at ' + prefs.reserve_units + '.',
      ],
    data.disk_free_gb != null &&
      data.disk_free_gb < 5 && ['warn', 'Low disk space. ' + fmt(data.disk_free_gb) + ' GB free.'],
    a.other_sessions > 0 && ['warn', 'Another Colab session is running outside Nimbus. It can use units.'],
  ])
  $('#empty').hidden = !!hero
  $('#empty').classList.toggle('compact', queued.length > 0 && !fresh)
  $('#feature').hidden = !hero
  if (hero) feature(hero)
  else {
    endVideo()
    current = pending = null
    put('title', 'Nimbus')
  }
  put('#total', queued.length + Number(!!active))
  put('#pause', data.queue_running ? 'Pause queue' : 'Resume queue')
  $('#pause').hidden = !active && !queued.length && data.queue_running
  const enough = a.units == null || a.units > prefs.reserve_units
  $('#pause').className = !data.queue_running && queued.length && enough && !next ? 'primary' : ''
  put(
    '#hint',
    !data.queue_running
      ? active
        ? 'The queue will pause after this job.'
        : 'Queue paused.'
      : queued.length || active ? '' : 'No jobs waiting.',
  )
  rows($('#jobs'), queued)
  $('#noHistory').hidden = !!history.length
  put('#historyCount', history.length)
  rows($('#past'), history)
  for (const x of bubbles) if (x.opener && !x.opener.isConnected) x.hidePopover()
  emphasis()
}
const prefs = $('#prefs form')
$('#preferences').onclick = () => {
  const box = $('#prefs')
  if (box.open) return box.close()
  if (!state) return error('Waiting for the local server.')
  for (const input of prefs.querySelectorAll('input')) input.value = state.prefs[input.name]
  box.show()
  $('#preferences').setAttribute('aria-expanded', true)
}
$('#prefs').onclose = () => $('#preferences').setAttribute('aria-expanded', false)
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
  submit: (body, plan) =>
    body.kind === 'full'
      ? launch(
          { ...body, ...plan },
          (name) => post('/api/jobs', { ...body, name }),
          (name) => post('/api/jobs', { ...body, name, kind: 'test' }),
        )
      : post('/api/jobs', body),
  save: (id, settings) => post('/api/jobs/' + id + '/update', { settings }),
  toast,
  changed: emphasis,
})
function upload(file) {
  if (!file || $('#upload').open) return
  if ($('#tools dialog[open]')) return toast('Finish or close the open form before adding a file.')
  if (!state) return error('Waiting for the local server.')
  if (!/\.blend$/i.test(file.name)) return error('Choose a .blend file.')
  const dialog = $('#upload')
  const meter = $('#upload progress')
  meter.value = 0
  put('#phase', 'Uploading…')
  put('#filename', file.name)
  dock(dialog)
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
    else {
      picked = null
      inspector.add(xhr.response)
      update(state)
    }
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
