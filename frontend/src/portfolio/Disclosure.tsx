import { useId, useState } from 'react'
import type { ReactNode } from 'react'

export default function Disclosure({ label, name = label, children }: { label: string; name?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return <div className="portfolio-disclosure">
    <button type="button" className="text-button portfolio-disclosure-toggle" aria-label={name}
      aria-expanded={open} aria-controls={id} onClick={() => setOpen((value) => !value)}>
      <span aria-hidden="true">{open ? '▾' : '▸'}</span> {label}
    </button>
    <div id={id} className="portfolio-disclosure-content" hidden={!open}>{children}</div>
  </div>
}
