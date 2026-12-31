import { test, expect, type Page } from '@playwright/test'
import jsQR from 'jsqr'
import { PNG } from 'pngjs'
import { readFile } from 'node:fs/promises'

const click = (p: Page, name: string) => p.getByRole('button', { name, exact: true }).first().click()
const chat = async (p: Page, text: string) => {
  await p.locator('#composer').fill(text)
  await click(p, '发送')
  await expect(p.locator('.turn .answer-actions').last()).toBeVisible()
  await expect(p.locator('.send.stop')).toHaveCount(0)
}
const settings = async (p: Page, name: string) => {
  await click(p, '给 Pilo 换个形象')
  await click(p, name)
  await expect(p.locator('.settings-pane h2')).toHaveText(name)
}

test.beforeEach(async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('#composer')).toBeVisible()
})

test('扫描真实二维码、确认手机权限、在另一端续聊和撤销', async ({ browser, page }) => {
  const phone = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  })
  try {
    await chat(page, '只分享海边的小故事')
    await page.keyboard.press('Meta+k')
    await expect(page.locator('.hello')).toBeVisible()
    await settings(page, '设备')
    const image = page.waitForResponse((r) => r.url().includes('/api/devices/qr?'))
    await click(page, '开始配对')
    const qr = PNG.sync.read(await (await image).body())
    const code = jsQR(new Uint8ClampedArray(qr.data), qr.width, qr.height)
    expect(code?.data).toMatch(/^https:\/\/127\.0\.0\.1:\d+\/#pair=/)
    await phone.goto(code!.data)
    await expect(phone.locator('.pairing')).toBeVisible()
    await phone.getByLabel('设备名称').fill('小岛的手机')
    await click(phone, '申请配对')
    await expect(phone.locator('.pair-code')).toHaveText(/^\d{6}$/)
    await expect(page.locator('.pair-code')).toHaveText((await phone.locator('.pair-code').textContent())!)
    expect(phone.url()).not.toContain('#pair=')
    await expect(phone.locator('#composer')).toHaveCount(0)
    await page.locator('.device-row select').selectOption({ label: '只分享海边的小故事' })
    await click(page, '号码一致，允许访问')
    await expect(phone.locator('#composer')).toBeVisible()
    await phone.locator('.brand').click()
    await expect(phone.locator('.phone-threads button:not(.danger-link)')).toHaveCount(1)
    await click(phone, '只分享海边的小故事')
    await expect(phone.locator('.user-bubble')).toHaveText('只分享海边的小故事')
    await phone.locator('#composer').fill('我们去海边散步吧')
    await click(phone, '发送')
    await expect(phone.locator('.answer-row').last()).toContainText('今天我们只聊一件事')
    await expect(phone.locator('.answer-row')).toHaveCount(2)
    // A partial answer is visible before the server commits the turn. Wait for the done event.
    await expect(phone.getByRole('button', { name: '发送', exact: true })).toBeVisible()
    await expect(phone.locator('.answer-row').last()).toContainText('慢慢来。')
    expect((await phone.request.get(new URL('/api/settings', phone.url()).href)).status()).toBe(404)
    await click(page, '撤销访问')
    await phone.reload()
    await expect(phone.locator('#composer')).toHaveCount(0)
    await expect(phone.locator('.pairing')).toContainText('扫描新二维码')
    await click(page, '关闭连接')
    await page.keyboard.press('Escape')
    await page.locator('.thread-title').filter({ hasText: '只分享海边的小故事' }).first().click()
    await expect(page.locator('.user-bubble').last()).toHaveText('我们去海边散步吧')
  } finally {
    await phone.close()
    await page.request.post('/api/devices/stop', { headers: { 'X-Pilo': '1' } })
  }
})

test('本机周期整理可预览、暂停、恢复和移除', async ({ page }) => {
  await page.locator('.nav-item').filter({ hasText: '今日' }).click()
  await page.locator('.book-rail nav button').filter({ hasText: '全部提醒' }).click()
  await click(page, '安排周期性整理')
  await page.locator('.journal-routines .popup button').filter({ hasText: '晨间梳理' }).click()
  await expect(page.locator('dialog')).toContainText('在本机整理')
  await expect(page.getByLabel('重复', { exact: true })).toHaveValue('每天')
  await click(page, '确认安排')
  const row = page.locator('.schedule-row').filter({ hasText: '每天看看提醒和目标' })
  await expect(row).toContainText('晨间梳理')
  await row.getByTitle('暂停重复提醒').click()
  await expect(row).toContainText('已暂停')
  await row.getByTitle('恢复重复提醒').click()
  await expect(row).toContainText('晨间梳理')
  await click(page, '移除提醒 每天看看提醒和目标')
  await click(page, '取消提醒')
  await expect(row).toHaveCount(0)
})

test('普通对话中要求某一轮不存档，前后消息仍在同一段对话', async ({ page }) => {
  await chat(page, '屋顶花园里的小鸟')
  await chat(page, '这条消息不要保存。是哪一种鸟？')
  await expect(page.locator('.answer-label').last()).toContainText('本轮未保存')
  await chat(page, '去花园看看')
  await page.reload()
  await page.locator('.thread-title').filter({ hasText: '屋顶花园里的小鸟' }).first().click()
  await expect(page.locator('.turn')).toHaveCount(2)
  await expect(page.locator('.messages')).not.toContainText('哪一种鸟')
  await expect(page.locator('.user-bubble').last()).toHaveText('去花园看看')
})

test('前端导出加密备份、口令检查和恢复前确认', async ({ page }) => {
  await chat(page, '迁移留存的故事')
  await page.keyboard.press('Meta+k')
  await settings(page, '隐私')
  const key = page.locator('dialog input[type=password]')
  await key.fill('test-snapshot-passphrase')
  const wait = page.waitForEvent('download')
  await click(page, '导出加密备份')
  const file = await wait,
    bytes = await readFile(await file.path())
  expect(bytes.subarray(0, 13).toString()).toBe('PILO-SNAPSHOT')
  expect(bytes.includes(Buffer.from('迁移留存的故事'))).toBeFalsy()
  await page
    .locator('dialog input[type=file]')
    .setInputFiles({ name: 'Pilo.pilo', mimeType: 'application/octet-stream', buffer: bytes })
  await key.fill('incorrect-secret')
  await click(page, '检查并恢复')
  await expect(page.locator('.toast-local')).toContainText('未能解密')
  await key.fill('test-snapshot-passphrase')
  await click(page, '检查并恢复')
  await expect(page.locator('.confirm')).toContainText('恢复前副本')
  await click(page, '恢复备份')
  await expect(page.locator('dialog[open]')).toHaveCount(0)
  await expect(page.locator('.thread-title').filter({ hasText: '迁移留存的故事' })).toHaveCount(1)
})

test('关于 Pilo 只展示本机实际留下的片段，支持切换姿态', async ({ page }) => {
  await chat(page, '一段想留下的小故事')
  await page.locator('.nav-item').filter({ hasText: '成长' }).click()
  await click(page, '关于 Pilo')
  await expect(page.locator('.pilo-letter h2')).toContainText('我是 Pilo')
  await expect(page.locator('.first-thread')).toBeVisible()
  await click(page, '预览其他形象')
  await expect(page.locator('.outfits button')).toHaveCount(8)
  await page.keyboard.press('Escape')
  await page.locator('.first-thread').click()
  await expect(page.locator('.user-bubble').first()).toBeVisible()
})

test('读取资料较慢时首屏仍能输入，资料到达后草稿不消失', async ({ page }) => {
  let finish!: () => void
  const gate = new Promise<void>((resolve) => {
    finish = resolve
  })
  await page.route('**/api/settings', async (route) => {
    await gate
    await route.continue()
  })
  try {
    await page.reload({ waitUntil: 'domcontentloaded' })
    expect(await page.locator('#composer').count()).toBe(1)
    await expect(page.locator('.hero-art img')).toBeVisible()
    await page.locator('#composer').fill('今天过得怎么样')
    await expect(page.locator('#composer')).toBeFocused()
    const loaded = page.waitForResponse((response) => response.url().endsWith('/api/settings'))
    finish()
    await loaded
    await expect(page.locator('#composer')).toHaveValue('今天过得怎么样')
  } finally {
    finish()
  }
})
