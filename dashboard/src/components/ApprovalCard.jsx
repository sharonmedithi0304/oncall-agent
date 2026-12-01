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
  const activeCodefix = incident?.codefix_proposal || codefixProposal
  const cfResult = codefixResult || incident?.codefix_result
  const d = diagData?.diagnosis || incident?.diagnosis
  const pol =
    (activeCodefix && activeCodefix.policy_decision) ||
    d?.policy_decision ||
    diagData?.policy ||
    incident?.policy_decision

  const res = fixResult || cfResult || incident?.fix_result
  const confidencePct = activeCodefix
    ? 90
    : d?.confidence != null
    ? Math.round(d.confidence * 100)
    : null
  const riskTier = pol?.risk_tier || (activeCodefix ? 'high' : '—')
  const decision = pol?.decision || 'NEEDS_APPROVAL'

  const tierCls =
    riskTier === 'low'
      ? 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]'
      : riskTier === 'medium'
      ? 'bg-[#F5B748]/15 border-[#F5B748]/40 text-[#F5B748]'
      : riskTier === 'high'
      ? 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]'
      : 'glass-soft text-[#7FA8A8]'

  const isInvestigate = !activeCodefix && d?.action === 'investigate'
  const canApprove = Boolean((activeCodefix && !cfResult) || (d && !res && !isInvestigate))

  return (
    <div className="glass-card p-5 space-y-4">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <ShieldCheck size={16} className="text-[#2DD4BF]" />
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Approval Gate</h2>
        </div>

        <span
          className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
            decision === 'AUTO_APPLY'
              ? 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]'
              : decision === 'BLOCKED'
              ? 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]'
              : 'bg-[#F5B748]/15 border-[#F5B748]/40 text-[#F5B748]'
          }`}
        >
          {decision}
        </span>
      </div>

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

      {/* Action / Outcome */}
      {res ? (
        <div
          className={`rounded-xl p-3.5 border space-y-2 text-xs ${
            res.recovered
              ? 'bg-[#34D399]/10 border-[#34D399]/35'
              : 'bg-[#F87171]/10 border-[#F87171]/35'
          }`}
        >
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span
              className={`font-bold flex items-center gap-1.5 ${
                res.recovered ? 'text-[#34D399]' : 'text-[#F87171]'
              }`}
            >
              {res.recovered ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
              {res.recovered
                ? 'RECOVERED'
                : res.auto_rolled_back
                ? 'FAILED - AUTO-ROLLED BACK'
                : 'NOT RECOVERED'}
            </span>
            {res.recovered && res.verified_twice !== false && (
              <span className="px-2 py-0.5 rounded-full bg-[#22D3EE]/15 border border-[#22D3EE]/35 text-[#22D3EE] font-semibold">
                Verified twice
              </span>
            )}
          </div>

          {res.before && res.after && (
            <p className="font-mono text-[#E6FFFA]/85">
              p95 {res.before.p95_ms}ms → {res.after.p95_ms ?? 'n/a'}ms · errors {res.before.errors} →{' '}
              {res.after.errors}
            </p>
          )}

          {!res.recovered && res.failure_reason && (
            <p className="text-[#F87171] font-semibold">Reason: {res.failure_reason}</p>
          )}

          {res.recovered && res.wrong_attempts_avoided != null && (
            <p className="text-[#34D399] font-medium">
              Wrong attempts avoided: {res.wrong_attempts_avoided}
              {res.avoided_outage_minutes != null && res.avoided_outage_minutes > 0
                ? ` · about ${res.avoided_outage_minutes} min of outage avoided`
                : ''}{' '}
              <span className="text-[#7FA8A8]">(measured from this run)</span>
            </p>
          )}

          {onRollback && (
            <button
              onClick={onRollback}
              disabled={rollingBack}
              className="w-full mt-1 py-2 rounded-xl border border-[#F87171]/35 bg-[#F87171]/15 text-[#F87171] font-semibold hover:bg-[#F87171]/25 transition flex items-center justify-center gap-1.5"
            >
              <RotateCcw size={13} className={rollingBack ? 'animate-spin' : ''} />
              {rollingBack ? 'Rolling back…' : 'Rollback'}
            </button>
          )}
        </div>
      ) : isInvestigate ? (
        <div className="rounded-xl p-3 bg-[#F5B748]/10 border border-[#F5B748]/35 text-[#F5B748] text-xs font-semibold flex items-center justify-center gap-2">
          <ShieldAlert size={15} /> Unconfirmed alert — manual check only
        </div>
      ) : canApprove ? (
        <div className="grid grid-cols-2 gap-2.5">
          <button
            onClick={activeCodefix ? onApproveCodefix : onApproveInfra}
            disabled={applying || codefixApplying}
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
            disabled={applying || codefixApplying}
            className="py-2.5 px-3 rounded-xl border border-[#F87171]/40 bg-[#F87171]/15 text-[#F87171] text-xs font-bold hover:bg-[#F87171]/25 transition flex items-center justify-center gap-1.5 disabled:opacity-45"
          >
            <XCircle size={14} /> Reject
          </button>
        </div>
      ) : (
        <div className="glass-soft rounded-xl p-3 text-center text-xs text-[#7FA8A8]">
          Run Diagnose on an active incident to enable approval controls.
        </div>
      )}
    </div>
  )
}
