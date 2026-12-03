import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { X, Code2 } from 'lucide-react'
import { api } from './api'
import Sidebar from './components/Sidebar'
import TopBar from './components/TopBar'
import HealthScoreGauge from './components/HealthScoreGauge'
import InvestigationCard from './components/InvestigationCard'
import ServiceTopology from './components/ServiceTopology'
import LatencyChart from './components/LatencyChart'
import IncidentTimeline from './components/IncidentTimeline'
import ApprovalCard from './components/ApprovalCard'
import IncidentTable from './components/IncidentTable'
import CodeFixCard from './components/CodeFixCard'
import MemoryView from './components/MemoryView'
import BenchmarkView from './components/BenchmarkView'
import BusinessImpactView from './components/BusinessImpactView'
import AuditPolicyView from './components/AuditPolicyView'
import IntegrationsView from './components/IntegrationsView'
import CountUp from './components/CountUp'

const RANGE_SECONDS = {
  '30s': 30,
  '15m': 15 * 60,
  '1h': 60 * 60,
}

export default function App() {
  const [tab, setTab] = useState('overview')
  const [st, setSt] = useState({ online: false })
  const [initialLoading, setInitialLoading] = useState(true)
  const [hist, setHist] = useState([]) // [{ ts, p95_ms }]
  const [diag, setDiag] = useState({ off: null, on: null })
  const [diagBusy, setDiagBusy] = useState({ off: false, on: false })
  const [diagNote, setDiagNote] = useState({ off: '', on: '' })
  const [activeArm, setActiveArm] = useState('on')
  const diagAbortRef = useRef({ off: null, on: null })
  const diagGenRef = useRef({ off: 0, on: 0 })
  const [fixes, setFixes] = useState({ off: null, on: null })
  const [busy, setBusy] = useState('')
  const [mem, setMem] = useState([])
  const [incidents, setIncidents] = useState([])
  const [auditEntries, setAuditEntries] = useState([])
  const [services, setServices] = useState([])
  const [integrations, setIntegrations] = useState({})
  const [selectedService, setSelectedService] = useState('all')
  const [timeRange, setTimeRange] = useState('15m')
  const [selectedFault, setSelectedFault] = useState('pool_exhaustion')
  const [toast, setToast] = useState('')
  const [codefixProposal, setCodefixProposal] = useState(null)
  const [codefixResult, setCodefixResult] = useState(null)
  const [codefixApplying, setCodefixApplying] = useState(false)
  const [rollingBack, setRollingBack] = useState(false)
  const [faultMarkerTs, setFaultMarkerTs] = useState(null)
  const [fixMarkerTs, setFixMarkerTs] = useState(null)
  const [diagTs, setDiagTs] = useState(null)
  const [recoveredFlash, setRecoveredFlash] = useState(false)
  const [selectedIncidentId, setSelectedIncidentId] = useState(null)
  const prevDegradedRef = useRef(false)
  const selectedIncidentIdRef = useRef(null)
  const activeDiagIncIdRef = useRef(null)
  selectedIncidentIdRef.current = selectedIncidentId

  const fail = (e) => {
    const raw = e?.message || String(e || '')
    const isNullRead =
      e instanceof TypeError ||
      /cannot read propert|null|undefined|reading 'incident_id'|reading 'id'/i.test(raw)
    setToast(isNullRead || !raw ? 'No active incident' : raw)
    setTimeout(() => setToast(''), 5000)
  }

  const refreshMemory = useCallback(() => api.memory().then(setMem).catch(() => {}), [])
  const refreshIncidents = useCallback(() => api.incidents().then(setIncidents).catch(() => {}), [])
  const refreshServices = useCallback(() => api.services().then(setServices).catch(() => {}), [])
  const refreshAudit = useCallback(() => api.audit().then((r) => setAuditEntries(Array.isArray(r) ? r : [])).catch(() => {}), [])
  const refreshIntegrations = useCallback(() => api.integrations().then(setIntegrations).catch(() => {}), [])

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const [s, incList, cfStatus, audList] = await Promise.all([
          api.state(),
          api.incidents(),
          api.codefixStatus().catch(() => ({})),
          api.audit().catch(() => []),
        ])
        if (!alive || !s || typeof s !== 'object') return
        setSt(s)
        setInitialLoading(false)
        if (Array.isArray(audList)) setAuditEntries(audList.filter(Boolean))

        const nowSec = Date.now() / 1000
        const nowDegraded = Boolean(s?.fault || s?.errors > 0 || s?.p95_ms > 500)
        if (nowDegraded && !prevDegradedRef.current) {
          setFaultMarkerTs(nowSec)
          setRecoveredFlash(false)
        }
        prevDegradedRef.current = nowDegraded

        if (s?.online) {
          setHist((h) => [...h.slice(-240), { ts: nowSec, p95_ms: Number(s?.p95_ms) || 0 }])
        }

        if (Array.isArray(incList)) {
          const validList = incList.filter(Boolean)
          setIncidents(validList)
          const active = validList.find(
            (i) =>
              ['OPEN', 'APPROVED', 'APPLIED'].includes(i?.state) ||
              ['detected', 'codefix_proposed'].includes(i?.status)
          )
          const selected = selectedIncidentIdRef.current
            ? validList.find((i) => i?.id === selectedIncidentIdRef.current)
            : null
          const diagMatched = activeDiagIncIdRef.current
            ? validList.find((i) => i?.id === activeDiagIncIdRef.current)
            : null
          const target = selected || diagMatched || active || null
          if (target?.id) {
            if (target?.codefix_proposal) {
              setCodefixProposal({ ...target.codefix_proposal, incident_id: target.id })
            }
            if (target?.codefix_result) {
              setCodefixResult({ ...target.codefix_result, incident_id: target.id })
            }
            if (target?.fix_result) {
              setFixes((f) => ({ ...f, on: { ...target.fix_result, incident_id: target.id } }))
            }
          }
          if (cfStatus?.proposal && active?.id) {
            const propIncId = cfStatus?.proposal?.incident_id
            if (!propIncId || propIncId === active.id) {
              setCodefixProposal((prev) =>
                prev?.incident_id === (propIncId || active.id)
                  ? prev
                  : { ...cfStatus.proposal, incident_id: propIncId || active.id }
              )
              if (
                cfStatus?.result &&
                (!cfStatus.result?.incident_id || cfStatus.result?.incident_id === active.id)
              ) {
                setCodefixResult({ ...cfStatus.result, incident_id: active.id })
              }
            }
          }
        }
      } catch {
        if (alive) {
          setSt((s) => ({ ...s, online: false }))
          setInitialLoading(false)
        }
      }
    }
    tick()
    refreshMemory()
    refreshServices()
    refreshIntegrations()
    const id = setInterval(tick, 1000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [refreshMemory, refreshServices, refreshIntegrations])

  const resetRun = () => {
    ;['off', 'on'].forEach((arm) => {
      diagGenRef.current[arm] += 1
      if (diagAbortRef.current[arm]) {
        diagAbortRef.current[arm].abort()
        diagAbortRef.current[arm] = null
      }
    })
    setDiagBusy({ off: false, on: false })
    setDiagNote({ off: '', on: '' })
    setDiag({ off: null, on: null })
    setFixes({ off: null, on: null })
    setCodefixProposal(null)
    setCodefixResult(null)
    setFaultMarkerTs(null)
    setFixMarkerTs(null)
    setDiagTs(null)
    setRecoveredFlash(false)
    setSelectedIncidentId(null)
  }

  const run = async (name, fn) => {
    setBusy(name)
    try {
      await fn()
    } catch (e) {
      fail(e)
    }
    setBusy('')
  }

  const breakIt = () =>
    run('break', async () => {
      resetRun()
      setFaultMarkerTs(Date.now() / 1000)
      await api.breakIt(selectedFault)
      refreshAudit()
    })

  const reset = () =>
    run('reset', async () => {
      resetRun()
      setHist([])
      await api.reset()
      refreshIncidents()
      refreshAudit()
    })

  const handleCodefixFollowup = async (evidence, incId = null) => {
    if (evidence?.has_code_bug) {
      try {
        const prop = await api.codefixPropose(incId || undefined)
        setCodefixProposal(
          incId && prop ? { ...prop, incident_id: prop?.incident_id || incId } : prop || null
        )
      } catch (e) {
        console.error('codefix proposal error', e)
      }
    }
  }

  const diagnose = async (useMemory, { forceOffline = false, customNote = '' } = {}) => {
    const arm = useMemory ? 'on' : 'off'
    setSelectedIncidentId(null)
    setActiveArm(arm)
    diagGenRef.current[arm] += 1
    const gen = diagGenRef.current[arm]
    if (diagAbortRef.current[arm]) diagAbortRef.current[arm].abort()
    const controller = new AbortController()
    diagAbortRef.current[arm] = controller

    setDiagBusy((b) => ({ ...b, [arm]: true }))
    setDiagNote((n) => ({ ...n, [arm]: customNote }))

    let timeoutId = null
    if (!forceOffline) {
      timeoutId = setTimeout(async () => {
        if (diagGenRef.current[arm] !== gen) return
        controller.abort()
        diagGenRef.current[arm] += 1
        try {
          const fallbackRes = await api.diagnose(useMemory, { forceOffline: true })
          setDiag((d) => ({ ...d, [arm]: fallbackRes }))
          setDiagTs(Date.now() / 1000)
          setDiagNote((n) => ({ ...n, [arm]: 'Gemini exceeded 25s — showing offline heuristic fallback.' }))
          await handleCodefixFollowup(fallbackRes?.evidence, fallbackRes?.incident_id)
          refreshAudit()
        } catch (e) {
          fail(e)
        } finally {
          setDiagBusy((b) => ({ ...b, [arm]: false }))
        }
      }, 25000)
    }

    try {
      const r = await api.diagnose(useMemory, { forceOffline, signal: controller.signal })
      if (diagGenRef.current[arm] !== gen) return
      if (timeoutId) clearTimeout(timeoutId)
      setDiag((d) => ({ ...d, [arm]: r }))
      setDiagTs(Date.now() / 1000)
      if (r?.diagnosis?.gemini_fallback && !customNote) {
        setDiagNote((n) => ({ ...n, [arm]: 'Gemini timed out — fell back to offline heuristic.' }))
      }
      await handleCodefixFollowup(r?.evidence, r?.incident_id)
      refreshAudit()
    } catch (e) {
      if (e.name === 'AbortError' || diagGenRef.current[arm] !== gen) return
      fail(e)
    } finally {
      if (timeoutId) clearTimeout(timeoutId)
      if (diagGenRef.current[arm] === gen) setDiagBusy((b) => ({ ...b, [arm]: false }))
    }
  }

  const diagnoseBoth = async ({ forceOffline = false } = {}) => {
    setSelectedIncidentId(null)
    diagGenRef.current.off += 1
    diagGenRef.current.on += 1
    const genOff = diagGenRef.current.off
    const genOn = diagGenRef.current.on
    ;['off', 'on'].forEach((arm) => {
      if (diagAbortRef.current[arm]) diagAbortRef.current[arm].abort()
    })
    const controller = new AbortController()
    diagAbortRef.current.off = controller
    diagAbortRef.current.on = controller

    setDiagBusy({ off: true, on: true })
    setDiagNote({ off: '', on: '' })

    let timeoutId = null
    if (!forceOffline) {
      timeoutId = setTimeout(async () => {
        if (diagGenRef.current.off !== genOff && diagGenRef.current.on !== genOn) return
        controller.abort()
        diagGenRef.current.off += 1
        diagGenRef.current.on += 1
        try {
          const fb = await api.diagnoseBoth({ forceOffline: true })
          setDiag({ off: fb.off, on: fb.on })
          setDiagTs(Date.now() / 1000)
          setDiagNote({
            off: 'Gemini exceeded 25s — showing offline heuristic fallback.',
            on: 'Gemini exceeded 25s — showing offline heuristic fallback.',
          })
          await handleCodefixFollowup(fb?.evidence, fb?.on?.incident_id || fb?.off?.incident_id)
          refreshAudit()
        } catch (e) {
          fail(e)
        } finally {
          setDiagBusy({ off: false, on: false })
        }
      }, 25000)
    }

    try {
      const res = await api.diagnoseBoth({ forceOffline, signal: controller.signal })
      if (diagGenRef.current.off !== genOff && diagGenRef.current.on !== genOn) return
      if (timeoutId) clearTimeout(timeoutId)
      setDiag({ off: res?.off, on: res?.on })
      setDiagTs(Date.now() / 1000)
      setDiagNote({
        off: res?.off?.diagnosis?.gemini_fallback ? 'Gemini timed out — fell back to offline heuristic.' : '',
        on: res?.on?.diagnosis?.gemini_fallback ? 'Gemini timed out — fell back to offline heuristic.' : '',
      })
      await handleCodefixFollowup(res?.evidence, res?.on?.incident_id || res?.off?.incident_id)
      refreshAudit()
    } catch (e) {
      if (e.name === 'AbortError') return
      fail(e)
    } finally {
      if (timeoutId) clearTimeout(timeoutId)
      setDiagBusy((b) => ({
        off: diagGenRef.current.off === genOff ? false : b.off,
        on: diagGenRef.current.on === genOn ? false : b.on,
      }))
    }
  }

  const triggerRecoveredFlash = () => {
    setFixMarkerTs(Date.now() / 1000)
    setRecoveredFlash(true)
    setTimeout(() => setRecoveredFlash(false), 5000)
  }

  const approve = (which) =>
    run('fix-' + which, async () => {
      const d = diag?.[which] || activeDiagData
      const usedIncId =
        d?.incident_id || d?.diagnosis?.incident_id || currentIncident?.id || null
      if (!usedIncId || !d?.diagnosis?.action) {
        setToast('No active incident')
        setTimeout(() => setToast(''), 4000)
        return
      }
      const r = await api.fix({
        action: d.diagnosis.action,
        diagnosis: d.diagnosis,
        evidence: d.evidence,
        use_memory: which === 'on',
        approval_id: d?.approval_id || d?.diagnosis?.approval_id,
        incident_id: usedIncId,
      })
      setFixes((f) => ({
        ...f,
        [which]: r ? { ...r, incident_id: usedIncId || r?.incident_id } : null,
      }))
      if (r?.recovered) triggerRecoveredFlash()
      refreshMemory()
      refreshIncidents()
      refreshAudit()
    })

  const approveCodefix = async () => {
    const activeProposal = currentIncident?.codefix_proposal || codefixProposal
    const usedIncId = activeProposal?.incident_id || currentIncident?.id || null
    if (!activeProposal || !usedIncId) {
      setToast('No active incident')
      setTimeout(() => setToast(''), 4000)
      return
    }
    setCodefixApplying(true)
    try {
      const res = await api.codefixApprove(
        activeProposal,
        activeProposal?.approval_id || currentIncident?.approval_id,
        usedIncId
      )
      setCodefixResult(res ? { ...res, incident_id: usedIncId || res?.incident_id } : null)
      if (res?.recovered) triggerRecoveredFlash()
      refreshMemory()
      refreshIncidents()
      refreshAudit()
    } catch (e) {
      fail(e)
    }
    setCodefixApplying(false)
  }

  const handleReject = async () => {
    const incId =
      currentIncident?.id || activeDiagData?.incident_id || diag?.[activeArm]?.incident_id || null
    if (!incId) {
      setToast('No active incident')
      setTimeout(() => setToast(''), 4000)
      return
    }
    try {
      await api.reject(incId, 'Rejected by operator in Command Center')
      setToast('Incident proposal rejected and logged to audit chain.')
      setTimeout(() => setToast(''), 4000)
      resetRun()
      refreshIncidents()
      refreshAudit()
    } catch (e) {
      fail(e)
    }
  }

  const clearMemory = async () => {
    await api.clearMemory().catch(fail)
    refreshMemory()
  }

  const handleRollback = async (incidentId) => {
    const targetIncId = incidentId || currentIncident?.id || activeDiagData?.incident_id || null
    if (!targetIncId) {
      setToast('No active incident')
      setTimeout(() => setToast(''), 4000)
      return
    }
    setRollingBack(true)
    try {
      await api.rollback(targetIncId)
      setToast('Rollback completed: state restored and audit entry logged.')
      setTimeout(() => setToast(''), 4000)
      setFixes({ off: null, on: null })
      setCodefixResult(null)
      setRecoveredFlash(false)
      refreshIncidents()
      refreshAudit()
    } catch (e) {
      fail(e)
    }
    setRollingBack(false)
  }

  const filteredIncidents = (Array.isArray(incidents) ? incidents : []).filter(
    (i) => i && (selectedService === 'all' || (i?.service || 'checkout') === selectedService)
  )

  const activeIncident = filteredIncidents.find(
    (i) =>
      ['OPEN', 'APPROVED', 'APPLIED'].includes(i?.state) ||
      ['detected', 'codefix_proposed'].includes(i?.status)
  )
  const activeDiagData = diag?.[activeArm] || diag?.on || diag?.off || null
  const diagIncId = activeDiagData?.incident_id || activeDiagData?.diagnosis?.incident_id || null
  activeDiagIncIdRef.current = diagIncId

  const currentIncident =
    (selectedIncidentId ? filteredIncidents.find((i) => i?.id === selectedIncidentId) : null) ||
    (diagIncId ? filteredIncidents.find((i) => i?.id === diagIncId) : null) ||
    activeIncident ||
    null

  const selectIncident = (inc) => {
    if (!inc?.id) return
    setSelectedIncidentId(inc.id)
    setDiagNote({ off: '', on: '' })
    if (inc?.diagnosis && inc?.evidence) {
      setDiag({
        off: null,
        on: {
          diagnosis: inc.diagnosis,
          evidence: inc.evidence,
          use_memory: true,
          approval_id: inc?.approval_id || inc?.diagnosis?.approval_id,
          incident_id: inc.id,
        },
      })
      setActiveArm('on')
    } else {
      setDiag({ off: null, on: null })
    }
    setCodefixProposal(inc?.codefix_proposal ? { ...inc.codefix_proposal, incident_id: inc.id } : null)
    setCodefixResult(inc?.codefix_result ? { ...inc.codefix_result, incident_id: inc.id } : null)
    setFixes({
      off: null,
      on: inc?.fix_result ? { ...inc.fix_result, incident_id: inc.id } : null,
    })
  }

  const degraded = Boolean(st?.fault || st?.errors > 0 || st?.p95_ms > 500)
  const canDiagnose = Boolean(st?.online && degraded)
  const rawFixResult = fixes?.[activeArm] || fixes?.on || fixes?.off || null
  const activeFixResult =
    rawFixResult &&
    (!currentIncident?.id || !rawFixResult?.incident_id || rawFixResult?.incident_id === currentIncident?.id)
      ? rawFixResult
      : currentIncident?.fix_result
        ? { ...currentIncident.fix_result, incident_id: currentIncident?.id }
        : null
  const evidence = activeDiagData?.evidence || currentIncident?.evidence

  // Real KPI computations
  const openCount = filteredIncidents.filter(
    (i) => ['OPEN', 'APPROVED', 'APPLIED'].includes(i.state) || ['detected', 'codefix_proposed'].includes(i.status)
  ).length
  const needsApprovalCount = filteredIncidents.filter(
    (i) =>
      (i.state === 'OPEN' || ['detected', 'codefix_proposed'].includes(i.status)) &&
      (i.policy_decision?.decision === 'NEEDS_APPROVAL' || !i.policy_decision)
  ).length
  const todayStartSec = new Date().setHours(0, 0, 0, 0) / 1000
  const resolvedTodayCount = filteredIncidents.filter(
    (i) =>
      (i.state === 'VERIFIED' || i.status === 'VERIFIED') &&
      ((i.resolved_at || i.started_at || 0) >= todayStartSec)
  ).length
  const mttfValues = filteredIncidents
    .filter((i) => i.state === 'VERIFIED' || i.status === 'VERIFIED')
    .map((i) => i.fix_result?.seconds_to_resolve)
    .filter((v) => typeof v === 'number')
  const meanTimeToFix =
    mttfValues.length > 0
      ? Number((mttfValues.reduce((a, b) => a + b, 0) / mttfValues.length).toFixed(2))
      : null

  // Windowed samples for LatencyChart
  const cutoffSec = Date.now() / 1000 - (RANGE_SECONDS[timeRange] || 900)
  const windowedSamples = hist.filter((s) => s.ts >= cutoffSec)

  const handleResetDemoData = () => {
    resetRun()
    refreshMemory()
    refreshIncidents()
    refreshAudit()
    setToast('Demo data reset successfully.')
    setTimeout(() => setToast(''), 4000)
  }

  const handleMemoryReset = (modeLabel) => {
    refreshMemory()
    api.state().then(setSt).catch(() => {})
    setToast(
      modeLabel === 'trained'
        ? 'Memory reset to trained (seeded history loaded).'
        : 'Memory reset to untrained (empty).'
    )
    setTimeout(() => setToast(''), 4000)
  }

  const cardAnim = (idx) => ({
    initial: { opacity: 0, y: 10 },
    animate: { opacity: 1, y: 0 },
    transition: { duration: 0.25, delay: idx * 0.04 },
  })

  return (
    <div className="relative flex h-[100dvh] w-full overflow-hidden gap-4 p-4">
      <Sidebar
        tab={tab}
        setTab={setTab}
        online={st.online}
        mode={st.mode}
        onResetDemoData={handleResetDemoData}
      />

      <div className="flex-1 min-w-0 min-h-0 flex flex-col gap-4">
        <TopBar
          st={st}
          services={services}
          selectedService={selectedService}
          setSelectedService={setSelectedService}
          timeRange={timeRange}
          setTimeRange={setTimeRange}
          selectedFault={selectedFault}
          setSelectedFault={setSelectedFault}
          onBreak={breakIt}
          onReset={reset}
          busy={busy}
          integrations={integrations}
          onMemoryReset={handleMemoryReset}
        />

        <main className="flex-1 min-w-0 min-h-0 overflow-y-auto pr-1">
          {tab === 'memory' ? (
            <MemoryView items={mem} onClear={clearMemory} />
          ) : tab === 'benchmark' ? (
            <BenchmarkView />
          ) : tab === 'business_impact' ? (
            <BusinessImpactView />
          ) : tab === 'audit_policy' ? (
            <AuditPolicyView />
          ) : tab === 'integrations' ? (
            <IntegrationsView demoMode={Boolean(st.demo_mode)} />
          ) : initialLoading ? (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
              <div className="xl:col-span-3 space-y-4">
                <div className="glass-card h-72 animate-pulse" />
                <div className="glass-card h-80 animate-pulse" />
              </div>
              <div className="xl:col-span-5 space-y-4">
                <div className="glass-card h-56 animate-pulse" />
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {[1, 2, 3, 4].map((i) => (
                    <div key={i} className="glass-card h-24 animate-pulse" />
                  ))}
                </div>
                <div className="glass-card h-56 animate-pulse" />
              </div>
              <div className="xl:col-span-4 space-y-4">
                <div className="glass-card h-96 animate-pulse" />
                <div className="glass-card h-52 animate-pulse" />
              </div>
            </div>
          ) : (
            <div className="space-y-4 pb-8">
              {!st.online && (
                <div className="glass-card p-4 border-[#F87171]/40 text-[#F87171] text-xs font-medium">
                  Cannot reach the agent API. Start it with{' '}
                  <code className="px-1.5 py-0.5 rounded bg-black/40 font-mono">python start.py</code>{' '}
                  — this dashboard reconnects automatically.
                </div>
              )}

              {/* 3-Column Incident Command Center Grid */}
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
                {/* LEFT COLUMN */}
                <div className="xl:col-span-3 space-y-4">
                  <motion.div {...cardAnim(0)}>
                    <HealthScoreGauge st={st} incidents={filteredIncidents} />
                  </motion.div>
                  <motion.div {...cardAnim(1)}>
                    <InvestigationCard
                      arm={activeArm}
                      setArm={setActiveArm}
                      diag={diag}
                      diagBusy={diagBusy}
                      diagNote={diagNote}
                      fixes={fixes}
                      canRun={canDiagnose}
                      isGeminiMode={st.mode === 'gemini'}
                      onRunSingle={(useMem) => diagnose(useMem)}
                      onRunBoth={() => diagnoseBoth()}
                      onUseOffline={(useMem) =>
                        diagnose(useMem, {
                          forceOffline: true,
                          customNote: 'Switched to offline heuristic manually.',
                        })
                      }
                    />
                  </motion.div>
                </div>

                {/* CENTER COLUMN */}
                <div className="xl:col-span-5 space-y-4">
                  <motion.div {...cardAnim(2)}>
                    <ServiceTopology
                      st={st}
                      incident={currentIncident}
                      evidence={evidence}
                      recoveredFlash={recoveredFlash}
                    />
                  </motion.div>

                  {/* 4 Real KPI Tiles */}
                  <motion.div {...cardAnim(3)} className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    {[
                      {
                        label: 'Open Incidents',
                        value: st.online ? openCount : null,
                        color: openCount > 0 ? '#F5B748' : '#2DD4BF',
                      },
                      {
                        label: 'Needs Approval',
                        value: st.online ? needsApprovalCount : null,
                        color: needsApprovalCount > 0 ? '#F87171' : '#2DD4BF',
                      },
                      {
                        label: 'Resolved Today',
                        value: st.online ? resolvedTodayCount : null,
                        color: '#34D399',
                      },
                      {
                        label: 'Mean Time To Fix',
                        value: meanTimeToFix,
                        decimals: 2,
                        suffix: 's',
                        color: '#22D3EE',
                      },
                    ].map((tile) => (
                      <div key={tile.label} className="glass-card p-3.5">
                        <p className="text-xs text-[#7FA8A8] leading-tight">{tile.label}</p>
                        <p className="text-2xl font-bold mt-1.5" style={{ color: tile.color }}>
                          <CountUp
                            value={tile.value}
                            decimals={tile.decimals || 0}
                            suffix={tile.suffix || ''}
                          />
                        </p>
                      </div>
                    ))}
                  </motion.div>

                  <motion.div {...cardAnim(4)}>
                    <LatencyChart
                      samples={windowedSamples}
                      faultMarkerTs={faultMarkerTs}
                      fixMarkerTs={fixMarkerTs}
                      degraded={degraded}
                      timeRange={timeRange}
                      online={st.online}
                    />
                  </motion.div>
                </div>

                {/* RIGHT COLUMN */}
                <div className="xl:col-span-4 space-y-4">
                  <motion.div {...cardAnim(5)}>
                    <IncidentTimeline
                      incident={currentIncident}
                      diagData={activeDiagData}
                      fixResult={activeFixResult}
                      auditEntries={auditEntries}
                      faultMarkerTs={faultMarkerTs}
                      diagTs={diagTs}
                      fixTs={fixMarkerTs}
                    />
                  </motion.div>
                  <motion.div {...cardAnim(6)}>
                    <ApprovalCard
                      diagData={activeDiagData}
                      incident={currentIncident}
                      codefixProposal={codefixProposal}
                      codefixResult={codefixResult}
                      fixResult={activeFixResult}
                      applying={busy.startsWith('fix')}
                      codefixApplying={codefixApplying}
                      rollingBack={rollingBack}
                      onApproveInfra={() => approve(diag?.[activeArm] ? activeArm : diag?.on ? 'on' : 'off')}
                      onApproveCodefix={approveCodefix}
                      onReject={handleReject}
                      onRollback={(incId) => handleRollback(incId || currentIncident?.id || null)}
                    />
                  </motion.div>
                </div>
              </div>

              {/* Code Fix Diff & Sandbox Card when code bug detected */}
              {(currentIncident?.codefix_proposal ||
                (codefixProposal &&
                  (!currentIncident?.id ||
                    !codefixProposal?.incident_id ||
                    codefixProposal?.incident_id === currentIncident?.id))) && (
                <motion.div {...cardAnim(7)} className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="text-base font-bold flex items-center gap-2 text-[#E6FFFA]">
                      <Code2 className="text-[#22D3EE]" size={18} /> Real Code Fix Patch
                    </h2>
                    <span className="text-xs text-[#7FA8A8]">Pre-verified in pytest sandbox</span>
                  </div>
                  <CodeFixCard
                    proposal={
                      currentIncident?.codefix_proposal || {
                        ...codefixProposal,
                        incident_id: currentIncident?.id || codefixProposal?.incident_id,
                      }
                    }
                    applying={codefixApplying}
                    onApprove={approveCodefix}
                    result={
                      (codefixResult &&
                        (!currentIncident?.id ||
                          !codefixResult?.incident_id ||
                          codefixResult?.incident_id === currentIncident?.id)
                        ? codefixResult
                        : null) || currentIncident?.codefix_result
                    }
                    onRollback={() =>
                      handleRollback(
                        (currentIncident?.codefix_proposal || codefixProposal)?.incident_id ||
                          currentIncident?.id ||
                          null
                      )
                    }
                    rollingBack={rollingBack}
                  />
                </motion.div>
              )}

              {/* BOTTOM FULL WIDTH: Incident Table */}
              <motion.div {...cardAnim(8)}>
                <IncidentTable
                  incidents={filteredIncidents}
                  onSelectIncident={selectIncident}
                />
              </motion.div>
            </div>
          )}
        </main>
      </div>

      <AnimatePresence>
        {toast && (
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="fixed bottom-5 right-5 z-50 glass-card px-4 py-3 text-xs font-medium text-[#2DD4BF] flex items-center gap-3 max-w-sm"
          >
            <span>{toast}</span>
            <button onClick={() => setToast('')} aria-label="Dismiss notification">
              <X size={14} />
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
