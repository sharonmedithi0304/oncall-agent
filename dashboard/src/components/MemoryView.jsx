import { motion } from 'framer-motion'
import { Trash2, CheckCircle2, XCircle, BrainCircuit } from 'lucide-react'
import CountUp from './CountUp'

const ACTION_LABEL = {
  rollback_config: 'Roll back config',
  scale_pool: 'Scale DB pool',
  restart_service: 'Restart service',
  add_index: 'Add DB index',
  rollback_deploy: 'Roll back deploy',
  enable_circuit_breaker: 'Enable circuit breaker',
  enable_cache: 'Enable cache',
  free_disk_space: 'Free disk space',
  rotate_certificate: 'Rotate certificate',
  enable_request_backoff: 'Enable request backoff',
  codefix: 'Source code patch',
}

export default function MemoryView({ items, onClear }) {
  const safeItems = Array.isArray(items) ? items : []
  const worked = safeItems.filter((m) => m.worked).length
  const failed = safeItems.length - worked

  return (
    <div className="space-y-6 pb-10">
      <div className="flex items-end justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#E6FFFA] flex items-center gap-2.5">
            <BrainCircuit className="text-[#2DD4BF]" size={26} /> Agent Memory
          </h1>
          <p className="text-sm text-[#7FA8A8] mt-1">
            Every incident the agent has handled. Failed fixes are never repeated.
          </p>
        </div>
        <button
          onClick={onClear}
          className="flex items-center gap-2 px-4 py-2 rounded-xl glass-soft text-xs font-semibold text-[#E6FFFA] hover:border-[#F87171]/40 hover:text-[#F87171] transition"
        >
          <Trash2 size={14} /> Clear memory
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {[
          { label: 'Incidents stored', val: safeItems.length, color: '#22D3EE' },
          { label: 'Fixes that worked', val: worked, color: '#34D399' },
          { label: 'Fixes that failed', val: failed, color: '#F87171' },
        ].map((card, idx) => (
          <motion.div
            key={card.label}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: idx * 0.04 }}
            className="glass-card p-5"
          >
            <p className="text-xs uppercase tracking-wider text-[#7FA8A8]">{card.label}</p>
            <p className="text-3xl font-bold mt-1.5" style={{ color: card.color }}>
              <CountUp value={card.val} />
            </p>
          </motion.div>
        ))}
      </div>

      {safeItems.length === 0 ? (
        <div className="glass-card p-10 text-center text-sm text-[#7FA8A8]">
          <BrainCircuit className="mx-auto mb-3 text-[#2DD4BF]/40" size={36} />
          Nothing remembered yet. Resolve an incident or load trained memory to inspect stored lessons.
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3.5">
          {[...safeItems].reverse().map((m, i) => (
            <motion.div
              key={(m.ts || i) + '-' + i}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: Math.min(i * 0.04, 0.36) }}
              className={`glass-card p-5 flex items-start gap-3.5 ${
                m.worked ? '' : 'border-[#F87171]/30'
              }`}
            >
              {m.worked ? (
                <CheckCircle2 className="text-[#34D399] shrink-0 mt-0.5" size={18} />
              ) : (
                <XCircle className="text-[#F87171] shrink-0 mt-0.5" size={18} />
              )}

              <div className="flex-1 min-w-0 space-y-1.5">
                <div className="flex items-center gap-2 flex-wrap">
                  <p className="font-semibold text-sm text-[#E6FFFA]">
                    {ACTION_LABEL[m.action] || m.action}
                  </p>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-xs font-bold border ${
                      m.worked
                        ? 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]'
                        : 'bg-[#F87171]/20 border-[#F87171]/50 text-[#F87171]'
                    }`}
                  >
                    {m.worked ? 'WORKED' : 'FAILED'}
                  </span>
                  {m.source === 'seeded' && (
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#F5B748]/15 border border-[#F5B748]/35 text-[#F5B748]">
                      seeded history
                    </span>
                  )}
                </div>

                <p className="text-xs text-[#7FA8A8] leading-snug line-clamp-2">
                  {m.root_cause || m.signature}
                </p>

                <div className="flex items-center justify-between gap-2 flex-wrap pt-1 text-xs font-mono text-[#7FA8A8]">
                  <span>
                    p95 {m.before?.p95_ms ?? '—'}ms → {m.after?.p95_ms ?? '—'}ms
                  </span>
                  <span>
                    {m.memory_on ? 'Memory ON' : 'Memory OFF'}
                    {m.wrong_attempts ? ` · ${m.wrong_attempts} wrong` : ''} ·{' '}
                    {m.ts ? new Date(m.ts * 1000).toLocaleTimeString() : '—'}
                  </span>
                </div>
              </div>
            </motion.div>
          ))}
        </div>
      )}
    </div>
  )
}
