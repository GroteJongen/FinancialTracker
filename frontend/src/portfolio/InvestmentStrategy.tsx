import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { formatDecimal, request } from '../shared/api'

type StrategyConfig = {
  stocks_pct: string
  etfs_pct: string
  bonds_pct: string
  include_bond_interest: boolean
  rebalance_mode: 'SELL_TO_BUY' | 'MONTHLY_BUY'
}
type Recommendation = {
  asset_class: string
  label: string
  current_value: string
  current_pct: string
  target_pct: string
  drift_pct: string
  outside_tolerance: boolean
  action: 'BUY' | 'SELL' | null
  amount: string
}
type Summary = {
  strategy: StrategyConfig & { configured: boolean }
  total_value: string
  complete: boolean
  threshold_pct_points: string
  rebalance_mode: 'SELL_TO_BUY' | 'MONTHLY_BUY'
  monthly_buy_total: string
  recommendations: Recommendation[]
  note: string
}
const defaults: StrategyConfig = {
  stocks_pct: '60', etfs_pct: '20', bonds_pct: '20',
  include_bond_interest: true, rebalance_mode: 'MONTHLY_BUY',
}
const money = (value: string) => formatDecimal(value, 2) + ' zł'

export default function InvestmentStrategy({ query, ready, version }: { query: string; ready: boolean; version: number }) {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [form, setForm] = useState<StrategyConfig>(defaults)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [formOpen, setFormOpen] = useState(false)
  const configQuery = useRef<string | null>(null)

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    request<Summary>('/api/portfolio/strategy?' + query, { signal: controller.signal })
      .then((result) => {
        if (!active) return
        setSummary(result)
        if (configQuery.current !== query) {
          setForm(result.strategy)
          configQuery.current = query
        }
        setError('')
      })
      .catch((failure: unknown) => {
        if (active && !(failure instanceof DOMException && failure.name === 'AbortError')) setError('Nie udało się pobrać strategii inwestycyjnej.')
      })
    return () => { active = false; controller.abort() }
  }, [query, version])

  function change<K extends keyof StrategyConfig>(key: K, value: StrategyConfig[K]) {
    setForm((current) => ({ ...current, [key]: value }))
    setMessage('')
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    const rawShares = [form.stocks_pct, form.etfs_pct, form.bonds_pct]
    const validPrecision = rawShares.every((value) => /^\\d+(?:[.,]\\d{1,2})?$/.test(value))
    const shares = rawShares.map((value) => Number(value.replace(',', '.')))
    if (!validPrecision || shares.some((value) => !Number.isFinite(value) || value < 0 || value > 100) || Math.round(shares.reduce((sum, value) => sum + value, 0) * 100) !== 10000) {
      setError('Udziały akcji, ETF-ów i obligacji muszą sumować się do 100%.')
      return
    }
    setSaving(true); setError(''); setMessage('')
    try {
      await request('/api/portfolio/strategy', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...form,
          stocks_pct: form.stocks_pct.replace(',', '.'),
          etfs_pct: form.etfs_pct.replace(',', '.'),
          bonds_pct: form.bonds_pct.replace(',', '.'),
        }),
      })
      setMessage('Strategia została zapisana.')
      setFormOpen(false)
      const result = await request<Summary>('/api/portfolio/strategy?' + query)
      setSummary(result)
      setForm(result.strategy)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Nie udało się zapisać strategii.')
    } finally { setSaving(false) }
  }

  return <section className="strategy-section" aria-labelledby="investment-strategy-title">
    <div className="section-heading"><h2 id="investment-strategy-title">Strategia inwestycyjna</h2>
      <button type="button" className="secondary-button strategy-toggle-button" aria-expanded={formOpen}
        aria-controls="investment-strategy-form" onClick={() => setFormOpen((open) => !open)}>
        {formOpen ? 'Ukryj formularz' : summary?.strategy.configured ? 'Edytuj strategię' : 'Utwórz strategię'}
      </button></div>
    {formOpen && <>
    <p className="form-hint">Ustal docelowy udział akcji, ETF-ów i obligacji. Gdy udział klasy odchyli się od celu o co najmniej 5 punktów procentowych, pokażemy kwotę korekty. REIT-y liczymy razem z akcjami; PPK nie wchodzi do tej struktury.</p>
    <form id="investment-strategy-form" className="strategy-form" noValidate onSubmit={(event) => { void save(event) }}>
      <fieldset disabled={saving} className="strategy-fieldset">
        <label>Akcje (%)<input type="number" min="0" max="100" step="0.01" value={form.stocks_pct} onChange={(event) => change('stocks_pct', event.target.value)} /></label>
        <label>ETF-y (%)<input type="number" min="0" max="100" step="0.01" value={form.etfs_pct} onChange={(event) => change('etfs_pct', event.target.value)} /></label>
        <label>Obligacje (%)<input type="number" min="0" max="100" step="0.01" value={form.bonds_pct} onChange={(event) => change('bonds_pct', event.target.value)} /></label>
        <label className="strategy-toggle"><input type="checkbox" checked={form.include_bond_interest} onChange={(event) => change('include_bond_interest', event.target.checked)} /> Uwzględniaj odsetki obligacji w strukturze</label>
        <label className="strategy-mode">Sposób równoważenia
          <select value={form.rebalance_mode} onChange={(event) => change('rebalance_mode', event.target.value as StrategyConfig['rebalance_mode'])}>
            <option value="MONTHLY_BUY">Dokupuj aktywa bez sprzedaży</option>
            <option value="SELL_TO_BUY">Sprzedawaj nadwyżki i kupuj brakujące</option>
          </select>
        </label>
        <button type="submit" className="primary-button" disabled={saving}>{saving ? 'Zapisywanie…' : summary?.strategy.configured ? 'Zapisz strategię' : 'Utwórz strategię'}</button>
      </fieldset>
    </form>
    </>}
    {message && <p role="status" className="purchase-message">{message}</p>}
    {error && <p role="alert" className="purchase-message message-error">{error}</p>}
    {summary && <div className="strategy-results">
      {!summary.strategy.configured && <p className="form-hint">Wartości domyślne są szkicem. Zapisz strategię, aby utworzyć ją na swoim koncie.</p>}
      <h3>Struktura portfela</h3>
      {!ready && <p className="form-hint">Ładowanie aktualnych wycen portfela…</p>}
      {ready && !summary.complete && <p className="purchase-message message-error">Nie wszystkie pozycje mają przeliczoną wartość PLN albo dane odsetek. Uzupełnij wyceny, aby otrzymać pełne kwoty równoważenia.</p>}
      {ready && summary.complete && Number(summary.total_value) === 0 && <p className="form-hint">Dodaj wycenione aktywa, aby zobaczyć strukturę oraz kwoty równoważenia.</p>}
      {ready && summary.complete && Number(summary.total_value) > 0 && <>
        <p>Wartość uwzględniona w strategii: <strong>{money(summary.total_value)}</strong>. Próg wskazówki: {summary.threshold_pct_points} p.p.</p>
        {summary.rebalance_mode === 'MONTHLY_BUY' && <p>Szacowana łączna kwota potrzebna, by dokupieniami w kolejnych wpłatach osiągnąć cele w klasach z niezerowym udziałem: <strong>{money(summary.monthly_buy_total)}</strong>.</p>}
        <div className="strategy-table-wrap"><table className="strategy-table">
          <thead><tr><th>Klasa aktywów</th><th>Obecnie</th><th>Cel</th><th>Odchylenie</th><th>Sugerowana zmiana</th></tr></thead>
          <tbody>{summary.recommendations.map((item) => <tr key={item.asset_class} className={item.outside_tolerance ? 'strategy-outside' : ''}>
            <th scope="row">{item.label}</th><td>{money(item.current_value)} ({formatDecimal(item.current_pct, 2)}%)</td><td>{formatDecimal(item.target_pct, 2)}%</td><td>{Number(item.drift_pct) > 0 ? '+' : ''}{formatDecimal(item.drift_pct, 2)} p.p.</td>
            <td>{!item.outside_tolerance ? 'W zakresie celu' : item.action === 'BUY' ? 'Dokup: ' + money(item.amount) : item.action === 'SELL' ? 'Sprzedaj: ' + money(item.amount) : 'Brak dokupienia; rozważ zmianę celu'}</td>
          </tr>)}</tbody>
        </table></div>
      </>}
      <p className="form-hint">{summary.note}</p>
    </div>}
  </section>
}
