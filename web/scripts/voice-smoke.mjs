// Optional macOS live check. Only a generated WAV is used as a microphone.
import { strict as assert } from 'node:assert'
import { once } from 'node:events'
import { execFileSync, spawn } from 'node:child_process'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createInterface } from 'node:readline'
import { chromium } from '@playwright/test'

const root = fileURLToPath(new URL('../../', import.meta.url))
const dir = await mkdtemp(join(tmpdir(), 'pilo-voice-check-'))
const sample = join(dir, 'park.aiff')
const wav = join(dir, 'park.wav')
let server
let browser

async function urlForService(child) {
  const lines = createInterface({ input: child.stderr })
  const timer = setTimeout(() => child.kill('SIGTERM'), 30000)
  try {
    for await (const line of lines) {
      const item = line.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
      if (item) return item[1]
      if (line.includes('Error')) console.error(line)
    }
    throw Error('无法启动隔离语音服务，请检查 Python 环境和前端构建。')
  } finally {
    clearTimeout(timer)
    lines.close()
    child.stderr.resume()
  }
}

try {
  execFileSync('/usr/bin/say', [
    '-v',
    'Tingting',
    '-r',
    '175',
    '-o',
    sample,
    '你好，今天的天气很好，我想去公园散步。',
  ])
  execFileSync(process.env.PILO_FFMPEG || 'ffmpeg', [
    '-nostdin',
    '-v',
    'error',
    '-i',
    sample,
    '-af',
    'adelay=850:all=1,apad=pad_dur=8',
    '-ac',
    '1',
    '-ar',
    '48000',
    '-c:a',
    'pcm_s16le',
    wav,
  ])
  const env = Object.fromEntries(
    Object.entries(process.env).filter(
      ([k]) => !k.startsWith('PILO_') || ['PILO_WHISPER_DIR', 'PILO_FFMPEG', 'PILO_MODEL'].includes(k),
    ),
  )
  const packaged = process.argv.includes('--bundle')
  const command = packaged
    ? join(root, 'artifacts/Pilo Standalone.app/Contents/Resources/Runtime/PiloService')
    : join(root, '.venv/bin/python')
  server = spawn(command, packaged ? [] : ['-m', 'pilo'], {
    cwd: packaged ? dir : root,
    env: { ...env, PILO_DATA_DIR: join(dir, 'data'), PILO_PORT: '0' },
    stdio: ['ignore', 'ignore', 'pipe'],
  })
  const url = await urlForService(server)
  const health = await (await fetch(url + '/api/health')).json()
  assert.equal(health.ui, true, '请先在 web 运行 npm run build')
  const headers = { 'X-Pilo': '1', 'Content-Type': 'application/json' }
  const info = await (await fetch(url + '/api/voice')).json()
  assert.ok(info.actor && info.samples && info.neural && info.asr && info.scenes.length === 14)
  const settings = await (await fetch(url + '/api/settings')).json()
  assert.equal(settings.voice_preset, 'bubble')
  assert.equal(settings.bubble_tone, '中性')
  assert.equal(settings.speech_mode, '日常双语')
  assert.equal(settings.speak, false)
  async function speak(text, voice = 'bubble', rate = 1, tone = '中性') {
    const r = await fetch(url + '/api/speak', {
      method: 'POST',
      headers,
      body: JSON.stringify({ voice, rate, text, tone }),
    })
    assert.equal(r.status, 200)
    assert.equal(
      r.headers.get('x-pilo-voice'),
      ['bubble', 'mochi', 'pip', 'original'].includes(voice) ? voice : 'pilo',
    )
    assert.equal(r.headers.get('cache-control'), 'no-store')
    const raw = Buffer.from(await r.arrayBuffer())
    assert.equal(raw.subarray(0, 4).toString(), 'RIFF')
    assert.equal(raw.readUInt32LE(24), 24000)
    assert.ok(raw.length > 24000)
    return raw
  }
  const question = "I'd like a small latte, please."
  const normal = await speak(question)
  const registers = [normal]
  for (const tone of ['清亮', '温润']) {
    const take = await speak(question, 'bubble', 1, tone)
    assert.equal(take.length, normal.length)
    assert.ok(registers.every((other) => !other.equals(take)))
    registers.push(take)
  }
  console.log('PASS  泡泡三档音色分别实时合成，台词时长不变')
  const takes = [normal]
  for (const voice of ['mochi', 'pip', 'original']) {
    const take = await speak(question, voice)
    assert.ok(takes.every((other) => !other.equals(take)))
    takes.push(take)
  }
  const slow = await speak(question, 'bubble', 0.8)
  assert.ok(slow.length > normal.length * 1.06)
  const cloud = await speak(question, 'cloud')
  const pine = await speak(question, 'pine')
  const star = await speak(question, 'star')
  assert.ok(!cloud.equals(normal) && !pine.equals(normal) && !cloud.equals(pine) && !star.equals(normal))
  const phrase = new FormData()
  phrase.append('file', new Blob([slow], { type: 'audio/wav' }), 'latte.wav')
  phrase.append('language', 'auto')
  const transcript = await (
    await fetch(url + '/api/transcribe', {
      method: 'POST',
      headers: { 'X-Pilo': '1' },
      body: phrase,
    })
  ).json()
  assert.match(transcript.text, /small latte/i)
  console.log('PASS  七种本机声线、四种角色即时合成、慢听和英语自动听写', transcript.text)
  async function ask(message, extra = {}) {
    const result = await fetch(url + '/api/stream', {
      method: 'POST',
      headers,
      body: JSON.stringify({ temporary: true, spoken: true, message, ...extra }),
    })
    const event = JSON.parse((await result.text()).trim().split('\n').at(-1))
    assert.equal(event.event, 'done')
    assert.equal(event.turn.thread, null)
    return event.turn.answer
  }
  const zhName = await ask('你叫什么名字？请用中文介绍一下自己。')
  const enName = await ask("Hi! What's your name?")
  assert.match(zhName, /Pilo/)
  assert.match(zhName, /[一-鿿]/)
  assert.match(enName, /Pilo/)
  const practice = await ask(transcript.text, { speech_mode: '英语陪练', practice_scene: 0 })
  assert.match(practice, /[a-z]+ [a-z]+/i)
  assert.ok(practice.split(/\s+/).length < 35)
  await speak(practice)
  console.log('PASS  中文和英文自称 Pilo，点咖啡对练', practice)
  const file = new FormData()
  file.append(
    'file',
    new Blob([await readFile(join(root, 'docs/previews/desktop.png'))], { type: 'image/png' }),
    'Pilo.png',
  )
  const result = await (
    await fetch(url + '/api/extract', { method: 'POST', headers: { 'X-Pilo': '1' }, body: file })
  ).json()
  assert.match(result.text, /Pilo/i)
  assert.match(result.text.replaceAll(' ', ''), /对话/)
  console.log('PASS  本机 Vision 从界面预览中读取中英文')
  const reply = await fetch(url + '/api/stream', {
    method: 'POST',
    headers: { 'X-Pilo': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify({ temporary: true, message: '请用一句简短的中文向来这里散步的我打个招呼。' }),
  })
  const events = (await reply.text())
    .trim()
    .split('\n')
    .map((json) => JSON.parse(json))
  const last = events.at(-1)
  assert.equal(last.event, 'done')
  assert.equal(last.turn.thread, null)
  assert.ok(last.turn.meta.usage.output > 0 && !last.turn.meta.model.startsWith('cloud:'))
  assert.match(last.turn.answer, /[一-龥]/)
  console.log('PASS  本机流式对话', last.turn.meta.model, events.length, '个事件')
  browser = await chromium.launch({
    channel: process.env.PILO_CHROME || 'chrome',
    headless: true,
    args: [
      '--use-fake-device-for-media-stream',
      '--use-fake-ui-for-media-stream',
      '--use-file-for-fake-audio-capture=' + wav,
      '--autoplay-policy=no-user-gesture-required',
      '--mute-audio',
    ],
  })
  const page = await browser.newPage({
    viewport: { width: 1280, height: 820 },
    locale: 'zh-CN',
    reducedMotion: 'reduce',
  })
  const errors = []
  const transcriptions = []
  const played = []
  await page.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play
    window.playedWaves = 0
    const start = AudioBufferSourceNode.prototype.start
    window.audioPieces = 0
    AudioBufferSourceNode.prototype.start = function (...args) {
      if (this.buffer?.sampleRate === 24000) window.audioPieces++
      return start.apply(this, args)
    }
    HTMLMediaElement.prototype.play = function () {
      this.muted = true
      this.addEventListener('playing', () => window.playedWaves++, { once: true })
      return play.call(this)
    }
  })
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('response', (res) => {
    if (res.url().endsWith('/api/transcribe')) transcriptions.push(res.status())
    if (res.url().endsWith('/api/speak')) played.push(res.headers()['x-pilo-voice'])
  })
  const click = (name) => page.getByRole('button', { name, exact: true }).first().click()
  await page.goto(url + '/', { waitUntil: 'networkidle' })
  await click('给 Pilo 换个形象')
  await click('声音')
  await page.locator('.timbres button[aria-pressed="true"]:enabled').waitFor()
  await click('试听')
  await page.waitForFunction(() => window.playedWaves >= 1, null, { timeout: 20000 })
  assert.deepEqual(played, ['bubble'])
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('dialog[open]').count(), 0)
  console.log('PASS  真实界面整句播放中英混合配音，关闭试听')
  await click('临时对话')
  await click('语音输入')
  await page.getByText('听写中', { exact: true }).waitFor({ timeout: 12000 })
  // Let the full generated phrase reach the virtual capture device.
  await page.waitForTimeout(5700)
  await click('完成听写')
  await page.waitForFunction(() => document.querySelector('#composer').value.length > 2, null, {
    timeout: 65000,
  })
  assert.match(await page.locator('#composer').inputValue(), /公园.*散步/)
  console.log('PASS  本机听写，文字正确且未自动发送')
  assert.equal(await page.locator('.user-bubble').count(), 0)
  await page.locator('#composer').fill('')
  await click('语音对话')
  await click('开始说话')
  await page.locator('.voice-state').getByText('我在听', { exact: true }).waitFor({ timeout: 10000 })
  await page.locator('.user-bubble').first().waitFor({ timeout: 75000 })
  assert.match(await page.locator('.user-bubble').first().innerText(), /公园.*散步/)
  await click('暂停')
  await page.locator('.voice-state').getByText('已暂停', { exact: true }).waitFor({ timeout: 7000 })
  await click('结束语音对话')
  await page.locator('.voice-panel').waitFor({ state: 'hidden' })
  assert.deepEqual(transcriptions, [200, 200])
  await page.locator('.turn .answer-actions').last().waitFor({ timeout: 75000 })
  assert.equal(played.length, 1, '已挂断的迟到回复不应继续发声')
  await click('朗读回答')
  await page.waitForFunction(() => window.audioPieces > 0, null, { timeout: 60000 })
  await click('停止朗读')
  const stopped = await page.evaluate(() => window.audioPieces)
  await page.waitForTimeout(900)
  assert.equal(await page.evaluate(() => window.audioPieces), stopped)
  assert.deepEqual(played.slice(0, 2), ['bubble', 'bubble'])
  console.log('PASS  即时回复流式播放，打断后不再排入新音频')
  assert.deepEqual(errors, [])
  assert.deepEqual(await (await fetch(url + '/api/threads')).json(), [])
  console.log('PASS  连续语音、停顿发送、暂停、挂断，临时对话没有进入历史')
} finally {
  try {
    await browser?.close()
  } finally {
    if (server && server.exitCode === null && server.signalCode === null) {
      const closed = once(server, 'exit')
      server.kill('SIGTERM')
      const timeout = setTimeout(() => server.kill('SIGKILL'), 8000)
      try {
        await closed
      } finally {
        clearTimeout(timeout)
      }
    }
    await rm(dir, { recursive: true, force: true })
  }
}
