import {
  ShieldCheck,
  ShieldAlert,
  Loader2,
  RotateCcw,
  XCircle,
  CheckCircle2,
  Code2,
} from 'lucide-react'

export default function ApprovalCard({
  diagData,
  incident,
  codefixProposal,
  codefixResult,
  fixResult,
  applying,
  codefixApplying,
  rollingBack,
  onApproveInfra,
  onApproveCodefix,
  onReject,
  onRollback,
}) {
  const activeCodefix = incident?.codefix_proposal || codefixProposal || null
  const d = diagData?.diagnosis || incident?.diagnosis || null
  const currentIncId =
    diagData?.incident_id ||
    diagData?.diagnosis?.incident_id ||
    incident?.id ||
    activeCodefix?.incident_id ||
    null

  const pol =
    activeCodefix?.policy_decision ||
    d?.policy_decision ||
    diagData?.policy ||
    incident?.policy_decision ||
    null

  const incState = (incident?.state || incident?.status || '').toUpperCase()
  const incStatus = (incident?.status || '').toUpperCase()
  const isRolledBack = incState === 'ROLLED_BACK' || incStatus === 'ROLLED_BACK'
  const isRejected = incState === 'REJECTED' || incStatus === 'REJECTED'
  const isResolvedState =
    ['APPROVED', 'APPLIED', 'RECOVERED', 'VERIFIED'].includes(incState) ||
    ['APPROVED', 'APPLIED', 'RECOVERED', 'VERIFIED'].includes(incStatus)

  // Scope any result strictly to the currently selected incident_id
  const rawRes = fixResult || codefixResult || incident?.codefix_result || incident?.fix_result || null
  const isOpenInc = !incident || ['OPEN', 'DETECTED', 'CODEFIX_PROPOSED'].includes(incState)
  const scopedRes =
    rawRes &&
    currentIncId &&
    (!rawRes?.incident_id || rawRes?.incident_id === currentIncId) &&
    (!isOpenInc || isResolvedState || rawRes?.incident_id === currentIncId)
      ? rawRes
      : null

  const cfResult =
    codefixResult &&
    currentIncId &&
    (!codefixResult?.incident_id || codefixResult?.incident_id === currentIncId)
      ? codefixResult
      : incident?.codefix_result || null

  const isRecoveredOrVerified =
    !isRolledBack &&
    !isRejected &&
    (isResolvedState || Boolean(scopedRes?.recovered) || Boolean(cfResult?.recovered))

  const isCurrentOpen = !isRolledBack && !isRejected && !isRecoveredOrVerified && isOpenInc

  const confidencePct = activeCodefix
    ? 90
    : d?.confidence != null
    ? Math.round(d.confidence * 100)
    : null
  const riskTier = pol?.risk_tier || (activeCodefix ? 'high' : '—')
  const badgeLabel = isRecoveredOrVerified
    ? 'APPROVED · APPLIED'
    : isRolledBack
    ? 'ROLLED_BACK'
    : isRejected
    ? 'REJECTED'
    : pol?.decision || 'NEEDS_APPROVAL'

  const tierCls =
    riskTier === 'low'
      ? 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]'
      : riskTier === 'medium'
      ? 'bg-[#F5B748]/15 border-[#F5B748]/40 text-[#F5B748]'
      : riskTier === 'high'
      ? 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]'
      : 'glass-soft text-[#7FA8A8]'

  const isInvestigate = !activeCodefix && d?.action === 'investigate'
  const showApproveReject = Boolean(
    isCurrentOpen &&
      !isRecoveredOrVerified &&
      !isInvestigate &&
      ((activeCodefix && !cfResult) || (d && !scopedRes?.recovered))
  )

  const showOutcomeBanner = Boolean(
    isRolledBack || isRecoveredOrVerified || (scopedRes && !isCurrentOpen)
  )

  return (
    <div className="glass-card p-5 space-y-4">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <ShieldCheck size={16} className="text-[#2DD4BF]" />
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Approval Gate</h2>
        </div>

        <div className="flex items-center gap-2">
          {currentIncId && (
            <span className="font-mono text-xs text-[#7FA8A8]">{currentIncId}</span>
          )}
          <span
            className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
              isRecoveredOrVerified || badgeLabel === 'AUTO_APPLY'
                ? 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]'
                : isRolledBack || badgeLabel === 'BLOCKED'
                ? 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]'
                : isRejected
                ? 'bg-white/10 border-white/20 text-[#7FA8A8]'
                : 'bg-[#F5B748]/15 border-[#F5B748]/40 text-[#F5B748]'
            }`}
          >
            {badgeLabel}
          </span>
        </div>
      </div>

      {/* Approve / Reject buttons ALWAYS ON TOP when current incident is OPEN / NEEDS_APPROVAL */}
      {showApproveReject && (
        <div className="grid grid-cols-2 gap-2.5">
          <button
            onClick={activeCodefix ? onApproveCodefix : onApproveInfra}
            disabled={applying || codefixApplying || !currentIncId}
            className="py-2.5 px-3 rounded-xl bg-gradient-to-r from-[#2DD4BF] to-[#34D399] text-[#040D12] text-xs font-bold hover:brightness-110 transition flex items-center justify-center gap-1.5 disabled:opacity-45 shadow-[0_0_18px_rgba(45,212,191,0.3)]"
          >
            {applying || codefixApplying ? (
              <Loader2 size={14} className="animate-spin" />
            ) : activeCodefix ? (
              <Code2 size={14} />
            ) : (
              <ShieldCheck size={14} />
            )}
            {applying || codefixApplying ? 'Applying…' : 'Approve'}
          </button>

          <button
            onClick={onReject}
            disabled={applying || codefixApplying || !currentIncId}
            className="py-2.5 px-3 rounded-xl border border-[#F87171]/40 bg-[#F87171]/15 text-[#F87171] text-xs font-bold hover:bg-[#F87171]/25 transition flex items-center justify-center gap-1.5 disabled:opacity-45"
          >
            <XCircle size={14} /> Reject
          </button>
        </div>
      )}

      {isInvestigate && isCurrentOpen && (
        <div className="rounded-xl p-3 bg-[#F5B748]/10 border border-[#F5B748]/35 text-[#F5B748] text-xs font-semibold flex items-center justify-center gap-2">
          <ShieldAlert size={15} /> Unconfirmed alert — manual check only
        </div>
      )}

      {/* Risk Tier & Confidence */}
      <div className="grid grid-cols-2 gap-2.5 text-xs">
        <div className="glass-soft rounded-xl p-2.5">
          <p className="text-[#7FA8A8]">Risk tier</p>
          <span
            className={`inline-block mt-1 px-2.5 py-0.5 rounded-full text-xs font-semibold uppercase border ${tierCls}`}
          >
            {riskTier}
          </span>
        </div>
        <div className="glass-soft rounded-xl p-2.5">
          <p className="text-[#7FA8A8]">Confidence</p>
          <p className="text-base font-bold text-[#E6FFFA] mt-0.5 font-mono">
            {confidencePct !== null ? `${confidencePct}%` : '—'}
          </p>
        </div>
      </div>

      {pol?.reasons?.length > 0 && (
        <ul className="glass-soft rounded-xl p-3 space-y-1 text-xs text-[#7FA8A8]">
          {pol.reasons.slice(0, 2).map((r, i) => (
            <li key={i} className="leading-snug">
              • {r}
            </li>
          ))}
        </ul>
      )}

      {/* Outcome Banner (scoped strictly to current incident; only shows ROLLED BACK if THIS incident is ROLLED_BACK) */}
      {showOutcomeBanner ? (
        <div
          className={`rounded-xl p-3.5 border space-y-2 text-xs ${
            isRecoveredOrVerified
              ? 'bg-[#34D399]/10 border-[#34D399]/35'
              : 'bg-[#F87171]/10 border-[#F87171]/35'
          }`}
        >
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span
              className={`font-bold flex items-center gap-1.5 ${
                isRecoveredOrVerified ? 'text-[#34D399]' : 'text-[#F87171]'
              }`}
            >
              {isRecoveredOrVerified ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
              {isRecoveredOrVerified
                ? 'RECOVERED'
                : isRolledBack || scopedRes?.auto_rolled_back
                ? 'FAILED - AUTO-ROLLED BACK'
                : 'NOT RECOVERED'}
            </span>
            {isRecoveredOrVerified && scopedRes?.verified_twice !== false && (
              <span className="px-2 py-0.5 rounded-full bg-[#22D3EE]/15 border border-[#22D3EE]/35 text-[#22D3EE] font-semibold">
                Verified twice
              </span>
            )}
          </div>

          {isRecoveredOrVerified && (
            <p className="text-[#E6FFFA] font-medium">
              Approved by operator, fix applied and verified
            </p>
          )}

          {scopedRes?.before && scopedRes?.after && (
            <p className="font-mono text-[#E6FFFA]/85">
              p95 {scopedRes.before.p95_ms}ms → {scopedRes.after.p95_ms ?? 'n/a'}ms · errors{' '}
              {scopedRes.before.errors} → {scopedRes.after.errors}
            </p>
          )}

          {(isRolledBack || (!isRecoveredOrVerified && !scopedRes?.recovered)) &&
            (incident?.failure_reason || incident?.rollback_reason || scopedRes?.failure_reason) && (
              <p className="text-[#F87171] font-semibold">
                Reason:{' '}
                {scopedRes?.failure_reason || incident?.failure_reason || incident?.rollback_reason}
              </p>
            )}

          {isRecoveredOrVerified && scopedRes?.wrong_attempts_avoided != null && (
            <p className="text-[#34D399] font-medium">
              Wrong attempts avoided: {scopedRes.wrong_attempts_avoided}
              {scopedRes.avoided_outage_minutes != null && scopedRes.avoided_outage_minutes > 0
                ? ` · about ${scopedRes.avoided_outage_minutes} min of outage avoided`
                : ''}{' '}
              <span className="text-[#7FA8A8]">(measured from this run)</span>
            </p>
          )}

          {onRollback && (
            <button
              onClick={() => currentIncId && onRollback(currentIncId)}
              disabled={rollingBack || !currentIncId}
              className="w-full mt-1 py-2 rounded-xl border border-[#F87171]/35 bg-[#F87171]/15 text-[#F87171] font-semibold hover:bg-[#F87171]/25 transition flex items-center justify-center gap-1.5 disabled:opacity-45"
            >
              <RotateCcw size={13} className={rollingBack ? 'animate-spin' : ''} />
              {rollingBack ? 'Rolling back…' : 'Rollback'}
            </button>
          )}
        </div>
      ) : !showApproveReject && !isInvestigate ? (
        <div className="glass-soft rounded-xl p-3 text-center text-xs text-[#7FA8A8]">
          Run Diagnose on an active incident to enable approval controls.
        </div>
      ) : null}
    </div>
  )
}
