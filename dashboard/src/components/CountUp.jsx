import { useEffect, useRef, useState } from 'react'

export default function CountUp({
  value,
  decimals = 0,
  prefix = '',
  suffix = '',
  duration = 550,
  formatter,
  className = '',
}) {
  const numeric = typeof value === 'number' && Number.isFinite(value) ? value : null
  const [display, setDisplay] = useState(numeric ?? 0)
  const prevRef = useRef(numeric ?? 0)

  useEffect(() => {
    if (numeric === null) return
    const start = prevRef.current
    const end = numeric
    if (start === end) {
      setDisplay(end)
      return
    }

    let rafId = null
    const startTime = performance.now()
    const step = (now) => {
      const t = Math.min(1, (now - startTime) / duration)
      const eased = 1 - Math.pow(1 - t, 3)
      const next = start + (end - start) * eased
      setDisplay(next)
      if (t < 1) {
        rafId = requestAnimationFrame(step)
      } else {
        prevRef.current = end
        setDisplay(end)
      }
    }
    rafId = requestAnimationFrame(step)
    return () => {
      if (rafId) cancelAnimationFrame(rafId)
      prevRef.current = end
    }
  }, [numeric, duration])

  if (numeric === null) {
    return <span className={`font-mono ${className}`}>—</span>
  }

  let formatted
  if (formatter) {
    formatted = formatter(display)
  } else if (decimals > 0) {
    formatted = Number(display.toFixed(decimals)).toLocaleString()
  } else {
    formatted = Math.round(display).toLocaleString()
  }

  return (
    <span className={`font-mono ${className}`}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  )
}
