import { expect, test } from '@playwright/test'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createInterface } from 'node:readline'

test('三年记录中的旧对话可按正文定位、导出和删除，来源回顾随之移除', async ({ page }) => {
  // This server has its own synthetic store. Never send restore/delete requests to a daily-use instance.
  const server = spawn('../.venv/bin/python', ['../scripts/browser_fixture.py', '--archive'], {
    stdio: ['ignore', 'ignore', 'pipe'],
  })
  const exited = once(server, 'close')
  const lines = createInterface({ input: server.stderr })
  const timer = setTimeout(() => server.kill('SIGINT'), 16000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  try {
    let url = ''
    for await (const line of lines) {
      const found = line.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
      if (found) {
        url = found[1]
        break
      }
    }
    clearTimeout(timer)
    lines.close()
    server.stderr.resume()
    expect(url).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/)
    await page.goto(url)
    const year = new Date().getFullYear() - 3
    const title = `${year}-01-01 的日常`
    await expect(page.locator('.thread-title')).toHaveCount(100)
    await expect(page.getByTitle(title)).toHaveCount(0)
    const annual = async (count: number) => {
      await page.locator('.nav-item').filter({ hasText: '成长' }).click()
      await page.getByRole('button', { name: '年', exact: true }).click()
      await expect(page.locator('.review-index button')).toHaveCount(count)
    }
    await annual(3)
    await page
      .locator('.review-index button')
      .filter({ hasText: String(year) })
      .click()
    await expect(page.locator('.review .dated-moment')).toContainText(year + ' 年元旦')
    const find = async () => {
      await page.keyboard.press('Meta+f')
      await page.getByPlaceholder('搜索标题或聊天内容').fill('白鲸旅行册')
    }
    await find()
    const results = page.locator('.search-results button')
    await expect(results).toHaveCount(1)
    await expect(results).toContainText(title)
    await results.click()
    await expect(page.locator('.turn')).toHaveCount(12)
    await expect(page.locator('.user-bubble').filter({ hasText: '白鲸旅行册' })).toBeInViewport()
    const manage = page.getByRole('button', { name: '管理对话 ' + title })
    await expect(manage).toHaveCount(1)
    await manage.click()
    const saving = page.waitForEvent('download')
    await page.getByRole('button', { name: '导出 Markdown' }).click()
    const stream = await (await saving).createReadStream()
    let text = ''
    stream.setEncoding('utf8')
    for await (const chunk of stream) text += chunk
    expect(text).toContain('白鲸旅行册')
    expect(text.match(/## 我\n/g)).toHaveLength(12)
    await page.locator('dialog').getByText('删除', { exact: true }).click()
    await page.locator('.confirm').getByText('删除', { exact: true }).click()
    await expect(page.locator('.hero-art')).toBeVisible()
    await find()
    await expect(page.locator('.search-results')).toContainText('没有找到相关对话')
    await page.keyboard.press('Escape')
    await annual(2)
    expect(errors).toEqual([])
  } finally {
    clearTimeout(timer)
    lines.close()
    server.kill('SIGINT')
    await exited
  }
})
