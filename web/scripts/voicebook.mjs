// Local listening room. The generated file contains only scripted dialogue and the approved art.
import { strict as assert } from 'node:assert'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { chromium } from '@playwright/test'

const root = fileURLToPath(new URL('../../', import.meta.url))
const folder = join(root, 'artifacts/voice')
const out = join(folder, '动画试音')
const voices = ['bubble', 'mochi', 'pip', 'original']
const lines = JSON.parse(await readFile(join(root, 'pilo/voices/lines.json'), 'utf8'))
const live = JSON.parse(await readFile(join(folder, 'dialogue.json'), 'utf8'))
const scenes = {
  tap: '好奇',
  rest: '安慰',
  hello: '中英问候',
  english: '英语',
  ready: '出发',
  library: '悄悄话',
  tea: '点茶',
}
await mkdir(out, { recursive: true })
function readWav(raw) {
  assert.equal(raw.subarray(0, 4).toString(), 'RIFF')
  assert.equal(raw.readUInt16LE(22), 1)
  assert.equal(raw.readUInt32LE(24), 24000)
  assert.equal(raw.readUInt16LE(34), 16)
  assert.equal(raw.subarray(36, 40).toString(), 'data')
  assert.equal(raw.readUInt32LE(40), raw.length - 44)
  return raw.subarray(44)
}
function bars(pcm) {
  const samples = Math.floor(pcm.length / 2)
  const volume = Array.from({ length: 64 }, (_, i) => {
    let sum = 0
    const begin = Math.floor((samples * i) / 64),
      end = Math.floor((samples * (i + 1)) / 64)
    for (let j = begin; j < end; j++) sum += pcm.readInt16LE(j * 2) ** 2
    return Math.sqrt(sum / (end - begin))
  })
  const max = Math.max(...volume)
  assert.ok(max > 30)
  return volume.map((n) => Math.max(3, Math.round(31 * (n / max) ** 0.72)))
}
async function compare(file, clips) {
  const parts = clips.flatMap((clip, i) => (i ? [Buffer.alloc(28800), readWav(clip)] : [readWav(clip)]))
  const raw = Buffer.concat([clips[0].subarray(0, 44), ...parts])
  raw.writeUInt32LE(raw.length - 8, 4)
  raw.writeUInt32LE(raw.length - 44, 40)
  await writeFile(join(out, file), raw)
}
const tracks = []
for (const [key, name] of Object.entries(scenes)) {
  const text = lines[key] ?? live[key]
  assert.ok(text)
  const recordings = await Promise.all(
    voices.map((v) => readFile(join(folder, 'Pilo-' + v + '-' + key + '.wav'))),
  )
  const clips = recordings.map((raw) => {
    const pcm = readWav(raw)
    return {
      url: 'data:audio/wav;base64,' + raw.toString('base64'),
      seconds: pcm.length / 48000,
      levels: bars(pcm),
    }
  })
  tracks.push({ name, key, text, clips, live: !!live[key] })
  await compare('Pilo-' + key + '-ABC.wav', recordings.slice(0, 3))
  if (key === 'ready' || key === 'tap')
    await compare('Pilo-' + key + '-before-after.wav', [recordings[3], recordings[0]])
}
const art = await readFile(join(root, 'web/public/art/pilo-ink-listen.webp'))
const template = await readFile(new URL('./voicebook.html', import.meta.url), 'utf8')
const html = template
  .replace('PILO_IMAGE', 'data:image/webp;base64,' + art.toString('base64'))
  .replace('"PILO_TRACKS"', () => JSON.stringify(tracks).replaceAll('<', '\\u003c'))
const target = join(folder, 'Pilo-动画试音.html')
await writeFile(target, html)
const browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--mute-audio'] })
try {
  for (const [width, height] of [
    [1320, 820],
    [390, 844],
    [320, 640],
    [768, 900],
  ]) {
    const p = await browser.newPage({
      viewport: { width, height },
      reducedMotion: 'reduce',
      offline: true,
      locale: 'zh-CN',
    })
    const errors = []
    p.on('pageerror', (e) => errors.push(String(e)))
    p.on('request', (r) => {
      if (/^https?:/.test(r.url())) errors.push(r.url())
    })
    await p.goto(pathToFileURL(target).href)
    await p.locator('.take').first().waitFor({ timeout: 3000 })
    await p.locator('img').evaluate((x) => x.decode())
    assert.equal(await p.locator('.take').count(), 4)
    assert.equal(await p.evaluate(() => document.querySelector('audio').paused), true)
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    if ([1320, 390].includes(width))
      await p.screenshot({ path: join(out, '试听页-' + width + '.png'), fullPage: true })
    if (width === 1320) {
      // Play each take on all seven scenes. Switching must replace the sole player.
      for (const item of tracks) {
        await p.getByRole('button', { name: item.name, exact: true }).click()
        assert.equal(await p.locator('blockquote').textContent(), item.text)
        for (let i = 0; i < 4; i++) {
          await p.locator('.take').nth(i).click()
          await p.waitForFunction(() => document.querySelector('audio').currentTime > 0.01, null, {
            timeout: 5000,
          })
          assert.equal(await p.locator('.take[aria-pressed="true"]').count(), 1)
          const length = await p.locator('audio').evaluate((a) => a.duration)
          assert.ok(Math.abs(length - item.clips[i].seconds) < 0.02)
        }
      }
      await p.keyboard.press('Escape')
      assert.ok(await p.locator('audio').evaluate((a) => a.paused))
      await p.locator('#sequence').click()
      await p.waitForFunction(() => !document.querySelector('audio').paused)
      for (let i = 0; i < 3; i++) {
        await p.waitForFunction(
          (i) =>
            document.querySelectorAll('.take')[i].getAttribute('aria-pressed') === 'true' &&
            document.querySelector('audio').currentTime > 0.01,
          i,
        )
        await p.locator('audio').evaluate((a) => {
          a.currentTime = a.duration - 0.03
        })
      }
      await p.waitForFunction(
        () => document.querySelector('audio').paused && !document.querySelector('.take[aria-pressed=true]'),
      )
    }
    assert.deepEqual(errors, [])
    await p.close()
  }
  console.log('PASS  离线试听页，28 段角色配音、逐段切换、连播、停止及 4 种屏宽', target)
} finally {
  await browser.close()
}
