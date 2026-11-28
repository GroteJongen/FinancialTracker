import { useEffect, useRef, useState } from 'react'
import { formatDate, formatDecimal } from '../shared/api'

export type HistoryPoint = { capital?: string | null; gain_percent?: string | null; date: string; contributions: string; value: string | null; gain: string | null; tax?: string | null; gross_value?: string | null; gross_gain?: string | null }
const cash = (value: string | null) => value == null ? '—' : formatDecimal(value, 2) + ' PLN'

export default function HistoryPlot({ points, simulated, taxed = false, measure = 'value', capitalLabel = 'Wpłaty', valueLabel }: { points: HistoryPoint[]; simulated: boolean; taxed?: boolean; measure?: 'value' | 'return'; capitalLabel?: string; valueLabel?: string }) {
  const container = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(650)
  const [hover, setHover] = useState<number | null>(null)
  useEffect(() => {
    if (!container.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(250, entry.contentRect.width)))
    observer.observe(container.current)
    return () => observer.disconnect()
  }, [])
  // Numbers below are display coordinates only; all financial values come from Decimal API results.
  const left = 64, right = width - 16, top = 25, bottom = 265, height = 315
  const times = points.map((point) => Date.parse(point.date))
  const first = times[0] ?? 0, last = times[times.length - 1] ?? first
  const capital = (point: HistoryPoint) => point.capital !== undefined ? point.capital : point.contributions
  const firstValue = (point: HistoryPoint) => measure === 'return' ? '0' : capital(point)
  const secondValue = (point: HistoryPoint) => measure === 'return' ? point.gain_percent ?? null : point.value
  const firstLabel = measure === 'return' ? 'Odniesienie 0%' : capitalLabel
  const secondLabel = measure === 'return' ? (taxed ? 'Stopa zwrotu po podatku' : 'Stopa zwrotu') : valueLabel ?? (simulated ? (taxed ? 'Symulacja po podatku' : 'Symulacja') : (taxed ? 'Wplaty + wynik po podatku' : 'Wplaty + wynik'))
  const display = (value: string | null) => measure === 'return' ? (value == null ? '-' : formatDecimal(value, 2) + '%') : cash(value)
  const low = Math.min(0, ...points.map((point) => Number(secondValue(point) ?? '0')))
  const floor = low < 0 ? low * 1.08 : 0
  const ceiling = measure === 'return' ? Math.max(1, ...points.map((point) => Number(secondValue(point) ?? '0'))) * 1.08 : Math.max(1, ...points.flatMap((point) => [Number(capital(point) ?? '0'), Number(point.gross_value ?? point.value ?? '0')])) * 1.08
  const x = (index: number) => left + (times[index] - first) / Math.max(1, last - first) * (right - left)
  const y = (value: string) => bottom - (Number(value) - floor) / (ceiling - floor) * (bottom - top)
  const path = (key: 'contributions' | 'value') => {
    let active = false
    return points.map((point, index) => {
      const value = key === 'contributions' ? firstValue(point) : secondValue(point)
      if (value == null) { active = false; return '' }
      const command = active ? (key === 'contributions' ? 'H' : 'L') : 'M'
      active = true
      if (command === 'H') return `H${x(index)} V${y(value)}`
      return `${command}${x(index)},${y(value)}`
    }).join(' ')
  }
  const index = Math.min(hover ?? points.length - 1, points.length - 1)
  const selected = points[index]
  const tickIndices = [...new Set([0, Math.floor((points.length - 1) / 2), points.length - 1])].filter((index) => index >= 0)
  return <div ref={container} className="history-plot">
    <div className="history-legend"><span><i className="history-line-deposits" />{firstLabel}</span><span><i className={simulated ? 'history-line-value simulated' : 'history-line-value'} />{secondLabel}</span></div>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={simulated ? 'Symulacja wpłat i wartości portfela' : 'Historia wpłat i wyniku portfela'} onPointerLeave={() => setHover(null)} onPointerMove={(event) => {
      const box = event.currentTarget.getBoundingClientRect()
      const at = (event.clientX - box.left) / box.width * width
      let closest = 0
      for (let i = 1; i < points.length; i++) if (Math.abs(x(i) - at) < Math.abs(x(closest) - at)) closest = i
      setHover(closest)
    }}>
      <title>{measure === 'return' ? 'Historia stopy zwrotu od nabycia' : simulated ? 'Symulacja wplat i wartosci' : 'Historia kapitalu i wartosci aktywow'}</title>
      <text x={left} y="14">{measure === 'return' ? 'Stopa zwrotu (%)' : 'Wartosc (PLN)'}</text>
      {[0, 1, 2, 3, 4].map((tick) => <g key={tick}><line x1={left} x2={right} y1={bottom - tick / 4 * (bottom - top)} y2={bottom - tick / 4 * (bottom - top)} className="history-grid" /><text x={left - 8} y={bottom - tick / 4 * (bottom - top) + 4} textAnchor="end">{(floor + (ceiling - floor) * tick / 4).toLocaleString('pl-PL', { notation: measure === 'return' ? 'standard' : 'compact', maximumFractionDigits: 2 }) + (measure === 'return' ? '%' : '')}</text></g>)}
      {tickIndices.map((i, n) => <text key={i} x={x(i)} y={bottom + 23} textAnchor={n === 0 ? 'start' : n === tickIndices.length - 1 ? 'end' : 'middle'}>{formatDate(points[i].date)}</text>)}
      <text x={(left + right) / 2} y={height - 4} textAnchor="middle">Data</text>
      <path d={path('contributions')} className="history-deposits-path" />
      <path d={path('value')} className={simulated ? 'history-value-path simulated' : 'history-value-path'} />
      {points.map((point, i) => secondValue(point) == null ? null : <circle key={point.date} cx={x(i)} cy={y(secondValue(point)!)} r={points.length < 5 ? 4 : 2} className="history-value-dot" />)}
      {selected && hover != null && <g><line x1={x(index)} x2={x(index)} y1={top} y2={bottom} className="history-guide" /><>{firstValue(selected) != null && <circle cx={x(index)} cy={y(firstValue(selected)!)} r="4" className="history-deposits-dot" />}</>{secondValue(selected) != null && <circle cx={x(index)} cy={y(secondValue(selected)!)} r="4" className="history-value-dot" />}</g>}
    </svg>
    {selected && <div className="history-point"><span>{formatDate(selected.date)}</span><span>{firstLabel}: {display(firstValue(selected))}</span><span>{secondLabel}: {display(secondValue(selected))}</span></div>}
  </div>
}
