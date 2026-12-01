import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import {
  Plug,
  GitPullRequest,
  Send,
  ShieldCheck,
  BookOpen,
  Lock,
  CheckCircle2,
  XCircle,
} from 'lucide-react'
import { api } from '../api'

export default function IntegrationsView({ demoMode }) {
  const [integrations, setIntegrations] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let alive = true
    api
      .integrations()
      .then((res) => {
        if (alive) setIntegrations(res || {})
      })
      .catch(() => {
        if (alive) setIntegrations({})
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [])

  const cards = [
    {
      key: 'github',
      name: 'GitHub Pull Requests',
      icon: GitPullRequest,
      accent: '#22D3EE',
      env: 'GITHUB_TOKEN',
      fallback: 'Commits locally to fix/<incident-id> and generates compare URL + PR body.',
    },
    {
      key: 'telegram',
      name: 'Telegram Approval Bot',
      icon: Send,
      accent: '#2DD4BF',
      env: 'TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID',
      fallback: 'Dashboard approval gate remains active without Telegram polling.',
    },
    {
      key: 'n8n',
      name: 'n8n Signed Webhooks',
      icon: ShieldCheck,
      accent: '#F5B748',
      env: 'N8N_WEBHOOK_URL, N8N_WEBHOOK_SECRET',
      fallback: 'Lifecycle audit trail still logs locally in SHA-256 audit.log.',
    },
    {
      key: 'olostep',
      name: 'Olostep Incident Research',
      icon: BookOpen,
      accent: '#34D399',
      env: 'OLOSTEP_API_KEY',
      fallback: 'Diagnosis continues uninterrupted with "research unavailable".',
    },
  ]

  return (
    <div className="space-y-6 pb-10">
      <div>
        <h1 className="text-2xl font-bold flex items-center gap-3 text-[#E6FFFA]">
          <Plug className="text-[#2DD4BF]" size={26} /> Integrations &amp; Auth Posture
        </h1>
        <p className="text-sm text-[#7FA8A8] mt-1">
          Live connector readiness and graceful degradation status from <span className="font-mono">/api/integrations</span>.
        </p>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="glass-card p-6 h-40 animate-pulse" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {cards.map(({ key, name, icon: Icon, accent, env, fallback }, idx) => {
            const info = integrations?.[key] || {}
            const configured = Boolean(info.configured)
            return (
              <motion.div
                key={key}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: idx * 0.04 }}
                className="glass-card p-6 space-y-3"
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <div
                      className="h-10 w-10 rounded-xl flex items-center justify-center border"
                      style={{
                        color: accent,
                        backgroundColor: `${accent}18`,
                        borderColor: `${accent}40`,
                      }}
                    >
                      <Icon size={20} />
                    </div>
                    <div>
                      <h2 className="text-sm font-bold text-[#E6FFFA]">{name}</h2>
                      <p className="text-xs font-mono text-[#7FA8A8]">{env}</p>
                    </div>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold border ${
                      configured
                        ? 'bg-[#34D399]/15 border-[#34D399]/40 text-[#34D399]'
                        : 'glass-soft text-[#7FA8A8]'
                    }`}
                  >
                    {configured ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
                    {configured ? 'Configured' : 'Not configured'}
                  </span>
                </div>

                <p className="text-xs text-[#E6FFFA]/85">
                  {info.feature || info.status || 'Connector active'}
                </p>
                {!configured && (
                  <p className="text-xs text-[#7FA8A8] pt-2 border-t border-[#2DD4BF]/15">
                    Fallback: {fallback}
                  </p>
                )}
              </motion.div>
            )
          })}
        </div>
      )}

      {/* Auth & Demo safety summary */}
      <div className="glass-card p-6 space-y-2">
        <div className="flex items-center gap-2 text-sm font-bold text-[#E6FFFA]">
          <Lock size={16} className="text-[#2DD4BF]" /> Backend Approval &amp; Auth Posture
        </div>
        <p className="text-xs text-[#7FA8A8] leading-relaxed">
          All remediation executions (<span className="font-mono text-[#E6FFFA]">/api/fix</span> and{' '}
          <span className="font-mono text-[#E6FFFA]">/api/codefix/approve</span>) require a single-use,
          time-bounded <span className="font-mono text-[#2DD4BF]">approval_id</span> bound to the incident
          and exact whitelisted action.{' '}
          {demoMode
            ? 'DEMO_MODE is active: remote git pushes/PRs are disabled, writes are rate-limited (30/min/IP), and API_TOKEN login is disabled so judges can run the dashboard without credentials.'
            : 'Set API_TOKEN in the environment to enforce Bearer token auth on write endpoints.'}
        </p>
      </div>
    </div>
  )
}
