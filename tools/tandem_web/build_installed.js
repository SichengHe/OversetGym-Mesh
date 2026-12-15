// Package verified grid faces, replay.py and Three.js in one offline HTML file.
import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const here = fileURLToPath(new URL('.', import.meta.url))
const base = join(here, '../../examples/installed-preview')
const read = name => readFileSync(join(here, name), 'utf8')
const temp = mkdtempSync(join(tmpdir(), 'fan-view-'))
function packageView(dir, js, ...args) {
  const path = join(temp, 'faces.json')
  execFileSync(process.env.PYTHON || 'python3', [join(here, 'installed_data.py'), path, ...args], {stdio:'inherit'})
  const faces = readFileSync(path, 'utf8')
  const replay = readFileSync(join(dir, 'replay.py'))
  if (createHash('sha256').update(replay).digest('hex') !== JSON.parse(faces).scriptSha256)
    throw Error('Stale installed fan script')
  const html = read('installed.html')
    .replace('__DATA__', () => faces.replaceAll('</','<\\/'))
    .replace('__SCRIPT__', () => replay.toString('base64'))
    .replace('__APP__', () => '/*\n' + read('node_modules/three/LICENSE') + '*/\n' + js.replaceAll('</script','<\\/script'))
  writeFileSync(join(dir,'interactive.html'), html)
}
try {
  const result = await build({absWorkingDir:here, entryPoints:['installed.js'], bundle:true,
    minify:true, write:false, format:'iife', target:'es2021'})
  const js = result.outputFiles[0].text
  for (const rotor of ['', 'projected']) for (const fairing of ['', 'streamlined']) {
    const dir = join(base, rotor, fairing)
    if (dir !== base && !existsSync(join(dir, 'run/manifest.json'))) continue
    packageView(dir, js, ...[rotor, fairing].filter(Boolean).map(name => '--' + name))
  }
} finally {
  rmSync(temp, {recursive:true, force:true})
}
