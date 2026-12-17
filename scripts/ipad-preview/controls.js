'use strict'
const $ = (id) => document.getElementById(id),
  device = $('device'),
  root = $('studio')
const ic = (name, angle = 0) =>
  `<svg class="i" aria-hidden="true" style="transform:rotate(${angle}deg)"><use href="#ic-${name}"></use></svg>`
document.querySelectorAll('[data-i]').forEach((el) => (el.outerHTML = ic(el.dataset.i)))
const variants = ['A', 'B', 'C'],
  qs = new URL(location.href).searchParams
const designs = {
  A: ['贴边工具条', '点右侧把手展开，竖排操作随手收起。拖动把手可以改变高度。'],
  B: ['拇指菜单', '从右侧展开带文字的大号菜单，方便单手区分输入、鼠标和体感。'],
  C: ['双键常驻', '右边常驻输入和鼠标。点更多，竖屏沿右侧展开，横屏在底部展开。'],
}
const tools = {
  input: ['keyboard', '输入'],
  mouse: ['mouse', '鼠标'],
  motion: ['axis-3d', '体感'],
  frame: ['monitor', '画面'],
  more: ['ellipsis', '更多'],
}
// Match DirectKeyStrip and Android. Text gestures stay on the example note.
const commands = {
  copy: ['复制', 'copy', 'C'],
  paste: ['粘贴', 'clipboard-paste', 'V'],
  esc: ['Esc', 'x'],
  tab: ['Tab', 'chevron-right'],
  undo: ['撤销', 'undo-2', 'Z'],
  left: ['左', 'arrow-left'],
  right: ['右', 'arrow-right'],
  up: ['上', 'arrow-up'],
  down: ['下', 'arrow-down'],
  all: ['全选', 'scan', 'A'],
  cut: ['剪切', 'type', 'X'],
  save: ['保存', 'download', 'S'],
  back: ['退格', 'delete'],
  remove: ['删除', 'trash-2'],
  enter: ['回车', 'keyboard'],
  switch: ['切换应用', 'app-window'],
  system: ['系统快捷键', 'command'],
}
const init = () => ({
  v: 'A',
  orientation: 'landscape',
  os: 'Mac',
  rail: false,
  pop: '',
  kbd: false,
  mode: '触控板',
  motion: false,
  pointer: true,
  psize: '标准',
  sensitivity: 65,
  zoom: '适应',
  profile: '自动',
  resolution: '1080p',
  height: 54,
  size: 58,
  opacity: 92,
  labels: true,
  ms: false,
  order: Object.keys(tools),
  short: Object.keys(commands),
  alt: false,
  shift: false,
  numbers: false,
  modifier: '',
  end: false,
  solo: false,
  position: [0.631, 0.614],
})
let s = init(),
  width,
  height,
  scale,
  mouseDrag = null,
  gDrag = null,
  ignoreGrip = false,
  localCopy = '',
  draft = '',
  selection = false,
  historyEdits = [],
  savedText = $('text').textContent
if (variants.includes(qs.get('variant')?.toUpperCase())) s.v = qs.get('variant').toUpperCase()
if (qs.get('rotate') === 'portrait') s.orientation = 'portrait'
if (qs.get('target') === 'Windows') s.os = 'Windows'
const action = (key, txt, sel = null, cls = '') =>
  `<button class="${cls}" data-a="${key}"${sel === null ? '' : ` aria-pressed="${!!sel}"`}>${txt}</button>`
const iconBtn = (key, label, icon, cls = '') =>
  `<button data-a="${key}" class="${cls}" aria-label="${label}" title="${label}">${ic(icon)}</button>`
const option = (items, picked, prefix) =>
  items.map(([key, txt]) => action(prefix + ':' + key, txt, picked === key)).join('')
const sw = (key, label, value) =>
  `<button class="toggle" role="switch" aria-checked="${value}" aria-pressed="${value}" aria-label="${label}" data-a="${key}"></button>`
const item = (key, icon, title, hint = '', on = null) =>
  action(
    key,
    ic(icon) +
      `<span><b>${title}</b>${hint ? '<small>' + hint + '</small>' : ''}</span><span class="grow"></span>` +
      (on === true ? ic('check') : on === false ? '' : ic('chevron-right')),
    on,
    'item'
  )
const row = (key, title, value) => `<div class="row"><span>${title}</span>${sw(key, title, value)}</div>`
const seg = (key, values, current) =>
  `<div class="segment">${option(
    values.map((t) => [t, t]),
    current,
    key
  )}</div>`
const title = (t) => `<div class="heading"><strong>${t}</strong>${iconBtn('close', '关闭', 'x')}</div>`
const clamp = (n, lo, hi) => Math.max(lo, Math.min(n, hi))
const set = (id, html) => {
  const e = $(id)
  if (e.innerHTML !== html) e.innerHTML = html
}
const notice = (txt, outer = false) => {
  const e = $(outer ? 'flash' : 'toast')
  clearTimeout(e.timer)
  e.hidden = false
  e.textContent = txt
  e.timer = setTimeout(() => (e.hidden = true), 1700)
}
function switchKey(id) {
  if (id === 'switch') return s.os === 'Mac' ? '⌘ Tab' : 'Alt Tab'
  if (id === 'system') return s.os === 'Mac' ? '⌘ Space' : 'Win D'
  const letter = commands[id][2]
  return letter ? (s.os === 'Mac' ? '⌘ ' : 'Ctrl ') + letter : ''
}
const keyName = (id) => [commands[id][0], switchKey(id)].filter(Boolean).join(' ')
const status = () =>
  [
    s.kbd
      ? '虚拟键盘'
      : s.pop
        ? {
            signal: '信号',
            input: '输入',
            motion: '体感',
            mouse: '鼠标',
            frame: '画面',
            reorder: '工具顺序',
            custom: '快捷键',
            more: '更多',
            bulk: '批量输出',
            voice: '语音',
            confirm: '断开确认',
          }[s.pop] || '设置'
        : s.rail
          ? '工具展开'
          : '全屏',
    s.mode,
    s.pointer ? '光标' + s.psize : '不显示光标',
    s.motion ? '体感开' : '体感关',
  ].join(' · ')
function report() {
  return [
    'Handy iPad · ' +
      s.v +
      ' ' +
      designs[s.v][0] +
      ' · ' +
      (s.orientation === 'portrait' ? '竖屏' : '横屏') +
      ' · ' +
      s.os,
    status(),
    '右侧 ' +
      s.height +
      '% · 按钮 ' +
      s.size +
      ' pt · 不透明度 ' +
      s.opacity +
      '% · ' +
      (s.labels ? '图文' : '仅图标') +
      ' · 信号' +
      (s.ms ? '带延迟' : '仅图标'),
    '工具顺序 ' + s.order.map((k) => tools[k][1]).join(' → '),
    '键盘 ' + s.short.map((k) => keyName(k)).join(' / '),
    '画面 ' +
      [s.zoom, s.profile, s.resolution].join(' · ') +
      (s.motion ? ' · 体感灵敏度 ' + s.sensitivity + '%' : ''),
    $('feedback').value.trim(),
    notesText(),
  ]
    .filter(Boolean)
    .join('\n')
}
function settings() {
  $('vTitle').textContent = s.v + '   ' + designs[s.v][0]
  $('vIntro').textContent = designs[s.v][1]
  $('state').textContent = status()
  set(
    'switcher',
    `<button data-cycle="-1" data-a="prev" aria-label="上一方案">${ic('chevron-left')}</button>` +
      variants
        .map((k, i) => action('variant:' + k, `<i>${k}</i>${['贴边条', '拇指菜单', '双键'][i]}`, s.v === k))
        .join('') +
      `<button data-cycle="1" data-a="next" aria-label="下一方案">${ic('chevron-right')}</button>`
  )
  set(
    'rotation',
    option(
      [
        ['landscape', ic('tablet', 90) + '横屏'],
        ['portrait', ic('tablet') + '竖屏'],
      ],
      s.orientation,
      'rotate'
    )
  )
  set(
    'os',
    option(
      [
        ['Mac', 'Mac'],
        ['Windows', 'Windows'],
      ],
      s.os,
      'os'
    )
  )
  set(
    'signalMode',
    option(
      [
        ['off', '仅图标'],
        ['on', '带延迟'],
      ],
      s.ms ? 'on' : 'off',
      'ms'
    )
  )
  set(
    'shortcuts',
    [
      ['show', '工具条'],
      ['keyboard', '键盘'],
      ['signal', '信号'],
      ['mouse', '光标'],
      ['motion', '体感'],
      ['default', '全屏'],
    ]
      .map(([id, txt]) =>
        action(
          id,
          txt,
          id === 'default'
            ? !s.rail && !s.kbd && !s.pop
            : id === 'keyboard'
              ? s.kbd
              : id === 'show'
                ? s.rail && !s.pop
                : s.pop === id
        )
      )
      .join('')
  )
  for (const key of ['height', 'size', 'opacity']) {
    $(key).value = s[key]
    $(key + 'Value').value = s[key] + (key === 'size' ? ' pt' : '%')
  }
  $('labels').setAttribute('aria-pressed', s.labels)
  $('labels').setAttribute('aria-checked', s.labels)
}
function chart() {
  let base = {
    signal: '信号',
    input: '输入方式',
    mouse: '鼠标与触控',
    motion: '体感控制',
    frame: '画面调整',
    more: '更多操作',
    custom: '键盘快捷键',
    reorder: '工具顺序',
    confirm: '结束连接？',
    voice: '语音输入',
    bulk: '批量输出',
  }
  let html = title(base[s.pop] || '')
  const rule = '<div class="rule"></div>',
    hint = (t) => `<p class="quiet">${t}</p>`
  switch (s.pop) {
    case 'signal':
      html =
        title(s.os + ' · 连接良好') +
        `<div class="metrics"><span><strong>18</strong><small>TCP 往返 ms</small></span><span><strong>58</strong><small>接收帧率</small></span><span><strong>465</strong><small>下载 KB/s</small></span></div>` +
        item('frame', 'monitor', '画面调整', s.zoom + ' · ' + s.resolution + ' · ' + s.profile) +
        hint('原型示例数值') +
        rule +
        action('confirm', '断开连接', null, 'widebtn danger')
      break
    case 'input':
      html +=
        item(
          'keyboard',
          'keyboard',
          '虚拟键盘',
          '内含 ' + (s.os === 'Mac' ? '⌘' : 'Ctrl') + ' 快捷键和方向键'
        ) +
        item('bulk', 'text-cursor-input', '批量输出') +
        item('voice', 'mic', '语音输入') +
        rule +
        item('custom', 'sliders-horizontal', '调整快捷键')
      break
    case 'mouse':
      html +=
        seg('mode', ['触控板', '直接触摸', '平移'], s.mode) +
        hint(
          s.mode === '触控板'
            ? '滑动移动指针，轻点单击。'
            : s.mode === '平移'
              ? '拖动画面，不触发远端点击。'
              : '用手指点按目标位置。'
        ) +
        rule +
        row('pointer', '显示光标', s.pointer) +
        (s.pointer ? seg('psize', ['精细', '标准', '醒目'], s.psize) : '') +
        rule +
        item('motion', 'axis-3d', '体感控制', s.motion ? '按住左下角按钮操作' : '已关闭')
      break
    case 'motion':
      html +=
        row('gyroSwitch', '按住体感', s.motion) +
        hint('开启后，按住左下角按钮并拖动来模拟指针移动。松手即停。') +
        rule +
        `<div class="row"><span>灵敏度</span><output id="sensitivityValue">${s.sensitivity}%</output></div><div class="row"><input style="width:100%" type="range" aria-label="体感灵敏度" min="15" max="100" id="sensitivity" value="${s.sensitivity}"></div>` +
        action('center', '回到中心', null, 'widebtn secondary')
      break
    case 'frame':
      html +=
        hint('显示区域') +
        seg('zoom', ['适应', '铺满', '原始'], s.zoom) +
        hint('画面策略') +
        seg('profile', ['自动', '清晰', '流畅'], s.profile) +
        hint('画面上限') +
        seg('resolution', ['720p', '900p', '1080p'], s.resolution) +
        rule +
        item('signal', 'signal', '连接状态') +
        hint('缩放即时预览，清晰度和上限只记录选择。')
      break
    case 'more':
      html +=
        item('reorder', 'list', '工具顺序') +
        item('custom', 'keyboard', '键盘快捷键') +
        item('rotateDemo', 'rotate-cw', '旋转预览') +
        rule +
        action('confirm', ic('power') + '断开连接', null, 'widebtn danger')
      break
    case 'confirm':
      html +=
        hint('只会结束这个模拟画面。') +
        action('end', '断开', null, 'widebtn dangerbtn') +
        action('close', '取消', null, 'widebtn')
      break
    case 'bulk':
      html +=
        `<textarea aria-label="批量输出草稿" id="draft" placeholder="输入示例内容"></textarea>` +
        action('writeDraft', '写入模拟备忘录', null, 'widebtn hot')
      break
    case 'voice':
      html +=
        hint('仅演示转写和确认，不会打开麦克风。') + action('voiceTest', '演示转写', null, 'widebtn hot')
      break
    case 'custom':
    case 'reorder': {
      const kb = s.pop === 'custom',
        keys = kb ? s.short : s.order
      html += hint(kb ? '常用操作排在前面，左右滑动可查看更多。' : '把常用操作移到拇指附近。')
      html += keys
        .map(
          (k, i) =>
            `<div class="row editrow">${ic(kb ? commands[k][1] : tools[k][0])}<span>${kb ? keyName(k) : tools[k][1]}</span><span class="grow"></span>${i ? iconBtn('up:' + k, '上移' + (kb ? commands[k][0] : tools[k][1]), 'arrow-up') : '<span style="width:44px"></span>'}${i < keys.length - 1 ? iconBtn('down:' + k, '下移' + (kb ? commands[k][0] : tools[k][1]), 'arrow-down') : '<span style="width:44px"></span>'}</div>`
        )
        .join('')
      html += action(kb ? 'keyboard' : 'show', kb ? '试用键盘' : '查看工具条', null, 'widebtn hot')
      break
    }
  }
  return html
}
function keyboard() {
  const keys = [
    s.os === 'Mac' ? '⌘' : 'Ctrl',
    'Shift',
    s.os === 'Mac' ? '⌥' : 'Alt',
    'Esc',
    'Tab',
    'home',
    'end',
    'del',
    'left',
    'up',
    'down',
    'right',
  ]
  const symbols = {
    left: 'arrow-left',
    up: 'arrow-up',
    down: 'arrow-down',
    right: 'arrow-right',
    del: 'delete',
  }
  set(
    'kbtop',
    iconBtn('alt', s.alt ? '常用快捷键' : '修饰键和方向键', s.alt ? 'command' : 'keyboard') +
      `<div id="quick">${s.alt ? keys.map((t) => action('key:' + t, symbols[t] ? ic(symbols[t]) : t, s.modifier === t)).join('') : s.short.map((id) => action('cmd:' + id, ic(commands[id][1]) + commands[id][0] + (switchKey(id) ? '<small>' + switchKey(id) + '</small>' : ''))).join('')}</div>` +
      iconBtn('custom', '调整快捷键', 'sliders-horizontal') +
      iconBtn('hideKeys', '收起键盘', 'chevron-down', 'close')
  )
  const line = (chars, extra1 = '', extra2 = '') =>
    '<div class="line letters">' +
    extra1 +
    [...chars].map((t) => action('letter:' + t, t)).join('') +
    extra2 +
    '</div>'
  const spec = (k, name, cls = '') => action('key:' + k, name, null, 'spec ' + cls)
  const chars = s.numbers
    ? ['1234567890', '-/:；()¥&@', '。，？！～…＋']
    : s.shift
      ? ['QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM']
      : ['qwertyuiop', 'asdfghjkl', 'zxcvbnm']
  // Quotes are never copied from arbitrary user text into markup.
  set(
    'keys',
    line(chars[0], spec('Tab', 'Tab'), spec('del', ic('delete'))) +
      line(chars[1], spec('caps', '⇪', 'wider'), spec('return', '换行', 'wider')) +
      line(
        chars[2],
        spec('shift', '⇧', 'thick ' + (s.shift ? 'chosen' : '')),
        spec('shift', '⇧', 'thick')
      ) +
      `<div class="line">${spec('numbers', s.numbers ? 'ABC' : '123')}${spec('chinese', '中 / 英')}${spec('left', ic('arrow-left'))}${action('key:space', '空格', null, 'space')}${spec('right', ic('arrow-right'))}${spec('numbers', s.numbers ? 'ABC' : '123')}${spec('hide', ic('chevron-down'))}</div>`
  )
}
function place() {
  if (!width) return
  const k = s.kbd ? $('kbd').offsetHeight : 0
  const free = height - k
  device.style.setProperty('--key-height', k + 'px')
  $('desktop').style.bottom = k + 'px'
  const fit = Math.min(width / 1440, free / 900),
    fill = Math.max(width / 1440, free / 900)
  const factor = s.zoom === '适应' ? fit : s.zoom === '铺满' ? fill : 1
  const maxX = Math.max(0, 1440 * factor - width) / 2,
    maxY = Math.max(0, 900 * factor - free) / 2
  s.px = clamp(s.px || 0, -maxX, maxX)
  s.py = clamp(s.py || 0, -maxY, maxY)
  $('computer').style.transform =
    'translate(calc(-50% + ' + s.px + 'px),calc(-50% + ' + s.py + 'px)) scale(' + factor + ')'
  const y = (height * s.height) / 100,
    side = $('rail'),
    ph = side.offsetHeight / 2 + 13
  device.style.setProperty('--sy', clamp(y, ph, height - ph) + 'px')
  const panel = $('pop'),
    signal = s.pop === 'signal' || (s.pop === 'frame' && s.fromSignal)
  if (s.pop) {
    const bottom = s.rail && s.v === 'C' && width > height
    const limit = height - (bottom ? side.offsetHeight + 65 : signal ? 99 : 32)
    panel.style.maxHeight = limit + 'px'
    const h = panel.offsetHeight
    const left = signal ? 18 : width - panel.offsetWidth - (bottom || !s.rail ? 24 : side.offsetWidth + 27)
    const top = signal
      ? 77
      : bottom
        ? height - h - side.offsetHeight - 47
        : clamp(y - h / 2, 16, height - h - 16)
    panel.style.left = Math.max(12, left) + 'px'
    panel.style.top = top + 'px'
  }
  const pointer = $('pointer')
  pointer.toggleAttribute('hidden', !s.pointer)
  pointer.style.transform = 'scale(' + { 精细: 0.75, 标准: 1, 醒目: 1.52 }[s.psize] + ')'
  pointer.style.left = clamp(s.position[0] * width, 2, width - 24) + 'px'
  pointer.style.top = clamp(s.position[1] * free, 2, free - 26) + 'px'
}
function size() {
  const stage = $('space')
  const w = stage.clientWidth,
    h = stage.clientHeight
  const wide = s.orientation === 'landscape'
  width = wide ? 1080 : 810
  height = wide ? 810 : 1080
  if (s.solo) {
    const f = Math.min(w / width, h / height)
    width = Math.round(w / f)
    height = Math.round(h / f)
  }
  scale = Math.min(w / width, h / height)
  device.style.width = width + 'px'
  device.style.height = height + 'px'
  device.style.transform = 'translate(-50%,-50%) scale(' + scale + ')'
  device.classList.toggle('wide', width > height)
  place()
}
function render() {
  const info = s.pop === 'signal' || (s.pop === 'frame' && s.fromSignal)
  root.classList.toggle('solo', s.solo)
  device.dataset.v = s.v
  device.classList.toggle('noLabel', !s.labels)
  device.classList.toggle('withKey', s.kbd)
  $('computer').classList.toggle('win', s.os === 'Windows')
  for (const [key, txt] of [
    ['--a', s.opacity / 100],
    ['--size', s.size + 'px'],
  ])
    device.style.setProperty(key, txt)
  $('signal').innerHTML = ic('signal') + (s.ms ? '<span>18 ms</span>' : '')
  $('signal').setAttribute('aria-expanded', info)
  $('grip').setAttribute('aria-expanded', s.rail)
  $('grip').hidden = s.rail || s.v === 'C' || (!!s.pop && !info)
  $('pins').hidden = s.rail || s.v !== 'C' || (!!s.pop && !info)
  $('rail').hidden = !s.rail
  const tool = (id) =>
    action(
      id,
      ic(tools[id][0]) + '<span>' + tools[id][1] + '</span>',
      s.pop === id || (id === 'motion' && s.motion)
    )
  set('pins', tool('input') + tool('mouse') + action('toggleRail', ic('ellipsis') + '<span>展开</span>'))
  set(
    'rail',
    s.order.map(tool).join('') +
      '<div class="division"></div>' +
      action(
        'default',
        ic(width > height && s.v === 'C' ? 'chevron-down' : 'chevron-right') + '<span>收起</span>'
      )
  )
  $('gyro').hidden = !s.motion
  $('sessionEnd').hidden = !s.end
  const pop = $('pop')
  if (s.pop) {
    pop.innerHTML = chart()
    if ($('draft')) $('draft').value = draft
  }
  pop.hidden = !s.pop
  $('kbd').hidden = !s.kbd
  if (s.kbd) keyboard()
  settings()
  size()
  if (!$('report').hidden) $('report').textContent = report()
  const url = new URL(location.href)
  for (const [key, value] of [
    ['variant', s.v],
    ['rotate', s.orientation],
    ['target', s.os],
  ])
    url.searchParams.set(key, value)
  try {
    history.replaceState(null, '', url)
  } catch (e) {}
}
function changeVariant(v) {
  s.v = v
  s.rail = v !== 'C'
  s.pop = ''
  s.kbd = false
  s.fromSignal = false
}
function open(key) {
  s.kbd = false
  s.alt = false
  s.modifier = ''
  s.fromSignal = key === 'signal' || (key === 'frame' && s.pop === 'signal')
  if (key === 'signal' || s.fromSignal) s.rail = false
  if (
    !s.rail &&
    ['input', 'mouse', 'motion', 'more', 'frame'].includes(key) &&
    !s.fromSignal &&
    s.v !== 'C'
  )
    s.rail = true
  s.pop = s.pop === key ? '' : key
}
function resetMenus() {
  s.rail = false
  s.pop = ''
  s.kbd = false
  s.alt = false
  s.modifier = ''
  s.fromSignal = false
}
function changeText(next, remember = true) {
  const e = $('text')
  if (remember) historyEdits.push(e.textContent)
  if (historyEdits.length > 50) historyEdits.shift()
  e.textContent = next.slice(-1024)
  e.classList.remove('selected')
  selection = false
  $('typed').scrollTop = $('typed').scrollHeight
}
function typeText(added) {
  changeText((selection ? '' : $('text').textContent) + added)
}
function cmd(key) {
  const e = $('text')
  switch (key) {
    case 'esc':
      selection = false
      e.classList.remove('selected')
      break
    case 'enter':
      keydown('return')
      break
    case 'back':
      keydown('del')
      break
    case 'remove':
      if (selection) changeText('')
      break
    case 'tab':
      typeText('\t')
      break
    case 'copy':
      localCopy = e.textContent
      break
    case 'paste':
      if (!localCopy) return notice('请先复制示例文字')
      typeText(localCopy)
      break
    case 'all':
      selection = true
      e.classList.add('selected')
      break
    case 'cut':
      localCopy = e.textContent
      changeText('')
      break
    case 'save':
      savedText = e.textContent
      break
    case 'undo':
      changeText(historyEdits.pop() ?? savedText, false)
      break
  }
  notice(keyName(key) + ' · 演示')
}
function keydown(key) {
  if (key === 'del') changeText(selection ? '' : Array.from($('text').textContent).slice(0, -1).join(''))
  else if (key === 'space') typeText(' ')
  else if (key === 'shift' || key === 'caps') s.shift = !s.shift
  else if (key === 'numbers') s.numbers = !s.numbers
  else if (key === 'return') typeText('\n')
  else if (key === 'hide') resetMenus()
  else if (key === 'chinese') notice('键帽演示，实际使用系统输入法')
  else if (['Shift', 'Ctrl', 'Alt', '⌘', '⌥'].includes(key)) s.modifier = s.modifier === key ? '' : key
  else notice((s.modifier ? s.modifier + ' + ' : '') + key + ' · 演示')
}
// Save only an explicit, validated selection. Never persist the mock desktop,
// drafts, pointer path, marked positions, clipboard contents or review text.
const layoutKey = 'Handy.iPad.preset.v1'
let inPageLayout = null
function preset(source) {
  const clean = {}
  const allowed = {
    orientation: ['portrait', 'landscape'],
    v: variants,
    os: ['Mac', 'Windows'],
    mode: ['触控板', '直接触摸', '平移'],
    psize: ['精细', '标准', '醒目'],
    zoom: ['适应', '铺满', '原始'],
    profile: ['自动', '清晰', '流畅'],
    resolution: ['720p', '900p', '1080p'],
  }
  for (const [field, values] of Object.entries(allowed)) {
    if (!values.includes(source[field])) throw Error('choice')
    clean[field] = source[field]
  }
  for (const field of ['motion', 'pointer', 'labels', 'ms']) {
    if (typeof source[field] !== 'boolean') throw Error('toggle')
    clean[field] = source[field]
  }
  for (const [field, start, end] of [
    ['height', 12, 88],
    ['size', 48, 72],
    ['opacity', 45, 100],
    ['sensitivity', 15, 100],
  ]) {
    const value = source[field]
    if (!Number.isInteger(value) || value < start || value > end) throw Error('slider')
    clean[field] = value
  }
  for (const [field, options] of [
    ['order', tools],
    ['short', commands],
  ]) {
    const list = source[field],
      keys = Object.keys(options)
    if (!Array.isArray(list) || list.length !== keys.length || !keys.every((key) => list.includes(key)))
      throw Error('order')
    clean[field] = [...list]
  }
  return clean
}
const storageStatus = (text) => {
  $('storageStatus').textContent = text
}
$('saveLayout').onclick = () => {
  inPageLayout = JSON.stringify(preset(s))
  try {
    localStorage.setItem(layoutKey, inPageLayout)
    storageStatus('已保存 ' + s.v + ' 的布局。标注和输入只留在本页。')
  } catch {
    storageStatus('浏览器未允许保存，布局暂存至本页关闭。')
  }
}
$('restoreLayout').onclick = () => {
  let text
  try {
    text = localStorage.getItem(layoutKey)
  } catch {}
  text = text || inPageLayout
  if (!text) return storageStatus('还没有保存过布局。')
  try {
    if (text.length > 4096) throw Error('length')
    const view = preset(JSON.parse(text))
    s = { ...init(), ...view, rail: view.v !== 'C' }
  } catch {
    return storageStatus('无法读取已存布局，当前设置已保留。')
  }
  render()
  storageStatus('已载入 ' + s.v + ' 的布局。')
}
$('deleteLayout').onclick = () => {
  inPageLayout = null
  try {
    localStorage.removeItem(layoutKey)
    storageStatus('已清除已存布局。')
  } catch {
    storageStatus('已清除本页暂存的布局。浏览器存储当前不可用。')
  }
}
$('writeNote').onclick = () => {
  $('feedback').focus({ preventScroll: true })
  $('feedback').scrollIntoView({ block: 'center' })
}
function copyNotice(message) {
  const label = $('copyLabel')
  clearTimeout(label.timer)
  label.textContent = message
  label.timer = setTimeout(() => (label.textContent = '复制方案和意见'), 2200)
}
async function copyReport() {
  const e = $('report')
  e.textContent = report()
  e.hidden = false
  try {
    if (!navigator.clipboard) throw Error('local')
    await navigator.clipboard.writeText(e.textContent)
    copyNotice('方案已复制')
  } catch (err) {
    const range = document.createRange()
    range.selectNodeContents(e)
    const sel = getSelection()
    sel.removeAllRanges()
    sel.addRange(range)
    let ok = false
    try {
      ok = document.execCommand('copy')
    } catch (e) {}
    e.scrollIntoView({ block: 'nearest' })
    copyNotice(ok ? '方案已复制' : '已选中，可直接拷贝')
  }
}
function route(key, arg) {
  const before = s.pop
  switch (key) {
    case 'settings':
      $('panel').classList.toggle('active')
      return
    case 'solo':
      s.solo = !s.solo
      $('panel').classList.remove('active')
      break
    case 'reset':
      s = { ...init(), os: s.os, orientation: s.orientation, v: s.v }
      break
    case 'variant':
      changeVariant(arg)
      break
    case 'prev':
    case 'next':
      changeVariant(variants[(variants.indexOf(s.v) + (key === 'next' ? 1 : 2)) % 3])
      break
    case 'rotate':
      s.orientation = arg
      break
    case 'rotateDemo':
      s.orientation = s.orientation === 'portrait' ? 'landscape' : 'portrait'
      s.pop = ''
      break
    case 'ms':
      s.ms = arg === 'on'
      break
    case 'os':
      s.os = arg
      s.modifier = ''
      break
    case 'toggleRail':
      if (ignoreGrip) {
        ignoreGrip = false
        return
      }
      resetMenus()
      s.rail = true
      break
    case 'show':
      resetMenus()
      s.rail = true
      break
    case 'default':
      resetMenus()
      break
    case 'input':
    case 'mouse':
    case 'motion':
    case 'more':
    case 'confirm':
    case 'frame':
    case 'reorder':
    case 'signal':
    case 'bulk':
    case 'voice':
    case 'custom':
      open(key)
      break
    case 'close':
      s.pop = ''
      break
    case 'mode':
    case 'psize':
    case 'zoom':
    case 'profile':
    case 'resolution':
      s[key] = arg
      break
    case 'labels':
      s.labels = !s.labels
      break
    case 'pointer':
      s.pointer = !s.pointer
      break
    case 'gyroSwitch':
      s.motion = !s.motion
      if (s.motion) s.pointer = true
      break
    case 'center':
      s.position = [0.5, 0.5]
      notice('指针已居中')
      break
    case 'keyboard':
      resetMenus()
      s.kbd = true
      break
    case 'hideKeys':
      resetMenus()
      break
    case 'up':
    case 'down': {
      const list = s.pop === 'custom' ? s.short : s.order,
        delta = key === 'up' ? -1 : 1,
        i = list.indexOf(arg)
      if (i >= 0 && list[i + delta]) [list[i], list[i + delta]] = [list[i + delta], list[i]]
      break
    }
    case 'voiceTest':
      draft = '下午四点在山脚下见。'
      s.pop = 'bulk'
      break
    case 'writeDraft':
      if (!draft.trim()) return notice('请先填写草稿')
      typeText(draft)
      draft = ''
      resetMenus()
      notice('已写入示例备忘录')
      break
    case 'cmd':
      cmd(arg)
      return
    case 'letter': {
      const actionID = s.short.find((k) => commands[k][2] === arg.toUpperCase())
      if (s.modifier && actionID && ['⌘', 'Ctrl'].includes(s.modifier)) cmd(actionID)
      else typeText(arg)
      s.modifier = ''
      s.shift = false
      break
    }
    case 'key':
      keydown(arg)
      break
    case 'alt':
      s.alt = !s.alt
      s.modifier = ''
      break
    case 'end':
      s.end = true
      resetMenus()
      break
    case 'restart':
      s.end = false
      break
    case 'report':
      return copyReport()
    default:
      return
  }
  if (before !== s.pop) $('pop').scrollTop = 0
  if (key === 'rotate' || key === 'rotateDemo')
    device.classList.toggle('wide', s.orientation === 'landscape')
  if (
    ['show', 'keyboard', 'signal', 'mouse', 'motion', 'custom', 'reorder', 'default', 'solo'].includes(key)
  )
    $('panel').classList.remove('active')
  if (s.end && key !== 'end') s.end = false
  render()
}
document.addEventListener('click', (e) => {
  const button = e.target.closest('button[data-a]')
  if (!button) return
  const [key, ...rest] = button.dataset.a.split(':')
  if (button.id === 'grip' && ignoreGrip) {
    ignoreGrip = false
    return
  }
  route(key, rest.join(':'))
})
// Keep participant feedback out of the mock desktop and keyboard handlers.
document.addEventListener('input', (e) => {
  const id = e.target.id
  if (id === 'draft') {
    draft = e.target.value
    return
  }
  if (id === 'feedback') {
    if (!$('report').hidden) $('report').textContent = report()
    return
  }
  if (!['opacity', 'height', 'size', 'sensitivity'].includes(id)) return
  s[id] = Number(e.target.value)
  $(id + 'Value').value = s[id] + (id === 'size' ? ' pt' : '%')
  if (id === 'size' && !s.pop && !s.kbd && !s.rail) {
    s.rail = true
    render()
  }
  device.style.setProperty('--a', s.opacity / 100)
  device.style.setProperty('--size', s.size + 'px')
  place()
  if (!$('report').hidden) $('report').textContent = report()
})
document.addEventListener('keydown', (e) => {
  if (e.target.matches('input,textarea,select,[contenteditable]') || e.metaKey || e.altKey || e.ctrlKey)
    return
  if (e.key === 'Escape') {
    if (s.kbd || s.pop || s.rail) route('default')
    else if (s.solo) route('solo')
    else $('panel').classList.remove('active')
    return
  }
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault()
    route(e.key === 'ArrowRight' ? 'next' : 'prev')
    return
  }
  if (!s.kbd || (e.target.matches('button') && [' ', 'Enter'].includes(e.key))) return
  if (e.key === 'Backspace') route('key', 'del')
  else if (e.key === 'Enter') route('key', 'return')
  else if (e.key.length === 1) typeText(e.key)
})
const local = (e) => {
  const r = device.getBoundingClientRect()
  return [(e.clientX - r.left) / scale, (e.clientY - r.top) / scale]
}
$('grip').onpointerdown = (e) => {
  ignoreGrip = false
  gDrag = { y: e.clientY, id: e.pointerId }
  e.currentTarget.setPointerCapture(e.pointerId)
}
$('grip').onpointermove = (e) => {
  if (!gDrag || e.pointerId !== gDrag.id) return
  if (Math.abs(gDrag.y - e.clientY) > 4) ignoreGrip = true
  if (ignoreGrip) {
    s.height = clamp(Math.round((100 * local(e)[1]) / height), 12, 88)
    $('height').value = s.height
    $('heightValue').value = s.height + '%'
    place()
  }
}
$('grip').onlostpointercapture = () => {
  gDrag = null
}
function dragStart(e) {
  if (s.pop && e.currentTarget !== $('gyro')) {
    route('close')
    return
  }
  if (s.end) return
  const gyro = e.currentTarget === $('gyro')
  if (gyro) $('gyro').classList.add('engaged')
  e.currentTarget.setPointerCapture(e.pointerId)
  mouseDrag = { point: local(e), id: e.pointerId, gyro: gyro, delta: 0 }
  if (!gyro && s.mode === '直接触摸') move(e)
}
function move(e) {
  if (!mouseDrag || e.pointerId !== mouseDrag.id) return
  const pos = local(e),
    x = pos[0] - mouseDrag.point[0],
    y = pos[1] - mouseDrag.point[1],
    h = height - (s.kbd ? $('kbd').offsetHeight : 0)
  mouseDrag.point = pos
  mouseDrag.delta += Math.abs(x) + Math.abs(y)
  if (mouseDrag.gyro || s.mode === '触控板') {
    const gain = mouseDrag.gyro ? s.sensitivity / 35 : 1.18
    s.position = [
      clamp(s.position[0] + (x / width) * gain, 0, 1),
      clamp(s.position[1] + (y / h) * gain, 0, 1),
    ]
  } else if (s.mode === '平移') {
    s.px = (s.px || 0) + x
    s.py = (s.py || 0) + y
  } else s.position = [pos[0] / width, pos[1] / h]
  place()
}
function endDrag(e) {
  if (!mouseDrag || e.pointerId !== mouseDrag.id) return
  if (mouseDrag.gyro) $('gyro').classList.remove('engaged')
  else if (s.mode !== '平移' && mouseDrag.delta < 6 && e.type === 'pointerup') {
    const d = $('tap')
    d.style.left = $('pointer').offsetLeft - 23 + 'px'
    d.style.top = $('pointer').offsetTop - 23 + 'px'
    d.classList.remove('blink')
    void d.offsetWidth
    d.classList.add('blink')
  }
  mouseDrag = null
}
for (const el of [$('desktop'), $('gyro')]) {
  el.onpointerdown = dragStart
  el.onpointermove = move
  el.onpointerup = endDrag
  el.onpointercancel = endDrag
  el.onlostpointercapture = endDrag
}
set(
  'dock',
  [
    ['folder', '#2087db'],
    ['compass', '#218af0'],
    ['send', '#32a9e7'],
    ['clock', '#e76648'],
    ['notebook-pen', '#deb145'],
    ['image', '#c870a3'],
    ['terminal', '#30323b'],
    ['settings', '#78899c'],
  ]
    .map(
      ([id, col]) =>
        `<span style="background:linear-gradient(155deg,#ffffff35,transparent),${col}">${ic(id)}</span>`
    )
    .join('')
)

document.addEventListener('DOMContentLoaded', () => {
  window.addEventListener('resize', size)
  if (window.ResizeObserver) new ResizeObserver(size).observe($('space'))
  if (qs.get('preview') === 'keys') s.kbd = true
  if (qs.get('preview') === 'rail') s.rail = true
  if (qs.get('preview') === 'status') s.pop = 'signal'
  if (qs.get('preview') === 'focus') s.solo = true
  render()
})
