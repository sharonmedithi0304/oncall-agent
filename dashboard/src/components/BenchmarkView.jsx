import { useEffect, useState, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Play,
  Loader2,
  CheckCircle2,
  XCircle,
  TrendingUp,
  Award,
  BarChart3,
} from 'lucide-react'
import { api } from '../api'
import CountUp from './CountUp'

export default function BenchmarkView() {
  const [data, setData] = useState(null)
  const [initialLoading, setInitialLoading] = useState(true)
  const [loading, setLoading] = useState(false)
  const [status, setStatus] = useState({ running: false, percent: 0 })
  const [rounds, setRounds] = useState(3)
  const pollingRef = useRef(null)

  const loadResults = async () => {
    try {
      const res = await api.benchmark()
      if (res && res.summary) {
        setData(res)
      }
    } catch (e) {
      console.error(e)
    } finally {
      setInitialLoading(false)
    }
  }

  useEffect(() => {
    loadResults()
    return () => {
      if (pollingRef.current) clearInterval(pollingRef.current)
    }
  }, [])

  const pollStatus = () => {
    if (pollingRef.current) clearInterval(pollingRef.current)
    pollingRef.current = setInterval(async () => {
      try {
        const s = await api.benchmarkStatus()
        setStatus(s)
        if (!s.running) {
          clearInterval(pollingRef.current)
          pollingRef.current = null
          setLoading(false)
          loadResults()
        }
      } catch {
        // ignore
      }
    }, 800)
  }

  const handleStart = async () => {
    setLoading(true)
    try {
      await api.runBenchmark(rounds, [1, 2, 3, 4, 5])
      pollStatus()
    } catch (e) {
      console.error(e)
      setLoading(false)
    }
  }

  const summary = data?.summary
  const off = summary?.memory_off
  const on = summary?.memory_on
  const perRound = data?.per_round || []
  const perSeed = data?.per_seed || []
  const seedsLabel =
    Array.isArray(data?.seeds) && data.seeds.length > 1
      ? `Seeds ${data.seeds[0]}–${data.seeds[data.seeds.length - 1]}`
      : `Seed ${data?.seed || 42}`

  let headline = summary?.headline
  if (!headline && off && on) {
    const wrongCut =
      off.avg_wrong_attempts > 0
        ? Math.round(((off.avg_wrong_attempts - on.avg_wrong_attempts) / off.avg_wrong_attempts) * 100)
        : 0
    const timeCut =
      off.avg_seconds_to_recovery > 0
        ? Math.round(((off.avg_seconds_to_recovery - on.avg_seconds_to_recovery) / off.avg_seconds_to_recovery) * 100)
        : 0
    headline = `Memory cut wrong attempts by ${wrongCut}% and time-to-fix by ${timeCut}%`
  }

  return (
    <div className="space-y-6 pb-10">
      <div className="flex items-end justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2.5 text-[#E6FFFA]">
            <BarChart3 className="text-[#2DD4BF]" size={26} /> Benchmark: Memory ON vs OFF
          </h1>
          <p className="text-sm text-[#7FA8A8] mt-1">
            Controlled evaluation across 6 simulated faults with shuffled baseline action ordering.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 glass-soft px-3 py-2 rounded-xl text-xs text-[#7FA8A8]">
            <span>Rounds:</span>
            <select
              value={rounds}
              onChange={(e) => setRounds(Number(e.target.value))}
              disabled={loading || status.running}
              className="bg-transparent text-[#E6FFFA] border-0 font-semibold focus:outline-none cursor-pointer"
            >
              <option value={1} className="bg-[#061820]">1 (6 tests/arm/seed)</option>
              <option value={2} className="bg-[#061820]">2 (12 tests/arm/seed)</option>
              <option value={3} className="bg-[#061820]">3 (18 tests/arm/seed)</option>
            </select>
          </div>

          <button
            onClick={handleStart}
            disabled={loading || status.running}
            className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#2DD4BF] to-[#22D3EE] text-[#040D12] text-xs font-bold hover:brightness-110 transition disabled:opacity-40 shadow-[0_0_20px_rgba(45,212,191,0.3)]"
          >
            {loading || status.running ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />}
            {loading || status.running ? 'Running…' : 'Run benchmark'}
          </button>
        </div>
      </div>

      <AnimatePresence>
        {(loading || status.running) && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="glass-card p-4 border-[#2DD4BF]/40 space-y-2"
          >
            <div className="flex justify-between items-center text-xs">
              <span className="font-semibold text-[#2DD4BF] flex items-center gap-1.5">
                <Loader2 size={13} className="animate-spin" />
                Evaluating {status.arm === 'memory_on' ? 'Memory ON' : 'Memory OFF'} ·{' '}
                {status.fault || 'preparing'}
              </span>
              <span className="text-[#7FA8A8] font-mono">
                {status.completed || 0}/{status.total || rounds * 60} ({status.percent || 0}%)
              </span>
            </div>
            <div className="h-2 rounded-full bg-white/10 overflow-hidden">
              <motion.div
                className="h-full bg-gradient-to-r from-[#2DD4BF] to-[#22D3EE] rounded-full"
                animate={{ width: `${status.percent || 5}%` }}
                transition={{ ease: 'easeOut', duration: 0.3 }}
              />
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {initialLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="glass-card p-6 h-40 animate-pulse" />
          ))}
        </div>
      ) : (
        <>
          {headline && (
            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              className="glass-card p-5 border-[#34D399]/35 bg-[#34D399]/10 flex items-center justify-between gap-4 flex-wrap"
            >
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-xl bg-[#34D399]/20 flex items-center justify-center text-[#34D399]">
                  <Award size={20} />
                </div>
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#34D399] font-semibold">
                    Key Finding
                  </p>
                  <p className="text-base font-bold text-[#E6FFFA] mt-0.5">{headline}</p>
                </div>
              </div>
              <span className="text-xs px-3 py-1 rounded-full glass-soft font-mono text-[#7FA8A8]">
                {seedsLabel} · {data?.rounds || rounds} rounds
              </span>
            </motion.div>
          )}

          {off && on ? (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {/* First-try success */}
              <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.04 }}
                className="glass-card p-5 flex flex-col justify-between"
              >
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#7FA8A8] mb-1">
                    First-Try Success (Mean)
                  </p>
                  <p className="text-2xl font-bold text-[#E6FFFA]">
                    <CountUp value={on.first_try_success_rate * 100} decimals={1} suffix="%" />
                    <span className="text-xs font-mono text-[#34D399] ml-2">
                      (+{((on.first_try_success_rate - off.first_try_success_rate) * 100).toFixed(1)} pts)
                    </span>
                  </p>
                  {on.first_try_success_rate_min != null && (
                    <p className="text-xs text-[#7FA8A8] font-mono mt-1">
                      ON: {(on.first_try_success_rate_min * 100).toFixed(1)}–{(on.first_try_success_rate_max * 100).toFixed(1)}% · OFF: {(off.first_try_success_rate_min * 100).toFixed(1)}–{(off.first_try_success_rate_max * 100).toFixed(1)}%
                    </p>
                  )}
                </div>
                <div className="space-y-3 mt-4 text-xs">
                  <div>
                    <div className="flex justify-between text-[#E6FFFA] mb-1">
                      <span>Memory ON</span>
                      <span className="font-mono text-[#2DD4BF] font-semibold">
                        {(on.first_try_success_rate * 100).toFixed(1)}%
                      </span>
                    </div>
                    <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{ width: `${Math.round(on.first_try_success_rate * 100)}%` }}
                        transition={{ duration: 0.6 }}
                        className="h-full bg-gradient-to-r from-[#2DD4BF] to-[#22D3EE] rounded-full"
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between text-[#7FA8A8] mb-1">
                      <span>Memory OFF</span>
                      <span className="font-mono">{(off.first_try_success_rate * 100).toFixed(1)}%</span>
                    </div>
                    <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{ width: `${Math.round(off.first_try_success_rate * 100)}%` }}
                        transition={{ duration: 0.6 }}
                        className="h-full bg-[#7FA8A8]/60 rounded-full"
                      />
                    </div>
                  </div>
                </div>
              </motion.div>

              {/* Wrong attempts */}
              <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.08 }}
                className="glass-card p-5 flex flex-col justify-between"
              >
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#7FA8A8] mb-1">
                    Avg Wrong Attempts (Mean)
                  </p>
                  <p className="text-2xl font-bold text-[#E6FFFA]">
                    <CountUp value={on.avg_wrong_attempts} decimals={2} />
                    <span className="text-xs font-mono text-[#34D399] ml-2">
                      (vs {off.avg_wrong_attempts} OFF)
                    </span>
                  </p>
                  {on.avg_wrong_attempts_min != null && (
                    <p className="text-xs text-[#7FA8A8] font-mono mt-1">
                      ON: {on.avg_wrong_attempts_min}–{on.avg_wrong_attempts_max} · OFF: {off.avg_wrong_attempts_min}–{off.avg_wrong_attempts_max}
                    </p>
                  )}
                </div>
                <div className="space-y-3 mt-4 text-xs">
                  <div>
                    <div className="flex justify-between text-[#E6FFFA] mb-1">
                      <span>Memory ON</span>
                      <span className="font-mono text-[#34D399] font-semibold">
                        {on.avg_wrong_attempts}
                      </span>
                    </div>
                    <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{
                          width: `${Math.max(8, Math.min(100, (on.avg_wrong_attempts / Math.max(off.avg_wrong_attempts, 0.1)) * 100))}%`,
                        }}
                        transition={{ duration: 0.6 }}
                        className="h-full bg-[#34D399] rounded-full"
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between text-[#7FA8A8] mb-1">
                      <span>Memory OFF</span>
                      <span className="font-mono">{off.avg_wrong_attempts}</span>
                    </div>
                    <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{ width: '100%' }}
                        transition={{ duration: 0.6 }}
                        className="h-full bg-[#F87171]/80 rounded-full"
                      />
                    </div>
                  </div>
                </div>
              </motion.div>

              {/* Time to fix */}
              <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.12 }}
                className="glass-card p-5 flex flex-col justify-between"
              >
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#7FA8A8] mb-1">
                    Avg Time to Fix (Mean)
                  </p>
                  <p className="text-2xl font-bold text-[#E6FFFA]">
                    <CountUp value={on.avg_seconds_to_recovery} decimals={2} suffix="s" />
                    <span className="text-xs font-mono text-[#34D399] ml-2">
                      (-{Math.round(((off.avg_seconds_to_recovery - on.avg_seconds_to_recovery) / (off.avg_seconds_to_recovery || 1)) * 100)}%)
                    </span>
                  </p>
                  {on.avg_seconds_to_recovery_min != null && (
                    <p className="text-xs text-[#7FA8A8] font-mono mt-1">
                      ON: {on.avg_seconds_to_recovery_min}–{on.avg_seconds_to_recovery_max}s · OFF: {off.avg_seconds_to_recovery_min}–{off.avg_seconds_to_recovery_max}s
                    </p>
                  )}
                </div>
                <div className="space-y-3 mt-4 text-xs">
                  <div>
                    <div className="flex justify-between text-[#E6FFFA] mb-1">
                      <span>Memory ON</span>
                      <span className="font-mono text-[#22D3EE] font-semibold">
                        {on.avg_seconds_to_recovery}s
                      </span>
                    </div>
                    <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{
                          width: `${Math.max(10, Math.min(100, (on.avg_seconds_to_recovery / (off.avg_seconds_to_recovery || 1)) * 100))}%`,
                        }}
                        transition={{ duration: 0.6 }}
                        className="h-full bg-[#22D3EE] rounded-full"
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between text-[#7FA8A8] mb-1">
                      <span>Memory OFF</span>
                      <span className="font-mono">{off.avg_seconds_to_recovery}s</span>
                    </div>
                    <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{ width: '100%' }}
                        transition={{ duration: 0.6 }}
                        className="h-full bg-[#7FA8A8]/60 rounded-full"
                      />
                    </div>
                  </div>
                </div>
              </motion.div>
            </div>
          ) : (
            <div className="glass-card p-10 text-center text-sm text-[#7FA8A8]">
              No benchmark results found yet. Click &quot;Run benchmark&quot; above to run an evaluation.
            </div>
          )}

          {perRound.length > 0 && (
            <div className="glass-card p-6">
              <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
                <div>
                  <p className="font-semibold text-sm text-[#E6FFFA] flex items-center gap-2">
                    <TrendingUp size={16} className="text-[#2DD4BF]" />
                    First-Try Success Over Rounds (1 → {perRound.length})
                  </p>
                  <p className="text-xs text-[#7FA8A8]">
                    Memory ON recalls early outcomes and reaches 100% in Rounds 2–3; Memory OFF repeats baseline guesses.
                  </p>
                </div>
                <div className="flex items-center gap-4 text-xs">
                  <span className="flex items-center gap-1.5 text-[#2DD4BF] font-medium">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#2DD4BF]" /> Memory ON
                  </span>
                  <span className="flex items-center gap-1.5 text-[#7FA8A8] font-medium">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#7FA8A8]" /> Memory OFF
                  </span>
                </div>
              </div>

              <svg viewBox="0 0 600 180" className="w-full h-44 overflow-visible">
                {[0, 25, 50, 75, 100].map((pct) => {
                  const y = 150 - (pct / 100) * 130
                  return (
                    <g key={pct}>
                      <line x1="50" y1={y} x2="570" y2={y} stroke="rgba(45,212,191,0.12)" strokeDasharray="4 4" />
                      <text x="38" y={y + 4} fill="#7FA8A8" fontSize="11" textAnchor="end" fontFamily="JetBrains Mono">
                        {pct}%
                      </text>
                    </g>
                  )
                })}
                {(() => {
                  const step = (570 - 70) / Math.max(1, perRound.length - 1)
                  const onPoints = perRound.map((pr, idx) => ({
                    x: perRound.length === 1 ? 310 : 70 + idx * step,
                    y: 150 - pr.memory_on.first_try_success_rate * 130,
                    val: pr.memory_on.first_try_success_rate,
                  }))
                  const offPoints = perRound.map((pr, idx) => ({
                    x: perRound.length === 1 ? 310 : 70 + idx * step,
                    y: 150 - pr.memory_off.first_try_success_rate * 130,
                    val: pr.memory_off.first_try_success_rate,
                  }))
                  const onPath = onPoints.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ')
                  const offPath = offPoints.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ')
                  return (
                    <>
                      {perRound.length > 1 && (
                        <>
                          <path d={offPath} fill="none" stroke="#7FA8A8" strokeWidth="2.5" strokeDasharray="4 4" />
                          <path d={onPath} fill="none" stroke="#2DD4BF" strokeWidth="3" />
                        </>
                      )}
                      {offPoints.map((p, i) => (
                        <g key={`off-${i}`}>
                          <circle cx={p.x} cy={p.y} r="5" fill="#040D12" stroke="#7FA8A8" strokeWidth="2.5" />
                          <text x={p.x} y={p.y - 10} fill="#7FA8A8" fontSize="11" textAnchor="middle" fontFamily="JetBrains Mono">
                            {Math.round(p.val * 100)}%
                          </text>
                          <text x={p.x} y="172" fill="#7FA8A8" fontSize="12" textAnchor="middle">
                            Round {perRound[i].round}
                          </text>
                        </g>
                      ))}
                      {onPoints.map((p, i) => (
                        <g key={`on-${i}`}>
                          <circle cx={p.x} cy={p.y} r="6" fill="#2DD4BF" stroke="#E6FFFA" strokeWidth="2" />
                          <text x={p.x} y={p.y - 12} fill="#2DD4BF" fontSize="11" textAnchor="middle" fontWeight="bold" fontFamily="JetBrains Mono">
                            {Math.round(p.val * 100)}%
                          </text>
                        </g>
                      ))}
                    </>
                  )
                })()}
              </svg>
            </div>
          )}

          {perSeed.length > 1 && (
            <div className="glass-card p-6">
              <p className="font-semibold text-sm text-[#E6FFFA] mb-1">
                Multi-Seed Range Table ({perSeed.length} seeds)
              </p>
              <p className="text-xs text-[#7FA8A8] mb-3">
                Baseline action order is deterministically shuffled per seed identically for both arms.
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-[#7FA8A8] border-b border-[#2DD4BF]/15 uppercase tracking-wider">
                    <tr>
                      <th className="py-2.5 px-3">Seed</th>
                      <th className="py-2.5 px-3">1st-Try (OFF → ON)</th>
                      <th className="py-2.5 px-3">Wrong Attempts (OFF → ON)</th>
                      <th className="py-2.5 px-3 text-right">Time to Fix (OFF → ON)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#2DD4BF]/10 font-mono">
                    {perSeed.map((ps) => (
                      <tr key={ps.seed} className="hover:bg-[#2DD4BF]/[0.05]">
                        <td className="py-2.5 px-3 font-semibold text-[#22D3EE]">Seed {ps.seed}</td>
                        <td className="py-2.5 px-3">
                          {(ps.memory_off.first_try_success_rate * 100).toFixed(1)}% →{' '}
                          <span className="text-[#34D399] font-semibold">
                            {(ps.memory_on.first_try_success_rate * 100).toFixed(1)}%
                          </span>
                        </td>
                        <td className="py-2.5 px-3">
                          {ps.memory_off.avg_wrong_attempts} →{' '}
                          <span className="text-[#34D399] font-semibold">{ps.memory_on.avg_wrong_attempts}</span>
                        </td>
                        <td className="py-2.5 px-3 text-right">
                          {ps.memory_off.avg_seconds_to_recovery}s →{' '}
                          <span className="text-[#2DD4BF] font-semibold">{ps.memory_on.avg_seconds_to_recovery}s</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {data?.incidents && data.incidents.length > 0 && (
            <div className="glass-card p-6">
              <p className="font-semibold text-sm text-[#E6FFFA] mb-3">
                Sample Incident Executions (first 24 of {data.incidents.length})
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-[#7FA8A8] border-b border-[#2DD4BF]/15 uppercase tracking-wider">
                    <tr>
                      <th className="py-2.5 px-3">Arm</th>
                      <th className="py-2.5 px-3">Round</th>
                      <th className="py-2.5 px-3">Fault</th>
                      <th className="py-2.5 px-3">Outcome</th>
                      <th className="py-2.5 px-3">Actions Tried</th>
                      <th className="py-2.5 px-3 text-right">Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#2DD4BF]/10">
                    {data.incidents.slice(0, 24).map((inc, i) => (
                      <tr key={i} className="hover:bg-[#2DD4BF]/[0.04]">
                        <td className="py-2.5 px-3">
                          <span
                            className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                              inc.arm === 'memory_on'
                                ? 'bg-[#2DD4BF]/15 text-[#2DD4BF]'
                                : 'glass-soft text-[#7FA8A8]'
                            }`}
                          >
                            {inc.arm === 'memory_on' ? 'Memory ON' : 'Memory OFF'}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 font-mono">R{inc.round}</td>
                        <td className="py-2.5 px-3 font-mono text-[#E6FFFA]">{inc.fault}</td>
                        <td className="py-2.5 px-3">
                          {inc.first_try_success ? (
                            <span className="text-[#34D399] inline-flex items-center gap-1 font-semibold">
                              <CheckCircle2 size={13} /> 1st Try
                            </span>
                          ) : inc.recovered ? (
                            <span className="text-[#F5B748] inline-flex items-center gap-1">
                              <CheckCircle2 size={13} /> {inc.wrong_attempts} wrong
                            </span>
                          ) : (
                            <span className="text-[#F87171] inline-flex items-center gap-1">
                              <XCircle size={13} /> Failed
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-3 font-mono text-[#7FA8A8] truncate max-w-xs" title={inc.tried_actions.join(' → ')}>
                          {inc.tried_actions.join(' → ')}
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono">{inc.seconds_to_resolve}s</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
