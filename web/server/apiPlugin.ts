// Dev-only local API for the khunt dashboard.
//
// Most routes are read-only against the filesystem. The only write action is a
// fixed replay-fixture report generator under /api/actions/run-fixture. It uses
// committed fixtures, cache-mode replay, and writes only reports/<run_id>/.
// `khunt doctor --json` only reports env var PRESENCE (never values). There is
// no network egress in replay mode and no code that could send, sign, or execute
// a trade.
import { execFile } from 'node:child_process'
import fs from 'node:fs/promises'
import type { ServerResponse } from 'node:http'
import path from 'node:path'
import type { Plugin } from 'vite'
import { parseCsv } from './csv.js'

const RUN_ID_RE = /^[A-Za-z0-9_.-]+$/
const WALLET_RE = /^[A-Za-z0-9]+$/

function sendJson(res: ServerResponse, status: number, body: unknown) {
  res.statusCode = status
  res.setHeader('content-type', 'application/json; charset=utf-8')
  res.end(JSON.stringify(body))
}

async function pathExists(p: string): Promise<boolean> {
  try {
    await fs.access(p)
    return true
  } catch {
    return false
  }
}

function runRoots(projectRoot: string) {
  return [
    { source: 'reports' as const, dir: path.join(projectRoot, 'reports') },
    { source: 'fixture' as const, dir: path.join(projectRoot, 'tests', 'fixtures', 'record-out') },
  ]
}

async function findRun(projectRoot: string, runId: string) {
  if (!RUN_ID_RE.test(runId)) return null
  for (const root of runRoots(projectRoot)) {
    const candidate = path.resolve(root.dir, runId)
    const rootResolved = path.resolve(root.dir)
    if (!candidate.startsWith(rootResolved + path.sep)) continue
    if (await pathExists(candidate)) {
      const stat = await fs.stat(candidate)
      if (stat.isDirectory()) return { source: root.source, dir: candidate }
    }
  }
  return null
}

async function listRuns(projectRoot: string) {
  const out: { run_id: string; source: string; started_at: string | null }[] = []
  for (const root of runRoots(projectRoot)) {
    if (!(await pathExists(root.dir))) continue
    const entries = await fs.readdir(root.dir, { withFileTypes: true })
    for (const entry of entries) {
      if (!entry.isDirectory()) continue
      if (!RUN_ID_RE.test(entry.name)) continue
      let startedAt: string | null = null
      try {
        const runJsonPath = path.join(root.dir, entry.name, 'run.json')
        const raw = await fs.readFile(runJsonPath, 'utf8')
        startedAt = JSON.parse(raw).started_at ?? null
      } catch {
        // run.json missing/unreadable — still list the run directory.
      }
      out.push({ run_id: entry.name, source: root.source, started_at: startedAt })
    }
  }
  out.sort((a, b) => (b.started_at ?? '').localeCompare(a.started_at ?? ''))
  return out
}

async function readRunDetail(dir: string, source: string, runId: string) {
  const readIfExists = async (rel: string) => {
    const p = path.join(dir, rel)
    return (await pathExists(p)) ? fs.readFile(p, 'utf8') : null
  }

  const [runJsonRaw, walletsCsvRaw, eventsCsvRaw, reportMd] = await Promise.all([
    readIfExists('run.json'),
    readIfExists('wallets.csv'),
    readIfExists('events.csv'),
    readIfExists('report.md'),
  ])

  let evidenceWallets: string[] = []
  const evidenceDir = path.join(dir, 'evidence')
  if (await pathExists(evidenceDir)) {
    const entries = await fs.readdir(evidenceDir, { withFileTypes: true })
    evidenceWallets = entries
      .filter((e) => e.isFile() && e.name.endsWith('.md'))
      .map((e) => e.name.slice(0, -3))
  }

  return {
    run_id: runId,
    source,
    run: runJsonRaw ? JSON.parse(runJsonRaw) : null,
    wallets: walletsCsvRaw ? parseCsv(walletsCsvRaw) : [],
    events: eventsCsvRaw ? parseCsv(eventsCsvRaw) : [],
    report_md: reportMd,
    evidence_wallets: evidenceWallets,
  }
}

function parseFirstJsonObject(stdout: string): unknown | null {
  const brace = stdout.indexOf('{')
  if (brace === -1) return null
  return JSON.parse(stdout.slice(brace))
}

async function runDoctor(projectRoot: string): Promise<{ status: number; body: unknown }> {
  return new Promise((resolve) => {
    execFile(
      'uv',
      ['run', 'khunt', '--json', 'doctor'],
      { cwd: projectRoot, timeout: 20_000, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout, stderr) => {
        if (err && (err as NodeJS.ErrnoException).code === 'ENOENT') {
          resolve({
            status: 200,
            body: {
              error: true,
              message:
                "Could not find 'uv' on PATH to invoke khunt. Run this manually from the project root and reload: uv run khunt --json doctor",
            },
          })
          return
        }
        try {
          const parsed = parseFirstJsonObject(stdout)
          if (!parsed) {
            resolve({
              status: 200,
              body: {
                error: true,
                message: 'khunt doctor produced no JSON output.',
                stderr: stderr.slice(0, 2000),
              },
            })
            return
          }
          resolve({ status: 200, body: { error: false, doctor: parsed } })
        } catch {
          resolve({
            status: 200,
            body: {
              error: true,
              message: 'Could not parse khunt doctor output as JSON.',
              stderr: stderr.slice(0, 2000),
            },
          })
        }
      },
    )
  })
}

async function runFixtureReport(projectRoot: string): Promise<{ status: number; body: unknown }> {
  await fs.mkdir(path.join(projectRoot, 'reports'), { recursive: true })
  return new Promise((resolve) => {
    execFile(
      'uv',
      [
        'run',
        'khunt',
        '--db',
        'tests/fixtures/fixtures.sqlite',
        '--cache-mode',
        'replay',
        '--json',
        'run',
        '--events',
        'tests/fixtures/events_fixture.yaml',
        '--out',
        'reports/',
      ],
      { cwd: projectRoot, timeout: 60_000, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout, stderr) => {
        if (err && (err as NodeJS.ErrnoException).code === 'ENOENT') {
          resolve({
            status: 200,
            body: {
              error: true,
              message:
                "Could not find 'uv' on PATH to run khunt. Run manually: uv run khunt --db tests/fixtures/fixtures.sqlite --cache-mode replay --json run --events tests/fixtures/events_fixture.yaml --out reports/",
            },
          })
          return
        }
        try {
          const parsed = parseFirstJsonObject(stdout) as null | {
            run_id?: string
            out_dir?: string
            events?: number
            confirmed?: number
            ranked_wallets?: number
            excluded_wallets?: number
            warnings?: string[]
          }
          if (!parsed || !parsed.run_id || !parsed.out_dir) {
            resolve({
              status: 200,
              body: {
                error: true,
                message: err ? 'khunt fixture run failed.' : 'khunt fixture run produced no JSON summary.',
                stderr: stderr.slice(0, 2000),
              },
            })
            return
          }
          resolve({
            status: 200,
            body: {
              error: false,
              message: 'Replay fixture run completed and wrote a local report.',
              run_id: parsed.run_id,
              out_dir: parsed.out_dir,
              summary: {
                events: parsed.events ?? 0,
                confirmed: parsed.confirmed ?? 0,
                ranked_wallets: parsed.ranked_wallets ?? 0,
                excluded_wallets: parsed.excluded_wallets ?? 0,
                warnings: parsed.warnings ?? [],
              },
            },
          })
        } catch {
          resolve({
            status: 200,
            body: {
              error: true,
              message: 'Could not parse khunt fixture run output as JSON.',
              stderr: stderr.slice(0, 2000),
            },
          })
        }
      },
    )
  })
}

export function khuntApiPlugin(projectRoot: string): Plugin {
  return {
    name: 'khunt-local-api',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        try {
          if (!req.url || !req.url.startsWith('/api/')) return next()
          const url = new URL(req.url, 'http://localhost')
          const parts = url.pathname.split('/').filter(Boolean) // ["api", ...]

          if (parts.length === 2 && parts[1] === 'runs') {
            return sendJson(res, 200, await listRuns(projectRoot))
          }

          if (parts.length === 2 && parts[1] === 'doctor') {
            const { status, body } = await runDoctor(projectRoot)
            return sendJson(res, status, body)
          }

          if (parts.length === 3 && parts[1] === 'actions' && parts[2] === 'run-fixture') {
            if (req.method !== 'POST') {
              return sendJson(res, 405, { error: true, message: 'method not allowed' })
            }
            const { status, body } = await runFixtureReport(projectRoot)
            return sendJson(res, status, body)
          }

          if (parts.length === 3 && parts[1] === 'runs') {
            const runId = decodeURIComponent(parts[2])
            const found = await findRun(projectRoot, runId)
            if (!found) return sendJson(res, 404, { error: true, message: 'run not found' })
            return sendJson(res, 200, await readRunDetail(found.dir, found.source, runId))
          }

          if (parts.length === 5 && parts[1] === 'runs' && parts[3] === 'evidence') {
            const runId = decodeURIComponent(parts[2])
            const wallet = decodeURIComponent(parts[4])
            if (!WALLET_RE.test(wallet)) {
              return sendJson(res, 400, { error: true, message: 'invalid wallet address' })
            }
            const found = await findRun(projectRoot, runId)
            if (!found) return sendJson(res, 404, { error: true, message: 'run not found' })
            const evidencePath = path.join(found.dir, 'evidence', `${wallet}.md`)
            if (!(await pathExists(evidencePath))) {
              return sendJson(res, 404, { error: true, message: 'no evidence file for this wallet' })
            }
            const markdown = await fs.readFile(evidencePath, 'utf8')
            return sendJson(res, 200, { wallet, markdown })
          }

          return sendJson(res, 404, { error: true, message: 'unknown API route' })
        } catch (e) {
          sendJson(res, 500, { error: true, message: e instanceof Error ? e.message : String(e) })
        }
      })
    },
  }
}
