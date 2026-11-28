import clsx from 'clsx'
import { Eye, Layers, Minus, Move, Plus, RotateCcw } from 'lucide-react'
import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { api, type Meta, type ShipmentDetail } from '../lib/api'

interface Props {
  shipment: ShipmentDetail
  meta: Meta
  highlight: number[][]          // regions of the hovered/pinned reason card
  highlightColor: string
  revealBox: number[] | null     // true concealment box, shown only after a (simulated) inspection
}

const W = 512, H = 128

export function ScanViewer({ shipment, meta, highlight, highlightColor, revealBox }: Props) {
  const [goods, setGoods] = useState(true)
  const [heat, setHeat] = useState(true)
  const [regions, setRegions] = useState(true)
  const [opacity, setOpacity] = useState(0.75)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const [dragging, setDragging] = useState(false)

  const sections = shipment.analysis.scan.sections
  const conc = shipment.analysis.scan.concealment.regions
  const [, , x0, x1] = meta.scan.interior
  const pxPerM = meta.scan.px_per_m

  function clampPan(x: number, y: number, z = zoom) {
    const el = box.current
    if (!el) return { x, y }
    const w = el.clientWidth, h = el.clientHeight
    return { x: Math.min(0, Math.max(w - w * z, x)), y: Math.min(0, Math.max(h - h * z, y)) }
  }
  function setZ(z: number) {
    const nz = Math.min(4, Math.max(1, z))
    setZoom(nz)
    setPan((p) => clampPan(p.x, p.y, nz))
  }
  function down(e: PointerEvent) {
    if (zoom === 1) return
    drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y }
    setDragging(true);
    (e.target as Element).setPointerCapture?.(e.pointerId)
  }
  function move(e: PointerEvent) {
    if (!drag.current) return
    setPan(clampPan(drag.current.px + e.clientX - drag.current.x, drag.current.py + e.clientY - drag.current.y))
  }

  function up() {
    drag.current = null
    setDragging(false)
  }
  // Ctrl/Cmd + wheel zooms the scan. React wheel listeners are passive, so preventDefault (to stop the
  // browser zooming the whole page) needs a native non-passive listener.
  useEffect(() => {
    const el = box.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return
      e.preventDefault()
      setZ(zoom - Math.sign(e.deltaY) * 0.25)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  })

  const present = Array.from(new Set(sections.map((s) => s.category)))

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
        <Layers size={15} className="text-muted" aria-hidden />
        <Toggle on={goods} set={setGoods}>Goods map</Toggle>
        <Toggle on={heat} set={setHeat}>Concealment heatmap</Toggle>
        <Toggle on={regions} set={setRegions}>Reason regions</Toggle>
        <label className="ml-1 flex items-center gap-2 text-xs text-muted">
          <Eye size={14} aria-hidden />Overlay
          <input type="range" min={0.2} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(+e.target.value)} className="w-20 accent-[var(--accent)]" aria-label="Overlay opacity" />
        </label>
        <div className="ml-auto flex items-center gap-1">
          {zoom > 1 && <span className="mr-1 flex items-center gap-1 text-[11px] text-muted"><Move size={12} />drag to pan</span>}
          <IconBtn label="Zoom out" onClick={() => setZ(zoom - 0.5)}><Minus size={14} /></IconBtn>
          <span className="num w-10 text-center text-xs font-medium text-ink-2">{zoom.toFixed(1)}×</span>
          <IconBtn label="Zoom in" onClick={() => setZ(zoom + 0.5)}><Plus size={14} /></IconBtn>
          <IconBtn label="Reset view" onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }) }}><RotateCcw size={14} /></IconBtn>
        </div>
      </div>

      <div className="bg-[#e9ebef] p-3 dark:bg-[#0a0e14]">
        <div ref={box} className={clsx('relative w-full overflow-hidden rounded-lg bg-white', zoom > 1 ? 'cursor-grab active:cursor-grabbing' : '')}
          style={{ aspectRatio: `${W} / ${H}` }} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
          <div className="absolute inset-0 origin-top-left" style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`, transition: dragging ? 'none' : 'transform .15s ease-out' }}>
            <img src={api.layer(shipment.id, 'scan')} alt={`X-ray scan of container ${shipment.container_id}`} className="scan-img absolute inset-0 h-full w-full" draggable={false} />
            {goods && <img src={api.layer(shipment.id, 'goods')} alt="" aria-hidden className="scan-img absolute inset-0 h-full w-full" style={{ opacity: opacity * 0.9 }} draggable={false} />}
            {heat && <img src={api.layer(shipment.id, 'heat')} alt="" aria-hidden className="scan-img absolute inset-0 h-full w-full" style={{ opacity }} draggable={false} />}
            <svg viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 h-full w-full" aria-hidden>
              <defs>
                <filter id="glow"><feGaussianBlur stdDeviation="1.2" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
              </defs>
              {/* Direct labels for each goods section (secondary encoding: identity never by colour alone). */}
              {goods && sections.map((s, i) => {
                const label = `${meta.categories[s.category]?.label ?? s.category} · ${(s.confidence * 100).toFixed(0)}%`
                const w = Math.min(s.x1 - s.x0 - 2, label.length * 2.55 + 6)
                return w > 14 ? (
                  <g key={i}>
                    <rect x={s.x0 + 1} y={15} width={w} height={7} rx={1.5} fill="rgba(255,255,255,.88)" stroke={meta.categories[s.category]?.color} strokeWidth={0.6} />
                    <text x={s.x0 + 3.5} y={20} fontSize={4.4} fontWeight={600} fill="#0e1726">{label.length * 2.55 + 6 > w ? label.slice(0, Math.floor((w - 6) / 2.55)) + '…' : label}</text>
                  </g>
                ) : null
              })}
              {regions && conc.map((r, i) => (
                <rect key={`c${i}`} x={r.bbox[2] - 1.5} y={r.bbox[0] - 1.5} width={r.bbox[3] - r.bbox[2] + 3} height={r.bbox[1] - r.bbox[0] + 3}
                  fill="none" stroke="#d03b3b" strokeWidth={0.9} rx={1} />
              ))}
              {regions && highlight.map((b, i) => (
                <rect key={`h${i}`} x={b[2] - 1} y={b[0] - 1} width={b[3] - b[2] + 2} height={b[1] - b[0] + 2}
                  fill={highlightColor} fillOpacity={0.12} stroke={highlightColor} strokeWidth={1.4} rx={1.5} filter="url(#glow)" />
              ))}
              {revealBox && (
                <g>
                  <rect x={revealBox[2] - 3} y={revealBox[0] - 3} width={revealBox[3] - revealBox[2] + 6} height={revealBox[1] - revealBox[0] + 6}
                    fill="none" stroke="#0e1726" strokeWidth={1} strokeDasharray="3 2" rx={1.5} />
                  <text x={revealBox[2] - 3} y={Math.max(6, revealBox[0] - 5)} fontSize={4.4} fontWeight={700} fill="#0e1726">Found on inspection</text>
                </g>
              )}
            </svg>
          </div>
        </div>
        {/* Ruler: metres from the nose (front wall) of the container. */}
        <svg viewBox={`0 0 ${W} 14`} className="mt-1 w-full" aria-hidden>
          {Array.from({ length: 13 }, (_, m) => {
            const x = x0 + m * pxPerM
            return x <= x1 + 0.5 ? (
              <g key={m}>
                <line x1={x} x2={x} y1={0} y2={m % 2 === 0 ? 4 : 2.5} stroke="var(--muted)" strokeWidth={0.5} />
                {m % 2 === 0 && <text x={x} y={10} fontSize={4.6} textAnchor="middle" fill="var(--muted)">{m} m</text>}
              </g>
            ) : null
          })}
          <text x={x0} y={13.5} fontSize={3.8} fill="var(--muted)">nose</text>
          <text x={x1} y={13.5} fontSize={3.8} textAnchor="end" fill="var(--muted)">doors</text>
        </svg>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line px-4 py-2.5 text-xs text-ink-2">
        <span className="label">Legend</span>
        {present.map((c) => (
          <span key={c} className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: meta.categories[c]?.color }} />{meta.categories[c]?.label}
          </span>
        ))}
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: 'repeating-linear-gradient(45deg,#d03b3b 0 2px,#fff 2px 4px)' }} />Possible concealment
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-6 rounded-sm" style={{ background: 'linear-gradient(90deg, rgba(208,59,59,.05), rgba(208,59,59,.9))' }} />Heatmap: concealment probability
        </span>
      </div>
    </div>
  )
}

function Toggle({ on, set, children }: { on: boolean; set: (v: boolean) => void; children: string }) {
  return (
    <button onClick={() => set(!on)} aria-pressed={on}
      className={clsx('rounded-md border px-2.5 py-1 text-xs font-medium transition',
        on ? 'border-accent/40 bg-accent-soft text-accent' : 'border-line text-muted hover:text-ink')}>
      {children}
    </button>
  )
}

function IconBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} aria-label={label} title={label} className="grid h-7 w-7 place-items-center rounded-md border border-line text-ink-2 hover:bg-surface-2">
      {children}
    </button>
  )
}
