import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Timer,
  TriangleAlert,
  Database,
  Brain,
  Flame,
  RotateCcw,
  Activity,
  ArrowUpRight,
  X,
  Siren,
  CheckCircle2,
  HardDrive,
  Code2,
  Filter,
  Radio,
  Layers,
  GitPullRequest,
  ExternalLink,
} from 'lucide-react'
import { api } from './api'
import Sidebar from './components/Sidebar'
import StatsCard from './components/StatsCard'
import Sparkline from './components/Sparkline'
import Pipeline from './components/Pipeline'
import DiagnosisCard from './components/DiagnosisCard'
import CodeFixCard from './components/CodeFixCard'
import MemoryView from './components/MemoryView'
import BenchmarkView from './components/BenchmarkView'
import AuditPolicyView from './components/AuditPolicyView'
import BusinessImpactView from './components/BusinessImpactView'

const FAULT_OPTIONS = [
  { id: 'pool_exhaustion', label: 'Pool Exhaustion' },
  { id: 'slow_query', label: 'Slow Query' },
  { id: 'bad_deploy', label: 'Bad Deploy (v3.8.3)' },
  { id: 'memory_leak', label: 'Memory Leak' },
  { id: 'downstream_timeout', label: 'Downstream Timeout' },
  { id: 'cache_disabled', label: 'Cache Disabled' },
  { id: 'discount_null', label: 'Code Bug: Discount Null (AttributeError)' },
  { id: 'off_by_one', label: 'Code Bug: Off-By-One (IndexError)' },
  { id: 'key_error', label: 'Code Bug: Missing Dict Key (KeyError)' },
]

const SOURCE_STYLES = {
  datadog: 'bg-purple-500/15 border-purple-500/30 text-purple-300',
  sentry: 'bg-rose-500/15 border-rose-500/30 text-rose-300',
  prometheus: 'bg-orange-500/15 border-orange-500/30 text-orange-300',
  cloudwatch: 'bg-amber-500/15 border-amber-500/30 text-amber-300',
  auto_detected: 'bg-cyan-500/15 border-cyan-500/30 text-cyan-300',
  generic: 'bg-slate-500/15 border-slate-500/30 text-slate-300',
}

const SOURCE_LABELS = {
  datadog: 'Datadog',
  sentry: 'Sentry',
  prometheus: 'Prometheus',
  cloudwatch: 'CloudWatch',
  auto_detected: 'Auto-detected',
  generic: 'Generic',
}

function SourceBadge({ source }) {
  const norm = (source || 'auto_detected').toLowerCase()
  const cls = SOURCE_STYLES[norm] || SOURCE_STYLES.generic
  const label = SOURCE_LABELS[norm] || source
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}`}>
      <Radio size={11} /> {label}
    </span>
  )
}

export default function App() {
  const [tab, setTab] = useState('overview')
  const [st, setSt] = useState({ online: false })
  const [hist, setHist] = useState([])
  const [diag, setDiag] = useState({ off: null, on: null })
  const [diagBusy, setDiagBusy] = useState({ off: false, on: false })
  const [diagNote, setDiagNote] = useState({ off: '', on: '' })
  const diagAbortRef = useRef({ off: null, on: null })
  const diagGenRef = useRef({ off: 0, on: 0 })
  const [fixes, setFixes] = useState({ off: null, on: null })
  const [busy, setBusy] = useState('')
  const [mem, setMem] = useState([])
  const [incidents, setIncidents] = useState([])
  const [services, setServices] = useState([])
  const [selectedService, setSelectedService] = useState('all')
  const [selectedFault, setSelectedFault] = useState('pool_exhaustion')
  const [toast, setToast] = useState('')
  const [codefixProposal, setCodefixProposal] = useState(null)
  const [codefixResult, setCodefixResult] = useState(null)
  const [codefixApplying, setCodefixApplying] = useState(false)
  const [rollingBack, setRollingBack] = useState(false)

  const fail = (e) => {
    setToast(e.message || String(e))
    setTimeout(() => setToast(''), 5000)
  }

  const refreshMemory = useCallback(() => api.memory().then(setMem).catch(() => { }), [])
  const refreshIncidents = useCallback(() => api.incidents().then(setIncidents).catch(() => { }), [])
  const refreshServices = useCallback(() => api.services().then(setServices).catch(() => { }), [])

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const [s, incList, cfStatus] = await Promise.all([
          api.state(),
          api.incidents(),
          api.codefixStatus().catch(() => ({})),
        ])
        if (!alive) return
        setSt(s)
        if (Array.isArray(incList)) {
          setIncidents(incList)
          const active = incList.find(
            (i) => ['OPEN', 'APPROVED', 'APPLIED'].includes(i.state) || ['detected', 'codefix_proposed'].includes(i.status)
          )
          const target = active || (incList.length > 0 ? incList[incList.length - 1] : null)
          if (target?.codefix_proposal) {
            setCodefixProposal(target.codefix_proposal)
          }
          if (target?.codefix_result) {
            setCodefixResult(target.codefix_result)
          }
          if (target?.fix_result) {
            setFixes((f) => ({ ...f, on: target.fix_result }))
          }
        }
        if (s.online) setHist((h) => [...h.slice(-29), s.p95_ms])
        if (cfStatus?.proposal && !codefixProposal) {
          setCodefixProposal(cfStatus.proposal)
          if (cfStatus.result) setCodefixResult(cfStatus.result)
        }
      } catch {
        if (alive) setSt((s) => ({ ...s, online: false }))
      }
    }
    tick()
    refreshMemory()
    refreshServices()
    const id = setInterval(tick, 1000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [refreshMemory, refreshServices, codefixProposal])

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

  const breakIt = () => run('break', async () => { resetRun(); await api.breakIt(selectedFault) })
  const reset = () => run('reset', async () => { resetRun(); setHist([]); await api.reset(); refreshIncidents() })

  const handleCodefixFollowup = async (evidence) => {
    if (evidence?.has_code_bug) {
      try {
        const prop = await api.codefixPropose()
        setCodefixProposal(prop)
      } catch (e) {
        console.error('codefix proposal error', e)
      }
    }
  }

  const diagnose = async (useMemory, { forceOffline = false, customNote = '' } = {}) => {
    const arm = useMemory ? 'on' : 'off'
    diagGenRef.current[arm] += 1
    const gen = diagGenRef.current[arm]
    if (diagAbortRef.current[arm]) {
      diagAbortRef.current[arm].abort()
    }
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
          setDiagNote((n) => ({ ...n, [arm]: 'Gemini exceeded 25s — showing offline rules fallback.' }))
          await handleCodefixFollowup(fallbackRes.evidence)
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
      if (r.diagnosis?.gemini_fallback && !customNote) {
        setDiagNote((n) => ({ ...n, [arm]: 'Gemini timed out — fell back to offline rules.' }))
      }
      await handleCodefixFollowup(r.evidence)
    } catch (e) {
      if (e.name === 'AbortError' || diagGenRef.current[arm] !== gen) return
      fail(e)
    } finally {
      if (timeoutId) clearTimeout(timeoutId)
      if (diagGenRef.current[arm] === gen) {
        setDiagBusy((b) => ({ ...b, [arm]: false }))
      }
    }
  }

  const diagnoseBoth = async ({ forceOffline = false } = {}) => {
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
          setDiagNote({
            off: 'Gemini exceeded 25s — showing offline rules fallback.',
            on: 'Gemini exceeded 25s — showing offline rules fallback.',
          })
          await handleCodefixFollowup(fb.evidence)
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
      setDiag({ off: res.off, on: res.on })
      setDiagNote({
        off: res.off?.diagnosis?.gemini_fallback ? 'Gemini timed out — fell back to offline rules.' : '',
        on: res.on?.diagnosis?.gemini_fallback ? 'Gemini timed out — fell back to offline rules.' : '',
      })
      await handleCodefixFollowup(res.evidence)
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
  const approve = (which) =>
    run('fix-' + which, async () => {
      const d = diag[which]
      const r = await api.fix({
        action: d.diagnosis.action,
        diagnosis: d.diagnosis,
        evidence: d.evidence,
        use_memory: which === 'on',
        approval_id: d.approval_id || d.diagnosis?.approval_id,
        incident_id: d.incident_id || d.diagnosis?.incident_id || detectedIncident?.id,
      })
      setFixes((f) => ({ ...f, [which]: r }))
      refreshMemory()
      refreshIncidents()
    })
  const approveCodefix = async () => {
    if (!codefixProposal) return
    setCodefixApplying(true)
    try {
      const activeProposal = currentIncident?.codefix_proposal || codefixProposal
      const res = await api.codefixApprove(
        activeProposal,
        activeProposal?.approval_id || currentIncident?.approval_id,
        activeProposal?.incident_id || currentIncident?.id
      )
      setCodefixResult(res)
      refreshMemory()
      refreshIncidents()
    } catch (e) {
      fail(e)
    }
    setCodefixApplying(false)
  }
  const clearMemory = async () => {
    await api.clearMemory().catch(fail)
    refreshMemory()
  }

  const handleRollback = async (incidentId) => {
    setRollingBack(true)
    try {
      await api.rollback(incidentId)
      setToast('Rollback completed: state restored and audit entry logged')
      setTimeout(() => setToast(''), 4000)
      refreshIncidents()
      setFixes({ off: null, on: null })
      setCodefixResult(null)
    } catch (e) {
      fail(e)
    }
    setRollingBack(false)
  }

  // Filter incidents by service
  const filteredIncidents = incidents.filter(
    (i) => selectedService === 'all' || (i.service || 'checkout') === selectedService
  )

  const activeIncident = filteredIncidents.find(
    (i) => ['OPEN', 'APPROVED', 'APPLIED'].includes(i.state) || ['detected', 'codefix_proposed'].includes(i.status)
  )
  const latestIncident = filteredIncidents.length > 0 ? filteredIncidents[filteredIncidents.length - 1] : null
  const currentIncident = activeIncident || latestIncident
  const isVerified = currentIncident && (currentIncident.state === 'VERIFIED' || currentIncident.status === 'VERIFIED')

  const detectedIncident = currentIncident

  const openDetectedIncident = (inc) => {
    if (inc.type === 'codefix' && inc.codefix_proposal) {
      setCodefixProposal(inc.codefix_proposal)
      const el = document.getElementById('codefix-section')
      if (el) el.scrollIntoView({ behavior: 'smooth' })
      return
    }
    if (inc.diagnosis && inc.evidence) {
      setDiag((d) => ({
        ...d,
        on: {
          diagnosis: inc.diagnosis,
          evidence: inc.evidence,
          use_memory: true,
          approval_id: inc.approval_id || inc.diagnosis?.approval_id,
          incident_id: inc.id,
        },
      }))
    } else {
      diagnose(true)
    }
    const card = document.getElementById('diagnosis-section')
    if (card) card.scrollIntoView({ behavior: 'smooth' })
  }

  const degraded = st.fault || st.errors > 0 || st.p95_ms > 500
  const anyDiag = diag.off || diag.on
  const anyFix = fixes.off || fixes.on
  const recovered = (fixes.off && fixes.off.recovered) || (fixes.on && fixes.on.recovered)
  const evidence = (diag.on || diag.off)?.evidence
  const canDiagnose = st.online && (st.fault || st.errors > 0 || st.p95_ms > 500)

  const steps = isVerified
    ? [
        { label: 'Detect', state: 'done' },
        { label: 'Diagnose', state: 'done' },
        { label: 'Approve', state: 'done' },
        { label: 'Apply fix', state: 'done' },
        { label: 'Verify', state: 'done' },
      ]
    : [
        { label: 'Detect', state: degraded || anyDiag || activeIncident ? 'done' : 'idle' },
        { label: 'Diagnose', state: diagBusy.on || diagBusy.off ? 'active' : anyDiag ? 'done' : 'idle' },
        { label: 'Approve', state: anyFix || currentIncident?.state === 'APPROVED' ? 'done' : anyDiag ? 'active' : 'idle' },
        { label: 'Apply fix', state: busy.startsWith('fix') ? 'active' : anyFix || currentIncident?.state === 'APPLIED' ? 'done' : 'idle' },
        { label: 'Verify', state: anyFix ? (recovered ? 'done' : 'bad') : 'idle' },
      ]

  const handleResetDemoData = () => {
    resetRun()
    refreshMemory()
    refreshIncidents()
    setCodefixProposal(null)
    setCodefixResult(null)
    setToast('Demo data reset successfully.')
    setTimeout(() => setToast(''), 4000)
  }

  const handleMemoryReset = (modeLabel) => {
    refreshMemory()
    api.state().then(setSt).catch(() => {})
    setToast(modeLabel === 'trained' ? 'Memory reset to trained (seeded history loaded).' : 'Memory reset to untrained (empty).')
    setTimeout(() => setToast(''), 4000)
  }

  return (
    <div className="relative flex h-[100dvh] w-full overflow-hidden gap-5 p-5">
      <div className="pointer-events-none fixed inset-0 overflow-hidden -z-10">
        <div className="absolute -top-40 -left-32 h-[28rem] w-[28rem] rounded-full bg-cyan-500/20 blur-[120px]" />
        <div className="absolute top-1/3 -right-40 h-[32rem] w-[32rem] rounded-full bg-blue-600/20 blur-[140px]" />
        <div className="absolute -bottom-40 left-1/3 h-[26rem] w-[26rem] rounded-full bg-teal-500/15 blur-[120px]" />
      </div>

      <Sidebar
        tab={tab}
        setTab={setTab}
        online={st.online}
        mode={st.mode}
        demoMode={Boolean(st.demo_mode)}
        onResetDemoData={handleResetDemoData}
        onMemoryReset={handleMemoryReset}
      />

      <main className="flex-1 min-w-0 min-h-0 overflow-y-auto pr-2">
        <div className="pb-10">
          {tab === 'audit_policy' ? (
            <AuditPolicyView />
          ) : tab === 'memory' ? (
            <MemoryView items={mem} onClear={clearMemory} />
          ) : tab === 'benchmark' ? (
            <BenchmarkView />
          ) : tab === 'business_impact' ? (
            <BusinessImpactView />
          ) : (
            <div className="space-y-6">
              <div className="flex items-end justify-between flex-wrap gap-4">
                <div>
                  <h1 className="text-3xl font-bold">Incident Command</h1>
                  <p className="text-white/50 mt-1 flex items-center gap-2">
                    checkout-service {st.version || ''}
                    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${degraded ? 'bg-rose-400/10 border-rose-400/30 text-rose-300' : 'bg-emerald-400/10 border-emerald-400/30 text-emerald-300'}`}>
                      <span className={`h-1.5 w-1.5 rounded-full ${degraded ? 'bg-rose-400 animate-pulse' : 'bg-emerald-400'}`} />
                      {!st.online ? 'Offline' : degraded ? 'Degraded' : 'Healthy'}
                    </span>
                  </p>
                </div>

                <div className="flex items-center gap-3 flex-wrap">
                  {/* Service registry filter */}
                  <div className="flex items-center gap-2 bg-white/5 border border-white/10 rounded-xl px-3 py-1.5 text-xs text-white/80">
                    <Layers size={14} className="text-cyan-400" />
                    <span className="text-white/40">Service:</span>
                    <select
                      value={selectedService}
                      onChange={(e) => setSelectedService(e.target.value)}
                      className="bg-transparent text-white focus:outline-none cursor-pointer font-medium"
                    >
                      <option value="all" className="bg-slate-900 text-white">All Services</option>
                      {services.map((s) => (
                        <option key={s.name} value={s.name} className="bg-slate-900 text-white font-mono">
                          {s.name} ({s.risk_tier})
                        </option>
                      ))}
                    </select>
                  </div>

                  <button onClick={reset} disabled={!st.online || !!busy} className="flex items-center gap-2 px-4 py-2.5 rounded-xl glass-soft text-sm text-white/70 hover:text-white hover:bg-white/10 transition disabled:opacity-40">
                    <RotateCcw size={15} /> Reset
                  </button>

                  <div className="flex items-center gap-2 bg-white/5 border border-white/10 rounded-xl p-1">
                    <select
                      value={selectedFault}
                      onChange={(e) => setSelectedFault(e.target.value)}
                      disabled={!st.online || !!busy}
                      className="bg-transparent text-sm text-white/90 px-3 py-1.5 rounded-lg border-0 focus:outline-none cursor-pointer"
                    >
                      {FAULT_OPTIONS.map((f) => (
                        <option key={f.id} value={f.id} className="bg-slate-900 text-white">
                          {f.label}
                        </option>
                      ))}
                    </select>

                    <button
                      onClick={breakIt}
                      disabled={!st.online || !!busy}
                      className="flex items-center gap-2 px-4 py-1.5 rounded-lg bg-gradient-to-r from-rose-500 to-orange-500 text-sm font-semibold hover:brightness-110 transition disabled:opacity-40 shadow-lg shadow-rose-500/20"
                    >
                      <Flame size={15} /> {busy === 'break' ? 'Breaking…' : 'Break service'}
                    </button>
                  </div>
                </div>
              </div>

              {detectedIncident && (
                <motion.div
                  initial={{ opacity: 0, y: -8 }}
                  animate={{ opacity: 1, y: 0 }}
                  className={`glass-card rounded-2xl p-4 flex items-center justify-between flex-wrap gap-3 shadow-lg ${
                    isVerified
                      ? 'border-emerald-400/40 bg-emerald-500/10 text-emerald-200 shadow-emerald-500/10'
                      : detectedIncident.type === 'codefix'
                      ? 'border-indigo-500/40 bg-indigo-500/15 text-indigo-200 shadow-indigo-500/10'
                      : 'border-amber-400/40 bg-amber-500/10 text-amber-200 shadow-amber-500/10'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div
                      className={`h-9 w-9 rounded-xl flex items-center justify-center ${
                        isVerified
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : detectedIncident.type === 'codefix'
                          ? 'bg-indigo-500/25 text-indigo-300'
                          : 'bg-amber-500/20 text-amber-300'
                      }`}
                    >
                      {isVerified ? (
                        <CheckCircle2 size={20} className="text-emerald-400" />
                      ) : (
                        <Siren size={20} className="animate-pulse" />
                      )}
                    </div>
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="font-semibold text-white">
                          {isVerified
                            ? 'Resolved'
                            : detectedIncident.type === 'codefix'
                            ? 'Code Bug Incident'
                            : 'Infrastructure Incident'}
                        </p>
                        <span className="text-xs px-2 py-0.5 rounded-full bg-white/10 text-white font-mono">
                          {detectedIncident.id}
                        </span>
                        <SourceBadge source={detectedIncident.source} />
                        <span className="text-xs px-2 py-0.5 rounded-full font-mono bg-cyan-400/15 text-cyan-300 border border-cyan-400/30">
                          svc: {detectedIncident.service || 'checkout'}
                        </span>
                        {isVerified ? (
                          <>
                            <span className="text-xs px-2 py-0.5 rounded-full font-semibold border bg-emerald-400/10 border-emerald-400/30 text-emerald-300">
                              Status: VERIFIED
                            </span>
                            {(detectedIncident.fix_result?.verified_twice !== false &&
                              detectedIncident.codefix_result?.verified_twice !== false) && (
                              <span className="text-xs px-2 py-0.5 rounded-full font-semibold border bg-cyan-400/10 border-cyan-400/30 text-cyan-200">
                                Verified twice
                              </span>
                            )}
                          </>
                        ) : detectedIncident.policy_decision ? (
                          <span
                            className={`text-xs px-2 py-0.5 rounded-full font-semibold border ${
                              detectedIncident.policy_decision.decision === 'AUTO_APPLY'
                                ? 'bg-emerald-400/10 border-emerald-400/30 text-emerald-300'
                                : 'bg-amber-400/10 border-amber-400/30 text-amber-300'
                            }`}
                          >
                            Policy: {detectedIncident.policy_decision.decision}
                          </span>
                        ) : null}
                      </div>
                      <p className="text-xs text-white/70 mt-0.5">
                        {isVerified
                          ? (detectedIncident.codefix_result?.metrics?.p95_ms
                              ? `Fix applied and verified: p95 ${detectedIncident.codefix_result.metrics.p95_ms}ms, ${detectedIncident.codefix_result.metrics.errors} errors`
                              : detectedIncident.fix_result?.after?.p95_ms
                              ? `Fix applied and verified: p95 ${detectedIncident.fix_result.after.p95_ms}ms, ${detectedIncident.fix_result.after.errors} errors`
                              : 'Incident resolved & verified in production. All SLO checks passing.')
                          : (detectedIncident.title || 'Incident detected by telemetry watcher.')}
                      </p>
                      {isVerified && detectedIncident.fix_result?.wrong_attempts_avoided != null && (
                        <p className="text-xs text-emerald-200/90 mt-1 flex items-center gap-2 flex-wrap">
                          <span className="font-semibold">
                            Wrong attempts avoided: {detectedIncident.fix_result.wrong_attempts_avoided}
                          </span>
                          {detectedIncident.fix_result.avoided_outage_minutes != null &&
                            detectedIncident.fix_result.avoided_outage_minutes > 0 && (
                              <span>
                                · about {detectedIncident.fix_result.avoided_outage_minutes} min of outage avoided
                              </span>
                            )}
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-400/15 border border-emerald-400/30 text-emerald-200">
                            Measured from this run
                          </span>
                        </p>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {detectedIncident.pr_url && (
                      <a
                        href={detectedIncident.pr_url}
                        target="_blank"
                        rel="noreferrer"
                        className="px-3 py-2 rounded-xl border border-indigo-400/30 bg-indigo-500/20 text-indigo-300 font-semibold text-xs hover:bg-indigo-500/30 transition flex items-center gap-1.5"
                        title="View Pull Request on GitHub"
                      >
                        <GitPullRequest size={13} /> View PR <ExternalLink size={12} />
                      </a>
                    )}
                    {!isVerified && (
                      <button
                        onClick={() => openDetectedIncident(detectedIncident)}
                        className="px-4 py-2 rounded-xl bg-white text-slate-950 font-semibold text-xs hover:brightness-110 transition flex items-center gap-1.5 shadow-md"
                      >
                        {detectedIncident.type === 'codefix' ? <Code2 size={14} /> : <Brain size={14} />}
                        {detectedIncident.type === 'codefix' ? 'View Code Fix Patch' : 'View Diagnosis'}
                      </button>
                    )}
                    <button
                      onClick={() => handleRollback(detectedIncident.id)}
                      disabled={rollingBack}
                      className="px-3 py-2 rounded-xl border border-rose-400/30 bg-rose-500/10 text-rose-300 font-semibold text-xs hover:bg-rose-500/20 transition flex items-center gap-1.5"
                      title="Rollback fix to pre-incident state"
                    >
                      <RotateCcw size={13} className={rollingBack ? 'animate-spin' : ''} /> Rollback
                    </button>
                  </div>
                </motion.div>
              )}

              {!st.online && (
                <div className="glass-card rounded-2xl p-4 border-rose-400/30 text-rose-200 text-sm">
                  Can't reach the agent API. Start it with <code className="px-1.5 py-0.5 rounded bg-white/10">run.bat</code> (or see README), then this page connects automatically.
                </div>
              )}

              <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
                <StatsCard title="p95 latency" value={st.online ? `${st.p95_ms}ms` : '—'} sub={<><ArrowUpRight size={16} /> last 30s window</>} icon={Timer} gradient="from-cyan-400 to-blue-500" tone={st.p95_ms > 500 ? 'text-rose-400' : 'text-emerald-400'} />
                <StatsCard title="Errors" value={st.online ? st.errors : '—'} sub="5xx in last 30s" icon={TriangleAlert} gradient="from-rose-500 to-orange-500" tone={st.errors > 0 ? 'text-rose-400' : 'text-emerald-400'} />
                <StatsCard title="Memory" value={st.online && st.memory_mb != null ? `${st.memory_mb} MB` : '—'} sub="process memory" icon={HardDrive} gradient="from-teal-400 to-emerald-500" tone={st.memory_mb > 800 ? 'text-rose-400' : 'text-white/60'} />
                <StatsCard title="Incidents learned" value={mem.length} sub={`${mem.filter((m) => m.worked).length} fixes worked`} icon={Brain} gradient="from-violet-500 to-blue-500" tone="text-cyan-300" />
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
                <div className="glass-card rounded-2xl p-6 xl:col-span-2">
                  <div className="flex items-center justify-between mb-3">
                    <p className="font-semibold flex items-center gap-2"><Activity size={16} className="text-cyan-300" /> Latency (p95)</p>
                    <span className="text-xs text-white/40">live, 1.5s refresh</span>
                  </div>
                  <Sparkline values={hist.length ? hist : [0, 0]} color={degraded ? '#fb7185' : '#22d3ee'} />
                </div>
                <div className="glass-card rounded-2xl p-6">
                  <p className="font-semibold mb-3">Evidence</p>
                  {evidence ? (
                    <div className="space-y-3">
                      <dl className="space-y-2 text-sm">
                        {[
                          ['Version', evidence.version],
                          ['p95 before', `${evidence.p95_before_ms}ms`],
                          ['p95 during', `${evidence.p95_after_ms}ms`],
                          ['Errors', evidence.error_count],
                          ['Top error', evidence.top_errors?.[0]?.[0] || '—'],
                          ['Symptom', evidence.symptom_type || '—'],
                          evidence.has_code_bug && ['Code Bug', evidence.code_exception],
                          evidence.has_code_bug && ['Source File', `${evidence.code_file}:${evidence.code_line}`],
                          ['First error', evidence.first_error_secs_after_change != null ? `${evidence.first_error_secs_after_change}s after change` : '—'],
                          ['Config change', evidence.last_config_change ? `pool_hold_s=${evidence.last_config_change.pool_hold_s}` : '—'],
                        ].filter(Boolean).map(([k, v]) => (
                          <div key={k} className="flex justify-between gap-3">
                            <dt className="text-white/45 shrink-0">{k}</dt>
                            <dd className="text-white/85 text-right truncate" title={String(v)}>{v}</dd>
                          </div>
                        ))}
                      </dl>

                      {evidence.has_code_bug && !codefixProposal && (
                        <button
                          onClick={async () => {
                            try {
                              const p = await api.codefixPropose()
                              setCodefixProposal(p)
                            } catch (e) {
                              fail(e)
                            }
                          }}
                          className="w-full py-2 px-3 rounded-xl bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 text-xs font-semibold hover:bg-indigo-500/30 transition flex items-center justify-center gap-1.5"
                        >
                          <Code2 size={13} /> Propose Code Fix
                        </button>
                      )}
                    </div>
                  ) : (
                    <p className="text-sm text-white/45">Parsed from logs and metrics when the agent investigates.</p>
                  )}
                </div>
              </div>

              <div className="glass-card rounded-2xl p-5">
                <Pipeline steps={steps} />
              </div>

              {(currentIncident?.codefix_proposal || codefixProposal) && (
                <div id="codefix-section" className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="text-xl font-semibold flex items-center gap-2 text-white">
                      <Code2 className="text-indigo-400" size={20} /> Real Code Fix
                    </h2>
                    <span className="text-xs text-white/50">Verified in sandbox pytest</span>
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
                    result={codefixResult || currentIncident?.codefix_result}
                    onRollback={() =>
                      handleRollback(
                        (currentIncident?.codefix_proposal || codefixProposal)?.incident_id ||
                          currentIncident?.id
                      )
                    }
                    rollingBack={rollingBack}
                  />
                </div>
              )}

              <div id="diagnosis-section">
                <div className="flex items-center justify-between gap-3 flex-wrap mb-3">
                  <h2 className="text-xl font-semibold">Same incident, with and without memory</h2>
                  {canDiagnose && (
                    <button
                      onClick={() => diagnoseBoth()}
                      disabled={diagBusy.off || diagBusy.on || !!busy}
                      className="px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-white/10 hover:bg-white/15 border border-white/15 text-cyan-200 transition disabled:opacity-40"
                    >
                      {diagBusy.off || diagBusy.on ? 'Diagnosing both…' : 'Diagnose both (parallel)'}
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <DiagnosisCard
                    memoryOn={false}
                    data={diag.off}
                    busy={diagBusy.off}
                    isGeminiMode={st.mode === 'gemini'}
                    fallbackNote={diagNote.off}
                    canRun={canDiagnose}
                    onRun={() => diagnose(false)}
                    onUseOffline={() => diagnose(false, { forceOffline: true, customNote: 'Switched to offline rules manually.' })}
                    onApprove={() => approve('off')}
                    applying={busy === 'fix-off'}
                    result={fixes.off}
                    onRollback={() => handleRollback(detectedIncident?.id)}
                    rollingBack={rollingBack}
                  />
                  <DiagnosisCard
                    memoryOn
                    data={diag.on}
                    busy={diagBusy.on}
                    isGeminiMode={st.mode === 'gemini'}
                    fallbackNote={diagNote.on}
                    canRun={canDiagnose}
                    onRun={() => diagnose(true)}
                    onUseOffline={() => diagnose(true, { forceOffline: true, customNote: 'Switched to offline rules manually.' })}
                    onApprove={() => approve('on')}
                    applying={busy === 'fix-on'}
                    result={fixes.on}
                    onRollback={() => handleRollback(detectedIncident?.id)}
                    rollingBack={rollingBack}
                  />
                </div>
                {!canDiagnose && st.online && <p className="text-sm text-white/40 mt-3">Click “Break service” to inject a failure, then let the agent investigate.</p>}
              </div>
            </div>
          )}
        </div>
      </main>

      <AnimatePresence>
        {toast && (
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="fixed bottom-6 right-6 glass-card rounded-xl px-4 py-3 text-sm text-cyan-200 flex items-center gap-3 max-w-sm shadow-xl">
            {toast}
            <button onClick={() => setToast('')}><X size={14} /></button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
