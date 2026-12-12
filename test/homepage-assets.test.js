import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile, stat } from 'node:fs/promises'

const assets = [
  { rel: 'icon', href: '/favicon.ico' },
  { rel: 'stylesheet', href: '/styles.css' },
  {
    rel: 'preload',
    href: '/fonts/Inter-roman.latin.var.woff2',
    as: 'font',
    type: 'font/woff2',
    crossorigin: 'anonymous'
  }
]

void test('the homepage links to its local assets', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8')
  const tokens = html.matchAll(/<!--[\s\S]*?(?:-->|$)|<link\b[^>]*>/gi)
  const links = []
  for (const [tag] of tokens) {
    if (tag.startsWith('<!--')) continue
    const attributes = new Map()
    for (const [, name, , value] of tag.matchAll(
      /\s([\w-]+)\s*=\s*(["'])(.*?)\2/gi
    )) {
      attributes.set(name.toLowerCase(), value)
    }
    links.push(attributes)
  }
  for (const asset of assets) {
    const expected = Object.entries(asset)
    const label = `${asset.rel}: ${asset.href}`
    assert.ok(
      links.some((link) =>
        expected.every(([name, value]) => link.get(name) === value)
      ),
      `missing homepage link (${label})`
    )
    const file = await stat(new URL(`..${asset.href}`, import.meta.url))
    assert.ok(
      file.isFile() && file.size > 0,
      `expected a nonempty file (${label})`
    )
  }
})
