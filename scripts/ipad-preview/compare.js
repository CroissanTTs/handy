// Each coordinate belongs to an offscreen iPad view. User text stays in memory.
const refSources = JSON.parse($('photos').textContent)
$('review55').hidden = Object.keys(refSources).length === 0
const refNames = { immersive: '进入桌面', floating: '右侧竖条', session: '原顶部栏' }
const refTurns = { portrait: '竖屏', landscape: '横屏' }
const refFrame = $('compare55'),
  refMsg = $('refDraft'),
  refNotes = []
let refAngle = 'landscape',
  refMode = 'immersive',
  pendingNote = null
const refTarget = () => refAngle + '_' + refMode
const refLabel = (o) => refTurns[o.angle] + ' · ' + refNames[o.view]
const refCoords = (o) => Math.round(o.x * 100) + '%, ' + Math.round(o.y * 100) + '%'
function notesText() {
  if (!refNotes.length) return ''
  return [
    'App 55 标注（图内位置从左上角起，依次为水平和垂直百分比）',
    ...refNotes.map((o, i) => i + 1 + '. ' + refLabel(o) + ' · ' + refCoords(o) + ' · ' + o.txt),
  ].join('\n')
}
function fitReference() {
  if (refFrame.hidden) return
  const vp = window.visualViewport
  if (vp && vp.scale === 1) {
    refFrame.style.top = vp.offsetTop + 'px'
    refFrame.style.height = vp.height + 'px'
  } else {
    refFrame.style.top = ''
    refFrame.style.height = ''
  }
  const area = $('refStage'),
    photo = $('refPhoto'),
    wide = refAngle === 'landscape'
  const w = wide ? 1180 : 820,
    h = wide ? 820 : 1180
  const f = Math.max(0.001, Math.min((area.clientWidth - 40) / w, (area.clientHeight - 36) / h))
  photo.style.width = w * f + 'px'
  photo.style.height = h * f + 'px'
  for (const p of $('dots').children) {
    p.style.left = clamp(Number(p.dataset.x) * w * f, 3, Math.max(3, w * f - 3)) + 'px'
    p.style.top = clamp(Number(p.dataset.y) * h * f, 3, Math.max(3, h * f - 3)) + 'px'
  }
}
function drawReference() {
  const face = refTarget(),
    photo = $('refImg')
  if (photo.dataset.view !== face) {
    photo.dataset.view = face
    photo.src = refSources[face]
    photo.alt = 'App 55 · ' + refTurns[refAngle] + ' · ' + refNames[refMode] + ' · iPad 离屏合成图'
  }
  refFrame
    .querySelectorAll('[data-turn]')
    .forEach((el) => el.setAttribute('aria-pressed', el.dataset.turn === refAngle))
  refFrame
    .querySelectorAll('[data-scene]')
    .forEach((el) => el.setAttribute('aria-pressed', el.dataset.scene === refMode))
  $('refEditor').hidden = !pendingNote
  $('refHelp').hidden = !!pendingNote
  const n = refNotes.length
  $('refHelp').innerHTML =
    '<span class="noteAbout">原生布局合成图。' +
    (refMode === 'floating' ? '测试环境没有体感传感器。' : '') +
    '</span>点选想改的位置，输入意见。<em>' +
    (n ? '已记 ' + n + ' 条，返回后复制反馈。' : '标注只保留到本页关闭。') +
    '</em>'
  $('reviewCount').textContent = n ? '· ' + n : ''
  $('noteCount').hidden = !n
  $('noteCount').textContent = n ? '已附 ' + n + ' 条 App 55 标注。刷新前请先复制。' : ''
  if (!$('report').hidden) $('report').textContent = report()
  if (pendingNote) {
    $('refCoord').textContent = '#' + (pendingNote.i + 1) + ' · ' + refCoords(pendingNote)
    $('refDelete').hidden = pendingNote.i >= n
    $('refSave').disabled = !refMsg.value.trim()
  }
  const dots = $('dots')
  dots.textContent = ''
  const visible = refNotes.slice()
  if (pendingNote) visible[pendingNote.i] = pendingNote
  visible.forEach((o, i) => {
    if (o.angle !== refAngle || o.view !== refMode) return
    const p = document.createElement('button'),
      badge = document.createElement('span')
    p.className = 'pin'
    p.setAttribute('aria-pressed', pendingNote?.i === i)
    p.setAttribute('aria-label', '标注 ' + (i + 1) + ' ' + (o.txt || '新增意见'))
    p.title = o.txt || '新标注'
    p.dataset.x = o.x
    p.dataset.y = o.y
    badge.textContent = String(i + 1)
    p.append(badge)
    dots.append(p)
    p.onclick = () => {
      if (pendingNote?.i === i) {
        refMsg.focus()
        return
      }
      storeNote()
      editNote(i, o)
    }
  })
  fitReference()
}
function storeNote() {
  if (!pendingNote) return
  const t = refMsg.value.trim(),
    o = pendingNote
  if (t) refNotes[o.i] = { angle: o.angle, view: o.view, x: o.x, y: o.y, txt: t }
  pendingNote = null
  refMsg.value = ''
}
function editNote(i, o) {
  pendingNote = { ...o, i }
  refMsg.value = o.txt || ''
  drawReference()
  refMsg.focus({ preventScroll: true })
}
$('newNote').onclick = (e) => {
  const rect = $('newNote').getBoundingClientRect()
  const position =
    e.detail === 0
      ? [0.5, 0.5]
      : [
          clamp((e.clientX - rect.left) / rect.width, 0, 1),
          clamp((e.clientY - rect.top) / rect.height, 0, 1),
        ]
  storeNote()
  editNote(refNotes.length, { angle: refAngle, view: refMode, x: position[0], y: position[1], txt: '' })
}
refMsg.addEventListener('input', () => {
  $('refSave').disabled = !refMsg.value.trim()
})
$('refEditor').onsubmit = (e) => {
  e.preventDefault()
  if (!refMsg.value.trim() || !pendingNote) return
  storeNote()
  drawReference()
  $('newNote').focus({ preventScroll: true })
}
$('refCancel').onclick = () => {
  pendingNote = null
  refMsg.value = ''
  drawReference()
  $('newNote').focus({ preventScroll: true })
}
$('refDelete').onclick = () => {
  if (pendingNote && pendingNote.i < refNotes.length) refNotes.splice(pendingNote.i, 1)
  $('refCancel').click()
}
refFrame.querySelectorAll('[data-turn],[data-scene]').forEach((el) => {
  el.onclick = () => {
    storeNote()
    refAngle = el.dataset.turn || refAngle
    refMode = el.dataset.scene || refMode
    drawReference()
  }
})
$('review55').onclick = () => {
  refAngle = s.orientation
  refMode = s.rail ? 'floating' : 'immersive'
  refFrame.hidden = false
  drawReference()
  $('refDone').focus({ preventScroll: true })
  root.setAttribute('aria-hidden', 'true')
  root.setAttribute('inert', '')
}
$('refDone').onclick = () => {
  storeNote()
  drawReference()
  refFrame.hidden = true
  root.removeAttribute('aria-hidden')
  root.removeAttribute('inert')
  $('review55').focus({ preventScroll: true })
}
document.addEventListener(
  'keydown',
  (e) => {
    if (refFrame.hidden) return
    e.stopImmediatePropagation()
    if (e.isComposing) return
    if (e.key === 'Escape') {
      e.preventDefault()
      $(pendingNote ? 'refCancel' : 'refDone').click()
      return
    }
    if (e.key === 'Tab') {
      const nodes = [...refFrame.querySelectorAll('button:not([disabled]),input')].filter(
        (x) => x.offsetWidth
      )
      const from = nodes.indexOf(document.activeElement)
      if (from < 0 || (e.shiftKey && from === 0) || (!e.shiftKey && from === nodes.length - 1)) {
        e.preventDefault()
        nodes[e.shiftKey ? nodes.length - 1 : 0].focus()
      }
    }
  },
  true
)
if (window.visualViewport) {
  visualViewport.addEventListener('resize', fitReference)
  visualViewport.addEventListener('scroll', fitReference)
}
window.addEventListener('resize', fitReference)
if (window.ResizeObserver) new ResizeObserver(fitReference).observe($('refStage'))
