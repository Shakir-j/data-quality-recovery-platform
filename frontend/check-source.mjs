import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'

// npm changes cwd to the package being tested. INIT_CWD is where the user ran npm.
const start = process.env.INIT_CWD ?? process.cwd()
const root = existsSync(join(start, 'backend', 'pyproject.toml')) ? start : resolve(start, '..')
const source = join(root, 'frontend')
const target = import.meta.dirname

if (!existsSync(join(root, 'backend', 'pyproject.toml')) || !existsSync(join(source, 'package.json'))) {
  throw new Error('Run npm from the DataQualityPlatform root or its source frontend directory.')
}

function files(dir, relative = '') {
  const names = []
  for (const entry of readdirSync(join(dir, relative), { withFileTypes: true })) {
    const path = join(relative, entry.name)
    if (entry.isSymbolicLink()) throw new Error(`Cannot verify linked input: ${path}`)
    if (entry.isDirectory()) {
      if (['node_modules', 'dist', 'coverage', '.vite'].includes(entry.name)) continue
      names.push(...files(dir, path))
    } else {
      names.push(path)
    }
  }
  return names
}

if (source !== target) {
  const original = new Set(files(source))
  const copy = new Set(files(target))
  const differences = [...new Set([...original, ...copy])].filter(path =>
    !original.has(path) || !copy.has(path) ||
    !readFileSync(join(source, path)).equals(readFileSync(join(target, path))),
  )
  if (differences.length) {
    throw new Error(`Stale frontend verification copy. Review and refresh: ${differences.join(', ')}`)
  }
  console.log(`Verified ${original.size} frontend inputs against source.`)
}
