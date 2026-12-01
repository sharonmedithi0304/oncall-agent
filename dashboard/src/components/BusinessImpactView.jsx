import { useEffect, useMemo, useState } from 'react'
import { motion } from 'framer-motion'
import {
  TrendingUp,
  Clock,
  DollarSign,
  IndianRupee,
  ShieldCheck,
  Copy,
  Check,
  AlertTriangle,
  Users,
  Info,
  BarChart3,
} from 'lucide-react'
import { api } from '../api'
import {
  calculateBusinessImpact,
  extractRates,
  formatCurrency,
  formatNum,
} from '../utils/businessImpact'

const EXAMPLE_INPUTS = {
  incidentsPerMonth: 8,
  avgMinutesToResolve: 40,
  downtimeCostPerMinute: 100,
  currency: 'USD',
  oncallEngineers: 3,
}

export default function BusinessImpactView() {
  const [rates, setRates] = useState(null)
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')
  const [inputs, setInputs] = useState(EXAMPLE_INPUTS)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let alive = true
    const load = async () => {
      setLoading(true)
      try {
        const res = await api.businessImpact()
        if (!alive) return
        if (!res || res.enabled === false) {
          setRates(null)
          setErrorMsg(
            res?.error ||
              'benchmark/results.json is missing. Run the benchmark on the Benchmark tab to enable the calculator.'
          )
        } else {
          const parsed = extractRates(res)
          if (!parsed) {
            setRates(null)
            setErrorMsg('benchmark/results.json is incomplete or missing summary metrics.')
          } else {
            setRates(parsed)
            setErrorMsg('')
          }
        }
      } catch (e) {
        if (!alive) return
        setRates(null)
        setErrorMsg(e.message || 'Failed to load benchmark/results.json.')
      } finally {
        if (alive) setLoading(false)
      }
    }
    load()
    return () => {
      alive = false
    }
  }, [])

  const enabled = Boolean(rates)
  const calc = useMemo(
    () => (rates ? calculateBusinessImpact(inputs, rates) : null),
    [inputs, rates]
  )

  const updateField = (field, raw) => {
    if (field === 'currency') {
      setInputs((prev) => ({ ...prev, currency: raw }))
      return
    }
    const parsed = raw === '' ? '' : Math.max(0, Number(raw))
    setInputs((prev) => ({ ...prev, [field]: parsed }))
  }

  const buildPlainTextSummary = () => {
    if (!calc || !rates) return ''
    const { inputs: inp, outputs: out } = calc
    const curr = inp.currency
    return [
      'OnCall AI — Business Impact Summary',
      '===================================',
      '',
      'Inputs (Example / Team Inputs):',
      `- Incidents per month: ${inp.incidentsPerMonth}`,
      `- Average minutes to resolve today: ${inp.avgMinutesToResolve} min`,
      `- Downtime cost per minute: ${formatCurrency(inp.downtimeCostPerMinute, curr)} (${curr})`,
      `- On-call engineers: ${inp.oncallEngineers}`,
      '',
      'Benchmark Assumptions & Formula:',
      `- Source: ${rates.source_text}`,
      `- Time-to-fix reduction: (${rates.off_avg_seconds}s OFF - ${rates.on_avg_seconds}s ON) / ${rates.off_avg_seconds}s = ${rates.time_to_fix_reduction_pct}%`,
      `- Wrong attempts avoided per incident: ${rates.off_avg_wrong_attempts} OFF - ${rates.on_avg_wrong_attempts} ON = ${formatNum(rates.wrong_attempts_avoided_per_incident, 2)}`,
      '- Downtime saved/mo = Incidents/mo * Avg minutes * Time-to-fix reduction',
      '- Cost saved/mo = Downtime saved/mo * Cost/min (Annual = Monthly * 12)',
      '- Wrong actions avoided/mo = Incidents/mo * Wrong attempts avoided per incident',
      '',
      'Estimated Outputs:',
      `- Minutes of downtime saved per month: ${formatNum(out.minutesSavedPerMonth, 1)} min (${formatNum(out.downtimeMinutesBefore, 1)} min -> ${formatNum(out.downtimeMinutesAfter, 1)} min)`,
      `- Estimated cost saved per month: ${formatCurrency(out.costSavedPerMonth, curr)} (${formatCurrency(out.costBeforePerMonth, curr)} -> ${formatCurrency(out.costAfterPerMonth, curr)})`,
      `- Estimated cost saved per year: ${formatCurrency(out.costSavedPerYear, curr)}`,
      `- Wrong production actions avoided per month: ${formatNum(out.wrongActionsAvoidedPerMonth, 1)} (${formatNum(out.wrongActionsBefore, 1)} -> ${formatNum(out.wrongActionsAfter, 1)})`,
      `- On-call engineer hours freed per month: ${formatNum(out.engineerHoursSavedPerMonth, 1)} hrs (${formatNum(out.hoursSavedPerEngineer, 1)} hrs/engineer)`,
      '',
      'Estimate extrapolated from simulated benchmark runs, not a guarantee.',
    ].join('\n')
  }

  const handleCopySummary = async () => {
    const text = buildPlainTextSummary()
    if (!text) return
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      const ta = document.createElement('textarea')
      ta.value = text
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
    }
    setCopied(true)
    setTimeout(() => setCopied(false), 2500)
  }

  const CurrencyIcon = inputs.currency === 'INR' ? IndianRupee : DollarSign
  const out = calc?.outputs

  const barRows = out
    ? [
        {
          label: 'Monthly Downtime (min)',
          before: out.downtimeMinutesBefore,
          after: out.downtimeMinutesAfter,
          beforeText: `${formatNum(out.downtimeMinutesBefore, 1)} min`,
          afterText: `${formatNum(out.downtimeMinutesAfter, 1)} min`,
          pctCut: rates.time_to_fix_reduction_pct,
        },
        {
          label: `Monthly Outage Cost (${inputs.currency})`,
          before: out.costBeforePerMonth,
          after: out.costAfterPerMonth,
          beforeText: formatCurrency(out.costBeforePerMonth, inputs.currency),
          afterText: formatCurrency(out.costAfterPerMonth, inputs.currency),
          pctCut: rates.time_to_fix_reduction_pct,
        },
        {
          label: 'Wrong Production Actions / Month',
          before: out.wrongActionsBefore,
          after: out.wrongActionsAfter,
          beforeText: `${formatNum(out.wrongActionsBefore, 1)} actions`,
          afterText: `${formatNum(out.wrongActionsAfter, 1)} actions`,
          pctCut: rates.wrong_attempts_reduction_pct,
        },
      ]
    : []

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex items-end justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-3 text-white">
            <TrendingUp className="text-cyan-400" size={30} /> Business Impact
          </h1>
          <p className="text-white/50 text-sm mt-1">
            Estimate monthly and annual incident savings using measured benchmark reduction rates.
          </p>
        </div>

        <button
          onClick={handleCopySummary}
          disabled={!enabled}
          className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 text-sm font-semibold hover:brightness-110 transition disabled:opacity-40 shadow-lg shadow-cyan-500/20"
        >
          {copied ? <Check size={16} /> : <Copy size={16} />}
          {copied ? 'Copied summary' : 'Copy summary'}
        </button>
      </div>

      {/* Disabled Notice if results.json is missing */}
      {!loading && !enabled && (
        <div
          data-testid="calculator-disabled-banner"
          className="glass-card rounded-2xl p-6 border-rose-400/40 bg-rose-500/10 flex items-start gap-4"
        >
          <div className="h-10 w-10 rounded-xl bg-rose-500/20 flex items-center justify-center text-rose-300 shrink-0">
            <AlertTriangle size={22} />
          </div>
          <div>
            <p className="font-semibold text-rose-200">Calculator disabled</p>
            <p className="text-sm text-rose-200/80 mt-1">
              {errorMsg ||
                'benchmark/results.json is missing. Run the benchmark first so reduction rates can be read from measured data.'}
            </p>
          </div>
        </div>
      )}

      {/* Inputs Card */}
      <div className={`glass-card rounded-2xl p-6 space-y-4 ${!enabled && !loading ? 'opacity-50 pointer-events-none' : ''}`}>
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <h2 className="text-lg font-bold text-white">Team &amp; Incident Inputs</h2>
            <p className="text-xs text-white/50 mt-0.5">
              Adjust any field below to model your service&apos;s incident profile.
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-400/15 border border-amber-400/30 text-amber-300">
            <Info size={13} /> Example inputs, replace with yours
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
          {/* Incidents per month */}
          <label className="block rounded-xl bg-white/5 border border-white/10 p-4 space-y-2">
            <span className="text-xs uppercase tracking-wider text-white/50 block">
              Incidents per month
            </span>
            <input
              type="number"
              min="0"
              step="1"
              disabled={!enabled}
              value={inputs.incidentsPerMonth}
              onChange={(e) => updateField('incidentsPerMonth', e.target.value)}
              className="w-full bg-black/30 border border-white/15 rounded-lg px-3 py-2 text-lg font-semibold text-white focus:outline-none focus:border-cyan-400"
            />
          </label>

          {/* Average minutes to resolve today */}
          <label className="block rounded-xl bg-white/5 border border-white/10 p-4 space-y-2">
            <span className="text-xs uppercase tracking-wider text-white/50 block">
              Avg minutes to resolve today
            </span>
            <input
              type="number"
              min="0"
              step="1"
              disabled={!enabled}
              value={inputs.avgMinutesToResolve}
              onChange={(e) => updateField('avgMinutesToResolve', e.target.value)}
              className="w-full bg-black/30 border border-white/15 rounded-lg px-3 py-2 text-lg font-semibold text-white focus:outline-none focus:border-cyan-400"
            />
          </label>

          {/* Downtime cost per minute + currency */}
          <div className="rounded-xl bg-white/5 border border-white/10 p-4 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs uppercase tracking-wider text-white/50">
                Downtime cost / min
              </span>
              <div className="inline-flex rounded-lg bg-black/40 border border-white/10 p-0.5 text-[11px] font-semibold">
                {['USD', 'INR'].map((curr) => (
                  <button
                    key={curr}
                    type="button"
                    disabled={!enabled}
                    onClick={() => updateField('currency', curr)}
                    className={`px-2 py-0.5 rounded-md transition ${
                      inputs.currency === curr
                        ? 'bg-cyan-500/30 text-cyan-200 border border-cyan-400/40'
                        : 'text-white/50 hover:text-white'
                    }`}
                  >
                    {curr}
                  </button>
                ))}
              </div>
            </div>
            <div className="relative">
              <input
                type="number"
                min="0"
                step="10"
                disabled={!enabled}
                value={inputs.downtimeCostPerMinute}
                onChange={(e) => updateField('downtimeCostPerMinute', e.target.value)}
                className="w-full bg-black/30 border border-white/15 rounded-lg px-3 py-2 text-lg font-semibold text-white focus:outline-none focus:border-cyan-400"
              />
            </div>
          </div>

          {/* On-call engineers */}
          <label className="block rounded-xl bg-white/5 border border-white/10 p-4 space-y-2">
            <span className="text-xs uppercase tracking-wider text-white/50 flex items-center gap-1.5">
              <Users size={12} /> On-call engineers
            </span>
            <input
              type="number"
              min="1"
              step="1"
              disabled={!enabled}
              value={inputs.oncallEngineers}
              onChange={(e) => updateField('oncallEngineers', e.target.value)}
              className="w-full bg-black/30 border border-white/15 rounded-lg px-3 py-2 text-lg font-semibold text-white focus:outline-none focus:border-cyan-400"
            />
          </label>
        </div>
      </div>

      {/* Big Number Output Cards */}
      {enabled && out && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            <motion.div
              whileHover={{ y: -4 }}
              transition={{ type: 'spring', stiffness: 300, damping: 22 }}
              className="glass-card p-6 rounded-2xl"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-white/50">
                    Downtime saved / month
                  </p>
                  <h2 className="text-3xl font-bold text-white mt-2">
                    {formatNum(out.minutesSavedPerMonth, 1)} min
                  </h2>
                  <p className="text-xs text-cyan-300 mt-2">
                    {formatNum(out.engineerHoursSavedPerMonth, 1)} hrs freed ·{' '}
                    {formatNum(out.hoursSavedPerEngineer, 1)} hrs / engineer
                  </p>
                </div>
                <div className="h-11 w-11 rounded-xl bg-gradient-to-br from-cyan-400 to-blue-500 flex items-center justify-center shrink-0 shadow-lg">
                  <Clock size={20} className="text-white" />
                </div>
              </div>
            </motion.div>

            <motion.div
              whileHover={{ y: -4 }}
              transition={{ type: 'spring', stiffness: 300, damping: 22 }}
              className="glass-card p-6 rounded-2xl"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-white/50">
                    Est. cost saved / month
                  </p>
                  <h2 className="text-3xl font-bold text-emerald-300 mt-2">
                    {formatCurrency(out.costSavedPerMonth, inputs.currency)}
                  </h2>
                  <p className="text-xs text-white/60 mt-2">
                    {formatCurrency(out.costBeforePerMonth, inputs.currency)} →{' '}
                    {formatCurrency(out.costAfterPerMonth, inputs.currency)}
                  </p>
                </div>
                <div className="h-11 w-11 rounded-xl bg-gradient-to-br from-emerald-400 to-teal-500 flex items-center justify-center shrink-0 shadow-lg">
                  <CurrencyIcon size={20} className="text-white" />
                </div>
              </div>
            </motion.div>

            <motion.div
              whileHover={{ y: -4 }}
              transition={{ type: 'spring', stiffness: 300, damping: 22 }}
              className="glass-card p-6 rounded-2xl"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-white/50">
                    Est. cost saved / year
                  </p>
                  <h2 className="text-3xl font-bold text-emerald-300 mt-2">
                    {formatCurrency(out.costSavedPerYear, inputs.currency)}
                  </h2>
                  <p className="text-xs text-white/60 mt-2">12 months annualized</p>
                </div>
                <div className="h-11 w-11 rounded-xl bg-gradient-to-br from-teal-400 to-emerald-600 flex items-center justify-center shrink-0 shadow-lg">
                  <TrendingUp size={20} className="text-white" />
                </div>
              </div>
            </motion.div>

            <motion.div
              whileHover={{ y: -4 }}
              transition={{ type: 'spring', stiffness: 300, damping: 22 }}
              className="glass-card p-6 rounded-2xl"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-white/50">
                    Wrong actions avoided / mo
                  </p>
                  <h2 className="text-3xl font-bold text-cyan-200 mt-2">
                    {formatNum(out.wrongActionsAvoidedPerMonth, 1)}
                  </h2>
                  <p className="text-xs text-white/60 mt-2">
                    {formatNum(rates.wrong_attempts_avoided_per_incident, 2)} avoided per incident
                  </p>
                </div>
                <div className="h-11 w-11 rounded-xl bg-gradient-to-br from-violet-500 to-blue-500 flex items-center justify-center shrink-0 shadow-lg">
                  <ShieldCheck size={20} className="text-white" />
                </div>
              </div>
            </motion.div>
          </div>

          <p className="text-xs text-white/55">
            Estimate extrapolated from simulated benchmark runs, not a guarantee.
          </p>

          {/* Before / After Bar Chart */}
          <div className="glass-card rounded-2xl p-6 space-y-5">
            <div className="flex items-center justify-between flex-wrap gap-3">
              <div>
                <h2 className="text-lg font-bold text-white flex items-center gap-2">
                  <BarChart3 size={18} className="text-cyan-400" /> Before vs After Memory (Monthly)
                </h2>
                <p className="text-xs text-white/50 mt-0.5">
                  Side-by-side comparison of baseline (Memory OFF) against OnCall AI (Memory ON).
                </p>
              </div>
              <div className="flex items-center gap-4 text-xs">
                <span className="flex items-center gap-1.5 text-rose-300">
                  <span className="h-2.5 w-2.5 rounded-full bg-rose-400/80" /> Before (No Memory)
                </span>
                <span className="flex items-center gap-1.5 text-cyan-300">
                  <span className="h-2.5 w-2.5 rounded-full bg-cyan-400" /> After (With Memory)
                </span>
              </div>
            </div>

            <div className="space-y-5">
              {barRows.map((row) => {
                const maxVal = Math.max(row.before, row.after, 1)
                const beforePct = Math.round((row.before / maxVal) * 100)
                const afterPct = Math.round((row.after / maxVal) * 100)
                return (
                  <div key={row.label} className="rounded-xl bg-white/[0.03] border border-white/10 p-4 space-y-3">
                    <div className="flex items-center justify-between text-sm">
                      <span className="font-semibold text-white">{row.label}</span>
                      <span className="text-xs px-2.5 py-0.5 rounded-full bg-emerald-400/15 border border-emerald-400/30 text-emerald-300 font-semibold">
                        -{row.pctCut}%
                      </span>
                    </div>

                    <div className="space-y-2 text-xs">
                      <div>
                        <div className="flex justify-between text-white/60 mb-1">
                          <span>Before (Memory OFF)</span>
                          <span className="font-mono text-rose-200">{row.beforeText}</span>
                        </div>
                        <div className="h-3 rounded-full bg-white/10 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-rose-500/80 to-orange-400/80 transition-all duration-300"
                            style={{ width: `${row.before > 0 ? Math.max(4, beforePct) : 0}%` }}
                          />
                        </div>
                      </div>

                      <div>
                        <div className="flex justify-between text-white/75 mb-1">
                          <span>After (Memory ON)</span>
                          <span className="font-mono font-semibold text-cyan-300">{row.afterText}</span>
                        </div>
                        <div className="h-3 rounded-full bg-white/10 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-emerald-400 transition-all duration-300"
                            style={{ width: `${row.after > 0 ? Math.max(4, afterPct) : 0}%` }}
                          />
                        </div>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>

          {/* Formula & Source Disclosure */}
          <div className="glass-card rounded-2xl p-6 space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="text-sm font-bold uppercase tracking-wider text-white/70">
                Formula &amp; Benchmark Source
              </h2>
              <span className="text-xs px-2.5 py-0.5 rounded-full bg-white/10 text-white/70 font-mono">
                benchmark/results.json
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs font-mono text-white/75">
              <div className="rounded-xl bg-black/30 border border-white/10 p-3 space-y-1">
                <p className="text-cyan-300 font-semibold">Time-to-fix reduction (mean across seeds)</p>
                <p>
                  ({rates.off_avg_seconds}s OFF − {rates.on_avg_seconds}s ON) / {rates.off_avg_seconds}s ={' '}
                  <span className="text-white font-semibold">{rates.time_to_fix_reduction_pct}%</span>
                  {rates.time_to_fix_reduction_pct_min != null && rates.time_to_fix_reduction_pct_max !== rates.time_to_fix_reduction_pct_min && (
                    <span className="text-white/55 ml-2">
                      (range: {rates.time_to_fix_reduction_pct_min}–{rates.time_to_fix_reduction_pct_max}%)
                    </span>
                  )}
                </p>
                <p className="text-white/50">
                  Downtime saved/mo = incidents × avg_minutes × {rates.time_to_fix_reduction_pct}%
                </p>
              </div>

              <div className="rounded-xl bg-black/30 border border-white/10 p-3 space-y-1">
                <p className="text-cyan-300 font-semibold">Wrong production actions avoided (mean across seeds)</p>
                <p>
                  ({rates.off_avg_wrong_attempts} OFF − {rates.on_avg_wrong_attempts} ON) ={' '}
                  <span className="text-white font-semibold">
                    {formatNum(rates.wrong_attempts_avoided_per_incident, 2)} / incident
                  </span>
                  {rates.wrong_attempts_avoided_min != null && rates.wrong_attempts_avoided_max !== rates.wrong_attempts_avoided_min && (
                    <span className="text-white/55 ml-2">
                      (range: {rates.wrong_attempts_avoided_min}–{rates.wrong_attempts_avoided_max})
                    </span>
                  )}
                </p>
                <p className="text-white/50">
                  Actions avoided/mo = incidents × {formatNum(rates.wrong_attempts_avoided_per_incident, 2)}
                </p>
              </div>
            </div>

            <p className="text-xs text-white/65 pt-1">
              {rates.source_text}
            </p>
          </div>
        </>
      )}
    </div>
  )
}
