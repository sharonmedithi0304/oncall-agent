import { CheckCircle2, Clock, CircleDot, XCircle } from 'lucide-react'

function fmtTime(ts) {
  if (!ts || typeof ts !== 'number') return '—'
  return new Date(ts * 1000).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export default function IncidentTimeline({
  incident,
  diagData,
  fixResult,
  auditEntries,
  faultMarkerTs,
  diagTs,
  fixTs,
}) {
  const incId = diagData?.incident_id || diagData?.diagnosis?.incident_id || incident?.id || null
  const hasActiveIncident = Boolean(incident?.id || diagData?.incident_id || diagData || faultMarkerTs)

  // Strictly scope audit events to THIS incident_id (never mix older incidents)
  const scopedAudit = incId
    ? (Array.isArray(auditEntries) ? auditEntries : []).filter((e) => e?.incident_id === incId)
    : []

  const findAudit = (eventName) => {
    const matches = scopedAudit.filter((e) => e?.event === eventName)
    return matches.length ? matches[matches.length - 1] : null
  }

  const d = diagData?.diagnosis || incident?.diagnosis || null
  const ev = diagData?.evidence || incident?.evidence || null
  const pol = d?.policy_decision || diagData?.policy || incident?.policy_decision || null

  // Only accept fixResult if it belongs to this incident_id
  const candidateRes = fixResult || incident?.fix_result || incident?.codefix_result || null
  const res =
    candidateRes && incId && (!candidateRes?.incident_id || candidateRes?.incident_id === incId)
      ? candidateRes
      : null

  const incState = (incident?.state || incident?.status || '').toUpperCase()
  const isRejected = incState === 'REJECTED'
  const isRolledBack = incState === 'ROLLED_BACK' || Boolean(res?.auto_rolled_back)

  const detectedEv = findAudit('detected') || findAudit('ingested')
  const researchEv = findAudit('research_performed')
  const diagnosedEv = findAudit('diagnosed')
  const policyEv = findAudit('policy_decision')
  const approvedEv = findAudit('approved')
  const appliedEv = findAudit('applied')
  const verifiedEv = findAudit('verified')
  const rejectedEv = findAudit('rejected')

  const detectedTs = hasActiveIncident
    ? detectedEv?.timestamp || incident?.started_at || faultMarkerTs || null
    : null
  const diagnosedTs = diagnosedEv?.timestamp || (d ? diagTs : null)
  const evidenceTs = ev ? diagnosedTs || detectedTs : null
  const researchTs = researchEv?.timestamp || (d ? diagnosedTs : null)
  const memoryTs = d ? diagnosedTs : null
  const approvalReqTs = policyEv?.timestamp || (pol ? diagnosedTs : null)
  const approvedTs = approvedEv?.timestamp || (res ? fixTs : null)
  const appliedTs = appliedEv?.timestamp || (res ? fixTs : null)
  const verifiedTs = verifiedEv?.timestamp || (res ? fixTs : null)
  const verifiedOk =
    Boolean(verifiedEv?.details?.recovered) || (Boolean(res?.recovered) && !isRolledBack)
  const verifiedBad =
    (verifiedEv && verifiedEv.details?.recovered === false) ||
    Boolean(res && !res.recovered) ||
    isRolledBack
  const rememberedTs = verifiedTs || (res ? fixTs : null)

  const rawSteps = [
    {
      label: 'Detected',
      ts: detectedTs,
      done: Boolean(detectedTs),
      pill: detectedTs ? 'Alert' : 'Pending',
    },
    {
      label: 'Evidence collected',
      ts: evidenceTs,
      done: Boolean(ev && evidenceTs),
      pill: ev ? 'Parsed' : 'Pending',
    },
    {
      label: 'Research (Olostep)',
      ts: researchTs,
      done: Boolean(researchEv || d),
      pill: d?.research_sources?.length
        ? `${d.research_sources.length} src`
        : researchEv || d
        ? 'No key'
        : 'Pending',
    },
    {
      label: 'Memory recalled',
      ts: memoryTs,
      done: Boolean(d),
      pill: d ? `${d.memories_recalled ?? 0} match` : 'Pending',
    },
    {
      label: 'Diagnosed',
      ts: diagnosedTs,
      done: Boolean(d || diagnosedEv),
      pill: d || diagnosedEv ? 'Ready' : 'Pending',
    },
    {
      label: 'Approval requested',
      ts: approvalReqTs,
      done: Boolean(pol || policyEv),
      pill: pol?.decision || policyEv?.details?.decision || 'Pending',
    },
    {
      label: 'Approved',
      ts: isRejected ? rejectedEv?.timestamp || null : approvedTs,
      done: Boolean(approvedEv || approvedTs) && !isRejected,
      bad: isRejected,
      pill: isRejected ? 'Rejected' : approvedEv || approvedTs ? 'Signed' : 'Pending',
    },
    {
      label: 'Fix applied',
      ts: appliedTs,
      done: Boolean(appliedEv || appliedTs),
      pill: appliedEv || appliedTs ? 'Applied' : 'Pending',
    },
    {
      label: 'Verified x2',
      ts: verifiedTs,
      done: verifiedOk,
      bad: verifiedBad,
      pill: verifiedOk ? 'Passed x2' : verifiedBad ? 'Rolled back' : 'Pending',
    },
    {
      label: 'Remembered',
      ts: rememberedTs,
      done: Boolean(rememberedTs),
      pill: rememberedTs ? 'Saved' : 'Pending',
    },
  ]

  let activeIdx = -1
  if (hasActiveIncident && !isRejected && !isRolledBack) {
    activeIdx = rawSteps.findIndex((s) => !s.done && !s.bad)
  }

  return (
    <div className={`glass-card p-5 space-y-3 transition-opacity ${hasActiveIncident ? '' : 'opacity-60'}`}>
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Clock size={16} className="text-[#2DD4BF]" />
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Incident Timeline</h2>
        </div>
        {hasActiveIncident && incId ? (
          <span className="font-mono text-xs px-2 py-0.5 rounded-full bg-[#2DD4BF]/10 border border-[#2DD4BF]/25 text-[#2DD4BF]">
            {incId}
          </span>
        ) : (
          <span className="text-xs px-2.5 py-0.5 rounded-full glass-soft text-[#7FA8A8]">
            No active incident
          </span>
        )}
      </div>

      {!hasActiveIncident && (
        <p className="text-xs text-[#7FA8A8]">
          No active incident — click &quot;Break checkout&quot; to begin a traced remediation timeline.
        </p>
      )}

      <div className="relative pl-4 space-y-2.5">
        <div className="absolute left-[23px] top-3 bottom-3 w-px bg-[#2DD4BF]/20" />

        {rawSteps.map((step, idx) => {
          const isActive = idx === activeIdx
          const icon = step.bad ? (
            <XCircle size={15} className="text-[#F87171]" />
          ) : step.done ? (
            <CheckCircle2 size={15} className="text-[#34D399]" />
          ) : isActive ? (
            <CircleDot size={15} className="text-[#22D3EE] animate-pulse" />
          ) : (
            <CircleDot size={15} className="text-[#7FA8A8]/45" />
          )

          const pillCls = step.bad
            ? 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]'
            : step.done
            ? 'bg-[#34D399]/15 border-[#34D399]/35 text-[#34D399]'
            : isActive
            ? 'bg-[#22D3EE]/15 border-[#22D3EE]/45 text-[#22D3EE]'
            : 'bg-white/[0.04] border-white/10 text-[#7FA8A8]'

          return (
            <div
              key={step.label}
              className={`relative flex items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 transition ${
                isActive
                  ? 'bg-[#2DD4BF]/10 border border-[#2DD4BF]/35 shadow-[0_0_18px_rgba(45,212,191,0.18)]'
                  : 'border border-transparent'
              }`}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="relative z-10 h-5 w-5 rounded-full bg-[#040D12] flex items-center justify-center shrink-0">
                  {icon}
                </div>
                <span
                  className={`text-xs font-medium truncate ${
                    step.bad
                      ? 'text-[#F87171]'
                      : step.done || isActive
                      ? 'text-[#E6FFFA]'
                      : 'text-[#7FA8A8]'
                  }`}
                >
                  {step.label}
                </span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <span className={`px-2 py-0.5 rounded-full text-xs font-medium border ${pillCls}`}>
                  {step.pill}
                </span>
                <span className="font-mono text-xs text-[#7FA8A8] w-[68px] text-right">
                  {fmtTime(step.ts)}
                </span>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
