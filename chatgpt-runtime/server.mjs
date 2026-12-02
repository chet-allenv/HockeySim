import {createServer} from 'node:http'
import {spawn} from 'node:child_process'
import {mkdir} from 'node:fs/promises'
import {homedir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const port = Number(process.env.CHL_CHATGPT_PORT || 8765)
const key = process.env.CHL_RUNTIME_KEY
if (!key || key.length < 32) throw new Error('Set CHL_RUNTIME_KEY to a random secret of at least 32 characters')
const data = resolve(process.env.CHL_DATA_DIR || join(homedir(), 'AppData', 'Local', 'CrossoverHockeyLeague'))
const modulePath = process.env.SIWC_LOCAL_MODULE
if (!modulePath) throw new Error('Set SIWC_LOCAL_MODULE to the built DevKit packages/local/dist/index.js')
await mkdir(data, {recursive: true})
const {createChatGPT} = await import(pathToFileURL(resolve(modulePath)).href)

// Windows DPAPI protects the SDK connection file for the current logon user.
// PowerShell is called with a fixed script; values are provided via stdin.
function dpapi(action, value) {
  return new Promise((resolvePromise, reject) => {
    const script = action === 'encrypt'
      ? "$s=[Console]::In.ReadToEnd(); $ss=ConvertTo-SecureString $s -AsPlainText -Force; ConvertFrom-SecureString $ss"
      : "$c=[Console]::In.ReadToEnd(); $ss=ConvertTo-SecureString $c; $b=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($ss); try {[Runtime.InteropServices.Marshal]::PtrToStringBSTR($b)} finally {[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b)}"
    const child = spawn('powershell.exe', ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script], {windowsHide: true, stdio: ['pipe', 'pipe', 'pipe']})
    let out = '', err = ''
    child.stdout.setEncoding('utf8').on('data', chunk => out += chunk)
    child.stderr.setEncoding('utf8').on('data', chunk => err += chunk)
    child.on('error', reject)
    child.on('close', code => code === 0 ? resolvePromise(out.trimEnd()) : reject(new Error(`Windows credential protection failed: ${err.slice(0, 300)}`)))
    child.stdin.end(value)
  })
}

function openAuthorizationBrowser(value) {
  const target = new URL(value)
  if (target.origin !== 'https://auth.openai.com') throw new Error('Refusing to open an unexpected ChatGPT sign-in destination')
  return new Promise((resolvePromise, reject) => {
    const child = spawn('powershell.exe', ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', '$url=[Console]::In.ReadToEnd(); Start-Process -FilePath $url'], {windowsHide: true, stdio: ['pipe', 'ignore', 'pipe']})
    let err = ''
    child.stderr.setEncoding('utf8').on('data', chunk => err += chunk)
    child.on('error', reject)
    child.on('close', code => code === 0 ? resolvePromise() : reject(new Error(`Could not open the sign-in browser: ${err.slice(0, 300)}`)))
    child.stdin.end(target.href)
  })
}

const encryption = {
  id: 'windows-dpapi-current-user-v1',
  isAvailable: async () => process.platform === 'win32',
  encrypt: async plaintext => Buffer.from(await dpapi('encrypt', plaintext), 'utf8'),
  decrypt: async ciphertext => dpapi('decrypt', Buffer.from(ciphertext).toString('utf8')),
}
if (process.platform !== 'win32') throw new Error('This setup currently supports Windows DPAPI only.')
const client = createChatGPT({appName: 'Crossover Hockey League', appId: 'crossover-hockey-league', sendHostId: true, redirectPort: 0, storageDir: join(data, 'chatgpt'), credentialEncryption: encryption, openBrowser: openAuthorizationBrowser})
const readBody = request => new Promise((resolvePromise, reject) => {
  let body = '', oversized = false
  request.setEncoding('utf8')
  request.on('data', part => {
    if (oversized) return
    body += part
    // Structured schemas and league context are bounded by the Python service;
    // allow their serialized request envelope room to pass through here.
    if (body.length > 64000) { oversized = true; reject(new Error('Request too large')) }
  })
  request.on('end', () => {
    if (oversized) return
    try {resolvePromise(body ? JSON.parse(body) : {})} catch {reject(new Error('Invalid JSON'))}
  })
})
const send = (response, status, value) => { response.writeHead(status, {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': 'http://127.0.0.1:5173', 'Access-Control-Allow-Headers': 'Content-Type, X-CHL-Runtime-Key', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS', 'Cache-Control': 'no-store'}); response.end(JSON.stringify(value)) }
const server = createServer(async (request, response) => {
  if (request.method === 'OPTIONS') return send(response, 204, {})
  if (request.headers['x-chl-runtime-key'] !== key) return send(response, 403, {error: 'Local runtime authentication failed'})
  try {
    if (request.method === 'GET' && request.url === '/status') {
      const session = await client.getSession()
      return send(response, 200, {session, models: session.sharing ? await client.listModels() : []})
    }
    if (request.method === 'POST' && request.url === '/sign-in') return send(response, 200, {session: await client.signIn()})
    if (request.method === 'POST' && request.url === '/disconnect') { await client.disconnect(); return send(response, 200, {session: await client.getSession()}) }
    if (request.method === 'POST' && request.url === '/generate') {
      const input = await readBody(request)
      if (typeof input.instructions !== 'string' || typeof input.context !== 'string' || typeof input.model !== 'string' || input.instructions.length > 16000 || input.context.length > 16000) return send(response, 422, {error: 'Invalid or oversized generation request'})
      const result = await client.streamResponse({model: input.model, instructions: input.instructions, input: input.context})
      return send(response, 200, {text: result.text})
    }
    return send(response, 404, {error: 'Not found'})
  } catch (error) { return send(response, 503, {error: error instanceof Error ? error.message : 'ChatGPT request failed'}) }
})
server.listen(port, '127.0.0.1', () => process.stdout.write(`CHL ChatGPT runtime listening on http://127.0.0.1:${port}\n`))
