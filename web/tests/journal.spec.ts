import { expect, test as base, type Page } from '@playwright/test'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createInterface } from 'node:readline'

// Start from an empty local store for each case, including the standalone Today views.
const test = base.extend<{ journal: Page }>({
  journal: async ({ page }, use) => {
    const server = spawn('../.venv/bin/python', ['../scripts/browser_fixture.py', '--isolated'], {
      stdio: ['ignore', 'ignore', 'pipe'],
    })
    const exited = once(server, 'close')
    const streams = createInterface({ input: server.stderr })
    const timeout = setTimeout(() => server.kill('SIGINT'), 12000)
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    try {
      let origin = ''
      for await (const line of streams) {
        const match = line.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
        if (match) {
          origin = match[1]
          break
        }
      }
      clearTimeout(timeout)
      streams.close()
      server.stderr.resume()
      expect(origin).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/)
      const cfg = await page.request.patch(origin + '/api/settings', {
        headers: { 'X-Pilo': '1' },
        data: { avatar: 'artist', background: '暮色' },
      })
      expect(cfg.ok()).toBeTruthy()
      await page.setViewportSize({ width: 1128, height: 673 })
      await page.goto(origin)
      await expect(page.locator('#composer')).toBeVisible()
      await use(page)
      expect(errors).toEqual([])
    } finally {
      clearTimeout(timeout)
      streams.close()
      server.kill('SIGINT')
      await exited
    }
  },
})

const button = (p: Page, name: string) => p.getByRole('button', { name, exact: true })
const dialog = (p: Page) => p.locator('dialog[open]')
const life = (p: Page, label: string) => p.locator('.side-main button').filter({ hasText: label }).click()
const today = (p: Page, label: string) =>
  p.locator('.book-rail nav button').filter({ hasText: label }).click()
const tab = (p: Page, label: string) =>
  p.locator('.journal-bar .tab-row button').filter({ hasText: label }).click()

const layouts = { companion: '陪伴', album: '画册', letter: '手写信' } as const
async function switchLayout(p: Page, key: keyof typeof layouts) {
  await button(p, '切换样式').click()
  const menu = p.locator('.memory-layout-menu .popup')
  await expect(menu).toBeInViewport({ ratio: 1 })
  await expect(menu.locator('[aria-pressed=true]')).toHaveCount(1)
  await menu.getByRole('button', { name: layouts[key] }).click()
  await expect(p.locator('.layout-' + key)).toBeVisible()
  await expect(menu).toHaveCount(0)
}

test('三种记忆样式和日常页面在常用窗口完整可见，保留选中的 Pilo', async ({ journal: p }) => {
  for (const [width, height, theme] of [
    [1128, 673, '暮色'],
    [1024, 660, '月夜'],
    [1440, 900, '晴空'],
  ] as const) {
    await p.setViewportSize({ width, height })
    await p.request.patch(new URL('/api/settings', p.url()).href, {
      headers: { 'X-Pilo': '1' },
      data: { background: theme },
    })
    await p.reload()
    await expect(p.locator('#composer')).toBeVisible()
    for (const label of ['记忆', '成长', '全部提醒', '长期目标']) {
      if (label === '全部提醒') await life(p, '今日')
      if (label.length === 2) await life(p, label)
      else await today(p, label)
      const area = p.locator('.journal-scroll:visible')
      await expect(area.locator('.journal-bar h1')).toHaveText(label)
      const memory = label === '记忆'
      for (const key of memory ? (['companion', 'album', 'letter'] as const) : [null]) {
        if (key) await switchLayout(p, key)
        const target = key === 'album' ? '.album-topics' : key ? '.writing-' + key : '.journal-scene'
        await expect(area.locator(target + ':last-child')).toBeVisible()
        await expect(area.locator('.pilo-art img')).toHaveAttribute('data-look', 'artist')
        const metrics = await area.evaluate(async (root) => {
          await document.fonts.ready
          await Promise.all(Array.from(root.querySelectorAll('img'), (img) => img.decode()))
          const bounds = (s: string) => root.querySelector(s)!.getBoundingClientRect()
          const letter = !!root.querySelector('.memory-letter')
          const album = !!root.querySelector('.album-topics')
          const companion = !!root.querySelector('.writing-companion')
          const scene = bounds(
            letter
              ? '.writing-letter'
              : album
                ? '.memory-cover'
                : companion
                  ? '.companion-sky'
                  : '.journal-landscape',
          )
          const surface = letter ? bounds('.memory-page') : root.getBoundingClientRect()
          const copy = bounds(
            letter
              ? '.memory-letter h2'
              : album
                ? '.album-intro h2'
                : companion
                  ? '.writing-companion h2'
                  : '.journal-copy',
          )
          const avatar = bounds('.pilo-art')
          return {
            width: root.scrollWidth - root.clientWidth,
            height: root.scrollHeight - root.clientHeight,
            edge: Math.abs(scene.width - surface.width),
            endpoint: album ? Math.abs(scene.top - surface.top) : Math.abs(scene.bottom - surface.bottom),
            copyCenter: copy.left + copy.width / 2,
            piloCenter: avatar.left + avatar.width / 2,
            copyGap: copy.top - avatar.bottom,
            tabs: root.querySelector('.tab-row')!.scrollWidth - root.querySelector('.tab-row')!.clientWidth,
          }
        })
        expect(metrics.width).toBe(0)
        expect(metrics.height).toBe(0)
        expect(metrics.tabs).toBe(0)
        expect(metrics.edge).toBeLessThan(1)
        expect(metrics.endpoint).toBeLessThan(1)
        if (key === 'companion') {
          expect(Math.abs(metrics.copyCenter - metrics.piloCenter)).toBeLessThan(1)
          expect(metrics.copyGap).toBeGreaterThan(0)
        } else expect(metrics.copyCenter).toBeLessThan(metrics.piloCenter)
      }
    }
  }
})

test('灵感只预填草稿，手写记忆须确认，空搜索可清除并返回原列表', async ({ journal: p }) => {
  await life(p, '记忆')
  await button(p, '找点灵感').click()
  await p.locator('.journal-ideas .popup button').filter({ hasText: '日常英语' }).click()
  await expect(dialog(p).locator('textarea')).toHaveValue('练口语时，请用简单的日常英语和我对话。')
  await expect(dialog(p).locator('select').nth(1)).toHaveValue('学习')
  await button(p, '取消').click()
  await expect(p.locator('.memo-entry')).toHaveCount(0)
  await switchLayout(p, 'letter')
  const notes = p.getByLabel('写下记忆')
  await p.getByLabel('记忆类别').selectOption('经历')
  await p.getByLabel('适用场景').selectOption('生活')
  await notes.fill('我想把周末留给散步。')
  for (const key of ['companion', 'album', 'letter'] as const) {
    await switchLayout(p, key)
    await expect(notes).toHaveValue('我想把周末留给散步。')
    await expect(dialog(p)).toHaveCount(0)
    await expect(p.locator('.memo-entry')).toHaveCount(0)
  }
  await expect(p.getByLabel('记忆类别')).toHaveValue('经历')
  await expect(p.getByLabel('适用场景')).toHaveValue('生活')
  await notes.press('Shift+Enter')
  await expect(dialog(p)).toHaveCount(0)
  await notes.press('Enter')
  await expect(dialog(p).locator('textarea')).toHaveValue('我想把周末留给散步。')
  await expect(dialog(p).locator('select').nth(0)).toHaveValue('经历')
  await expect(dialog(p).locator('select').nth(1)).toHaveValue('生活')
  await button(p, '确认记住').click()
  await expect(p.locator('.memo-entry')).toHaveCount(1)
  await expect(p.locator('.journal-scene')).toHaveCount(0)
  await p.reload()
  await life(p, '记忆')
  await expect(p.locator('.layout-letter .memo-entry')).toHaveCount(1)
  for (const key of ['album', 'companion'] as const) {
    await switchLayout(p, key)
    await expect(p.locator('.memo-entry')).toHaveCount(1)
    await expect(p.locator('.memo-entry')).toContainText('周末留给散步')
  }
  await p.getByPlaceholder('搜索记忆').fill('不相符的内容')
  await button(p, '清除筛选').click()
  await expect(p.locator('.memo-entry')).toContainText('周末留给散步')
  await life(p, '成长')
  await button(p, '生成周回顾').click()
  await expect(p.locator('.review')).toBeVisible()
  await button(p, '上一周').click()
  await expect(p.locator('.review-missing')).toBeVisible()
  await expect(p.locator('.review')).toHaveCount(0)
  await button(p, '回到本周').click()
  await expect(p.locator('.review')).toBeVisible()
  await expect(button(p, '下一周')).toBeDisabled()
  await button(p, '回到对话').click()
  await expect(p.locator('#composer')).toBeVisible()
})

test('提醒快捷时间和目标模板都能编辑、确认、筛选', async ({ journal: p }) => {
  await life(p, '今日')
  await today(p, '全部提醒')
  await button(p, '安排周期性整理').click()
  await expect(p.locator('.journal-routines .popup')).toBeVisible()
  await p.keyboard.press('Escape')
  await button(p, '明早 9 点').click()
  const tomorrow = await p.evaluate(() => {
    const d = new Date()
    d.setDate(d.getDate() + 1)
    return d.toLocaleDateString('sv-SE') + 'T09:00'
  })
  await expect(dialog(p).locator('input[type=datetime-local]')).toHaveValue(tomorrow)
  await dialog(p).getByPlaceholder('给绿植浇水').fill('给薄荷浇水')
  await button(p, '确认安排').click()
  await expect(p.locator('.schedule-row')).toContainText('给薄荷浇水')
  await tab(p, '已提醒')
  await expect(p.locator('.scene-reminders')).toContainText('还没有发出过提醒')
  await tab(p, '待提醒')
  await expect(p.locator('.schedule-row')).toHaveCount(1)
  await today(p, '长期目标')
  await tab(p, '已完成')
  await expect(p.locator('.scene-goals')).toContainText('还没有完成的目标')
  await button(p, '查看全部目标').click()
  await button(p, '找点灵感').click()
  await p.locator('.journal-ideas .popup button').filter({ hasText: '练习口语' }).click()
  await expect(dialog(p).locator('input[data-focus]')).toHaveValue('用英语完成一次日常对话')
  await expect(dialog(p).locator('select')).toHaveValue('学习')
  await expect(dialog(p).locator('textarea')).toHaveValue(/咖啡/)
  await button(p, '保存目标').click()
  await tab(p, '进行中')
  await p.locator('.goal-row').click()
  await dialog(p).locator('input[type=range]').fill('100')
  await button(p, '保存目标').click()
  await expect(p.locator('.scene-goals')).toContainText('手头的目标都完成了')
  await tab(p, '已完成')
  await expect(p.locator('.goal-row')).toContainText('已完成')
})

test('外观切换只保存样式，换分类、取消确认或选用例句不丢原稿', async ({ journal: p }) => {
  await life(p, '记忆')
  await expect(p.locator('.writing-companion')).toBeVisible()
  const text = '只留在这个窗口里的草稿'
  const textarea = p.getByLabel('写下记忆')
  await textarea.fill(text)
  await switchLayout(p, 'album')
  await button(p, '收起').click()
  await expect(p.locator('.album-topics')).toBeVisible()
  await button(p, '继续写').click()
  await expect(textarea).toHaveValue(text)
  await tab(p, '时光线')
  await button(p, '继续写').click()
  await expect(textarea).toHaveValue(text)
  await textarea.press('Enter')
  await button(p, '取消').click()
  await expect(textarea).toHaveValue(text)
  await button(p, '找点灵感').click()
  await p.locator('.journal-ideas .popup button').filter({ hasText: '生活偏好' }).click()
  await button(p, '确认记住').click()
  await expect(p.locator('.memo-entry')).toHaveCount(1)
  await button(p, '继续写').click()
  await expect(textarea).toHaveValue(text)
  await switchLayout(p, 'letter')
  const settings = await (await p.request.get(new URL('/api/settings', p.url()).href)).json()
  expect(settings.memory_layout).toBe('letter')
  expect(JSON.stringify(settings)).not.toContain(text)
  expect(await p.evaluate(() => JSON.stringify(localStorage))).not.toContain(text)
  await p.reload()
  await life(p, '记忆')
  await expect(p.locator('.layout-letter .memo-entry')).toHaveCount(1)
  await button(p, '新增记忆').click()
  await expect(textarea).toHaveValue('')
})

test('画册的筛选结果和其他分类只呈现一个 Pilo', async ({ journal: p }) => {
  await life(p, '记忆')
  await switchLayout(p, 'album')
  for (const name of ['关于我', '时光线', '关联图', '历史版本']) {
    await tab(p, name)
    await expect(p.locator('.journal-bar .tab-row button.selected')).toHaveText(name)
    if (name === '关联图') await expect(p.locator('.journal-scene')).toBeVisible()
    await expect(p.locator('.memory-page .pilo-art:visible')).toHaveCount(1)
    await expect(p.locator('.memory-page .memory-cover')).toBeVisible()
  }
  await tab(p, '全部记忆')
  await p.locator('.album-topics button').first().click()
  await button(p, '确认记住').click()
  await p.getByPlaceholder('搜索记忆').fill('不会出现的文字')
  await expect(button(p, '清除筛选')).toBeInViewport({ ratio: 1 })
  await expect(p.locator('.memory-page .pilo-art:visible')).toHaveCount(1)
  await button(p, '清除筛选').click()
  await expect(p.locator('.memo-entry')).toHaveCount(1)
})

test('今日保留聊天草稿，跨月选日可预填提醒，侧栏可切换页面', async ({ journal: p }) => {
  await p.locator('#composer').fill('周末的草稿')
  await life(p, '今日')
  await expect(p.locator('.book-mobile-date')).toBeHidden()
  const dates = p.locator('.book-dates')
  const before = await dates.locator('button[aria-pressed=true]').getAttribute('aria-label')
  await button(p, '下个月').click()
  const selected = dates.locator('button:not(.adjacent)').nth(8)
  const day = await selected.getAttribute('aria-label')
  expect(day).not.toBe(before)
  await selected.click()
  await button(p, '新建提醒').click()
  await expect(dialog(p).locator('input[type=datetime-local]')).toHaveValue(day + 'T09:00')
  await button(p, '取消').click()
  await button(p, '回到今天').click()
  await expect(dates.locator('button[aria-pressed=true]')).toHaveAttribute('aria-label', before!)
  await button(p, '和 Pilo 理一理').click()
  await expect(dialog(p)).toContainText('切换对话')
  await button(p, '取消').click()
  await button(p, '展开侧栏').click()
  await life(p, '记忆')
  await button(p, '回到对话').click()
  await expect(p.locator('#composer')).toHaveValue('周末的草稿')
  await p.keyboard.press('Meta+Shift+p')
  await expect(p.locator('.outfits')).toBeVisible()
})
