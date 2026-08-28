export interface RunSummary {
  run_id: string
  source: 'reports' | 'fixture'
  started_at: string | null
}

export interface RunJson {
  cache: { by_provider: Record<string, unknown>; hits: number; misses: number; writes: number }
  cache_mode: string
  config_hash: string
  cost_usd: number
  events: { confirmed: number; supplied: number }
  network_calls: number
  providers: Record<string, string[]>
  run_id: string
  started_at: string
  wallets: { excluded: number; ranked: number }
  warnings: string[]
}

export interface WalletRow {
  rank: string
  wallet: string
  score: string
  wallet_class: string
  cluster_id: string
  cluster_size: string
  n_events: string
  base_rate_denom: string
  precision_raw: string
  precision_shrunk: string
  median_lead_pump_s: string
  median_lead_mention_s: string
  median_roi: string
  roi_iqr: string
  capture_ratio: string
  copy_pnl_usd: string
  copy_win_rate: string
  copy_max_dd: string
  lag_survival: string
  not_copyable: string
  event_ids: string
}

export interface EventRow {
  event_id: string
  mint: string
  status: string
  kol: string
  mention_ts: string
  pump_start_ts: string
  pump_peak_ts: string
  anchor_ts: string
  peak_mult: string
  window_vol_usd: string
  buyer_count: string
  reject_reason: string
  resolve_confidence: string
  resolve_method: string
}

export interface RunDetail {
  run_id: string
  source: string
  run: RunJson | null
  wallets: WalletRow[]
  events: EventRow[]
  report_md: string | null
  evidence_wallets: string[]
}

export interface LiveReadinessRow {
  capability: string
  chain: string[]
  ready: boolean
  ready_with: string | null
  blocked: string[]
  unblocked_by: string[]
}

export interface DoctorPayload {
  cache_mode: string
  config: string
  config_hash: string
  key_presence: Record<string, boolean>
  providers: {
    provider: string
    env: string
    key_present: boolean
    available: boolean
    capabilities: string[]
    contract: string | null
    contract_verified_live: boolean
  }[]
  missing_keys: string[]
  live_readiness: LiveReadinessRow[]
  live_go: boolean
  live_blocked_by: string[]
}

export type DoctorResponse =
  | { error: false; doctor: DoctorPayload }
  | { error: true; message: string; stderr?: string }

export type ActionRunResponse =
  | {
      error: false
      message: string
      run_id: string
      out_dir: string
      summary: {
        events: number
        confirmed: number
        ranked_wallets: number
        excluded_wallets: number
        warnings: string[]
      }
    }
  | { error: true; message: string; stderr?: string }
