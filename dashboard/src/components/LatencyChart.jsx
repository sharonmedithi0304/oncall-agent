import { Activity } from 'lucide-react'

export default function LatencyChart({
  samples,
  faultMarkerTs,
  fixMarkerTs,
  degraded,
  timeRange,
  online,
}) {
  const safe = Array.isArray(samples) ? samples : []
  const values = safe.map((s) => s.p95_ms)
  const w = 600
  const h = 150
  const padL = 42
  const padR = 14
  const padT = 14
  const padB = 22
  const plotW = w - padL - padR
  const plotH = h - padT - padB
  const maxVal = Math.max(...values, 600)

  const pts = safe.map((s, i) => {
    const x = safe.length < 2 ? padL + plotW / 2 : padL + (i / (safe.length - 1)) * plotW
    const y = padT + plotH - (Math.min(s.p95_ms, maxVal) / maxVal) * plotH
    return { x, y, ts: s.ts, val: s.p95_ms }
  })

  const line = pts.map((p) => `${p.x},${p.y}`).join(' ')
  const area =
    pts.length > 1
      ? `${pts[0].x},${padT + plotH} ${line} ${pts[pts.length - 1].x},${padT + plotH}`
      : ''

  const sloY = padT + plotH - (Math.min(500, maxVal) / maxVal) * plotH
  const strokeColor = degraded ? '#F87171' : '#2DD4BF'

  const findMarkerX = (markerTs) => {
    if (!markerTs || pts.length === 0) return null
    let bestIdx = 0
    let bestDiff = Infinity
    pts.forEach((p, idx) => {
      const diff = Math.abs(p.ts - markerTs)
      if (diff < bestDiff) {
        bestDiff = diff
        bestIdx = idx
      }
    })
    return pts[bestIdx].x
  }

  const faultX = findMarkerX(faultMarkerTs)
  const fixX = findMarkerX(fixMarkerTs)
  const latestVal = values.length ? values[values.length - 1] : null

  return (
    <div className="glass-card p-5 space-y-3">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2">
          <Activity size={16} className="text-[#2DD4BF]" />
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Live p95 Latency</h2>
        </div>
        <div className="flex items-center gap-3 text-xs">
          {faultX !== null && (
            <span className="flex items-center gap-1 text-[#F87171]">
              <span className="h-2 w-2 rounded-full bg-[#F87171]" /> Fault
            </span>
          )}
          {fixX !== null && (
            <span className="flex items-center gap-1 text-[#34D399]">
              <span className="h-2 w-2 rounded-full bg-[#34D399]" /> Fix
            </span>
          )}
          <span className="font-mono text-[#7FA8A8]">
            {online && latestVal !== null ? `${latestVal}ms` : '—'} · window {timeRange}
          </span>
        </div>
      </div>

      <div className="rounded-2xl bg-[#040D12]/65 border border-[#2DD4BF]/15 p-2">
        {pts.length < 2 ? (
          <div className="h-36 flex items-center justify-center text-xs text-[#7FA8A8]">
            {online ? 'Collecting live p95 samples…' : 'Service offline — no latency samples.'}
          </div>
        ) : (
          <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-36 overflow-visible">
            <defs>
              <linearGradient id="latencyAreaGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={strokeColor} stopOpacity="0.38" />
                <stop offset="100%" stopColor={strokeColor} stopOpacity="0.02" />
              </linearGradient>
            </defs>

            {/* SLO 500ms dashed threshold */}
            <line
              x1={padL}
              y1={sloY}
              x2={w - padR}
              y2={sloY}
              stroke="rgba(245, 183, 72, 0.45)"
              strokeDasharray="4 4"
            />
            <text x={padL - 6} y={sloY + 4} textAnchor="end" fill="#F5B748" fontSize="11" fontFamily="JetBrains Mono">
              500
            </text>
            <text x={padL - 6} y={padT + 8} textAnchor="end" fill="#7FA8A8" fontSize="11" fontFamily="JetBrains Mono">
              {maxVal}
            </text>
            <text x={padL - 6} y={padT + plotH} textAnchor="end" fill="#7FA8A8" fontSize="11" fontFamily="JetBrains Mono">
              0
            </text>

            {/* Area & Line */}
            <polygon points={area} fill="url(#latencyAreaGrad)" />
            <polyline
              points={line}
              fill="none"
              stroke={strokeColor}
              strokeWidth="2.5"
              strokeLinejoin="round"
            />

            {/* Fault marker */}
            {faultX !== null && (
              <g>
                <line x1={faultX} y1={padT} x2={faultX} y2={padT + plotH} stroke="#F87171" strokeWidth="1.8" strokeDasharray="3 3" />
                <text x={faultX} y={padT + plotH + 14} textAnchor="middle" fill="#F87171" fontSize="11" fontWeight="600">
                  Fault
                </text>
              </g>
            )}

            {/* Fix marker */}
            {fixX !== null && (
              <g>
                <line x1={fixX} y1={padT} x2={fixX} y2={padT + plotH} stroke="#34D399" strokeWidth="1.8" strokeDasharray="3 3" />
                <text x={fixX} y={padT + plotH + 14} textAnchor="middle" fill="#34D399" fontSize="11" fontWeight="600">
                  Fix
                </text>
              </g>
            )}
          </svg>
        )}
      </div>
    </div>
  )
}
