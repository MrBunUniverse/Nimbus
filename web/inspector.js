const $ = (s) => document.querySelector(s)
const make = (tag, parent, cls = '', text = '') => {
  const el = document.createElement(tag)
  el.className = cls
  el.textContent = text
  parent.append(el)
  return el
}
function action(parent, cls, text, label) {
  const b = make('button', parent, cls, text)
  b.type = 'button'
  b.setAttribute('aria-label', label)
  return b
}
function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem('farm:' + key)) ?? fallback
  } catch {
    return fallback
  }
}
function save(key, value) {
  try {
    localStorage.setItem('farm:' + key, JSON.stringify(value))
  } catch {
    $('#warnings').textContent = 'Could not save settings in this browser.'
  }
}
// A saved value can outlive the option or range it came from, if the file was changed since.
function fits(c, v) {
  if (v == null || c.animated) return false
  if (c.type === 'enum') return c.options.some((o) => o.value === v)
  return !(v < (c.min ?? -Infinity) || v > (c.max ?? Infinity))
}
// Which tab each group belongs to. A group the page does not know goes to Render.
const TABS = [
  ['render', 'Render'],
  ['scene', 'Scene', 'camera', 'lights', 'visible', 'geometry'],
  ['look', 'Look', 'color', 'film', 'motion'],
  ['output', 'Output', 'output'],
]
const tabOf = (g) => g.tab || TABS.find((t) => t.slice(2).includes(g.id))?.[0] || 'render'
const OPEN = ['workbench', 'light-paths', 'lights', 'color', 'film']
function basics(scene, gpus) {
  const gpu = gpus.find((g) => g.blurb === 'Recommended') || gpus[0]
  const group = (tab, label, items) => ({ id: 'basic-' + label, tab, label, basic: true, sections: [{ items }] })
  return [
    group('render', 'Quality', [
      {
        id: 'gpu',
        label: 'GPU',
        type: 'enum',
        value: gpu?.id,
        options: gpus.map((g) => ({
          value: g.id,
          label: g.id + ' · ' + (g.rate == null ? 'Unknown rate' : g.rate + ' units/h'),
          help: g.blurb,
        })),
      },
      { id: 'engine', label: 'Engine', type: 'enum', value: scene.engine || 'CYCLES',
        options: [{ value: 'CYCLES', label: 'Cycles' }, { value: 'EEVEE', label: 'EEVEE' },
          { value: 'WORKBENCH', label: 'Workbench' }] },
      { id: 'eevee_samples', label: 'Samples', type: 'int', min: 1, value: scene.eevee_samples ?? 64 },
      { id: 'samples', label: 'Samples', type: 'int', min: 1, value: scene.samples },
      { id: 'preview', label: 'Early preview', type: 'bool', value: false,
        help: 'Render small 1 and 8 sample drafts before the first frame when possible. Adds render time and uses extra units.' },
    ]),
    group('render', 'Video', [
      {
        id: 'height',
        label: 'Resolution',
        type: 'enum',
        value: null,
        options: [
          { value: null, label: 'As saved (' + scene.height + 'p)' },
          ...[720, 1080, 1440, 2160].map((value) => ({ value, label: value + 'p' })),
        ],
      },
      {
        id: 'fps',
        label: 'FPS',
        type: 'int',
        min: 1,
        value: scene.fps,
        help: 'Higher FPS adds frames and keeps the same video length.',
      },
      { id: 'frame_start', label: 'First frame', type: 'int', value: scene.frame_start },
      { id: 'frame_end', label: 'Last frame', type: 'int', value: scene.frame_end },
      { id: 'video', label: 'Make video', type: 'bool', value: true },
      { id: 'half', label: 'Render half, interpolate', type: 'bool', value: false,
        help: 'Full renders only. Blender renders every second frame and a model on the same GPU makes the ones between. Camera-marker cuts stay rendered. Uses fewer units. Fine lines, particles and very fast motion can smear.' },
    ]),
  ]
}
function numberValue(c, input) {
  if (!Number.isFinite(input.valueAsNumber)) return c.value
  const n = Number(input.valueAsNumber.toFixed(c.type === 'int' ? 0 : (c.digits ?? 3)))
  return Math.max(c.min ?? -Infinity, Math.min(c.max ?? Infinity, n))
}
const bubble = $('#tip')
const hideTip = () => bubble.hidePopover()
function showTip(help, text) {
  bubble.textContent = text
  bubble.showPopover()
  const at = help.getBoundingClientRect(),
    box = bubble.getBoundingClientRect(),
    { clientWidth, clientHeight } = document.documentElement
  bubble.style.left = Math.max(12, Math.min(at.left - 10, clientWidth - box.width - 12)) + 'px'
  bubble.style.top =
    (at.bottom + 4 + box.height > clientHeight - 8 ? at.top - 4 - box.height : at.bottom + 4) + 'px'
}
// Opens or closes a section, unless it is already sliding there.
function setOpen(body, open) {
  if (body.sliding === open) return
  delete body.sliding
  body.getAnimations().forEach((a) => a.cancel())
  body.hidden = !open
}
// `change` flips a section's state and calls setOpen; this animates between the two.
function slide(body, change) {
  const look = () => {
    const s = getComputedStyle(body)
    return { height: body.getBoundingClientRect().height + 'px', opacity: s.opacity, marginBottom: s.marginBottom, overflow: 'hidden' }
  }
  const none = { height: '0px', opacity: 0, marginBottom: '0px', overflow: 'hidden' }
  const from = body.hidden ? none : look() // mid-slide, this is how it looks now
  delete body.sliding
  body.getAnimations().forEach((a) => a.cancel())
  change()
  const open = !body.hidden
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
  body.hidden = false // stays on screen while it closes
  body.sliding = open
  const a = body.animate([from, open ? look() : none], { duration: 380, easing: 'cubic-bezier(.65, 0, .35, 1)', fill: 'forwards' })
  a.onfinish = () => setOpen(body, (delete body.sliding, open))
}
export function createInspector({ error, gpus, submit, save: store, toast, changed }) {
  const panel = $('#inspector'),
    form = $('#settings'),
    scroll = $('#scroll'),
    search = $('#search')
  const wide = matchMedia('(min-width:900px)')
  const expanded = new Map(read('expanded', []))
  const rows = new Map()
  let groups = [],
    file,
    only = false,
    tab = TABS.find((t) => t[0] === read('tab', 'render'))?.[0] || 'render',
    started = false,
    sequence = 0,
    editing = null, // a waiting job whose settings are open, with the draft to go back to
    name // of the job these settings came from
  // There is nothing to show until a file is loaded
  function display(open, remember = true) {
    open &&= !!file || remember // without a file it opens only on request, for Preferences
    panel.classList.toggle('nofile', !file)
    if (remember && file && wide.matches) save('open', open)
    if (!open) panel.close()
    else if (!panel.open) {
      panel.show()
    }
    $('#toggle').setAttribute('aria-expanded', open)
    document.body.classList.toggle('inspecting', open)
    if (open && !wide.matches) {
      $('#library').hidden = true
      $('#libraryToggle').setAttribute('aria-expanded', false)
    }
    $('#timeline').hidden = !file
    if (open && !file && !$('#prefs').open) $('#preferences').click()
  }
  $('#toggle').onclick = () => display(!panel.open)
  $('#fold').onclick = () => {
    display(false)
    $('#toggle').focus({ preventScroll: true })
  }
  panel.oncancel = (e) => {
    e.preventDefault()
    display(false)
  }
  wide.onchange = () => {
    panel.close()
    display(wide.matches && read('open', true), false)
  }
  display(wide.matches && read('open', true), false)

  const tabs = TABS.map(([id, label], i) => {
    const b = action($('#tabs'), 'tab', label, label)
    b.append(document.createElement('i'))
    b.id = 'tab-' + id
    b.setAttribute('role', 'tab')
    b.setAttribute('aria-controls', 'groups')
    b.onclick = () => choose(id)
    b.onkeydown = (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key]
      if (!step) return
      e.preventDefault()
      const next = tabs[(i + step + tabs.length) % tabs.length]
      next.b.click()
      next.b.focus()
    }
    return { id, label, b }
  })
  function choose(id) {
    tab = id
    save('tab', id)
    search.value = ''
    only = false
    $('#only').setAttribute('aria-pressed', false)
    refresh()
    scroll.scrollTop = Math.min(scroll.scrollTop, $('#filters').offsetTop)
  }

  function active(id) {
    const engine = rows.get('engine').value
    if (engine !== 'WORKBENCH' && /^(workbench|shading)\//.test(id)) return false
    if (engine === 'CYCLES') return id !== 'eevee_samples'
    if (id === 'samples' || /^(cycles|curves)\//.test(id)) return false
    return engine === 'EEVEE' || id !== 'eevee_samples'
  }
  function settings(forDraft = false) {
    const out = { changes: Object.create(null) }
    for (const r of rows.values()) {
      const { id, value } = r.c
      if (!forDraft && !active(id)) continue
      if (!forDraft && id === 'eevee_samples') out.samples = r.value === value && file.scene.eevee_samples != null ? null : r.value
      else if (r.basic) out[id] = ['samples', 'fps'].includes(id) && r.value === value ? null : r.value
      else if (r.value !== value) out.changes[id] = r.value
    }
    return out
  }
  // What the next job would be
  function plan() {
    const { width, height, samples, fps } = file.scene
    const value = (id) => rows.get(id).value
    const h = value('height') || height
    const rate = value('fps') ?? fps
    return {
      width: value('height') ? Math.round((h * width) / height / 2) * 2 : width,
      height: h,
      samples: value('engine') === 'WORKBENCH' ? null // it uses anti-aliasing instead
        : value('engine') === 'EEVEE' ? value('eevee_samples') : value('samples') ?? samples,
      fps: rate,
      frames: Math.max(1, Math.round(((value('frame_end') - value('frame_start') + 1) * rate) / fps)),
    }
  }
  function reason(c) {
    if (c.animated) return 'Animated in Blender'
    if (!c.needs) return ''
    const control = rows.get(c.needs.id)
    if (!control) return 'Unavailable in this scene'
    const parentReason = reason(control.c)
    if (parentReason && !control.c.animated) return parentReason
    if (control.value === c.needs.value) return ''
    const expected = control.c.options?.find((o) => o.value === c.needs.value)?.label ?? c.needs.value
    return (
      'Requires ' +
      control.c.label +
      ' ' +
      (typeof expected === 'boolean' ? (expected ? 'on' : 'off') : expected)
    )
  }
  function refresh() {
    const term = search.value.trim().toLowerCase()
    const all = !!term || only // search and Changed only look through every tab
    const counts = {}
    let total = 0,
      visible = 0
    for (const group of groups) {
      let count = 0,
        found = false
      for (const section of group.sections) {
        const show = section.show
        const allowed = !show || rows.get(show.id)?.value === show.value
        let match = false,
          said = ''
        for (const r of section.rows) {
          const changed = active(r.c.id) && r.value !== r.c.value
          if (changed) count++
          const editing = r.input.type === 'number' && document.activeElement === r.input
          const hit = active(r.c.id) && allowed && (!only || changed || editing) && (!term || r.text.includes(term))
          match ||= hit
          r.row.hidden = !hit && !r.disclosure
          r.reset.hidden = !changed
          r.row.classList.toggle('modified', changed)
          const why = reason(r.c)
          r.input.disabled = !active(r.c.id) || !!why
          if (r.slider) r.slider.disabled = !active(r.c.id) || !!why
          // say a reason once per run of rows, keep it as a tooltip on the others
          const note = why === said && hit ? '' : why
          if (hit) said = why
          if (r.note.textContent !== note) r.note.textContent = note
          r.row.title = why
          if (r.slider) r.slider.style.setProperty('--at', (100 * (r.value - r.c.soft_min)) / (r.c.soft_max - r.c.soft_min) + '%')
          r.row.classList.toggle('unavailable', !!why)
        }
        section.node.hidden = !match
        if (section.body) {
          const open = !!term || only || section.open
          setOpen(section.body, open)
          section.rows[0].disclosure.setAttribute('aria-expanded', open)
        }
        found ||= match
      }
      total += count
      counts[group.tab] = (counts[group.tab] || 0) + count
      found &&= all || group.tab === tab
      if (found) visible++
      group.node.hidden = !found
      group.badge.textContent = count || ''
      const open = group.basic || group.alone || all || (expanded.get(group.id) ?? OPEN.includes(group.id))
      setOpen(group.body, open)
      group.toggle?.setAttribute('aria-expanded', open)
    }
    for (const t of tabs) {
      const on = !all && t.id === tab
      t.b.setAttribute('aria-selected', on)
      t.b.tabIndex = t.id === tab ? 0 : -1
      t.b.classList.toggle('changed', !!counts[t.id])
      t.b.setAttribute('aria-label', t.label + (counts[t.id] ? ', ' + counts[t.id] + ' changed' : ''))
    }
    $('#nothing').hidden = visible > 0
    $('#changes').textContent = total + ' change' + (total === 1 ? '' : 's')
    $('#reset').disabled = !total
    const p = plan()
    $('#next').textContent = editing
      ? 'Editing the waiting job “' + editing.name + '”'
      : p.width + ' × ' + p.height + (p.samples ? ' · ' + p.samples + ' samples' : '') + ' · ' + p.fps + ' fps'
    $('#test').textContent = editing ? 'Save changes' : 'Test 5 frames'
    $('#single').hidden = $('#range').hidden = !!editing
    timeline()
    $('#full').textContent = editing ? 'Cancel' : rows.get('video').value ? 'Render full video' : 'Render all frames'
    changed()
  }
  const frameNo = $('#frameNo')
  const range = () => ['frame_start', 'frame_end'].map((id) => rows.get(id).value)
  let dragging = false // a handle being dragged must not rescale the track under the pointer
  // The timeline shows the sidebar's first and last frame, so there is one place they are kept
  function timeline() {
    const [a, z] = range()
    const min = dragging ? Number($('#playhead').min) : Math.min(file.scene.frame_start, a, z),
      max = dragging ? Number($('#playhead').max) : Math.max(file.scene.frame_end, a, z)
    const at = Math.max(min, Math.min(max, Math.round(frameNo.value === '' ? a : Number(frameNo.value))))
    for (const [id, value] of [['inHandle', a], ['outHandle', z], ['playhead', at]]) Object.assign($('#' + id), { min, max, value })
    for (const [input, value] of [[$('#inFrame'), a], [$('#outFrame'), z], [frameNo, at]])
      if (input !== document.activeElement) input.value = value
    for (const [name, value] of [['--in', a], ['--out', z]])
      $('#lanes').style.setProperty(name, (value - min) / (max - min || 1))
    canRender(at)
    const frames = z - a + 1
    $('#rangeInfo').textContent = frames + (frames === 1 ? ' frame' : ' frames') + ' · ' + (frames / file.scene.fps).toFixed(1) + ' s'
    cached()
  }
  // A frame job keeps the in and out it was made with, so the frame has to be between them
  function canRender(frame) {
    const [a, z] = range()
    $('#single').disabled = frame < a || frame > z
  }
  // Moving one end past the other takes the other with it
  function trim(id, value) {
    if (Number.isFinite(value)) {
      const start = id === 'frame_start',
        r = rows.get(id),
        other = rows.get(start ? 'frame_end' : 'frame_start')
      r.value = Math.max(0, Math.round(value))
      r.write()
      if (start ? other.value < r.value : other.value > r.value) {
        other.value = r.value
        other.write()
      }
      keep()
    }
    refresh()
  }
  const at = () => Number($('#playhead').value)
  $('#playhead').oninput = () => {
    frameNo.value = at()
    canRender(at())
    scrub()
  }
  frameNo.onchange = () => {
    timeline()
    frameNo.value = at()
    scrub()
  }
  for (const [handle, box, id] of [['inHandle', 'inFrame', 'frame_start'], ['outHandle', 'outFrame', 'frame_end']]) {
    $('#' + handle).oninput = (e) => {
      dragging = true // only for this redraw, so a drag that never sends "change" cannot leave it set
      trim(id, e.target.valueAsNumber)
      dragging = false
    }
    $('#' + handle).onchange = () => refresh() // let go: fit the track to the new range
    $('#' + box).onchange = (e) => {
      trim(id, e.target.valueAsNumber)
      e.target.value = rows.get(id).value // it may still have focus, which timeline() leaves alone
    }
  }
  $('#setIn').onclick = () => trim('frame_start', at())
  $('#setOut').onclick = () => trim('frame_end', at())

  let shot = 0 // only the newest preview may show
  function closePreview() {
    showFirst = false
    stop()
    shot++
    $('#viewport').hidden = true
    $('#previewFrame').disabled = false
  }
  $('#previewClose').onclick = closePreview
  // Editor keys, when the focus is not on something that uses them itself
  addEventListener('keydown', (e) => {
    if (!file || e.metaKey || e.ctrlKey || e.altKey || document.querySelector('dialog:modal')) return
    if (e.target.closest('input, select, textarea, button, a, video, [tabindex]')) return
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (e.key === ' ') $('#play').click()
    else if (e.key === 'i') $('#setIn').click()
    else if (e.key === 'o') $('#setOut').click()
    else if (step) {
      frameNo.value = at() + step
      frameNo.onchange()
    } else return
    e.preventDefault()
  })
  $('#previewFrame').onclick = async () => {
    showFirst = false
    stop()
    const token = ++shot,
      frame = at(),
      image = $('#previewImage')
    $('#previewFrame').disabled = true
    $('#viewport').hidden = image.hidden = false
    image.hidden = true
    $('#previewWait').hidden = false
    $('#viewportTitle').textContent = 'Frame ' + frame + ' · Workbench preview'
    $('main').scrollTop = 0
    try {
      const response = await fetch('/api/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_id: file.file_id, frame, settings: settings() }),
      })
      const data = await response.json()
      if (token !== shot) return
      if (!response.ok) throw Error(data.error)
      image.src = data.image
      image.hidden = false
      $('#previewWait').hidden = true
      $('#previewFrame').disabled = false
    } catch (e) {
      if (token !== shot) return
      closePreview()
      error(e.message || 'Could not render the preview. Check the local server.')
    }
  }
  // The built preview: one small picture per frame, so the playhead can scrub it and Play can loop it
  let built = null, // the server's last answer
    builtWith = null, // the settings it was built with, if this page started it
    showFirst = false,
    fetched = 0,
    loading = 0,
    asked = 0, // only the newest answer counts
    playing = 0,
    polling = 0
  const look = () => JSON.stringify({ ...settings(), frame_start: 0, frame_end: 0 }) // In and Out do not change a picture
  const mine = () => built && file && built.file_id === file.file_id
  const ready = (n) => mine() && n >= built.first && n < built.first + built.done
  const picture = (n) => '/api/build/' + built.id + '/' + n + '.jpg'
  function show(n) {
    shot++ // a single preview still on its way must not replace this
    const image = $('#previewImage')
    $('#viewport').hidden = image.hidden = false
    $('#previewWait').hidden = true
    $('#previewFrame').disabled = false
    image.src = picture(n)
    $('#viewportTitle').textContent = 'Frame ' + n + ' · Workbench preview' + (builtWith && builtWith !== look() ? ' · settings changed, build again' : '')
  }
  function scrub() {
    stop()
    if (ready(at())) show(at())
  }
  function stop() {
    clearInterval(playing)
    playing = 0
    $('#play').setAttribute('aria-label', 'Play')
  }
  // In, Out and how much is built can all change while it plays, so ask every time
  const span = () => {
    const [a, z] = range().map(Number)
    return [Math.max(a, built.first), Math.min(z, built.first + built.done - 1)]
  }
  $('#play').onclick = () => {
    if (playing) return stop()
    const [first, last] = span()
    if (last < first) return toast('The preview has not reached the In frame yet.')
    const length = 1000 / file.scene.fps
    let since = performance.now()
    const go = (n) => {
      $('#playhead').value = frameNo.value = n
      canRender(n)
      show(n)
    }
    go(at() >= first && at() < last ? at() : first)
    // by the clock, so a slow picture skips frames instead of slowing the motion
    playing = setInterval(() => {
      const step = Math.floor((performance.now() - since) / length)
      if (!step) return
      since += step * length
      const [first, last] = span()
      if (last < first) return stop()
      const n = at() + step
      go(n < first || n > last ? first : n)
    }, length / 2)
    $('#play').setAttribute('aria-label', 'Pause')
  }
  // The green line under the playhead: the frames that can be scrubbed
  function cached() {
    const { min, max } = $('#playhead'),
      place = (n) => Math.max(0, Math.min(1, (n - min) / (max - min || 1))),
      any = mine() && built.done
    $('#lanes').style.setProperty('--b0', any ? place(built.first) : 0)
    $('#lanes').style.setProperty('--b1', any ? place(built.first + built.done - 1) : 0)
  }
  function paint() {
    const running = mine() && built.running
    $('#build').textContent = running ? 'Stop ' + built.done + '/' + (built.last - built.first + 1) : 'In–Out'
    $('#play').disabled = !(mine() && built.done)
    cached()
  }
  // Fetch each new frame once, so scrubbing never waits. A few at a time, so other requests get through
  function prefetch() {
    while (loading < 3 && mine() && fetched < built.done) {
      const image = new Image()
      image.onload = image.onerror = () => {
        loading--
        prefetch()
      }
      loading++
      image.src = picture(built.first + fetched++)
    }
  }
  function took(data) {
    const before = built
    built = data.id ? data : null
    if (before?.id !== built?.id || before?.first !== built?.first) {
      stop()
      fetched = 0
    }
    prefetch()
    if (showFirst && ready(built.first)) {
      showFirst = false
      if (!ready(at())) $('#playhead').value = frameNo.value = built.first // the frame box must name what is shown
      canRender(at())
      show(at())
    }
    paint()
    clearTimeout(polling)
    if (built?.running) polling = setTimeout(() => ask('/api/build'), 500)
    else if (built?.error && before?.running) error(built.error)
  }
  async function ask(url, body) {
    const token = ++asked
    clearTimeout(polling)
    try {
      const response = await fetch(url, body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      const data = await response.json()
      if (token !== asked) return
      if (!response.ok) throw Error(data.error)
      took(data)
    } catch (e) {
      if (token !== asked) return
      showFirst = false
      error(e.message || 'Could not build the preview. Check the local server.')
    }
  }
  $('#build').onclick = () => {
    if (mine() && built.running) return ask('/api/build/cancel', {})
    closePreview()
    builtWith = look()
    showFirst = true
    ask('/api/build', { file_id: file.file_id, settings: settings() })
  }
  function update(r, value, render = true) {
    r.value = value
    if (render) r.write()
    keep()
    refresh()
  }
  // Edits to a waiting job belong to that job, not to the file's own draft
  function keep() {
    // The inline confirmation describes a snapshot of the previous draft.
    $('#launch').close()
    if (editing) return
    const values = settings(true)
    save('file:' + file.file_id, values)
    // Dropping the same file again gets a new id. Keep only real changes, so edits made in Blender still come through.
    const mine = { changes: values.changes }
    for (const r of rows.values()) if (r.basic) mine[r.c.id] = r.value === r.c.value ? null : r.value
    save('mine:' + file.name, mine)
  }
  function control(c, parent, group, section, initial, fold) {
    const row = make('div', parent, 'setting')
    const label = fold ? section.label : c.label
    const head = make('div', row, 'label')
    const shown = label.replaceAll('_', '_\u200b')
    const name = fold ? action(head, 'disclose', shown, label) : make('label', head, 'name', shown)
    name.title = label
    const r = {
      row,
      c,
      basic: group.basic,
      value: fits(c, initial) ? initial : c.value,
      text: [group.label, section.label, c.label, c.help].join(' ').toLowerCase(),
    }
    rows.set(c.id, r)
    row.dataset.id = c.id
    if (fold) {
      r.disclosure = name
      name.onclick = () => {
        slide(section.body, () => {
          section.open = !section.open
          refresh()
        })
      }
    }
    const value = make('div', row, 'value')
    const input = make(c.type === 'enum' ? 'select' : 'input', value)
    r.input = input
    input.id = 'setting-' + rows.size
    input.setAttribute('aria-label', label)
    if (c.type === 'bool') {
      input.type = 'checkbox'
      input.setAttribute('role', 'switch')
      r.write = () => (input.checked = r.value)
      input.onchange = () => update(r, input.checked)
    } else if (c.type === 'enum') {
      const current = make('small', row, 'selection')
      value.classList.add('menu')
      c.options.forEach((o, i) => {
        const opt = new Option(o.label, String(i))
        opt.title = o.help || ''
        input.add(opt)
      })
      r.write = () => {
        input.selectedIndex = c.options.findIndex((o) => o.value === r.value)
        input.title = input.selectedOptions[0]?.textContent || ''
        current.textContent = input.title.length > 19 ? input.title : ''
        if (r.tip) {
          r.tip.textContent =
            [c.help, c.options[input.selectedIndex]?.help].filter(Boolean).join('\n') || input.title
        }
      }
      input.onchange = () => update(r, c.options[input.selectedIndex].value)
      if (group.basic && (c.id === 'gpu' || c.id === 'engine')) {
        row.classList.add('segmented')
        value.classList.remove('menu')
        const seg = make('div', value, 'seg')
        seg.setAttribute('role', 'group')
        seg.setAttribute('aria-label', label)
        const picks = c.options.map((o) => {
          const [title, detail = c.id === 'engine' && o.value === c.value ? 'In file' : ''] = o.label.split(' · ')
          const b = make('button', seg, '', title)
          b.type = 'button'
          b.title = o.help || ''
          if (detail) make('small', b, '', detail.replace('units/h', 'u/h'))
          b.onclick = () => update(r, o.value)
          return b
        })
        r.seg = seg
        name.onclick = () => seg.querySelector('[aria-pressed=true]')?.focus()
        const write = r.write
        r.write = () => {
          write()
          current.textContent = ''
          picks.forEach((b, i) => b.setAttribute('aria-pressed', c.options[i].value === r.value))
        }
      }
    } else if (c.type === 'color') {
      input.type = 'color'
      r.write = () => (input.value = r.value)
      input.oninput = () => update(r, input.value, false)
    } else {
      input.type = 'number'
      input.step = c.type === 'int' ? 1 : 10 ** -(c.digits ?? 3)
      if (c.min != null) input.min = c.min
      if (c.max != null) input.max = c.max
      const span = c.soft_max - c.soft_min
      if (
        c.type === 'float' &&
        Number.isFinite(c.soft_min) &&
        Number.isFinite(c.soft_max) &&
        span > 0 &&
        (span <= 1000 || c.unit === 'K')
      ) {
        const slider = make('input', value, 'slider')
        r.slider = slider
        slider.type = 'range'
        slider.min = c.soft_min
        slider.max = c.soft_max
        slider.step = input.step
        slider.setAttribute('aria-label', label + ' slider')
        slider.oninput = () => update(r, numberValue(c, slider))
        value.prepend(slider)
      }
      if (c.unit) make('span', value, 'unit', c.unit)
      r.write = () => {
        input.value = r.value
        if (r.slider) r.slider.value = r.value
      }
      input.onblur = () => {
        if (input.value !== String(r.value)) update(r, numberValue(c, input))
        else if (only) refresh()
      }
      input.oninput = () => {
        if (Number.isFinite(input.valueAsNumber)) update(r, numberValue(c, input), false)
        if (r.slider) r.slider.value = r.value
      }
    }
    r.reset = action(row, 'undo', '↺', 'Reset ' + label)
    r.reset.title = 'Reset to ' + c.value
    r.reset.onclick = () => update(r, c.value)
    const tip = c.help || c.options?.find((o) => o.help)?.help
    if (tip) {
      const help = action(head, 'help', 'i', 'Help for ' + label)
      const text = make('div', row, 'tip', tip)
      r.tip = text
      text.id = 'tip-' + rows.size
      help.setAttribute('aria-describedby', text.id)
      input.setAttribute('aria-describedby', text.id)
      help.onclick = () => help.focus()
      help.onfocus = help.onmouseenter = () => showTip(help, text.textContent)
      help.onblur = help.onmouseleave = hideTip
      help.onkeydown = (e) => {
        if (e.key !== 'Escape') return
        e.preventDefault()
        hideTip()
      }
    }
    r.write()
    r.seg?.setAttribute('aria-describedby', input.getAttribute('aria-describedby') || '')
    r.note = make('small', row, 'why')
    r.note.id = 'why-' + rows.size
    input.setAttribute(
      'aria-describedby',
      [input.getAttribute('aria-describedby'), r.note.id].filter(Boolean).join(' '),
    )
    return r
  }
  function load(data, draft, open = true) {
    sequence++
    file = data
    if (!editing) save('current', file.file_id)
    const scene = file.scene
    $('#sceneName').textContent = file.name.replaceAll('_', '_\u200b')
    $('#warnings').textContent = [...file.warnings, !scene.camera && 'No scene camera found.']
      .filter(Boolean)
      .join('\n')
    search.value = ''
    only = false
    $('#only').setAttribute('aria-pressed', false)
    rows.clear()
    const fragment = document.createDocumentFragment()
    const list = [...basics(scene, gpus()), ...file.controls]
    groups = list.map((g) => {
      const node = make('section', fragment, 'group')
      const basic = !!g.basic
      const alone = list.filter((x) => tabOf(x) === tabOf(g)).length === 1 // nothing to fold away
      const head = basic || alone
        ? make('h3', node, 'base', g.label)
        : action(node, 'disclose groupTitle', g.label, g.label)
      const group = {
        id: g.id,
        label: g.label,
        basic,
        alone,
        tab: tabOf(g),
        node,
        badge: make('span', head, 'badge'),
        body: make('div', node, 'fold'),
      }
      if (!basic && !alone) {
        group.toggle = head
        head.onclick = () => {
          slide(group.body, () => {
            expanded.set(g.id, head.getAttribute('aria-expanded') !== 'true')
            save('expanded', [...expanded])
            refresh()
          })
        }
      }
      group.sections = g.sections.map((s) => {
        const section = { label: s.label, show: s.show, node: make('div', group.body, 'part') }
        const fold = g.sections.length > 5 && !s.show && s.items.length > 1 && s.items[0].type === 'bool'
        if (!fold && s.label && s.label !== g.label) make('h4', section.node, '', s.label)
        section.rows = s.items.map((c, i) => {
          if (fold && i === 1) section.body = make('div', section.node, 'nested')
          let initial = basic ? draft?.[c.id] : draft?.changes?.[c.id]
          if (draft?.engine === 'EEVEE' && !('eevee_samples' in draft)) {
            if (c.id === 'eevee_samples') initial = draft.samples
            if (c.id === 'samples') initial = null
          }
          return control(c, section.body || section.node, group, section, initial, fold && i === 0)
        })
        return section
      })
      return group
    })
    $('#groups').replaceChildren(fragment)
    closePreview()
    frameNo.value = ''
    fetched = 0
    paint()
    builtWith = null
    ask('/api/build') // one built before a reload, or for the file that was open before
    refresh()
    keep()
    $('#offer').hidden = true
    display(open || (wide.matches && read('open', true)), open)
    scroll.scrollTop = 0
  }
  async function restore(id, draft, open, start) {
    const token = ++sequence
    try {
      const response = await fetch('/api/files/' + encodeURIComponent(id))
      if (token !== sequence) return
      if (response.status === 404) {
        if (read('current') === id) save('current', null)
        return error('This .blend file is gone. Drop it again to edit its settings.')
      }
      if (!response.ok) throw Error()
      const data = await response.json()
      if (token !== sequence) return
      start?.()
      load(data, draft, open)
      return true
    } catch {
      error('Could not load settings. Check the local server.')
    }
  }
  scroll.onscroll = hideTip
  const draft = () => file && { file, values: settings(true), name }
  function back(old) {
    editing = null
    name = old?.name
    if (old) return load(old.file, old.values, false)
    sequence++
    closePreview()
    file = null
    paint()
    rows.clear()
    groups = []
    $('#groups').replaceChildren()
    display(false, false)
    changed()
  }
  const changedRows = () => [...rows.values()].filter((r) => active(r.c.id) && r.value !== r.c.value)
  const leave = () => back(editing.before)
  // A new file: offer to bring over what was changed in the last one
  function add(data) {
    if (editing) leave()
    const from = file && { name: file.name, list: changedRows().map((r) => ({ ...r.c, now: r.value })) }
    name = null
    const saved = read('mine:' + data.name)
    load(data, saved)
    if (saved && changedRows().length) return toast('Restored your settings for this file.')
    if (!from?.list.length) return
    const n = from.list.length
    $('#offer span').textContent = 'Use your ' + n + (n === 1 ? ' change' : ' changes') + ' from ' + from.name.replace(/\.blend$/i, '').replaceAll('_', '_\u200b') + '?'
    $('#offer').hidden = false
    $('#offer button').onclick = () => {
      let used = 0
      for (const old of from.list) {
        const r = rows.get(old.id),
          c = r?.c
        if (!c || c.type !== old.type || c.animated) continue
        if (!fits(c, old.now)) continue
        r.value = old.now
        r.write()
        used++
      }
      $('#offer').hidden = true
      keep()
      refresh()
      toast(used === n ? 'Settings copied.' : used + ' of ' + n + ' copied. The rest do not exist or fit in this file.')
    }
  }
  async function edit(j) {
    $('#launch').close()
    if (editing) leave()
    let before, had
    const start = () => {
      before = draft()
      had = changedRows().length
      if (j.status === 'queued') editing = { id: j.id, name: j.name, before }
      else name = j.name
    }
    if ((await restore(j.file_id, j.settings, true, start)) && !editing && had && JSON.stringify(before.values) !== JSON.stringify(settings(true)))
      toast('Your settings were replaced.', () => back(before))
  }
  search.oninput = () => {
    refresh()
    scroll.scrollTop = Math.min(scroll.scrollTop, $('#filters').offsetTop)
  }
  $('#only').onclick = () => {
    only = !only
    $('#only').setAttribute('aria-pressed', only)
    refresh()
  }
  $('#reset').onclick = () => {
    const old = new Map([...rows.values()].map((r) => [r, r.value]))
    const set = (value) => {
      for (const r of old.keys()) {
        r.value = value(r)
        r.write()
      }
      keep()
      refresh()
    }
    set((r) => r.c.value)
    toast('All settings reset.', () => rows.get('gpu') === [...old.keys()][0] && set((r) => old.get(r)))
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    send(e.submitter?.value || 'test')
  }
  // Not a submit button: it sits before the form in the page, so Enter in a setting would press it
  $('#single').onclick = () => send('frame')
  $('#range').onclick = () => send('full') // the job's first and last frame are In and Out
  async function send(kind) {
    if (document.activeElement?.type === 'number') document.activeElement.blur()
    if (editing && kind === 'full') return leave()
    if (kind !== 'full') $('#launch').close()
    const values = settings()
    if (values.frame_end < values.frame_start)
      return error('The last frame must be at least the first frame.')
    if (editing) {
      const job = editing
      if ((await store(job.id, values)) && editing === job) {
        leave()
        toast('Saved “' + job.name + '”.')
      }
      return
    }
    const ok = await submit(
      {
        file_id: file.file_id,
        name: name || file.name.replace(/\.blend$/i, ''),
        kind,
        frame: at(),
        settings: values,
      },
      plan(),
    )
    if (ok) closePreview() // it would hide the new job
    if (ok && !wide.matches) display(false)
  }
  return {
    add,
    edit,
    file: () => file,
    plan: () => file && plan(),
    hide: () => display(false, false),
    closePreview,
    editing: () => !!editing,
    // True if the sidebar holds the same settings this job used
    // `picture` ignores what changes which frames are made, not how each one looks
    matches: (j, picture) =>
      file?.file_id === j.file_id &&
      [...rows.values()].every(
        ({ basic, c, value }) => !active(c.id) || (picture && ['frame_start', 'frame_end', 'video', 'preview', 'half'].includes(c.id)) ||
          ((basic ? j.settings : j.settings.changes)?.[c.id === 'eevee_samples' ? 'samples' : c.id] ?? c.value) === value,
      ),
    sync(fallback) {
      if (started) return
      started = true
      const id = read('current') || fallback
      if (id) restore(id, read('file:' + id), false)
    },
  }
}
