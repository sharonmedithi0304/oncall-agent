import { BookOpen } from 'lucide-react'

function getDomain(url) {
  try {
    const parsed = new URL(url)
    if (parsed.protocol !== 'https:') return ''
    return parsed.hostname.replace(/^www\./, '')
  } catch {
    return ''
  }
}

function getSiteName(domain) {
  const parts = domain.split('.').filter(Boolean)
  if (parts.length >= 2) return parts[parts.length - 2]
  return parts[0] || ''
}

function resolveDisplayTitle(rawTitle, url, domain) {
  const title = (rawTitle || '').trim()
  const normTitle = title.toLowerCase().replace(/[^a-z0-9]+/g, '')
  const siteName = getSiteName(domain).toLowerCase().replace(/[^a-z0-9]+/g, '')
  const domainBase = domain.replace(/\.[^.]+$/, '').toLowerCase().replace(/[^a-z0-9]+/g, '')
  if (title.length >= 12 && normTitle !== siteName && normTitle !== domainBase && normTitle !== domain.replace(/[^a-z0-9]+/g, '')) {
    return title
  }
  try {
    const parsed = new URL(url)
    const segs = parsed.pathname.split('/').filter(Boolean)
    while (segs.length > 1 && /^index\.(html?|php)$/i.test(segs[segs.length - 1])) segs.pop()
    const rawSeg = segs.length
      ? (/^\d+$/.test(segs[segs.length - 1]) && segs.length >= 2 ? `${segs[segs.length - 2]} ${segs[segs.length - 1]}` : segs[segs.length - 1])
      : ''
    const cleanSeg = rawSeg.replace(/\.(html?|md|php|aspx?|jsp)$/i, '').replace(/[-_]+/g, ' ').trim()
    const slugTitle = cleanSeg
      .split(/\s+/)
      .filter(Boolean)
      .map((w) => (w.length >= 2 && w === w.toUpperCase() ? w : w[0].toUpperCase() + w.slice(1).toLowerCase()))
      .join(' ')
    const label = domain.replace(/^(docs|en|www)\./, '').replace(/\.[^.]+$/, '')
    if (slugTitle && label) return `${slugTitle} | ${label}`
    if (slugTitle) return slugTitle
  } catch {
    // ignore
  }
  return title || domain
}

export default function SourcesConsulted({
  sources,
  query,
  status,
  iconClassName = 'text-cyan-400',
  headerTextClassName = 'text-xs uppercase tracking-wider text-white/40 flex items-center gap-1.5',
}) {
  const validSources = Array.isArray(sources)
    ? sources.filter((src) => src && typeof src.url === 'string' && getDomain(src.url))
    : []

  return (
    <div className="rounded-xl p-3 bg-white/5 border border-white/10 space-y-2.5 text-xs">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <p className={headerTextClassName}>
            <BookOpen size={12} className={iconClassName} /> Sources consulted
          </p>
          <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-white/5 border border-white/10 text-white/50 font-medium">
            via Olostep
          </span>
        </div>
        {query && (
          <span className="text-[10px] font-mono text-white/40 truncate max-w-[200px]" title={query}>
            {query}
          </span>
        )}
      </div>

      {validSources.length > 0 ? (
        <ul className="space-y-2">
          {validSources.map((src, i) => {
            const domain = getDomain(src.url)
            return (
              <li
                key={src.url || i}
                className="rounded-lg px-3 py-2 bg-black/25 border border-white/10 hover:border-white/20 transition space-y-1"
              >
                <div className="flex items-center gap-2 flex-wrap">
                  <a
                    href={src.url}
                    target="_blank"
                    rel="noopener"
                    className="text-xs font-bold text-cyan-300 hover:text-cyan-200 hover:underline leading-snug"
                  >
                    {resolveDisplayTitle(src.title, src.url, domain)}
                  </a>
                  {domain && (
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-white/5 border border-white/10 text-slate-400 font-mono shrink-0">
                      {domain}
                    </span>
                  )}
                </div>
                {src.snippet && (
                  <p className="text-[11px] text-white/55 leading-snug">
                    {src.snippet}
                  </p>
                )}
              </li>
            )
          })}
        </ul>
      ) : (
        <p className="text-xs text-white/45">
          {status === 'research unavailable'
            ? 'Research unavailable (no OLOSTEP_API_KEY configured or offline).'
            : 'No external sources returned.'}
        </p>
      )}
    </div>
  )
}
