import { useEffect, useState } from 'react'
import {
  Brain,
  BrainCog,
  Loader2,
  ShieldAlert,
  Wrench,
  BookOpen,
  ExternalLink,
  Sparkles,
} from 'lucide-react'

const ACTION_LABEL = {
  investigate: 'Investigate alert',
  rollback_config: 'Roll back config',
  scale_pool: 'Scale DB pool',
  restart_service: 'Restart service',
  add_index: 'Add DB index',
  rollback_deploy: 'Roll back deploy',
  enable_circuit_breaker: 'Enable circuit breaker',
  enable_cache: 'Enable cache',
  free_disk_space: 'Free disk space',
  rotate_certificate: 'Rotate certificate',
  enable_request_backoff: 'Enable request backoff',
}

function safeHttpsUrl(url) {
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'https:' ? parsed.href : ''
  } catch {
    return ''
  }
}

export default function InvestigationCard({
  arm,
  setArm,
  diag,
  diagBusy,
  diagNote,
  fixes,
  canRun,
  isGeminiMode,
  onRunSingle,
  onRunBoth,
  onUseOffline,
}) {
  const [elapsed, setElapsed] = useState(0)
  const isMemoryOn = arm === 'on'
  const busy = Boolean(isMemoryOn ? diagBusy?.on : diagBusy?.off)
  const data = (isMemoryOn ? diag?.on : diag?.off) || null
  const fixRes = (isMemoryOn ? fixes?.on : fixes?.off) || null
  const note = (isMemoryOn ? diagNote?.on : diagNote?.off) || ''
  const d = data?.diagnosis || null

  useEffect(() => {
    if (!busy) {
      setElapsed(0)
      return
    }
    setElapsed(0)
    const id = setInterval(() => setElapsed((s) => s + 1), 1000)
    return () => clearInterval(id)
  }, [busy])

  const isGeminiSource = Boolean(d?.model_used && String(d.model_used).startsWith('gemini-'))
  const wrongAvoided =
    fixRes?.wrong_attempts_avoided ?? (d ? d.wrong_attempts_avoided ?? 0 : null)
  const outageMin = fixRes?.avoided_outage_minutes
  const sources = Array.isArray(d?.research_sources)
    ? d.research_sources.filter((s) => s && safeHttpsUrl(s.url))
    : []

  return (
    <div className="glass-card p-5 space-y-4">
      {/* Header + Arm Switcher */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          {isMemoryOn ? (
            <Brain size={16} className="text-[#2DD4BF]" />
          ) : (
            <BrainCog size={16} className="text-[#7FA8A8]" />
          )}
          <h2 className="text-sm font-semibold text-[#E6FFFA]">AI Investigation</h2>
        </div>

        <div className="inline-flex rounded-xl bg-[#040D12]/70 border border-[#2DD4BF]/20 p-0.5 text-xs">
          {[
            { id: 'on', label: 'Memory ON' },
            { id: 'off', label: 'Memory OFF' },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setArm(opt.id)}
              className={`px-2.5 py-1 rounded-lg font-medium transition ${
                arm === opt.id
                  ? 'bg-[#2DD4BF]/20 text-[#2DD4BF] border border-[#2DD4BF]/40'
                  : 'text-[#7FA8A8] hover:text-[#E6FFFA]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Action buttons when degraded */}
      {canRun && (
        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={() => onRunSingle(isMemoryOn)}
            disabled={busy}
            className="flex-1 min-w-[120px] py-2 px-3 rounded-xl bg-gradient-to-r from-[#2DD4BF] to-[#22D3EE] text-[#040D12] text-xs font-bold hover:brightness-110 transition disabled:opacity-40 flex items-center justify-center gap-1.5"
          >
            {busy && <Loader2 size={14} className="animate-spin" />}
            {busy
              ? isGeminiMode
                ? `Gemini… ${elapsed}s`
                : `Investigating… ${elapsed}s`
              : d
              ? `Re-run (${isMemoryOn ? 'ON' : 'OFF'})`
              : 'Diagnose'}
          </button>

          <button
            onClick={onRunBoth}
            disabled={Boolean(diagBusy?.on || diagBusy?.off)}
            className="py-2 px-3 rounded-xl glass-soft text-xs font-semibold text-[#22D3EE] hover:border-[#22D3EE]/50 transition disabled:opacity-40"
          >
            {diagBusy?.on || diagBusy?.off ? 'Running…' : 'Compare both'}
          </button>
        </div>
      )}

      {busy && elapsed >= 8 && onUseOffline && (
        <button
          onClick={() => onUseOffline(isMemoryOn)}
          className="w-full py-1.5 px-3 rounded-xl text-xs font-semibold bg-[#F5B748]/15 text-[#F5B748] border border-[#F5B748]/35 hover:bg-[#F5B748]/25 transition"
        >
          Use offline heuristic now
        </button>
      )}

      {/* Empty state */}
      {!d && !busy && (
        <div className="glass-soft rounded-2xl p-5 text-center space-y-1.5">
          <p className="text-xs text-[#E6FFFA]">
            {canRun
              ? 'Incident detected. Click Diagnose to run root-cause analysis.'
              : 'Service is healthy.'}
          </p>
          <p className="text-xs text-[#7FA8A8]">
            {canRun
              ? `Active arm: ${isMemoryOn ? 'Memory ON (recalls past fixes)' : 'Memory OFF (baseline)'}`
              : 'Click "Break checkout" in the top bar to trigger a live incident.'}
          </p>
        </div>
      )}

      {/* Diagnosis Body */}
      {d && (
        <div className="space-y-3 text-xs">
          {(note || d.gemini_fallback) && (
            <div className="rounded-xl px-3 py-2 bg-[#F5B748]/10 border border-[#F5B748]/30 text-[#F5B748]">
              {note || 'Gemini timed out — fell back to offline heuristic.'}
            </div>
          )}

          {d.validator_overrode && (
            <div
              className="rounded-xl px-3 py-2 bg-[#F87171]/10 border border-[#F87171]/35 space-y-1"
              title={d.validator_reason || ''}
            >
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#F87171]/20 border border-[#F87171]/40 text-[#F87171] font-semibold text-xs">
                <ShieldAlert size={12} /> Validator overrode the model
              </span>
              {d.validator_reason && <p className="text-[#E6FFFA]/85">{d.validator_reason}</p>}
            </div>
          )}

          {/* Source & Seeded Badges */}
          <div className="flex items-center gap-2 flex-wrap">
            <span
              className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                isGeminiSource
                  ? 'bg-[#22D3EE]/15 border-[#22D3EE]/35 text-[#22D3EE]'
                  : 'bg-[#2DD4BF]/10 border-[#2DD4BF]/30 text-[#2DD4BF]'
              }`}
            >
              <Sparkles size={11} />
              {isGeminiSource ? `Gemini (${d.model_used})` : d.model_used || 'offline-heuristic'}
            </span>
            {d.has_seeded_history && (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#F5B748]/15 border border-[#F5B748]/30 text-[#F5B748]">
                seeded history
              </span>
            )}
          </div>

          {/* Root cause */}
          <div className="glass-soft rounded-xl p-3 space-y-1">
            <p className="text-[#7FA8A8] uppercase tracking-wider font-semibold text-xs">
              Root cause
            </p>
            <p className="text-sm text-[#E6FFFA] leading-snug">{d.root_cause}</p>
          </div>

          {/* Chosen action + confidence */}
          <div className="flex items-center justify-between gap-3 flex-wrap glass-soft rounded-xl p-3">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#2DD4BF]/15 border border-[#2DD4BF]/35 text-[#2DD4BF] font-semibold">
              <Wrench size={12} /> {ACTION_LABEL[d.action] || d.action}
            </span>
            <span className="font-mono text-[#E6FFFA] font-semibold">
              {d.confidence != null ? `${Math.round(d.confidence * 100)}% confidence` : '—'}
            </span>
          </div>

          {/* Memory recall + Wrong attempts avoided */}
          <div className="grid grid-cols-1 gap-2">
            <div className="glass-soft rounded-xl px-3 py-2 flex items-center justify-between">
              <span className="text-[#7FA8A8]">Memory recalled</span>
              <span className="font-mono font-semibold text-[#E6FFFA]">
                {d.memories_recalled ?? 0} past incident(s)
              </span>
            </div>
            <div className="glass-soft rounded-xl px-3 py-2 flex items-center justify-between flex-wrap gap-1">
              <span className="text-[#7FA8A8]">Wrong attempts avoided</span>
              <span className="font-mono font-semibold text-[#34D399]">
                {wrongAvoided !== null ? wrongAvoided : '—'}
                {outageMin != null && outageMin > 0 ? ` (~${outageMin} min)` : ''}
              </span>
            </div>
          </div>

          {/* Olostep sources as small chips with titles */}
          <div className="glass-soft rounded-xl p-3 space-y-2">
            <p className="text-[#7FA8A8] flex items-center gap-1.5 font-semibold">
              <BookOpen size={13} className="text-[#2DD4BF]" /> Olostep sources
            </p>
            {sources.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {sources.map((src, idx) => {
                  const href = safeHttpsUrl(src.url)
                  return (
                    <a
                      key={href || idx}
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#2DD4BF]/10 border border-[#2DD4BF]/25 text-[#22D3EE] hover:border-[#2DD4BF]/60 transition max-w-full"
                      title={src.snippet || src.title || href}
                    >
                      <span className="truncate max-w-[200px]">
                        {src.title || new URL(href).hostname}
                      </span>
                      <ExternalLink size={11} className="shrink-0" />
                    </a>
                  )
                })}
              </div>
            ) : (
              <p className="text-[#7FA8A8]">
                {d.research_status === 'research unavailable'
                  ? d.research_reason || 'Research unavailable'
                  : 'No external sources returned.'}
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
