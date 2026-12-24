import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

void test('the homepage links to both repositories and the Tetris game', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8')
  const tokens = html.matchAll(/<!--[\s\S]*?(?:-->|$)|<a\b[^>]*>/gi)
  const links = new Set()
  for (const [anchor] of tokens) {
    if (anchor.startsWith('<!--')) continue
    const href = /\shref\s*=\s*(["'])(.*?)\1/i.exec(anchor)?.[2]
    if (href !== undefined)
      links.add(new URL(href, 'https://soliskit.com/').href)
  }
  for (const destination of [
    'https://github.com/Soliskit-Studio/pinto',
    'https://github.com/Soliskit-Studio/tetris-js',
    'https://soliskit.com/tetris/'
  ]) {
    assert.ok(links.has(destination), `missing link to ${destination}`)
  }
})

void test('each Source link names its project for screen readers', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8')
  const labels = [...html.matchAll(/<a\b[^>]*class="source"[^>]*>/gi)].map(
    ([anchor]) => /\saria-label="([^"]*)"/.exec(anchor)?.[1]
  )
  assert.deepEqual(labels, ['Source code for Tetris', 'Source code for Pinto'])
})
