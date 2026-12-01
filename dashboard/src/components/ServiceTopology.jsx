import { motion, AnimatePresence } from 'framer-motion'
import { Network, CheckCircle2 } from 'lucide-react'

function inferFaultNode(st, incident, evidence) {
  const degraded = Boolean(st?.fault || (st?.errors || 0) > 0 || (st?.p95_ms || 0) > 500)
  if (!degraded) return null

  const activeFault = (st?.active_faults && st.active_faults[0]) || ''
  const errClass = (evidence?.error_class || '').toLowerCase()
  const incTitle = (incident?.title || '').toLowerCase()
  const sig = (incident?.signature || '').toLowerCase()
  const blob = `${activeFault} ${errClass} ${incTitle} ${sig}`

  if (blob.includes('pool') || blob.includes('slow_query') || blob.includes('slow query')) {
    return 'db'
  }
  if (blob.includes('cache')) {
    return 'cache'
  }
  if (blob.includes('downstream') || blob.includes('payment-gateway') || blob.includes('payments')) {
    return 'payments'
  }
  return 'checkout'
}

const NODES = [
  { id: 'client', label: 'Client', short: 'CLI', x: 64, y: 78 },
  { id: 'checkout', label: 'Checkout API', short: 'API', x: 215, y: 78 },
  { id: 'db', label: 'DB pool', short: 'DB', x: 395, y: 32 },
  { id: 'cache', label: 'Cache', short: 'MEM', x: 395, y: 124 },
  { id: 'payments', label: 'Payments', short: 'PAY', x: 565, y: 78 },
]

const EDGES = [
  ['client', 'checkout'],
  ['checkout', 'db'],
  ['checkout', 'cache'],
  ['checkout', 'payments'],
]

export default function ServiceTopology({ st, incident, evidence, recoveredFlash }) {
  const online = Boolean(st?.online)
  const faultyNode = online ? inferFaultNode(st, incident, evidence) : null
  const isRecovered = Boolean(recoveredFlash)

  const nodeMap = Object.fromEntries(NODES.map((n) => [n.id, n]))

  const isEdgeFaulty = (from, to) => {
    if (!faultyNode) return false
    if (faultyNode === 'checkout') return from === 'client' && to === 'checkout'
    return (from === 'client' && to === 'checkout') || to === faultyNode
  }

  return (
    <div className="glass-card p-5 space-y-3 relative overflow-hidden">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <Network size={16} className="text-[#2DD4BF]" />
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Service Topology</h2>
        </div>

        <div className="flex items-center gap-2">
          <AnimatePresence>
            {isRecovered && (
              <motion.span
                initial={{ opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0 }}
                className="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-xs font-bold bg-[#34D399]/20 border border-[#34D399]/50 text-[#34D399] shadow-[0_0_20px_rgba(52,211,153,0.45)]"
              >
                <CheckCircle2 size={13} /> RECOVERED
              </motion.span>
            )}
          </AnimatePresence>
          {!isRecovered && (
            <span
              className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                !online
                  ? 'glass-soft text-[#7FA8A8]'
                  : faultyNode
                  ? 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]'
                  : 'bg-[#2DD4BF]/15 border-[#2DD4BF]/35 text-[#2DD4BF]'
              }`}
            >
              {!online ? 'Offline' : faultyNode ? `Fault: ${nodeMap[faultyNode]?.label}` : 'All paths healthy'}
            </span>
          )}
        </div>
      </div>

      <div className="rounded-2xl bg-[#040D12]/65 border border-[#2DD4BF]/15 p-3">
        <svg viewBox="0 0 640 182" className="w-full h-44">
          {/* Edges connecting node borders */}
          {EDGES.map(([a, b]) => {
            const n1 = nodeMap[a]
            const n2 = nodeMap[b]
            const x1 = n1.x + 28
            const y1 = n1.y
            const x2 = n2.x - 28
            const y2 = n2.y
            const hot = isEdgeFaulty(a, b)
            const stroke = !online
              ? 'rgba(127,168,168,0.25)'
              : isRecovered
              ? '#34D399'
              : hot
              ? '#F87171'
              : 'rgba(45,212,191,0.45)'

            return (
              <g key={`${a}-${b}`}>
                <line
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  stroke={stroke}
                  strokeWidth={hot ? 2.8 : 2}
                  strokeDasharray={hot ? '6 5' : undefined}
                >
                  {hot && (
                    <animate
                      attributeName="stroke-dashoffset"
                      from="22"
                      to="0"
                      dur="0.8s"
                      repeatCount="indefinite"
                    />
                  )}
                </line>
                {online && (
                  <circle r={hot ? 4 : 3} fill={isRecovered ? '#34D399' : hot ? '#F87171' : '#22D3EE'}>
                    <animateMotion
                      dur={hot ? '0.9s' : '2.2s'}
                      repeatCount="indefinite"
                      path={`M ${x1} ${y1} L ${x2} ${y2}`}
                    />
                  </circle>
                )}
              </g>
            )
          })}

          {/* Nodes + Labels cleanly positioned BELOW each node */}
          {NODES.map((node) => {
            const isFault = online && faultyNode === node.id && !isRecovered
            const fill = !online
              ? 'rgba(10,30,36,0.9)'
              : isRecovered
              ? 'rgba(52,211,153,0.18)'
              : isFault
              ? 'rgba(248,113,113,0.22)'
              : 'rgba(45,212,191,0.14)'
            const border = !online
              ? 'rgba(127,168,168,0.35)'
              : isRecovered
              ? '#34D399'
              : isFault
              ? '#F87171'
              : '#2DD4BF'
            const textColor = !online ? '#7FA8A8' : isRecovered ? '#34D399' : isFault ? '#F87171' : '#E6FFFA'

            return (
              <g key={node.id}>
                {isFault && (
                  <rect
                    x={node.x - 30}
                    y={node.y - 20}
                    width="60"
                    height="40"
                    rx="14"
                    fill="none"
                    stroke="#F87171"
                    strokeWidth="2"
                    opacity="0.7"
                  >
                    <animate attributeName="opacity" values="0.9;0.15;0.9" dur="1.1s" repeatCount="indefinite" />
                  </rect>
                )}
                <rect
                  x={node.x - 26}
                  y={node.y - 16}
                  width="52"
                  height="32"
                  rx="11"
                  fill={fill}
                  stroke={border}
                  strokeWidth="1.8"
                />
                <text
                  x={node.x}
                  y={node.y + 4}
                  textAnchor="middle"
                  fill={textColor}
                  fontSize="12"
                  fontWeight="700"
                  fontFamily="JetBrains Mono, monospace"
                >
                  {node.short}
                </text>
                <text
                  x={node.x}
                  y={node.y + 34}
                  textAnchor="middle"
                  fill={textColor}
                  fontSize="12"
                  fontWeight="600"
                  fontFamily="Inter, system-ui, sans-serif"
                >
                  {node.label}
                </text>
              </g>
            )
          })}
        </svg>
      </div>
    </div>
  )
}
