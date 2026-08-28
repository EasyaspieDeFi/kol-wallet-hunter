import { useEffect, useState } from 'react'
import { api } from './api'
import { ActionPanel } from './components/ActionPanel'
import { EventsTable } from './components/EventsTable'
import { Overview } from './components/Overview'
import { ProviderReadiness } from './components/ProviderReadiness'
import { RunSelector } from './components/RunSelector'
import { SafetyBanner } from './components/SafetyBanner'
import { WalletDetail } from './components/WalletDetail'
import { WalletRankings } from './components/WalletRankings'
import type { ActionRunResponse, RunDetail, RunSummary } from './types'

type Tab = 'overview' | 'events' | 'wallets' | 'readiness'

export default function App() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null)
  const [runId, setRunId] = useState<string | null>(null)
  const [detail, setDetail] = useState<RunDetail | null>(null)
  const [selectedWallet, setSelectedWallet] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('overview')
  const [error, setError] = useState<string | null>(null)
  const [actionRunning, setActionRunning] = useState(false)
  const [lastAction, setLastAction] = useState<ActionRunResponse | null>(null)

  const refreshRuns = async (preferredRunId?: string) => {
    const list = await api.listRuns()
    setRuns(list)
    if (preferredRunId) {
      setRunId(preferredRunId)
    } else if (!runId && list.length > 0) {
      setRunId(list[0].run_id)
    } else if (runId && !list.some((r) => r.run_id === runId)) {
      setRunId(list[0]?.run_id ?? null)
    }
  }

  const runFixture = async () => {
    setActionRunning(true)
    setError(null)
    try {
      const result = await api.runFixture()
      setLastAction(result)
      if (result.error) {
        setError(result.message)
      } else {
        await refreshRuns(result.run_id)
        setTab('overview')
      }
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e)
      setLastAction({ error: true, message })
      setError(message)
    } finally {
      setActionRunning(false)
    }
  }

  useEffect(() => {
    api
      .listRuns()
      .then((list) => {
        setRuns(list)
        if (list.length > 0) setRunId(list[0].run_id)
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
  }, [])

  useEffect(() => {
    if (!runId) return
    setSelectedWallet(null)
    api
      .getRun(runId)
      .then(setDetail)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
  }, [runId])

  return (
    <div className="app">
      <SafetyBanner />
      <header className="app-header">
        <h1>khunt dashboard</h1>
        {runs && runs.length > 0 && (
          <RunSelector runs={runs} selected={runId} onSelect={setRunId} />
        )}
      </header>

      {error && <div className="error-box">{error}</div>}

      <ActionPanel
        running={actionRunning}
        lastAction={lastAction}
        onRunFixture={runFixture}
        onRefresh={() => refreshRuns().catch((e) => setError(e instanceof Error ? e.message : String(e)))}
      />

      {runs && runs.length === 0 && (
        <div className="panel">
          <p>
            No runs found under <code>reports/</code> or <code>tests/fixtures/record-out/</code>.
            Click <strong>Generate demo report</strong> above to produce a local replay run, or run{' '}
            <code>khunt run --events events.yaml --out reports/ --cache-mode replay</code> manually.
          </p>
        </div>
      )}

      {runId && (
        <nav className="tabs">
          <button className={tab === 'overview' ? 'active' : ''} onClick={() => setTab('overview')}>
            Overview
          </button>
          <button className={tab === 'events' ? 'active' : ''} onClick={() => setTab('events')}>
            Events
          </button>
          <button className={tab === 'wallets' ? 'active' : ''} onClick={() => setTab('wallets')}>
            Wallet rankings
          </button>
          <button className={tab === 'readiness' ? 'active' : ''} onClick={() => setTab('readiness')}>
            Live readiness
          </button>
        </nav>
      )}

      {detail && tab === 'overview' && <Overview detail={detail} />}
      {detail && tab === 'events' && <EventsTable events={detail.events} />}
      {detail && tab === 'wallets' && (
        <div className="wallets-layout">
          <WalletRankings wallets={detail.wallets} selected={selectedWallet} onSelect={setSelectedWallet} />
          <WalletDetail runId={detail.run_id} wallet={selectedWallet} />
        </div>
      )}
      {tab === 'readiness' && <ProviderReadiness />}
    </div>
  )
}
