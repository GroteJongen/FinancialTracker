import { useEffect, useRef, useState } from 'react'
import { formatDecimal, request } from '../shared/api'
import { refreshHistory } from './historyData'
import Disclosure from './Disclosure'

type AnnualReturn = { year: number; period_start: string; period_end: string; return_percent: string | null; gain: string | null }
type AnnualHistory = { annual_returns?: AnnualReturn[]; as_of?: string; history_requirements?: number }
const cash = (value: string | null) => value == null ? '—' : formatDecimal(value, 2) + ' PLN'

export default function AnnualReturns({ query, version, ready }: { query: string; version: number; ready: boolean }) {
  const [loaded, setLoaded] = useState<{ key: string; data: AnnualHistory } | null>(null)
  const [error, setError] = useState('')
  const [refreshMessage, setRefreshMessage] = useState('')
  const [retry, setRetry] = useState(0)
  const [year, setYear] = useState<number | null>(null)
  const tried = useRef(new Set<string>())
  const key = query + '/' + version + '/' + retry
  const data = loaded?.key === key ? loaded.data : null

  useEffect(() => {
    if (!ready) return
    const controller = new AbortController()
    let active = true
    void request<AnnualHistory>('/api/portfolio/history?' + query + '&years=5', { signal: controller.signal })
      .then((result) => { if (active) { setLoaded({ key, data: result }); setError('') } })
      .catch((failure) => { if (active) setError(failure instanceof Error ? failure.message : 'Nie udało się pobrać rocznych wyników.') })
    return () => { active = false; controller.abort() }
  }, [ready, query, key])

  useEffect(() => {
    const attemptKey = query + '/' + version
    if (!ready || !data?.history_requirements || tried.current.has(attemptKey)) return
    tried.current.add(attemptKey)
    let active = true
    setRefreshMessage('Uzupełnianie historycznych wycen potrzebnych do rocznych wyników…')
    void refreshHistory(query + '&years=5', (remaining) => setRefreshMessage('Pobieranie historii — pozostało danych: ' + remaining + '.'))
      .then((result) => {
        if (active) setRefreshMessage(result.failed || result.remaining
          ? 'Część historycznych wycen jest niedostępna. Brakujących danych nie zastępujemy bieżącą ceną.'
          : 'Historyczne wyceny uzupełnione.')
      })
      .catch(() => { if (active) setRefreshMessage('Nie udało się uzupełnić historii. Zachowano dostępne dane.') })
      .finally(() => { if (active) setRetry((value) => value + 1) })
    return () => { active = false }
  }, [ready, data, query, version])

  const rows = data?.annual_returns ?? []
  const selectedYear = rows.some((row) => row.year === year) ? year! : rows[rows.length - 1]?.year
  const selected = rows.find((row) => row.year === selectedYear)
  const isPartial = !!selected && selected.year === Number(data?.as_of?.slice(0, 4))
  return <section className="annual-return-section" aria-labelledby="annual-return-title">
    <div className="section-heading"><h3 id="annual-return-title">Roczna stopa zwrotu</h3><span>WYNIK SKORYGOWANY O PRZEPŁYWY</span></div>
    {!data && !error && <p role="status">Pobieranie rocznych wyników…</p>}
    {error && <p role="alert" className="portfolio-warning">{error}<button type="button" className="text-button" onClick={() => setRetry((value) => value + 1)}>Ponów</button></p>}
    {data && rows.length > 0 && <div className="annual-return-content">
      <label>Rok<select aria-label="Rok stopy zwrotu" value={selectedYear ?? ''} onChange={(event) => setYear(Number(event.target.value))}>
        {rows.map((row) => <option key={row.year} value={row.year}>{row.year}{row.year === Number(data.as_of?.slice(0, 4)) ? ' (bieżący)' : ''}</option>)}
      </select></label>
      <dl className="portfolio-cards annual-return-metrics">
        <div><dt>Stopa zwrotu{isPartial ? ' · do ' + data.as_of : ''}</dt><dd>{selected?.return_percent == null ? 'Brak danych' : formatDecimal(selected.return_percent, 2) + '%'}</dd></div>
        <div><dt>Zysk / strata w roku</dt><dd>{cash(selected?.gain ?? null)}</dd></div>
      </dl>
      {selected?.return_percent == null && <p role="status" className="valuation-note">Nie ma kompletu wycen na początku i końcu wybranego okresu.</p>}
    </div>}
    <Disclosure label="Szczegóły historycznych wycen i obliczeń">
      {refreshMessage && <p role="status" className="valuation-note">{refreshMessage}</p>}
          <p className="form-hint">Stopa roczna jest liczona metodą Modified Dietz, która koryguje wynik o czas i wielkość wpłat lub zmian kapitału. Bieżący rok obejmuje okres do ostatniej wyceny. Pełna stopa zwrotu portfela powyżej pozostaje wynikiem od początku inwestycji.</p>
    </Disclosure>
  </section>
}
