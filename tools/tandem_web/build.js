import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'
import { gzipSync } from 'node:zlib'
import { createHash } from 'node:crypto'

function cylinderComponent(path) {
  const manifest = JSON.parse(readFileSync(join(path, 'run/manifest.json'), 'utf8'))
  if (manifest.settings.quarter_cells%2) throw Error('The axial section requires an even number of cells per quarter')
  const snapshot = manifest.snapshots[0]
  function checked(file, hash) {
    const bytes = readFileSync(join(path, file))
    if (createHash('sha256').update(bytes).digest('hex') !== hash) throw Error('Stale baseline for '+file)
    return bytes
  }
  const mesh = checked('run/'+snapshot.file, snapshot.sha256)
  const replay = checked('replay.py',manifest.script_sha256)
  return {metadata:JSON.stringify(manifest), mesh:gzipSync(mesh).toString('base64'), script:replay.toString('base64')}
}

const here = fileURLToPath(new URL('.', import.meta.url))
const views = join(here, '../../blender_views')
const blender = process.env.BLENDER || [
  '/Applications/Blender.app/Contents/MacOS/Blender',
  '/Volumes/Blender/Blender.app/Contents/MacOS/Blender'
].find(existsSync) || 'blender'
const temp = mkdtempSync(join(tmpdir(), 'tandem-web-'))
try {
  const component = cylinderComponent(join(here, '../../examples/ground_cylinder'))
  const file = join(temp, 'scene.glb')
  let glb
  if(process.argv.includes('--reuse-wings')){
    // Keep the existing 41 wing shapes when only the domain or viewer changes.
    const page=readFileSync(join(views,'Tandem-3D.html'),'utf8')
    glb=page.match(/<script id="data" type="application\/octet-stream">([\w+/=]+)<\/script>/)?.[1]
    if(!glb || Buffer.from(glb.slice(0,8),'base64').toString('ascii',0,4)!=='glTF')
      throw Error('No embedded wing scene. Run npm run build to export from Blender.')
  }else{
    execFileSync(blender, ['-b', '--factory-startup', '--disable-autoexec',
      join(views, 'Tandem.blend'), '--python-exit-code', '1', '-P', join(here, 'export.py'),
      '--', file], {stdio:'inherit'})
    glb=readFileSync(file).toString('base64')
  }
  const result = await build({absWorkingDir: here, entryPoints:['preview.js'],
    bundle:true, minify:true, write:false, format:'iife', target:'es2021'})
  const js = result.outputFiles[0].text
  const license = readFileSync(join(here, 'node_modules/three/LICENSE'), 'utf8')
  const html = readFileSync(join(here, 'preview.html'), 'utf8')
    .replace('__BLOCK_REPLAY__', () => readFileSync(join(here,'../../examples/sliding_block/replay.py')).toString('base64'))
    .replace('__MESH__', () => component.mesh)
    .replace('__MANIFEST__', () => component.metadata)
    .replace('__REPLAY__', () => component.script)
    .replace('__GLB__', () => glb)
    .replace('__JS__', () => '/*\n' + license + '*/\n' + js.replaceAll('</script', '<\\/script'))
  writeFileSync(join(views, 'Tandem-3D.html'), html)
} finally {
  rmSync(temp, {recursive: true})
}
