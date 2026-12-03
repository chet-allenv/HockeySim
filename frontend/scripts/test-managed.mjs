// Optional component-test runner for hosts that cannot spawn esbuild.
// Uses installed TypeScript sources; normal npm test remains the release check.
import ts from 'typescript'
import { startVitest } from 'vitest/node'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
process.chdir(root)
const compiler = {
  name: 'managed-test-typescript', enforce: 'pre',
  transform(code, id) {
    if (!/\.[jt]sx?(\?.*)?$/.test(id) || id.includes('node_modules')) return null
    const output = ts.transpileModule(code, {
      fileName: id,
      compilerOptions: {
        target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext,
        jsx: ts.JsxEmit.ReactJSX, sourceMap: true, esModuleInterop: true,
      },
    })
    return {code: output.outputText, map: output.sourceMapText}
  },
}
const runner = await startVitest('test', [], {
  run: true, config: false, pool: 'threads', maxWorkers: 1,
  fileParallelism: false, environment: 'jsdom', globals: true,
  setupFiles: ['./src/test-setup.ts'],
}, {
  root, configFile: false, resolve: {preserveSymlinks: true},
  plugins: [compiler], esbuild: false,
  optimizeDeps: {noDiscovery: true, include: []},
})
await runner.close()
