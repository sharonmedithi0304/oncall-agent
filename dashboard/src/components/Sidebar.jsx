import { useState } from 'react'
import {
  Siren,
  BrainCircuit,
  BarChart3,
  TrendingUp,
  ShieldCheck,
  Plug,
  Wifi,
  WifiOff,
  RotateCcw,
} from 'lucide-react'
import { api } from '../api'

const NAV_ITEMS = [
  { id: 'overview', label: 'Incidents', icon: Siren },
  { id: 'memory', label: 'Memory', icon: BrainCircuit },
  { id: 'benchmark', label: 'Benchmark', icon: BarChart3 },
  { id: 'business_impact', label: 'Impact', icon: TrendingUp },
  { id: 'audit_policy', label: 'Audit', icon: ShieldCheck },
  { id: 'integrations', label: 'Integrations', icon: Plug },
]

export default function Sidebar({ tab, setTab, online, mode, onResetDemoData }) {
  const [resetting, setResetting] = useState(false)

  const handleResetDemoData = async () => {
    if (!window.confirm('Reset all demo data (audit log, memory, incidents, ingested logs)?')) return
    setResetting(true)
    try {
      await api.resetDemoData()
      if (onResetDemoData) onResetDemoData()
    } catch (err) {
      alert('Failed to reset demo data: ' + err.message)
    } finally {
      setResetting(false)
    }
  }

  return (
    <aside className="glass-card w-[88px] shrink-0 py-4 px-2 flex flex-col items-center h-full min-h-0">
      {/* Brand mark */}
      <button
        onClick={() => setTab('overview')}
        title="OnCall AI — Incident Command Center"
        className="h-12 w-12 rounded-2xl bg-gradient-to-br from-[#2DD4BF] to-[#22D3EE] text-[#040D12] flex items-center justify-center shadow-[0_0_24px_rgba(45,212,191,0.45)] mb-5 hover:brightness-110 transition"
      >
        <Siren size={22} strokeWidth={2.3} />
      </button>

      {/* Navigation */}
      <nav className="flex-1 w-full flex flex-col items-center gap-2 overflow-y-auto py-1">
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
          const active = tab === id
          return (
            <button
              key={id}
              onClick={() => setTab(id)}
              title={label}
              className={`group relative w-full py-2.5 px-1 rounded-2xl flex flex-col items-center justify-center gap-1 transition ${
                active
                  ? 'bg-[#2DD4BF]/15 text-[#2DD4BF] border border-[#2DD4BF]/45 shadow-[0_0_20px_rgba(45,212,191,0.22)]'
                  : 'text-[#7FA8A8] hover:text-[#E6FFFA] hover:bg-white/[0.04] border border-transparent'
              }`}
            >
              {active && (
                <span className="absolute left-0 top-2.5 bottom-2.5 w-1 rounded-r-full bg-[#2DD4BF] shadow-[0_0_10px_#2DD4BF]" />
              )}
              <Icon size={20} />
              <span className="text-xs font-medium leading-tight tracking-tight">{label}</span>
            </button>
          )
        })}
      </nav>

      {/* Bottom status + reset */}
      <div className="w-full pt-3 border-t border-[#2DD4BF]/15 flex flex-col items-center gap-2.5">
        <div
          title={
            online
              ? `Service connected · Reasoning: ${mode === 'gemini' ? 'Gemini LLM' : 'Offline heuristic'}`
              : 'Service offline'
          }
          className={`w-full py-2 px-1 rounded-xl flex flex-col items-center gap-1 text-xs border ${
            online
              ? 'bg-[#34D399]/10 border-[#34D399]/30 text-[#34D399]'
              : 'bg-[#F87171]/10 border-[#F87171]/30 text-[#F87171]'
          }`}
        >
          {online ? <Wifi size={15} /> : <WifiOff size={15} />}
          <span className="font-mono text-xs">{online ? 'LIVE' : 'OFF'}</span>
        </div>

        <button
          onClick={handleResetDemoData}
          disabled={resetting}
          title="Reset demo data (audit, memory, incidents)"
          className="w-full py-2 px-1 rounded-xl flex flex-col items-center gap-1 text-xs text-[#F87171] bg-[#F87171]/10 hover:bg-[#F87171]/20 border border-[#F87171]/25 transition disabled:opacity-40"
        >
          <RotateCcw size={14} className={resetting ? 'animate-spin' : ''} />
          <span className="text-xs font-medium">Clear</span>
        </button>
      </div>
    </aside>
  )
}
