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
import CountUp from './CountUp'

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
    const parsed = raw === '' ? 0 : Math.max(0, Number(raw))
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
      '',
      'Estimated Outputs:',
      `- Minutes of downtime saved per month: ${formatNum(out.minutesSavedPerMonth, 1)} min`,
      `- Estimated cost saved per month: ${formatCurrency(out.costSavedPerMonth, curr)}`,
      `- Estimated cost saved per year: ${formatCurrency(out.costSavedPerYear, curr)}`,
      `- Wrong production actions avoided per month: ${formatNum(out.wrongActionsAvoidedPerMonth, 1)}`,
      `- On-call engineer hours freed per month: ${formatNum(out.engineerHoursSavedPerMonth, 1)} hrs`,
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
    <div className="space-y-6 pb-10">
      {/* Header */}
      <div className="flex items-end justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2.5 text-[#E6FFFA]">
            <TrendingUp className="text-[#2DD4BF]" size={26} /> Business Impact
          </h1>
          <p className="text-sm text-[#7FA8A8] mt-1">
            Interactive ROI model driven strictly by measured rates in <span className="font-mono">benchmark/results.json</span>.
          </p>
        </div>

        <button
          onClick={handleCopySummary}
          disabled={!enabled}
          className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-[#2DD4BF] to-[#22D3EE] text-[#040D12] text-xs font-bold hover:brightness-110 transition disabled:opacity-40 shadow-[0_0_20px_rgba(45,212,191,0.3)]"
        >
          {copied ? <Check size={15} /> : <Copy size={15} />}
          {copied ? 'Copied summary' : 'Copy summary'}
        </button>
      </div>

      {!loading && !enabled && (
        <div
          data-testid="calculator-disabled-banner"
          className="glass-card p-6 border-[#F87171]/40 bg-[#F87171]/10 flex items-start gap-4"
        >
          <div className="h-10 w-10 rounded-xl bg-[#F87171]/20 flex items-center justify-center text-[#F87171] shrink-0">
            <AlertTriangle size={22} />
          </div>
          <div>
            <p className="font-semibold text-[#F87171]">Calculator disabled</p>
            <p className="text-xs text-[#E6FFFA]/85 mt-1">
              {errorMsg ||
                'benchmark/results.json is missing. Run the benchmark first so reduction rates can be read from measured data.'}
            </p>
          </div>
        </div>
      )}

      {/* Inputs Card with Sliders */}
      <div className={`glass-card p-6 space-y-4 ${!enabled && !loading ? 'opacity-50 pointer-events-none' : ''}`}>
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <h2 className="text-base font-bold text-[#E6FFFA]">Team &amp; Incident Inputs</h2>
            <p className="text-xs text-[#7FA8A8] mt-0.5">
              Drag the sliders or enter exact values for your service.
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-[#F5B748]/15 border border-[#F5B748]/35 text-[#F5B748]">
            <Info size={13} /> Example inputs, replace with yours
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
          {/* Incidents/month slider */}
          <div className="glass-soft rounded-2xl p-4 space-y-3">
            <div className="flex items-center justify-between text-xs">
              <span className="text-[#7FA8A8] font-medium">Incidents / month</span>
              <span className="font-mono text-base font-bold text-[#2DD4BF]">
                {inputs.incidentsPerMonth}
              </span>
            </div>
            <input
              type="range"
              min="1"
              max="100"
              step="1"
              disabled={!enabled}
              value={inputs.incidentsPerMonth}
              onChange={(e) => updateField('incidentsPerMonth', e.target.value)}
              className="w-full teal-slider"
            />
            <div className="flex justify-between text-xs font-mono text-[#7FA8A8]">
              <span>1</span>
              <span>50</span>
              <span>100</span>
            </div>
          </div>

          {/* Avg minutes slider */}
          <div className="glass-soft rounded-2xl p-4 space-y-3">
            <div className="flex items-center justify-between text-xs">
              <span className="text-[#7FA8A8] font-medium">Avg min to resolve</span>
              <span className="font-mono text-base font-bold text-[#2DD4BF]">
                {inputs.avgMinutesToResolve}m
              </span>
            </div>
            <input
              type="range"
              min="5"
              max="180"
              step="5"
              disabled={!enabled}
              value={inputs.avgMinutesToResolve}
              onChange={(e) => updateField('avgMinutesToResolve', e.target.value)}
              className="w-full teal-slider"
            />
            <div className="flex justify-between text-xs font-mono text-[#7FA8A8]">
              <span>5m</span>
              <span>90m</span>
              <span>180m</span>
            </div>
          </div>

          {/* Downtime cost / min slider + Currency */}
          <div className="glass-soft rounded-2xl p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="text-[#7FA8A8] font-medium">Cost / min</span>
              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-lg bg-[#040D12] border border-[#2DD4BF]/25 p-0.5 text-xs font-semibold">
                  {['USD', 'INR'].map((curr) => (
                    <button
                      key={curr}
                      type="button"
                      disabled={!enabled}
                      onClick={() => updateField('currency', curr)}
                      className={`px-2 py-0.5 rounded-md transition ${
                        inputs.currency === curr
                          ? 'bg-[#2DD4BF]/25 text-[#2DD4BF]'
                          : 'text-[#7FA8A8] hover:text-[#E6FFFA]'
                      }`}
                    >
                      {curr}
                    </button>
                  ))}
                </div>
                <span className="font-mono text-sm font-bold text-[#2DD4BF]">
                  {formatCurrency(inputs.downtimeCostPerMinute, inputs.currency)}
                </span>
              </div>
            </div>
            <input
              type="range"
              min="10"
              max={inputs.currency === 'INR' ? '50000' : '2000'}
              step={inputs.currency === 'INR' ? '500' : '25'}
              disabled={!enabled}
              value={inputs.downtimeCostPerMinute}
              onChange={(e) => updateField('downtimeCostPerMinute', e.target.value)}
              className="w-full teal-slider"
            />
            <div className="flex justify-between text-xs font-mono text-[#7FA8A8]">
              <span>{inputs.currency === 'INR' ? '₹10' : '$10'}</span>
              <span>{inputs.currency === 'INR' ? '₹25k' : '$1k'}</span>
              <span>{inputs.currency === 'INR' ? '₹50k' : '$2k'}</span>
            </div>
          </div>

          {/* On-call engineers slider */}
          <div className="glass-soft rounded-2xl p-4 space-y-3">
            <div className="flex items-center justify-between text-xs">
              <span className="text-[#7FA8A8] font-medium flex items-center gap-1">
                <Users size={12} /> On-call engineers
              </span>
              <span className="font-mono text-base font-bold text-[#2DD4BF]">
                {inputs.oncallEngineers}
              </span>
            </div>
            <input
              type="range"
              min="1"
              max="25"
              step="1"
              disabled={!enabled}
              value={inputs.oncallEngineers}
              onChange={(e) => updateField('oncallEngineers', e.target.value)}
              className="w-full teal-slider"
            />
            <div className="flex justify-between text-xs font-mono text-[#7FA8A8]">
              <span>1</span>
              <span>12</span>
              <span>25</span>
            </div>
          </div>
        </div>
      </div>

      {/* Big Count-Up Cards */}
      {enabled && out && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.04 }}
              className="glass-card p-6"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#7FA8A8]">
                    Downtime saved / month
                  </p>
                  <h2 className="text-3xl font-bold text-[#E6FFFA] mt-2">
                    <CountUp value={out.minutesSavedPerMonth} decimals={1} suffix=" min" />
                  </h2>
                  <p className="text-xs text-[#2DD4BF] mt-2 font-mono">
                    {formatNum(out.engineerHoursSavedPerMonth, 1)} hrs freed ·{' '}
                    {formatNum(out.hoursSavedPerEngineer, 1)} hrs/eng
                  </p>
                </div>
                <div className="h-10 w-10 rounded-xl bg-[#2DD4BF]/15 border border-[#2DD4BF]/35 flex items-center justify-center text-[#2DD4BF] shrink-0">
                  <Clock size={19} />
                </div>
              </div>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.08 }}
              className="glass-card p-6"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#7FA8A8]">
                    Est. cost saved / month
                  </p>
                  <h2 className="text-3xl font-bold text-[#34D399] mt-2">
                    <CountUp
                      value={out.costSavedPerMonth}
                      formatter={(v) => formatCurrency(v, inputs.currency)}
                    />
                  </h2>
                  <p className="text-xs text-[#7FA8A8] mt-2 font-mono">
                    {formatCurrency(out.costBeforePerMonth, inputs.currency)} →{' '}
                    {formatCurrency(out.costAfterPerMonth, inputs.currency)}
                  </p>
                </div>
                <div className="h-10 w-10 rounded-xl bg-[#34D399]/15 border border-[#34D399]/35 flex items-center justify-center text-[#34D399] shrink-0">
                  <CurrencyIcon size={19} />
                </div>
              </div>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.12 }}
              className="glass-card p-6"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#7FA8A8]">
                    Est. cost saved / year
                  </p>
                  <h2 className="text-3xl font-bold text-[#34D399] mt-2">
                    <CountUp
                      value={out.costSavedPerYear}
                      formatter={(v) => formatCurrency(v, inputs.currency)}
                    />
                  </h2>
                  <p className="text-xs text-[#7FA8A8] mt-2">12 months annualized</p>
                </div>
                <div className="h-10 w-10 rounded-xl bg-[#22D3EE]/15 border border-[#22D3EE]/35 flex items-center justify-center text-[#22D3EE] shrink-0">
                  <TrendingUp size={19} />
                </div>
              </div>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.16 }}
              className="glass-card p-6"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wider text-[#7FA8A8]">
                    Wrong actions avoided / mo
                  </p>
                  <h2 className="text-3xl font-bold text-[#22D3EE] mt-2">
                    <CountUp value={out.wrongActionsAvoidedPerMonth} decimals={1} />
                  </h2>
                  <p className="text-xs text-[#7FA8A8] mt-2 font-mono">
                    {formatNum(rates.wrong_attempts_avoided_per_incident, 2)} avoided / incident
                  </p>
                </div>
                <div className="h-10 w-10 rounded-xl bg-[#22D3EE]/15 border border-[#22D3EE]/35 flex items-center justify-center text-[#22D3EE] shrink-0">
                  <ShieldCheck size={19} />
                </div>
              </div>
            </motion.div>
          </div>

          <p className="text-xs text-[#7FA8A8]">
            Estimate extrapolated from simulated benchmark runs, not a guarantee.
          </p>

          {/* Before / After Bar Chart */}
          <div className="glass-card p-6 space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-3">
              <div>
                <h2 className="text-base font-bold text-[#E6FFFA] flex items-center gap-2">
                  <BarChart3 size={17} className="text-[#2DD4BF]" /> Before vs After Memory (Monthly)
                </h2>
                <p className="text-xs text-[#7FA8A8] mt-0.5">
                  Baseline (Memory OFF) compared against OnCall AI (Memory ON).
                </p>
              </div>
              <div className="flex items-center gap-4 text-xs">
                <span className="flex items-center gap-1.5 text-[#F87171]">
                  <span className="h-2.5 w-2.5 rounded-full bg-[#F87171]" /> Before
                </span>
                <span className="flex items-center gap-1.5 text-[#2DD4BF]">
                  <span className="h-2.5 w-2.5 rounded-full bg-[#2DD4BF]" /> After
                </span>
              </div>
            </div>

            <div className="space-y-4">
              {barRows.map((row) => {
                const maxVal = Math.max(row.before, row.after, 1)
                const beforePct = Math.round((row.before / maxVal) * 100)
                const afterPct = Math.round((row.after / maxVal) * 100)
                return (
                  <div key={row.label} className="glass-soft rounded-2xl p-4 space-y-2.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-[#E6FFFA]">{row.label}</span>
                      <span className="px-2.5 py-0.5 rounded-full bg-[#34D399]/15 border border-[#34D399]/35 text-[#34D399] font-mono font-semibold">
                        -{row.pctCut}%
                      </span>
                    </div>
                    <div className="space-y-2 text-xs">
                      <div>
                        <div className="flex justify-between text-[#7FA8A8] mb-1">
                          <span>Before (Memory OFF)</span>
                          <span className="font-mono text-[#F87171]">{row.beforeText}</span>
                        </div>
                        <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-[#F87171] to-[#F5B748] transition-all duration-300"
                            style={{ width: `${row.before > 0 ? Math.max(4, beforePct) : 0}%` }}
                          />
                        </div>
                      </div>
                      <div>
                        <div className="flex justify-between text-[#E6FFFA] mb-1">
                          <span>After (Memory ON)</span>
                          <span className="font-mono font-semibold text-[#2DD4BF]">{row.afterText}</span>
                        </div>
                        <div className="h-2.5 rounded-full bg-white/10 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-[#2DD4BF] to-[#34D399] transition-all duration-300"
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

          {/* Formula & Source */}
          <div className="glass-card p-6 space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-[#7FA8A8]">
                Formula &amp; Benchmark Source
              </h2>
              <span className="text-xs px-2.5 py-0.5 rounded-full glass-soft text-[#2DD4BF] font-mono">
                benchmark/results.json
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs font-mono">
              <div className="glass-soft rounded-xl p-3 space-y-1">
                <p className="text-[#2DD4BF] font-semibold">Time-to-fix reduction (mean across seeds)</p>
                <p className="text-[#E6FFFA]">
                  ({rates.off_avg_seconds}s OFF − {rates.on_avg_seconds}s ON) / {rates.off_avg_seconds}s ={' '}
                  <span className="font-bold">{rates.time_to_fix_reduction_pct}%</span>
                  {rates.time_to_fix_reduction_pct_min != null &&
                    rates.time_to_fix_reduction_pct_max !== rates.time_to_fix_reduction_pct_min && (
                      <span className="text-[#7FA8A8] ml-2">
                        (range: {rates.time_to_fix_reduction_pct_min}–{rates.time_to_fix_reduction_pct_max}%)
                      </span>
                    )}
                </p>
              </div>
              <div className="glass-soft rounded-xl p-3 space-y-1">
                <p className="text-[#2DD4BF] font-semibold">Wrong actions avoided (mean across seeds)</p>
                <p className="text-[#E6FFFA]">
                  ({rates.off_avg_wrong_attempts} OFF − {rates.on_avg_wrong_attempts} ON) ={' '}
                  <span className="font-bold">
                    {formatNum(rates.wrong_attempts_avoided_per_incident, 2)} / incident
                  </span>
                  {rates.wrong_attempts_avoided_min != null &&
                    rates.wrong_attempts_avoided_max !== rates.wrong_attempts_avoided_min && (
                      <span className="text-[#7FA8A8] ml-2">
                        (range: {rates.wrong_attempts_avoided_min}–{rates.wrong_attempts_avoided_max})
                      </span>
                    )}
                </p>
              </div>
            </div>

            <p className="text-xs text-[#7FA8A8] pt-1">{rates.source_text}</p>
          </div>
        </>
      )}
    </div>
  )
}
