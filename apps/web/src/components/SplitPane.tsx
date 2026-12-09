import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'

export function SplitPane({
  left,
  right,
  initialLeftPct = 64,
  minLeftPct = 40,
  maxLeftPct = 78,
  className = '',
}: {
  left: ReactNode
  right: ReactNode
  initialLeftPct?: number
  minLeftPct?: number
  maxLeftPct?: number
  className?: string
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [leftPct, setLeftPct] = useState(initialLeftPct)
  const [dragging, setDragging] = useState(false)

  const onPointerMove = useCallback(
    (event: PointerEvent) => {
      const container = containerRef.current
      if (!container) return
      const rect = container.getBoundingClientRect()
      if (rect.width <= 0) return
      const next = ((event.clientX - rect.left) / rect.width) * 100
      setLeftPct(Math.min(maxLeftPct, Math.max(minLeftPct, next)))
    },
    [maxLeftPct, minLeftPct],
  )

  useEffect(() => {
    if (!dragging) return
    const stop = () => setDragging(false)
    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', stop)
    return () => {
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerup', stop)
    }
  }, [dragging, onPointerMove])

  return (
    <div
      ref={containerRef}
      className={`split-pane ${dragging ? 'split-pane-dragging' : ''} ${className}`}
      style={{ '--split-left': `${leftPct}%` } as React.CSSProperties}
    >
      <div className="split-pane-left">{left}</div>
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize workspace panels"
        tabIndex={0}
        className="split-pane-handle"
        onPointerDown={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onKeyDown={(event) => {
          if (event.key === 'ArrowLeft') setLeftPct((prev) => Math.max(minLeftPct, prev - 3))
          if (event.key === 'ArrowRight') setLeftPct((prev) => Math.min(maxLeftPct, prev + 3))
        }}
      >
        <span />
      </div>
      <div className="split-pane-right">{right}</div>
    </div>
  )
}
