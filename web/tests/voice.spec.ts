import { test, expect, type Page } from '@playwright/test'

const button = (p: Page, name: string) => p.getByRole('button', { name, exact: true }).first()
const click = (p: Page, name: string) => button(p, name).click()

// The regular UI suite needs neither a model download nor a microphone. Live speech is
// exercised separately by npm run test:voice on the target Mac.
function silentClip() {
  const b = Buffer.alloc(44 + 48000)
  b.write('RIFF', 0)
  b.writeUInt32LE(b.length - 8, 4)
  b.write('WAVEfmt ', 8)
  b.writeUInt32LE(16, 16)
  b.writeUInt16LE(1, 20)
  b.writeUInt16LE(1, 22)
  b.writeUInt32LE(24000, 24)
  b.writeUInt32LE(48000, 28)
  b.writeUInt16LE(2, 32)
  b.writeUInt16LE(16, 34)
  b.write('data', 36)
  b.writeUInt32LE(48000, 40)
  return b
}

async function openSettings(p: Page) {
  await click(p, '给 Pilo 换个形象')
  await click(p, '声音')
  await expect(p.locator('.voice-heading')).toBeVisible()
}

test.beforeEach(async ({ page: p }) => {
  await p.request.patch('/api/settings', {
    headers: { 'X-Pilo': '1' },
    data: {
      voice: 'old-local-URI',
      voice_preset: 'bubble',
      bubble_tone: '中性',
      speech_mode: '日常双语',
      avatar: 'ink',
      ink_pose: '随场景',
      background: '晴空',
      speech_rate: 1,
      speak: false,
      model: '',
    },
  })
  await p.addInitScript(() => {
    let opens = 0,
      plays = 0
    Object.defineProperty(window, 'micOpens', { get: () => opens })
    Object.defineProperty(window, 'voicePlays', { get: () => plays })
    navigator.mediaDevices.getUserMedia = async () => {
      opens++
      throw new DOMException('Test microphone blocked', 'NotAllowedError')
    }
    const play = HTMLMediaElement.prototype.play
    HTMLMediaElement.prototype.play = function () {
      plays++
      this.muted = true
      return play.call(this)
    }
  })
  await p.route('**/api/voice', async (route) => {
    const actual = await (await route.fetch()).json()
    await route.fulfill({ json: { ...actual, actor: true, samples: true, neural: true, asr: true } })
  })
  await p.route('**/api/voice/warm', (r) => r.fulfill({ json: { ready: true } }))
  await p.route('**/api/speak', (route) => route.fulfill({ body: silentClip(), contentType: 'audio/wav' }))
  await p.goto('/', { waitUntil: 'networkidle' })
})
const counters = (p: Page) => p.evaluate(() => [(window as any).micOpens, (window as any).voicePlays])

test('声线、中英试听和语速可切换，切页会停止，旧系统音色可保留', async ({ page: p }) => {
  const audio: { text: string; rate: number; voice: string }[] = []
  p.on('request', (r) => {
    if (r.url().endsWith('/api/speak')) audio.push(r.postDataJSON())
  })
  await openSettings(p)
  await expect(button(p, '泡泡，云朵精灵')).toHaveAttribute('aria-pressed', 'true')
  await expect(button(p, '日常双语')).toHaveAttribute('aria-pressed', 'true')
  await expect(p.getByRole('switch', { name: '自动朗读回答' })).not.toBeChecked()
  await click(p, '试听')
  await expect
    .poll(() => audio.map((s) => s.text))
    .toEqual(['嘿，你回来啦！ 我是 Pilo。 How was your day?'])
  expect(audio[0].voice).toBe('bubble')
  await click(p, '停止试听')
  await click(p, '经典声线')
  await click(p, '云朵，轻柔明亮')
  await expect(button(p, '云朵，轻柔明亮')).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(() => audio.at(-1)?.voice).toBe('cloud')
  await p.getByLabel('试听台词').selectOption('英文')
  await p.getByRole('slider', { name: '语速' }).press('ArrowLeft')
  await expect
    .poll(async () => (await (await p.request.get('/api/settings')).json()).speech_rate)
    .toBe(0.95)
  await click(p, '试听')
  await expect.poll(() => audio.at(-1)).toMatchObject({ text: "Hi, I'm Pilo.", voice: 'cloud', rate: 0.95 })
  await click(p, '用这个声音')
  await expect
    .poll(async () => (await (await p.request.get('/api/settings')).json()).voice_preset)
    .toBe('cloud')
  await click(p, '外观')
  await expect(p.locator('.preview-play')).toHaveCount(0)
  await click(p, '声音')
  await expect(button(p, '试听')).toBeVisible()
  await click(p, '松木，温暖低缓')
  await expect(button(p, '松木，温暖低缓')).toHaveAttribute('aria-pressed', 'true')
  await click(p, '用这个声音')
  await expect
    .poll(async () => (await (await p.request.get('/api/settings')).json()).voice_preset)
    .toBe('pine')
  await click(p, '英语陪练')
  await expect(button(p, '英语陪练')).toHaveAttribute('aria-pressed', 'true')
  await p.reload({ waitUntil: 'networkidle' })
  await openSettings(p)
  await expect(button(p, '松木，温暖低缓')).toHaveAttribute('aria-pressed', 'true')
  await expect(button(p, '英语陪练')).toHaveAttribute('aria-pressed', 'true')
  const settings = await (await p.request.get('/api/settings')).json()
  expect(settings.voice).toBe('old-local-URI')
  expect((await counters(p))[0]).toBe(0)
})

test('泡泡默认中性，音色试听互相打断，确认后用于日常问候', async ({ page: p }) => {
  const saved = async () => (await (await p.request.get('/api/settings')).json()).bubble_tone
  await openSettings(p)
  const register = p.getByRole('group', { name: '泡泡音色' })
  await expect(register.getByRole('button', { name: '中性' })).toHaveAttribute('aria-pressed', 'true')
  for (const name of ['清亮', '中性', '温润']) {
    const req = p.waitForRequest('**/api/speak')
    await register.getByRole('button', { name }).click()
    expect((await req).postDataJSON()).toMatchObject({ voice: 'bubble', tone: name })
    await expect(register.getByRole('button', { name })).toHaveAttribute('aria-pressed', 'true')
    expect(await saved()).toBe('中性')
  }
  await p.keyboard.press('Escape')
  await openSettings(p)
  await expect(register.getByRole('button', { name: '中性' })).toHaveAttribute('aria-pressed', 'true')
  await register.getByRole('button', { name: '温润' }).click()
  await click(p, '用这个声音')
  await expect.poll(saved).toBe('温润')
  await p.reload({ waitUntil: 'networkidle' })
  const req = p.waitForRequest('**/api/speak')
  await click(p, '听 Pilo 说一句')
  expect((await req).postDataJSON()).toMatchObject({ voice: 'bubble', tone: '温润' })
  expect((await counters(p))[0]).toBe(0)
})

test('角色可听不同情绪，试听不写入选择，确认后首页也用新声线', async ({ page: p }) => {
  const current = async () => (await (await p.request.get('/api/settings')).json()).voice_preset
  await openSettings(p)
  await p.getByLabel('试听台词').selectOption('好奇')
  const first = p.waitForRequest('**/api/speak')
  await click(p, '糯米，毛绒小兽')
  expect((await first).postDataJSON()).toMatchObject({
    voice: 'mochi',
    mood: '好奇',
    text: '咦？ 云朵怎么会打喷嚏呀？ 嘿嘿，好痒！',
  })
  await p.keyboard.press('Escape')
  expect(await current()).toBe('bubble')
  await openSettings(p)
  await expect(button(p, '泡泡，云朵精灵')).toHaveAttribute('aria-pressed', 'true')
  await p.getByLabel('试听台词').selectOption('安慰')
  const second = p.waitForRequest('**/api/speak')
  await click(p, '叮咚，发条玩具')
  expect((await second).postDataJSON()).toMatchObject({
    voice: 'pip',
    mood: '倾听',
    text: '嗯，我在呢。 咱们先歇一会儿，好不好？',
  })
  expect(await current()).toBe('bubble')
  await click(p, '用这个声音')
  await expect.poll(current).toBe('pip')
  await p.reload({ waitUntil: 'networkidle' })
  const greeting = p.waitForRequest('**/api/speak')
  await click(p, '听 Pilo 说一句')
  expect((await greeting).postDataJSON()).toMatchObject({ voice: 'pip' })
  expect((await counters(p))[0]).toBe(0)
})

test('练英语可先听示范、切场景和打字接话，临时练习不写历史', async ({ page: p }) => {
  const before = await (await p.request.get('/api/threads')).json()
  await click(p, '临时对话')
  await click(p, '语音对话')
  await click(p, '练英语')
  const line = await p.locator('.practice-line strong').innerText()
  await expect(p.locator('.practice-example')).toHaveCount(0)
  const sample = p.waitForRequest('**/api/speak')
  await click(p, '慢速听示范')
  expect((await sample).postDataJSON()).toMatchObject({ text: line, rate: 0.8, voice: 'bubble' })
  await click(p, '换一句')
  await expect(p.locator('.practice-line strong')).not.toHaveText(line)
  await click(p, '看中文和示范回答')
  await expect(p.locator('.practice-example p')).toContainText(/[一-鿿]/)
  const stream = p.waitForRequest('**/api/stream')
  await p.getByLabel('打字练习').fill('Sure. That sounds great!')
  await click(p, '发送练习回答')
  const payload = (await stream).postDataJSON()
  expect(payload).toMatchObject({ speech_mode: '英语陪练', temporary: true, files: [] })
  expect(payload.practice_scene).toBeGreaterThanOrEqual(0)
  await expect(p.locator('.turn .markdown').last()).toContainText('That sounds good.')
  const english = p.waitForRequest('**/api/speak')
  await click(p, '慢听英文')
  expect((await english).postDataJSON()).toMatchObject({ text: 'That sounds good.', rate: 0.8 })
  await click(p, '停止慢听')
  await click(p, '结束语音对话')
  await expect(p.locator('#composer')).toBeVisible()
  expect((await counters(p))[0]).toBe(0)
  expect(await (await p.request.get('/api/threads')).json()).toEqual(before)
})

test('取消仍在合成的试听后不播放旧片段，隐藏窗口也停止朗读', async ({ page: p }) => {
  let allow: () => void = () => {}
  const wait = new Promise<void>((ok) => {
    allow = ok
  })
  await p.route('**/api/speak', async (route) => {
    await wait
    await route.fulfill({ body: silentClip(), contentType: 'audio/wav' }).catch(() => {})
  })
  await openSettings(p)
  const pending = p.waitForRequest('**/api/speak')
  await click(p, '试听')
  await pending
  await click(p, '停止试听')
  allow()
  await p.waitForLoadState('networkidle')
  expect(await counters(p)).toEqual([0, 0])
  await click(p, '试听')
  await expect.poll(async () => (await counters(p))[1]).toBe(1)
  await p.evaluate(() => window.dispatchEvent(new Event('pilo-hide')))
  await expect(button(p, '试听')).toBeVisible()
})

test('极窄屏的声音与练习控件不越界，麦克风被拒后可回到文字', async ({ page: p }) => {
  await p.setViewportSize({ width: 320, height: 660 })
  await openSettings(p)
  await expect(p.locator('.timbres button')).toHaveCount(3)
  await click(p, '经典声线')
  await expect(p.locator('.timbres button')).toHaveCount(4)
  await p.locator('.voice-advanced summary').click()
  expect(
    await p.locator('.settings-pane').evaluate((e) => e.scrollWidth - e.clientWidth),
  ).toBeLessThanOrEqual(1)
  await p.keyboard.press('Escape')
  await click(p, '语音对话')
  await click(p, '练英语')
  await click(p, '看中文和示范回答')
  await p.getByLabel('听写语言').selectOption('en')
  expect(
    await p.locator('.voice-panel').evaluate((e) => e.scrollWidth - e.clientWidth),
  ).toBeLessThanOrEqual(1)
  expect(await counters(p)).toEqual([0, 0])
  await click(p, '开始说话')
  await expect(p.locator('.voice-panel')).toHaveCount(0)
  await expect(p.locator('#composer')).toBeVisible()
  await expect(p.getByText(/没有麦克风权限/)).toBeVisible()
  expect(await counters(p)).toEqual([1, 0])
})

test('衣橱只展示亲选的十六款新造型，先试穿再保存，问候语按需播放', async ({ page: p }) => {
  const before = await (await p.request.get('/api/threads')).json()
  await click(p, '给 Pilo 换个形象')
  const current = async () => (await (await p.request.get('/api/settings')).json()).avatar
  const expected = {
    云上日常: ['cafe', 'cat', 'sprout', 'baker', 'snow', 'artist', 'fox', 'music'],
    奇妙冒险: ['post', 'berry', 'whale', 'firefly', 'sleuth', 'bamboo', 'photo', 'kite'],
    经典: ['ink', 'cloud', 'reading', 'scarf', 'glasses', 'greeting', 'sitting', 'classic'],
  }
  for (const [title, group] of Object.entries(expected)) {
    await click(p, title)
    const grid = p.locator('.outfits img')
    await expect(grid).toHaveCount(8)
    expect(
      await grid.evaluateAll(async (images) => {
        await Promise.all(images.map((el) => (el as HTMLImageElement).decode()))
        return images.map((el) => el.getAttribute('data-look'))
      }),
    ).toEqual(group)
  }
  await click(p, '奇妙冒险')
  await click(p, '小摄影师')
  expect(await current()).toBe('ink')
  await expect(p.locator('.try-on p')).toContainText('咔嚓')
  const req = p.waitForRequest('**/api/speak')
  await click(p, '听听这句')
  expect((await req).postDataJSON()).toMatchObject({ voice: 'bubble', text: '咔嚓！ 这朵云，送给你。' })
  await click(p, '停止这句')
  await click(p, '换成这个形象')
  await expect.poll(current).toBe('photo')
  const seen = new Set<string>()
  for (let i = 0; i < 5; i++) {
    await click(p, '帮我挑')
    const look = await p.locator('.try-on img').getAttribute('data-look')
    expect(look).not.toBe('photo')
    expect(seen.has(look!)).toBe(false)
    seen.add(look!)
  }
  await p.keyboard.press('Escape')
  await p.reload({ waitUntil: 'networkidle' })
  expect(await current()).toBe('photo')
  await expect(p.locator('.hero-art img')).toHaveAttribute('src', '/art/pilo-photo.webp')
  expect(await counters(p)).toEqual([0, 0])
  await click(p, '听 Pilo 说一句')
  await expect(p.locator('.hello p')).toHaveText('咔嚓！这朵云，送给你。')
  await click(p, '停止问候')
  await expect(p.locator('.hello p')).not.toContainText('咔嚓')
  expect(await (await p.request.get('/api/threads')).json()).toEqual(before)
})
