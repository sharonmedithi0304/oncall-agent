import { useEffect, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  ShieldCheck,
  ShieldAlert,
  Shield,
  FileCheck2,
  RefreshCw,
  Search,
  CheckCircle2,
  XCircle,
  Clock,
  User,
  Link2,
  ChevronDown,
  ChevronRight,
  Filter,
  FlaskConical,
  X,
} from 'lucide-react'
import { api } from '../api'

const EVENT_COLORS = {
  ingested: 'bg-[#22D3EE]/15 border-[#22D3EE]/35 text-[#22D3EE]',
  detected: 'bg-[#2DD4BF]/15 border-[#2DD4BF]/35 text-[#2DD4BF]',
  diagnosed: 'bg-[#22D3EE]/15 border-[#22D3EE]/35 text-[#22D3EE]',
  research_performed: 'bg-[#2DD4BF]/15 border-[#2DD4BF]/35 text-[#2DD4BF]',
  policy_decision: 'bg-[#F5B748]/15 border-[#F5B748]/35 text-[#F5B748]',
  validator_override: 'bg-[#F5B748]/20 border-[#F5B748]/45 text-[#F5B748]',
  fix_rejected: 'bg-[#F87171]/20 border-[#F87171]/45 text-[#F87171]',
  approved: 'bg-[#34D399]/15 border-[#34D399]/35 text-[#34D399]',
  applied: 'bg-[#2DD4BF]/20 border-[#2DD4BF]/45 text-[#2DD4BF]',
  verified: 'bg-[#34D399]/20 border-[#34D399]/45 text-[#34D399]',
  rolled_back: 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]',
  rejected: 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]',
}

const TIER_COLORS = {
  low: 'bg-[#34D399]/15 border-[#34D399]/35 text-[#34D399]',
  medium: 'bg-[#F5B748]/15 border-[#F5B748]/35 text-[#F5B748]',
  high: 'bg-[#F87171]/15 border-[#F87171]/35 text-[#F87171]',
}

export default function AuditPolicyView() {
  const [auditLog, setAuditLog] = useState([])
  const [verifyStatus, setVerifyStatus] = useState(null)
  const [policies, setPolicies] = useState({})
  const [loading, setLoading] = useState(true)
  const [verifying, setVerifying] = useState(false)
  const [tampering, setTampering] = useState(false)
  const [tamperResult, setTamperResult] = useState(null)
  const [verifyBanner, setVerifyBanner] = useState(false)
  const [selectedIncident, setSelectedIncident] = useState('all')
  const [filterText, setFilterText] = useState('')
  const [expandedId, setExpandedId] = useState(null)

  const loadData = async () => {
    try {
      const [entries, pol] = await Promise.all([
        api.audit().catch(() => []),
        api.policies().catch(() => ({})),
      ])
      setAuditLog(Array.isArray(entries) ? entries : [])
      setPolicies(pol || {})
    } catch (e) {
      console.error('Audit view fetch error', e)
    } finally {
      setLoading(false)
    }
  }

  const checkVerification = async ({ showBanner = false } = {}) => {
    setVerifying(true)
    try {
      const v = await api.auditVerify()
      setVerifyStatus(v)
      if (showBanner) setVerifyBanner(true)
    } catch (e) {
      setVerifyStatus({ verified: false, error: String(e) })
      if (showBanner) setVerifyBanner(true)
    }
    setVerifying(false)
  }

  const runTamperTest = async () => {
    setTampering(true)
    try {
      const res = await api.auditTamperTest()
      setTamperResult(res)
      await checkVerification({ showBanner: false })
    } catch (e) {
      setTamperResult({ tamper_detected: false, error: String(e) })
    }
    setTampering(false)
  }

  useEffect(() => {
    loadData()
    checkVerification()
    const timer = setInterval(() => {
      loadData()
    }, 3000)
    return () => clearInterval(timer)
  }, [])

  const incidentIds = Array.from(new Set(auditLog.map((e) => e.incident_id).filter(Boolean)))

  const filteredEntries = auditLog.filter((entry) => {
    if (selectedIncident !== 'all' && entry.incident_id !== selectedIncident) {
      return false
    }
    if (filterText) {
      const q = filterText.toLowerCase()
      return (
        (entry.event || '').toLowerCase().includes(q) ||
        (entry.actor || '').toLowerCase().includes(q) ||
        (entry.incident_id || '').toLowerCase().includes(q) ||
        JSON.stringify(entry.details || {}).toLowerCase().includes(q)
      )
    }
    return true
  })

  return (
    <div className="space-y-6 pb-10">
      {/* Header & Chain Controls */}
      <div className="flex items-center justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2.5 text-[#E6FFFA]">
            <FileCheck2 className="text-[#2DD4BF]" size={26} /> Audit Chain &amp; Policy Engine
          </h1>
          <p className="text-sm text-[#7FA8A8] mt-1">
            Tamper-evident append-only SHA-256 hash chain and deterministic safety policies.
          </p>
        </div>

        <div className="flex items-center gap-2.5 flex-wrap">
          <div
            className={`px-4 py-2 rounded-2xl flex items-center gap-2 border text-xs font-semibold ${
              verifyStatus?.verified
                ? 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]'
                : 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]'
            }`}
          >
            {verifyStatus?.verified ? (
              <>
                <ShieldCheck size={16} />
                <span>Chain Verified ({verifyStatus.total_entries} blocks)</span>
              </>
            ) : (
              <>
                <ShieldAlert size={16} className="animate-pulse" />
                <span>{verifyStatus?.error ? `Tamper Alert: ${verifyStatus.error}` : 'Verifying…'}</span>
              </>
            )}
          </div>

          <button
            onClick={() => checkVerification({ showBanner: true })}
            disabled={verifying || tampering}
            className="flex items-center gap-2 px-3.5 py-2 rounded-xl bg-[#34D399]/15 border border-[#34D399]/40 text-[#34D399] hover:bg-[#34D399]/25 text-xs font-bold transition disabled:opacity-40"
          >
            <RefreshCw size={13} className={verifying ? 'animate-spin' : ''} />
            Verify real chain
          </button>

          <button
            onClick={runTamperTest}
            disabled={tampering || verifying}
            className="flex items-center gap-2 px-3.5 py-2 rounded-xl bg-[#F87171]/15 border border-[#F87171]/40 text-[#F87171] hover:bg-[#F87171]/25 text-xs font-bold transition disabled:opacity-40"
          >
            <FlaskConical size={13} />
            {tampering ? 'Testing…' : 'Run tamper test'}
          </button>
        </div>
      </div>

      {/* Green Banner for Verify real chain */}
      {verifyBanner && verifyStatus?.verified && (
        <div
          data-testid="verify-real-chain-banner"
          className="glass-card p-4 border-[#34D399]/45 bg-[#34D399]/15 flex items-center justify-between gap-4"
        >
          <div className="flex items-center gap-3">
            <ShieldCheck size={20} className="text-[#34D399] shrink-0" />
            <div className="text-xs">
              <p className="font-bold text-[#E6FFFA]">Real audit chain verified (untouched log intact)</p>
              <p className="text-[#34D399] mt-0.5">
                All {verifyStatus.total_entries} entries passed SHA-256 chain verification with zero mismatches.
              </p>
            </div>
          </div>
          <button
            onClick={() => setVerifyBanner(false)}
            className="text-[#7FA8A8] hover:text-[#E6FFFA] p-1"
            aria-label="Dismiss verification banner"
          >
            <X size={16} />
          </button>
        </div>
      )}

      {/* Red Banner for Tamper test */}
      {tamperResult && (
        <div
          data-testid="tamper-test-banner"
          className="glass-card p-5 border-[#F87171]/50 bg-[#F87171]/15 space-y-2.5"
        >
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-3">
              <ShieldAlert size={20} className="text-[#F87171] shrink-0 mt-0.5" />
              <div className="text-xs">
                <p className="font-bold text-[#F87171] text-sm">
                  Broken Chain Detected in Temporary Copy (Tamper Test)
                </p>
                <p className="text-[#E6FFFA]/85 mt-0.5">
                  Copied audit log to a temporary file, altered{' '}
                  <span className="font-mono font-semibold">
                    entry index {tamperResult.tampered_index ?? 0}
                  </span>{' '}
                  (<span className="font-mono">{tamperResult.tampered_field || 'actor'}</span>:{' '}
                  <span className="font-mono">{tamperResult.original_value}</span> →{' '}
                  <span className="font-mono">{tamperResult.altered_value}</span>), and ran the chain verifier on the copy.
                </p>
              </div>
            </div>
            <button
              onClick={() => setTamperResult(null)}
              className="text-[#7FA8A8] hover:text-[#E6FFFA] p-1"
              aria-label="Dismiss tamper test banner"
            >
              <X size={16} />
            </button>
          </div>

          <div className="rounded-xl bg-[#040D12]/80 border border-[#F87171]/30 p-3 font-mono text-xs space-y-1">
            <p className="text-[#E6FFFA]">
              <span className="text-[#7FA8A8]">Entry index:</span> {tamperResult.tampered_index} (of{' '}
              {tamperResult.total_entries} entries in copy)
            </p>
            <p className="break-all text-[#F5B748]">
              <span className="text-[#7FA8A8]">Stored hash:</span> {tamperResult.stored_hash || 'n/a'}
            </p>
            <p className="break-all text-[#F87171]">
              <span className="text-[#7FA8A8]">Recomputed hash:</span>{' '}
              {tamperResult.computed_hash || 'n/a'}
            </p>
            {tamperResult.error && (
              <p className="text-[#E6FFFA]/80 pt-1 border-t border-white/10">{tamperResult.error}</p>
            )}
          </div>

          <p className="text-xs text-[#34D399] flex items-center gap-1.5">
            <ShieldCheck size={14} /> Real audit log was never modified ({tamperResult.real_log_total_entries}{' '}
            blocks intact).
          </p>
        </div>
      )}

      {/* Connected Vertical Hash Chain */}
      <div className="glass-card p-6 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <h2 className="text-base font-bold text-[#E6FFFA] flex items-center gap-2">
              <Link2 size={17} className="text-[#2DD4BF]" /> Connected SHA-256 Hash Chain
            </h2>
            <p className="text-xs text-[#7FA8A8]">
              Each block hashes its payload + previous block&apos;s hash.
            </p>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            <div className="flex items-center gap-2 glass-soft rounded-xl px-3 py-1.5 text-xs">
              <Filter size={13} className="text-[#2DD4BF]" />
              <select
                value={selectedIncident}
                onChange={(e) => setSelectedIncident(e.target.value)}
                className="bg-transparent text-[#E6FFFA] font-mono focus:outline-none cursor-pointer"
              >
                <option value="all" className="bg-[#061820]">
                  All Incidents
                </option>
                {incidentIds.map((id) => (
                  <option key={id} value={id} className="bg-[#061820]">
                    {id}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-2 glass-soft rounded-xl px-3 py-1.5 text-xs">
              <Search size={13} className="text-[#7FA8A8]" />
              <input
                type="text"
                placeholder="Search chain…"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                className="bg-transparent text-[#E6FFFA] placeholder-[#7FA8A8] focus:outline-none w-36"
              />
            </div>
          </div>
        </div>

        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="glass-soft rounded-xl h-20 animate-pulse" />
            ))}
          </div>
        ) : filteredEntries.length === 0 ? (
          <div className="text-center py-10 text-sm text-[#7FA8A8]">
            No audit blocks match the selected filter.
          </div>
        ) : (
          <div className="relative pl-6 space-y-3">
            {/* Vertical cryptographic spine */}
            <div className="absolute left-[11px] top-4 bottom-4 w-0.5 bg-gradient-to-b from-[#2DD4BF]/60 via-[#22D3EE]/35 to-[#2DD4BF]/15" />

            {filteredEntries.map((entry, idx) => {
              const isExpanded = expandedId === (entry.id || idx)
              const dateStr = new Date((entry.timestamp || 0) * 1000).toLocaleTimeString([], {
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit',
              })
              const badgeClass =
                EVENT_COLORS[entry.event] || 'glass-soft text-[#E6FFFA]'

              return (
                <motion.div
                  key={entry.id || idx}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: Math.min(idx * 0.03, 0.28) }}
                  className="relative glass-soft rounded-2xl p-4 hover:border-[#2DD4BF]/40 transition"
                >
                  {/* Node dot on spine */}
                  <span className="absolute -left-[19px] top-5 h-3 w-3 rounded-full bg-[#2DD4BF] border-2 border-[#040D12] shadow-[0_0_10px_#2DD4BF]" />

                  <div className="flex items-center justify-between flex-wrap gap-2 text-xs">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono text-[#7FA8A8]">#{idx}</span>
                      <span className={`px-2.5 py-0.5 rounded-full font-semibold uppercase border ${badgeClass}`}>
                        {entry.event}
                      </span>
                      {entry.incident_id && (
                        <span className="font-mono bg-[#040D12] px-2 py-0.5 rounded text-[#22D3EE]">
                          {entry.incident_id}
                        </span>
                      )}
                      <span className="text-[#7FA8A8] inline-flex items-center gap-1">
                        <User size={12} /> {entry.actor}
                      </span>
                    </div>

                    <div className="flex items-center gap-3 font-mono text-[#7FA8A8]">
                      <span title={`hash: ${entry.hash}`}>
                        {entry.prev_hash ? entry.prev_hash.slice(0, 6) : '000000'} →{' '}
                        <span className="text-[#2DD4BF]">{entry.hash ? entry.hash.slice(0, 8) : '00000000'}</span>
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Clock size={12} /> {dateStr}
                      </span>
                      <button
                        onClick={() => setExpandedId(isExpanded ? null : entry.id || idx)}
                        className="text-[#7FA8A8] hover:text-[#E6FFFA] p-1"
                        title="Toggle raw block"
                      >
                        {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      </button>
                    </div>
                  </div>

                  {entry.details && Object.keys(entry.details).length > 0 && (
                    <div className="mt-2 text-xs text-[#7FA8A8] flex flex-wrap gap-x-4 gap-y-1">
                      {entry.details.action && (
                        <span>
                          Action: <span className="font-mono text-[#2DD4BF]">{entry.details.action}</span>
                        </span>
                      )}
                      {entry.details.decision && (
                        <span>
                          Decision: <span className="font-semibold text-[#F5B748]">{entry.details.decision}</span>
                        </span>
                      )}
                      {entry.details.reason && (
                        <span>
                          Reason: <span className="text-[#E6FFFA]/85">{entry.details.reason}</span>
                        </span>
                      )}
                    </div>
                  )}

                  <AnimatePresence>
                    {isExpanded && (
                      <motion.div
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: 'auto' }}
                        exit={{ opacity: 0, height: 0 }}
                        className="mt-3 pt-3 border-t border-[#2DD4BF]/15 font-mono text-xs space-y-2 overflow-hidden"
                      >
                        <div className="text-[#7FA8A8] break-all space-y-0.5">
                          <p>prev_hash: {entry.prev_hash}</p>
                          <p>hash: {entry.hash}</p>
                        </div>
                        <pre className="p-3 rounded-xl bg-[#040D12] text-[#2DD4BF] overflow-x-auto text-xs">
                          {JSON.stringify(entry.details || {}, null, 2)}
                        </pre>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </motion.div>
              )
            })}
          </div>
        )}
      </div>

      {/* Policy Engine Table */}
      <div className="glass-card p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Shield className="text-[#2DD4BF]" size={18} />
            <h2 className="text-base font-bold text-[#E6FFFA]">Active Policy Engine Rules</h2>
          </div>
          <span className="text-xs font-mono text-[#7FA8A8]">policies.yaml</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[#2DD4BF]/15 text-[#7FA8A8] uppercase tracking-wider">
                <th className="py-2.5 px-3">Action</th>
                <th className="py-2.5 px-3">Risk Tier</th>
                <th className="py-2.5 px-3">Auto-Apply</th>
                <th className="py-2.5 px-3">Min Confidence</th>
                <th className="py-2.5 px-3">Hourly Cap</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#2DD4BF]/10">
              {Object.entries(policies)
                .filter(([, rule]) => typeof rule === 'object' && rule !== null)
                .map(([action, rule]) => (
                  <tr key={action} className="hover:bg-[#2DD4BF]/[0.04]">
                    <td className="py-2.5 px-3 font-mono text-[#22D3EE]">{action}</td>
                    <td className="py-2.5 px-3">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-xs font-semibold uppercase border ${
                          TIER_COLORS[rule.risk_tier] || 'glass-soft text-[#E6FFFA]'
                        }`}
                      >
                        {rule.risk_tier}
                      </span>
                    </td>
                    <td className="py-2.5 px-3">
                      {rule.auto_apply_allowed ? (
                        <span className="inline-flex items-center gap-1 text-[#34D399]">
                          <CheckCircle2 size={13} /> Allowed
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[#7FA8A8]">
                          <XCircle size={13} /> Needs Approval
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 font-mono">{Math.round((rule.min_confidence || 0) * 100)}%</td>
                    <td className="py-2.5 px-3 font-mono text-[#7FA8A8]">{rule.max_auto_per_hour} / hr</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
