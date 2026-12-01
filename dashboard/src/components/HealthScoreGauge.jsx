import { Activity } from 'lucide-react'
import CountUp from './CountUp'

export function computeHealthScore(st, activeIncidentsCount) {
  if (!st?.online) return null
  const p95 = Number(st.p95_ms) || 0
  const errors = Number(st.errors) || 0
  const p95Penalty = p95 > 200 ? Math.min(45, Math.round(((p95 - 150) / 1500) * 45)) : 0
  const errorPenalty = Math.min(35, errors * 5)
  const activePenalty = Math.min(20, activeIncidentsCount * 10 + (st.fault ? 10 : 0))
  return Math.max(0, Math.min(100, 100 - p95Penalty - errorPenalty - activePenalty))
}

export default function HealthScoreGauge({ st, incidents }) {
  const safeIncidents = Array.isArray(incidents) ? incidents : []
  const activeCount = safeIncidents.filter(
    (i) =>
      ['OPEN', 'APPROVED', 'APPLIED'].includes(i.state) ||
      ['detected', 'codefix_proposed'].includes(i.status)
  ).length

  const pendingApprovals = safeIncidents.filter(
    (i) =>
      (['OPEN'].includes(i.state) || ['detected', 'codefix_proposed'].includes(i.status)) &&
      (i.policy_decision?.decision === 'NEEDS_APPROVAL' || !i.policy_decision)
  ).length

  const resolvedTimes = safeIncidents
    .filter((i) => i.state === 'VERIFIED' || i.status === 'VERIFIED')
    .map((i) => {
      if (typeof i.fix_result?.seconds_to_resolve === 'number') {
        return i.fix_result.seconds_to_resolve
      }
      if (typeof i.resolved_at === 'number' && typeof i.started_at === 'number' && i.resolved_at >= i.started_at) {
        return Number((i.resolved_at - i.started_at).toFixed(2))
      }
      return null
    })
    .filter((v) => v !== null)

  const avgResolveSec =
    resolvedTimes.length > 0
      ? Number((resolvedTimes.reduce((a, b) => a + b, 0) / resolvedTimes.length).toFixed(2))
      : null

  const terminalCount = safeIncidents.filter((i) =>
    ['VERIFIED', 'ROLLED_BACK'].includes(i.state) || ['VERIFIED', 'rolled_back', 'failed'].includes(i.status)
  ).length
  const verifiedCount = safeIncidents.filter(
    (i) => i.state === 'VERIFIED' || i.status === 'VERIFIED'
  ).length
  const successRate =
    terminalCount > 0 ? Math.round((verifiedCount / terminalCount) * 100) : null

  const score = computeHealthScore(st, activeCount)
  const statusLabel =
    score === null ? 'Offline' : score >= 80 ? 'Excellent' : score >= 50 ? 'Degraded' : 'Critical'
  const statusColor =
    score === null
      ? '#7FA8A8'
      : score >= 80
      ? '#2DD4BF'
      : score >= 50
      ? '#F5B748'
      : '#F87171'

  // Semicircle arc length (r = 76 -> pi * 76 ≈ 238.76)
  const radius = 76
  const arcLen = Math.PI * radius
  const dashOffset = score === null ? arcLen : arcLen - (arcLen * score) / 100

  return (
    <div className="glass-card p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity size={16} className="text-[#2DD4BF]" />
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Incident Health Score</h2>
        </div>
        <span
          className="px-2.5 py-0.5 rounded-full text-xs font-semibold border"
          style={{
            color: statusColor,
            borderColor: `${statusColor}55`,
            backgroundColor: `${statusColor}18`,
          }}
        >
          {statusLabel}
        </span>
      </div>

      {/* Semicircle SVG Gauge */}
      <div className="flex flex-col items-center pt-1">
        <svg viewBox="0 0 200 112" className="w-48 h-28 overflow-visible">
          <defs>
            <linearGradient id="healthGaugeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#F87171" />
              <stop offset="50%" stopColor="#F5B748" />
              <stop offset="100%" stopColor="#2DD4BF" />
            </linearGradient>
          </defs>
          {/* Background track */}
          <path
            d="M 24 96 A 76 76 0 0 1 176 96"
            fill="none"
            stroke="rgba(127, 168, 168, 0.18)"
            strokeWidth="14"
            strokeLinecap="round"
          />
          {/* Active arc */}
          <path
            d="M 24 96 A 76 76 0 0 1 176 96"
            fill="none"
            stroke="url(#healthGaugeGrad)"
            strokeWidth="14"
            strokeLinecap="round"
            strokeDasharray={arcLen}
            strokeDashoffset={dashOffset}
            style={{ transition: 'stroke-dashoffset 0.6s ease' }}
          />
        </svg>
        <div className="-mt-12 text-center">
          <div className="text-4xl font-bold tracking-tight" style={{ color: statusColor }}>
            <CountUp value={score} />
          </div>
          <p className="text-xs text-[#7FA8A8] mt-0.5">
            {st?.online ? `p95 ${st.p95_ms}ms · ${st.errors} err` : 'Waiting for telemetry'}
          </p>
        </div>
      </div>

      {/* 4 real sub-metrics */}
      <div className="grid grid-cols-2 gap-2.5 pt-2 border-t border-[#2DD4BF]/15 text-xs">
        <div className="glass-soft rounded-xl p-2.5">
          <p className="text-[#7FA8A8]">Active incidents</p>
          <p className="text-base font-bold text-[#E6FFFA] mt-0.5 font-mono">
            {st?.online ? <CountUp value={activeCount} /> : '—'}
          </p>
        </div>
        <div className="glass-soft rounded-xl p-2.5">
          <p className="text-[#7FA8A8]">Pending approvals</p>
          <p className="text-base font-bold text-[#F5B748] mt-0.5 font-mono">
            {st?.online ? <CountUp value={pendingApprovals} /> : '—'}
          </p>
        </div>
        <div className="glass-soft rounded-xl p-2.5">
          <p className="text-[#7FA8A8]">Avg time to resolve</p>
          <p className="text-base font-bold text-[#2DD4BF] mt-0.5 font-mono">
            {avgResolveSec !== null ? <CountUp value={avgResolveSec} decimals={2} suffix="s" /> : '—'}
          </p>
        </div>
        <div className="glass-soft rounded-xl p-2.5">
          <p className="text-[#7FA8A8]">Fix success rate</p>
          <p className="text-base font-bold text-[#34D399] mt-0.5 font-mono">
            {successRate !== null ? <CountUp value={successRate} suffix="%" /> : '—'}
          </p>
        </div>
      </div>
    </div>
  )
}
