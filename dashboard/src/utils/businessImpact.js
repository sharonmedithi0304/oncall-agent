export function extractRates(benchmarkResponse) {
  if (!benchmarkResponse || benchmarkResponse.enabled === false) return null
  if (benchmarkResponse.rates) return benchmarkResponse.rates

  const summary = benchmarkResponse.summary
  const off = summary?.memory_off
  const on = summary?.memory_on
  if (!off || !on) return null

  const offSeconds = Number(off.avg_seconds_to_recovery)
  const onSeconds = Number(on.avg_seconds_to_recovery)
  const offWrong = Number(off.avg_wrong_attempts)
  const onWrong = Number(on.avg_wrong_attempts)

  if (!Number.isFinite(offSeconds) || offSeconds <= 0 || !Number.isFinite(onSeconds)) return null
  if (!Number.isFinite(offWrong) || !Number.isFinite(onWrong)) return null

  const timeReductionRate = Math.max(0, (offSeconds - onSeconds) / offSeconds)
  const wrongAvoidedPerIncident = Math.max(0, offWrong - onWrong)
  const wrongReductionRate = offWrong > 0 ? Math.max(0, (offWrong - onWrong) / offWrong) : 0
  const rounds = benchmarkResponse.rounds
  const seed = benchmarkResponse.seed
  const seeds = benchmarkResponse.seeds
  const perSeed = Array.isArray(benchmarkResponse.per_seed) ? benchmarkResponse.per_seed : []

  const timeCuts = []
  const wrongDiffs = []
  for (const ps of perSeed) {
    const po = ps?.memory_off
    const pn = ps?.memory_on
    if (po && pn && Number(po.avg_seconds_to_recovery) > 0) {
      timeCuts.push(Math.max(0, (Number(po.avg_seconds_to_recovery) - Number(pn.avg_seconds_to_recovery)) / Number(po.avg_seconds_to_recovery)) * 100)
    }
    if (po && pn) {
      wrongDiffs.push(Math.max(0, Number(po.avg_wrong_attempts) - Number(pn.avg_wrong_attempts)))
    }
  }

  const timePct = Number((timeReductionRate * 100).toFixed(1))
  const sourceText = Array.isArray(seeds) && seeds.length > 1
    ? `Based on our benchmark: ${rounds} rounds across ${seeds.length} seeds (${seeds[0]}-${seeds[seeds.length - 1]}), memory the only difference. Your results will vary.`
    : `Based on our benchmark: ${rounds} rounds, seed ${seed}, memory the only difference. Your results will vary.`

  return {
    rounds,
    seed,
    seeds,
    off_avg_seconds: offSeconds,
    on_avg_seconds: onSeconds,
    off_avg_wrong_attempts: offWrong,
    on_avg_wrong_attempts: onWrong,
    time_to_fix_reduction_rate: timeReductionRate,
    time_to_fix_reduction_pct: timePct,
    time_to_fix_reduction_pct_min: timeCuts.length ? Number(Math.min(...timeCuts).toFixed(1)) : timePct,
    time_to_fix_reduction_pct_max: timeCuts.length ? Number(Math.max(...timeCuts).toFixed(1)) : timePct,
    wrong_attempts_avoided_per_incident: wrongAvoidedPerIncident,
    wrong_attempts_avoided_min: wrongDiffs.length ? Number(Math.min(...wrongDiffs).toFixed(2)) : Number(wrongAvoidedPerIncident.toFixed(2)),
    wrong_attempts_avoided_max: wrongDiffs.length ? Number(Math.max(...wrongDiffs).toFixed(2)) : Number(wrongAvoidedPerIncident.toFixed(2)),
    wrong_attempts_reduction_rate: wrongReductionRate,
    wrong_attempts_reduction_pct: Number((wrongReductionRate * 100).toFixed(1)),
    source_text: sourceText,
  }
}

export function calculateBusinessImpact(inputs, rates) {
  if (!rates) return null

  const incidents = Math.max(0, Number(inputs.incidentsPerMonth) || 0)
  const avgMins = Math.max(0, Number(inputs.avgMinutesToResolve) || 0)
  const costPerMin = Math.max(0, Number(inputs.downtimeCostPerMinute) || 0)
  const engineers = Math.max(1, Math.floor(Number(inputs.oncallEngineers) || 1))
  const currency = inputs.currency === 'INR' ? 'INR' : 'USD'

  const timeReduction = rates.time_to_fix_reduction_rate
  const wrongDiff = rates.wrong_attempts_avoided_per_incident

  const downtimeMinutesBefore = incidents * avgMins
  const minutesSavedPerMonth = downtimeMinutesBefore * timeReduction
  const downtimeMinutesAfter = Math.max(0, downtimeMinutesBefore - minutesSavedPerMonth)

  const costBeforePerMonth = downtimeMinutesBefore * costPerMin
  const costSavedPerMonth = minutesSavedPerMonth * costPerMin
  const costAfterPerMonth = Math.max(0, costBeforePerMonth - costSavedPerMonth)
  const costSavedPerYear = costSavedPerMonth * 12

  const wrongActionsBefore = incidents * rates.off_avg_wrong_attempts
  const wrongActionsAfter = incidents * rates.on_avg_wrong_attempts
  const wrongActionsAvoidedPerMonth = incidents * wrongDiff

  const engineerHoursSavedPerMonth = minutesSavedPerMonth / 60
  const hoursSavedPerEngineer = engineerHoursSavedPerMonth / engineers

  return {
    inputs: {
      incidentsPerMonth: incidents,
      avgMinutesToResolve: avgMins,
      downtimeCostPerMinute: costPerMin,
      currency,
      oncallEngineers: engineers,
    },
    outputs: {
      downtimeMinutesBefore,
      downtimeMinutesAfter,
      minutesSavedPerMonth,
      costBeforePerMonth,
      costAfterPerMonth,
      costSavedPerMonth,
      costSavedPerYear,
      wrongActionsBefore,
      wrongActionsAfter,
      wrongActionsAvoidedPerMonth,
      engineerHoursSavedPerMonth,
      hoursSavedPerEngineer,
    },
  }
}

export function formatCurrency(amount, currency = 'USD') {
  const num = Number(amount) || 0
  const locale = currency === 'INR' ? 'en-IN' : 'en-US'
  const decimals = num > 0 && num < 100 && !Number.isInteger(num) ? 2 : 0
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: currency === 'INR' ? 'INR' : 'USD',
    maximumFractionDigits: decimals,
  }).format(num)
}

export function formatNum(val, decimals = 1) {
  const num = Number(val) || 0
  if (Number.isInteger(num)) return num.toLocaleString()
  return Number(num.toFixed(decimals)).toLocaleString()
}
