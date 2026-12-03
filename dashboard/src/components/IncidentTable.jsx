import { useState } from 'react'
import { X, ExternalLink, GitPullRequest, ShieldAlert, Code2 } from 'lucide-react'

const SEVERITY_BADGE = {
  critical: 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]',
  high: 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]',
  warning: 'bg-[#F5B748]/15 border-[#F5B748]/40 text-[#F5B748]',
  medium: 'bg-[#F5B748]/15 border-[#F5B748]/40 text-[#F5B748]',
  info: 'bg-[#2DD4BF]/15 border-[#2DD4BF]/35 text-[#2DD4BF]',
  low: 'bg-[#2DD4BF]/15 border-[#2DD4BF]/35 text-[#2DD4BF]',
}

const STATUS_BADGE = {
  VERIFIED: 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]',
  OPEN: 'bg-[#F5B748]/15 border-[#F5B748]/40 text-[#F5B748]',
  ROLLED_BACK: 'bg-[#F87171]/15 border-[#F87171]/40 text-[#F87171]',
  REJECTED: 'bg-white/10 border-white/20 text-[#7FA8A8]',
}

export default function IncidentTable({ incidents, onSelectIncident }) {
  const [selected, setSelected] = useState(null)
  const rows = [...(Array.isArray(incidents) ? incidents.filter(Boolean) : [])].reverse()

  const handleRowClick = (inc) => {
    if (!inc) return
    setSelected(inc)
    if (onSelectIncident) onSelectIncident(inc)
  }

  return (
    <>
      <div className="glass-card p-5 space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-sm font-semibold text-[#E6FFFA]">Recent Incidents</h2>
          <span className="text-xs font-mono text-[#7FA8A8]">
            {rows.length} record{rows.length === 1 ? '' : 's'} · click a row for details
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[#2DD4BF]/15 text-[#7FA8A8] uppercase tracking-wider">
                <th className="py-2.5 px-3">ID</th>
                <th className="py-2.5 px-3">Type</th>
                <th className="py-2.5 px-3">Action</th>
                <th className="py-2.5 px-3">Severity</th>
                <th className="py-2.5 px-3">Status</th>
                <th className="py-2.5 px-3">Time</th>
                <th className="py-2.5 px-3 text-right">Memory ON/OFF</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#2DD4BF]/10">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-[#7FA8A8]">
                    No incidents recorded yet in this session.
                  </td>
                </tr>
              ) : (
                rows.map((inc, idx) => {
                  const sev = (inc?.severity || 'critical').toLowerCase()
                  const state = (inc?.state || inc?.status || 'OPEN').toUpperCase()
                  const action =
                    inc?.type === 'codefix'
                      ? 'codefix'
                      : inc?.diagnosis?.action || inc?.fix_result?.action || '—'
                  const ts = inc?.started_at || inc?.created_at
                  const timeStr = ts
                    ? new Date(ts * 1000).toLocaleTimeString([], {
                        hour: '2-digit',
                        minute: '2-digit',
                        second: '2-digit',
                      })
                    : '—'
                  const memMode =
                    inc?.fix_result?.memory_on != null
                      ? inc.fix_result.memory_on
                        ? 'Memory ON'
                        : 'Memory OFF'
                      : inc?.diagnosis
                      ? inc.diagnosis.memories_recalled > 0 || inc.diagnosis.has_seeded_history
                        ? 'Memory ON'
                        : 'Memory OFF'
                      : '—'

                  return (
                    <tr
                      key={inc?.id || idx}
                      onClick={() => handleRowClick(inc)}
                      className="hover:bg-[#2DD4BF]/[0.06] cursor-pointer transition"
                    >
                      <td className="py-2.5 px-3 font-mono text-[#22D3EE] font-semibold">
                        {inc?.id || '—'}
                      </td>
                      <td className="py-2.5 px-3 text-[#E6FFFA]">
                        {inc?.type === 'codefix' ? 'Code Bug' : 'Infrastructure'}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[#2DD4BF]">{action}</td>
                      <td className="py-2.5 px-3">
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                            SEVERITY_BADGE[sev] || SEVERITY_BADGE.critical
                          }`}
                        >
                          {sev}
                        </span>
                      </td>
                      <td className="py-2.5 px-3">
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                            STATUS_BADGE[state] || STATUS_BADGE.OPEN
                          }`}
                        >
                          {state}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[#7FA8A8]">{timeStr}</td>
                      <td className="py-2.5 px-3 text-right font-mono text-[#E6FFFA]">
                        {memMode}
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Incident Detail Modal */}
      {selected && (
        <div
          className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setSelected(null)}
        >
          <div
            className="glass-card max-w-2xl w-full p-6 space-y-4 max-h-[85vh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 flex-wrap">
                <span className="font-mono text-sm font-bold text-[#22D3EE]">{selected.id}</span>
                <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#2DD4BF]/15 border border-[#2DD4BF]/35 text-[#2DD4BF]">
                  {selected.service || 'checkout'}
                </span>
                <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-white/10 text-[#E6FFFA]">
                  {selected.state || selected.status}
                </span>
              </div>
              <button
                onClick={() => setSelected(null)}
                className="p-1.5 rounded-lg glass-soft text-[#7FA8A8] hover:text-[#E6FFFA]"
                aria-label="Close detail"
              >
                <X size={16} />
              </button>
            </div>

            <p className="text-sm text-[#E6FFFA]">{selected.title || selected.description}</p>

            {selected.diagnosis && (
              <div className="glass-soft rounded-xl p-4 space-y-2 text-xs">
                <p className="font-semibold text-[#2DD4BF] uppercase tracking-wider">Diagnosis</p>
                <p className="text-[#E6FFFA] text-sm">{selected.diagnosis.root_cause}</p>
                <p className="font-mono text-[#7FA8A8]">
                  Action: {selected.diagnosis.action} · Confidence:{' '}
                  {Math.round((selected.diagnosis.confidence || 0) * 100)}%
                </p>
                {selected.diagnosis.validator_overrode && (
                  <p className="text-[#F87171] flex items-center gap-1.5">
                    <ShieldAlert size={13} /> {selected.diagnosis.validator_reason}
                  </p>
                )}
              </div>
            )}

            {selected.codefix_proposal && (
              <div className="glass-soft rounded-xl p-4 space-y-2 text-xs">
                <p className="font-semibold text-[#22D3EE] flex items-center gap-1.5 uppercase tracking-wider">
                  <Code2 size={13} /> Codefix Diff
                </p>
                <pre className="p-3 rounded-lg bg-[#040D12] text-[#E6FFFA] font-mono overflow-x-auto text-xs">
                  {selected.codefix_proposal.diff}
                </pre>
              </div>
            )}

            {selected.evidence && (
              <div className="glass-soft rounded-xl p-4 space-y-2 text-xs">
                <p className="font-semibold text-[#7FA8A8] uppercase tracking-wider">Evidence</p>
                <pre className="p-3 rounded-lg bg-[#040D12] text-[#2DD4BF] font-mono overflow-x-auto text-xs">
                  {JSON.stringify(selected.evidence, null, 2)}
                </pre>
              </div>
            )}

            {selected.pr_url && (
              <a
                href={selected.pr_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#2DD4BF]/15 border border-[#2DD4BF]/35 text-[#2DD4BF] text-xs font-semibold hover:bg-[#2DD4BF]/25"
              >
                <GitPullRequest size={14} /> View Pull Request <ExternalLink size={12} />
              </a>
            )}
          </div>
        </div>
      )}
    </>
  )
}
