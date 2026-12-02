const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

async function call(path, method = 'GET', body, signal) {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    signal,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`)
  return data
}

export const api = {
  health: () => call('/api/health'),
  state: () => call('/api/state'),
  breakIt: (fault = 'pool_exhaustion') => call(`/api/break?fault=${encodeURIComponent(fault)}`, 'POST'),
  reset: () => call('/api/reset', 'POST'),
  diagnose: (useMemory, { forceOffline = false, signal } = {}) =>
    call(`/api/diagnose?use_memory=${useMemory}&force_offline=${forceOffline}`, 'POST', undefined, signal),
  diagnoseBoth: ({ forceOffline = false, signal } = {}) =>
    call(`/api/diagnose/both?force_offline=${forceOffline}`, 'POST', undefined, signal),
  fix: (body) => call('/api/fix', 'POST', body),
  incidents: () => call('/api/incidents'),
  memory: () => call('/api/memory'),
  clearMemory: () => call('/api/memory', 'DELETE'),
  benchmark: () => call('/api/benchmark'),
  runBenchmark: (rounds = 3, seeds = [1, 2, 3, 4, 5]) => call('/api/benchmark/run', 'POST', { rounds, seeds }),
  benchmarkStatus: () => call('/api/benchmark/status'),
  codefixPropose: (incidentId) => call('/api/codefix/propose', 'POST', { incident_id: incidentId }),
  codefixApprove: (proposal, approvalId, incidentId) =>
    call('/api/codefix/approve', 'POST', {
      proposal,
      approval_id: approvalId || proposal?.approval_id,
      incident_id: incidentId || proposal?.incident_id,
    }),
  codefixStatus: () => call('/api/codefix/status'),
  injectBug: (name) => call(`/api/bug/inject?name=${encodeURIComponent(name)}`, 'POST'),
  restoreBug: () => call('/api/bug/restore', 'POST'),
  audit: (incidentId) => call(incidentId ? `/api/audit?incident_id=${encodeURIComponent(incidentId)}` : '/api/audit'),
  auditVerify: () => call('/api/audit/verify'),
  auditTamperTest: () => call('/api/audit/tamper-test', 'POST'),
  businessImpact: () => call('/api/business-impact'),
  policies: () => call('/api/policies'),
  services: () => call('/api/services'),
  rollback: (incidentId) => call('/api/rollback', 'POST', { incident_id: incidentId }),
  reject: (incidentId, reason = 'Rejected via dashboard') => call('/api/reject', 'POST', { incident_id: incidentId, reason }),
  resetDemoData: () => call('/api/admin/reset-demo-data', 'POST'),
  resetTrainedMemory: () => call('/api/admin/memory/seed', 'POST'),
  resetUntrainedMemory: () => call('/api/admin/memory/empty', 'POST'),
  integrations: () => call('/api/integrations'),
}
