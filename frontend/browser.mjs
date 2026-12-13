import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { setTimeout as wait } from 'node:timers/promises'
import { chromium } from 'playwright'
import axe from 'axe-core'

const [, , port, review, reviewed] = process.argv
const origin = 'http://127.0.0.1:' + port
const executablePath = ['/usr/bin/chromium', '/usr/bin/google-chrome', '/opt/google/chrome/chrome'].find(
  existsSync,
)
const browser = await chromium.launch({ executablePath, headless: true })
const errors = [],
  scans = []
try {
  const page = await browser.newPage({ viewport: { width: 1350, height: 990 } })
  page.setDefaultTimeout(7000)
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (r) => {
    if (new URL(r.url()).origin !== origin) errors.push('unexpected remote request')
    if (
      r.method() !== 'GET' &&
      !['/v1/planning/plans', '/v1/planning/simulations'].includes(new URL(r.url()).pathname)
    )
      errors.push('unexpected write')
  })
  const text = (t) => page.getByText(t, { exact: true }).first()
  const button = (name) => page.getByRole('button', { name, exact: true })
  const select = (label, value) => page.getByRole('combobox', { name: label }).selectOption(value)
  const click = (t) => text(t).click()
  const visible = (t) => text(t).waitFor()
  async function scan(name) {
    await page.evaluate(axe.source)
    const failures = await page.evaluate(async () =>
      (
        await window.axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] })
      ).violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
    )
    if (failures.length) errors.push([name, failures])
    scans.push(name)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
  }
  for (let i = 0; i < 100; i++) {
    if (
      await fetch(origin + '/healthz')
        .then((r) => r.ok)
        .catch(() => false)
    )
      break
    await wait(100)
  }
  await page.goto(origin)
  await visible('3 of 3 customer minimums met')
  await visible('60%')
  await visible('20 today · 20 tomorrow')
  await visible('10 today · 20 tomorrow')
  await visible('30 today · 0 tomorrow')
  await scan('overview')
  await click('What-if scenario')
  await scan('dialog')
  await page.keyboard.press('Escape')
  await page.getByRole('dialog').waitFor({ state: 'hidden' })
  assert.ok(await button('What-if scenario').evaluate((e) => e === document.activeElement))
  await click('Compare plans')
  await visible('40 today · 0 tomorrow')
  await visible('0 today · 30 tomorrow')
  await scan('comparison')
  await click('Overview')
  await click('What-if scenario')
  await page.getByLabel('On hand today').fill('-1')
  await click('Run simulation')
  assert.ok(await page.getByRole('dialog').isVisible())
  await page.getByLabel('On hand today').fill('60')
  await select('After planning, the inbound truck', 'cancel')
  await click('Run simulation')
  await visible('40 units remain unfilled')
  await visible('Planned for tomorrow: 20. Inbound disruption.')
  await click('Timeline')
  await visible('replenishment cancelled')
  await select('Timeline strategy', 'fcfs')
  await visible('unfulfilled at horizon')
  await scan('timeline')
  await click('Overview')
  await click('What-if scenario')
  await page.getByLabel('On hand today').fill('0')
  await select('After planning, the inbound truck', 'delay')
  await click('Run simulation')
  await visible('100 units remain unfilled')
  await click('What-if scenario')
  await page.getByLabel('On hand today').fill('100')
  await click('Run simulation')
  await visible('100%')
  await click('Reset demo')
  await visible('60%')
  await page.setViewportSize({ width: 375, height: 812 })
  await scan('mobile')
  await select('Demo view', 'customer')
  await select('Demo participant', 'B')
  await page.getByLabel('Units needed today').fill('18')
  await click('Review preferences')
  await page.getByText(/At least 18 of 30/).waitFor()
  await page.getByLabel('Units needed today').fill('20')
  assert.equal(await button('Apply to simulation').count(), 0)
  await click('Review preferences')
  await click('Apply to simulation')
  await visible('Order B · 30 units')
  await scan('customer')
  await click('Voice or text session')
  await page.waitForURL('**/voice?customer=CUSTOMER-B')
  assert.equal(await page.locator('#customer').inputValue(), 'CUSTOMER-B')
  await page.goto(origin + '/#review')
  const file = page.locator('input[type=file]')
  await file.setInputFiles({
    name: 'bad.json',
    mimeType: 'application/json',
    buffer: Buffer.from('{"packet":null}'),
  })
  await visible('Cannot read this file. Use a manager review export up to 240 KiB.')
  const original = JSON.parse(readFileSync(review, 'utf8'))
  const expired = structuredClone(original)
  expired.packet.expires_at = '2000-01-01T00:00:00Z'
  await file.setInputFiles({
    name: 'old.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(expired)),
  })
  await page.getByText(/Review expired/).waitFor()
  await file.setInputFiles(review)
  await visible('Proposed changes')
  await scan('manager review')
  assert.ok(await button('Download reviewed request').isDisabled())
  await page.getByRole('checkbox').check()
  const download = page.waitForEvent('download')
  await click('Download reviewed request')
  await (await download).saveAs(reviewed)
  assert.deepEqual(JSON.parse(readFileSync(reviewed, 'utf8')), { ...original, reviewed: true })
  await page.route(
    '**/v1/planning/plans',
    (r) => r.fulfill({ json: { authorized_for_execution: true, validation: { valid: true } } }),
    { times: 1 },
  )
  await page.goto(origin + '/?retry')
  await visible('Calculation unavailable')
  await click('Retry')
  await visible('60%')
  assert.deepEqual(errors, [])
  console.log(
    'PASS planning, disruptions, comparison, keyboard, mobile, voice link, offline file review, invalid result and retry',
  )
  console.log('PASS axe scans', scans)
} finally {
  await browser.close()
}
