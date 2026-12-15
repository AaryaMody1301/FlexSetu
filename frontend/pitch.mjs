// Export the editable HTML without a network request or a presentation service.
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const browser = await chromium.launch({
  executablePath: ['/usr/bin/chromium', '/usr/bin/google-chrome', '/opt/google/chrome/chrome'].find(existsSync),
})
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, offline: true })
  await page.setContent(readFileSync(new URL('../submission/pitch.html', import.meta.url), 'utf8'))
  await page.emulateMedia({ media: 'print' })
  assert.equal(await page.locator('article').count(), 7)
  assert.deepEqual(await page.locator('main').evaluateAll((pages) =>
    pages.flatMap((p, i) => p.scrollHeight > p.clientHeight || p.scrollWidth > p.clientWidth ? [i+1] : [])
  ), [])
  const path = resolve(process.argv[2] || 'FlexSetu.pdf')
  if (existsSync(path)) throw new Error('Choose an unused PDF output path')
  await page.pdf({ path, printBackground: true, preferCSSPageSize: true })
  console.log('Exported seven slides', pathToFileURL(path).href)
} finally {
  await browser.close()
}
