import { build } from 'esbuild'
import { mkdir, copyFile, readFile, writeFile } from 'node:fs/promises'

const outdir = '../src/flexsetu/workspace_web'
await mkdir(outdir, { recursive: true })
await build({
  entryPoints: ['workspace.tsx', 'workspace.css'],
  outdir,
  bundle: true,
  minify: true,
  target: 'es2022',
  legalComments: 'none',
  external: ['/workspace/inter.woff2'],
  define: { 'process.env.NODE_ENV': '"production"' },
})
await copyFile('index.html', outdir + '/index.html')
await copyFile(
  'node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2',
  outdir + '/inter.woff2',
)
const packages = ['react', 'react-dom', 'scheduler', 'lucide-react', '@fontsource-variable/inter']
const licenses = await Promise.all(
  packages.map(async (pkg) => pkg + '\n' + (await readFile('node_modules/' + pkg + '/LICENSE', 'utf8'))),
)
await writeFile(outdir + '/licenses.txt', licenses.join('\n\n'))
