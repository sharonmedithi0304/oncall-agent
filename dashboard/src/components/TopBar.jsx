import { useState } from 'react'
import {
  Flame,
  RotateCcw,
  Layers,
  Clock,
  Send,
  Sparkles,
  DatabaseZap,
  Eraser,
} from 'lucide-react'
import { api } from '../api'

const FAULT_OPTIONS = [
  { id: 'pool_exhaustion', label: 'Pool Exhaustion' },
  { id: 'slow_query', label: 'Slow Query' },
  { id: 'bad_deploy', label: 'Bad Deploy (v3.8.3)' },
  { id: 'memory_leak', label: 'Memory Leak' },
  { id: 'downstream_timeout', label: 'Downstream Timeout' },
  { id: 'cache_disabled', label: 'Cache Disabled' },
  { id: 'disk_full', label: 'Disk Full' },
  { id: 'cert_expired', label: 'Expired TLS Certificate' },
  { id: 'rate_limited', label: 'Upstream Rate Limit (429)' },
  { id: 'discount_null', label: 'Code Bug: Discount Null' },
  { id: 'off_by_one', label: 'Code Bug: Off-By-One' },
  { id: 'key_error', label: 'Code Bug: Missing Key' },
]

export default function TopBar({
  st,
  services,
  selectedService,
  setSelectedService,
  timeRange,
  setTimeRange,
  selectedFault,
  setSelectedFault,
  onBreak,
  onReset,
  busy,
  integrations,
  onMemoryReset,
}) {
  const [memBusy, setMemBusy] = useState('')
  const telegramOk = Boolean(integrations?.telegram?.configured)
  const demoMode = Boolean(st?.demo_mode)

  const handleMemMode = async (modeType) => {
    setMemBusy(modeType)
    try {
      if (modeType === 'trained') await api.resetTrainedMemory()
      else await api.resetUntrainedMemory()
      if (onMemoryReset) onMemoryReset(modeType)
    } catch (err) {
      alert('Failed to update memory: ' + err.message)
    } finally {
      setMemBusy('')
    }
  }

  return (
    <header className="glass-card px-5 py-3.5 flex items-center justify-between flex-wrap gap-3 shrink-0">
      {/* Left: Title + DEMO MODE + Reasoning mode */}
      <div className="flex items-center gap-3 flex-wrap">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="text-lg font-bold tracking-tight text-[#E6FFFA]">
              Incident Command Center
            </h1>
            {demoMode && (
              <span
                className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#F5B748]/15 text-[#F5B748] border border-[#F5B748]/35 font-mono"
                title="Public demo mode: rate-limited writes, git push/PR disabled, auto-resets every 30m"
              >
                DEMO MODE
              </span>
            )}
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#2DD4BF]/10 border border-[#2DD4BF]/25 text-[#2DD4BF]">
              <Sparkles size={12} />
              {st?.mode === 'gemini' ? 'Gemini LLM' : 'Offline Heuristic'}
            </span>
          </div>
        </div>
      </div>

      {/* Right: Controls & Pills */}
      <div className="flex items-center gap-2.5 flex-wrap">
        {/* Service selector */}
        <div className="glass-soft rounded-xl px-3 py-1.5 flex items-center gap-2 text-xs">
          <Layers size={14} className="text-[#2DD4BF]" />
          <span className="text-[#7FA8A8]">Service:</span>
          <select
            aria-label="Service selector"
            value={selectedService}
            onChange={(e) => setSelectedService(e.target.value)}
            className="bg-transparent text-[#E6FFFA] font-mono font-medium focus:outline-none cursor-pointer"
          >
            <option value="all" className="bg-[#061820] text-[#E6FFFA]">
              All Services
            </option>
            {services.map((s) => (
              <option key={s.name} value={s.name} className="bg-[#061820] text-[#E6FFFA]">
                {s.name} ({s.risk_tier})
              </option>
            ))}
          </select>
        </div>

        {/* Time range */}
        <div className="glass-soft rounded-xl px-3 py-1.5 flex items-center gap-2 text-xs">
          <Clock size={14} className="text-[#22D3EE]" />
          <select
            aria-label="Time range"
            value={timeRange}
            onChange={(e) => setTimeRange(e.target.value)}
            className="bg-transparent text-[#E6FFFA] font-mono font-medium focus:outline-none cursor-pointer"
          >
            <option value="30s" className="bg-[#061820] text-[#E6FFFA]">
              Last 30s
            </option>
            <option value="15m" className="bg-[#061820] text-[#E6FFFA]">
              Last 15m
            </option>
            <option value="1h" className="bg-[#061820] text-[#E6FFFA]">
              Last 1h
            </option>
          </select>
        </div>

        {/* Telegram status pill */}
        <span
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium border ${
            telegramOk
              ? 'bg-[#34D399]/10 border-[#34D399]/35 text-[#34D399]'
              : 'glass-soft text-[#7FA8A8]'
          }`}
          title={telegramOk ? '2-way Telegram approval active' : 'TELEGRAM_BOT_TOKEN not configured'}
        >
          <Send size={13} />
          {telegramOk ? 'Telegram connected' : 'Telegram offline'}
        </span>

        {/* Demo mode memory toggles */}
        {demoMode && (
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => handleMemMode('trained')}
              disabled={!!memBusy || !!busy}
              className="px-2.5 py-1.5 rounded-xl text-xs font-medium bg-[#2DD4BF]/10 hover:bg-[#2DD4BF]/20 border border-[#2DD4BF]/30 text-[#2DD4BF] transition flex items-center gap-1 disabled:opacity-40"
              title="Load pre-trained seeded incident memory"
            >
              <DatabaseZap size={13} />
              {memBusy === 'trained' ? 'Loading…' : 'Trained'}
            </button>
            <button
              onClick={() => handleMemMode('untrained')}
              disabled={!!memBusy || !!busy}
              className="px-2.5 py-1.5 rounded-xl text-xs font-medium bg-[#F5B748]/10 hover:bg-[#F5B748]/20 border border-[#F5B748]/30 text-[#F5B748] transition flex items-center gap-1 disabled:opacity-40"
              title="Empty incident memory"
            >
              <Eraser size={13} />
              {memBusy === 'untrained' ? 'Clearing…' : 'Untrained'}
            </button>
          </div>
        )}

        {/* Reset */}
        <button
          onClick={onReset}
          disabled={!st?.online || !!busy}
          className="px-3.5 py-1.5 rounded-xl glass-soft text-xs font-semibold text-[#E6FFFA] hover:border-[#2DD4BF]/40 transition flex items-center gap-1.5 disabled:opacity-40"
        >
          <RotateCcw size={13} /> Reset
        </button>

        {/* Fault picker + Break checkout */}
        <div className="flex items-center gap-1.5 glass-soft rounded-xl p-1">
          <select
            aria-label="Fault type"
            value={selectedFault}
            onChange={(e) => setSelectedFault(e.target.value)}
            disabled={!st?.online || !!busy}
            className="bg-transparent text-xs text-[#E6FFFA] px-2.5 py-1 focus:outline-none cursor-pointer"
          >
            {FAULT_OPTIONS.map((f) => (
              <option key={f.id} value={f.id} className="bg-[#061820] text-[#E6FFFA]">
                {f.label}
              </option>
            ))}
          </select>

          <button
            onClick={onBreak}
            disabled={!st?.online || !!busy}
            className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-[#F87171] to-[#F5B748] text-[#040D12] text-xs font-bold hover:brightness-110 transition flex items-center gap-1.5 disabled:opacity-40 shadow-[0_0_16px_rgba(248,113,113,0.35)]"
          >
            <Flame size={14} />
            {busy === 'break' ? 'Breaking…' : 'Break checkout'}
          </button>
        </div>
      </div>
    </header>
  )
}
