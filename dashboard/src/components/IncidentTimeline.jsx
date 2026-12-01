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
  const incId = incident?.id || diagData?.incident_id
  const scopedAudit = (Array.isArray(auditEntries) ? auditEntries : []).filter(
    (e) => !incId || e.incident_id === incId
  )

  const findAuditTs = (eventName) => {
    const match = scopedAudit.find((e) => e.event === eventName)
    return match?.timestamp ?? null
  }

  const d = diagData?.diagnosis || incident?.diagnosis
  const ev = diagData?.evidence || incident?.evidence
  const pol = d?.policy_decision || diagData?.policy || incident?.policy_decision
  const res = fixResult || incident?.fix_result || incident?.codefix_result
  const isRejected = incident?.state === 'REJECTED' || incident?.status === 'rejected'
  const isRolledBack = incident?.state === 'ROLLED_BACK' || res?.auto_rolled_back

  const detectedTs = findAuditTs('detected') || incident?.started_at || faultMarkerTs || null
  const diagnosedTs = findAuditTs('diagnosed') || (d ? diagTs : null)
  const evidenceTs = ev ? (diagnosedTs || detectedTs) : null
  const researchTs = findAuditTs('research_performed') || (d?.research_status && d.research_status !== 'research unavailable' ? diagnosedTs : null)
  const memoryTs = d ? diagnosedTs : null
  const approvalReqTs = findAuditTs('policy_decision') || (pol ? diagnosedTs : null)
  const approvedTs = findAuditTs('approved') || (res ? fixTs : null)
  const appliedTs = findAuditTs('applied') || (res ? fixTs : null)
  const verifiedTs = findAuditTs('verified') || (res ? fixTs : null)
  const rememberedTs = res ? (verifiedTs || fixTs) : null

  const rawSteps = [
    { label: 'Detected', ts: detectedTs, done: Boolean(detectedTs), pill: detectedTs ? 'Alert' : 'Pending' },
    { label: 'Evidence collected', ts: evidenceTs, done: Boolean(evidenceTs), pill: ev ? 'Parsed' : 'Pending' },
    {
      label: 'Research (Olostep)',
      ts: researchTs,
      done: Boolean(researchTs),
      pill: d?.research_sources?.length ? `${d.research_sources.length} src` : d ? 'Skipped' : 'Pending',
    },
    {
      label: 'Memory recalled',
      ts: memoryTs,
      done: Boolean(memoryTs),
      pill: d ? `${d.memories_recalled ?? 0} match` : 'Pending',
    },
    { label: 'Diagnosed', ts: diagnosedTs, done: Boolean(diagnosedTs), pill: d ? 'Ready' : 'Pending' },
    {
      label: 'Approval requested',
      ts: approvalReqTs,
      done: Boolean(approvalReqTs),
      pill: pol?.decision || 'Pending',
    },
    {
      label: 'Approved',
      ts: approvedTs,
      done: Boolean(approvedTs),
      bad: isRejected,
      pill: isRejected ? 'Rejected' : approvedTs ? 'Signed' : 'Waiting',
    },
    { label: 'Fix applied', ts: appliedTs, done: Boolean(appliedTs), pill: appliedTs ? 'Applied' : 'Pending' },
    {
      label: 'Verified x2',
      ts: verifiedTs,
      done: Boolean(res?.recovered),
      bad: Boolean(res && !res.recovered) || isRolledBack,
      pill: res?.recovered ? 'Passed x2' : res ? 'Rolled back' : 'Pending',
    },
    { label: 'Remembered', ts: rememberedTs, done: Boolean(rememberedTs), pill: rememberedTs ? 'Saved' : 'Pending' },
  ]

  // Active step = first step that is not done and not bad (if at least Detected is done)
  let activeIdx = -1
  if (detectedTs && !isRejected) {
    activeIdx = rawSteps.findIndex((s) => !s.done && !s.bad)
  }

  return (
    <div className="glass-card p-5 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Clock size={16} className="text-[#2DD4BF]" />
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Incident Timeline</h2>
        </div>
        {incId && (
          <span className="font-mono text-xs px-2 py-0.5 rounded-full bg-[#2DD4BF]/10 border border-[#2DD4BF]/25 text-[#2DD4BF]">
            {incId}
          </span>
        )}
      </div>

      <div className="relative pl-4 space-y-2.5">
        {/* Vertical connector line */}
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
