import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { formatDate, formatDecimal, request, todayWarsaw } from '../shared/api'
import Disclosure from './Disclosure'
import HistoryPlot from './HistoryPlot'
import { refreshHistory } from './historyData'
import type { HistoryPoint } from './HistoryPlot'

type Contribution = { id: string; account_id: string; account_name: string; trade_date: string; amount: string }
type HistoryData = { history_requirements?: number; reconstructed_points?: number; capital_basis?: 'cost' | 'contributions'; points: HistoryPoint[]; summary: HistoryPoint; has_contributions: boolean; observed_points: number; accounts: { id: string; name: string }[]; contributions: Contribution[] }
type SimulationData = { points: HistoryPoint[]; summary: HistoryPoint }
const cash = (value: string | null | undefined) => value == null ? '—' : formatDecimal(value, 2) + ' PLN'
const decimal = (value: string) => value.trim().replace(',', '.')
const canonicalCash = (value: string) => {
  const normalized = decimal(value)
  if (!/^\d+(?:\.\d{1,2})?$/.test(normalized)) return normalized
  const [whole, fraction = ''] = normalized.split('.')
  const cents = fraction.replace(/0+$/, '')
  return whole.replace(/^0+(?=\d)/, '') + (cents ? '.' + cents : '')
}

export default function PortfolioHistory({ query, version, ready, currentValue }: { query: string; version: number; ready: boolean; currentValue: string | null }) {
  const [open, setOpen] = useState(false)
  const [mode, setMode] = useState<'history' | 'simulation'>('history')
  const [years, setYears] = useState('3')
  const [initial, setInitial] = useState('10000')
  const [initialSource, setInitialSource] = useState<'portfolio' | 'manual'>('portfolio')
  const [measure, setMeasure] = useState<'value' | 'return'>('return')
  const [historyMessage, setHistoryMessage] = useState('')
  const [refreshingHistory, setRefreshingHistory] = useState(false)
  const historyTried = useRef(new Set<string>())
  const [monthly, setMonthly] = useState('0')
  const [annual, setAnnual] = useState('15')
  const [taxEnabled, setTaxEnabled] = useState(false)
  const [taxRate, setTaxRate] = useState('19')
  const taxParam = taxEnabled ? decimal(taxRate) : '19'
  const [history, setHistory] = useState<{ key: string; data: HistoryData } | null>(null)
  const [simulation, setSimulation] = useState<{ key: string; data: SimulationData } | null>(null)
  const [historyError, setHistoryError] = useState('')
  const [simulationError, setSimulationError] = useState('')
  const [retry, setRetry] = useState(0)
  const id = useId()
  const key = query + '/' + version + '/' + years + '/' + retry + '/' + taxEnabled + '/' + taxParam
  const simKey = JSON.stringify([initial, monthly, annual, years, taxEnabled, taxParam, initialSource, currentValue, version])
  const data = history?.key === key ? history.data : null
  const sim = simulation?.key === simKey ? simulation.data : null
  const fundingData = data ?? history?.data ?? null
  useEffect(() => {
    if (!open || mode !== 'history' || !ready) return
    const controller = new AbortController()
    let active = true
    void request<HistoryData>('/api/portfolio/history?' + query + '&years=' + years + '&tax_enabled=' + taxEnabled + '&tax_rate=' + encodeURIComponent(taxParam), { signal: controller.signal })
      .then((data) => { if (active) { setHistory({ key, data }); setHistoryError('') } })
      .catch((failure) => { if (active) setHistoryError(failure instanceof Error ? failure.message : 'Nie udało się pobrać historii.') })
    return () => { active = false; controller.abort() }
  }, [open, mode, ready, query, years, key, taxEnabled, taxParam])
  useEffect(() => {
    if (!open || mode !== 'simulation' || (initialSource === 'portfolio' && !ready)) return
    const controller = new AbortController()
    let active = true
    const timer = setTimeout(() => {
      void request<SimulationData>('/api/portfolio/simulation', { method: 'POST', signal: controller.signal, body: JSON.stringify({ ...(initialSource === 'manual' ? { initial: decimal(initial) } : {}), use_portfolio: initialSource === 'portfolio', scope: new URLSearchParams(query).get('scope') ?? 'ALL', portfolio_id: new URLSearchParams(query).get('portfolio_id'), monthly: decimal(monthly), annual_rate: decimal(annual), years: Number(years), tax_enabled: taxEnabled, tax_rate: taxParam }) })
        .then((data) => { if (active) { setSimulation({ key: simKey, data }); setSimulationError('') } })
        .catch((failure) => { if (active) setSimulationError(failure instanceof Error ? failure.message : 'Nie udało się obliczyć symulacji.') })
    }, 300)
    return () => { active = false; clearTimeout(timer); controller.abort() }
  }, [open, mode, initial, monthly, annual, years, simKey, taxEnabled, taxParam, initialSource, ready, query])
  const historicalQuery = query + '&years=' + years
  async function loadHistory() {
    setRefreshingHistory(true); setHistoryMessage('Pobieranie historycznych kursów i danych obligacji…')
    try {
      const result = await refreshHistory(historicalQuery, (remaining) => setHistoryMessage('Pobieranie historii — pozostało danych: ' + remaining + '.'))
      setHistoryMessage(result.failed || result.remaining ? 'Historia jest częściowa. Nie zastępujemy brakujących cen dzisiejszym kursem. Sprawdź źródła i mapowanie Yahoo lub ponów pobranie.' : 'Historia uzupełniona z historycznych cen i zasad naliczania odsetek.')
    } catch { setHistoryMessage('Nie udało się pobrać pełnej historii. Zachowano dostępne dane.') }
    finally { setRefreshingHistory(false); setRetry((value) => value + 1) }
  }
  useEffect(() => {
    if (!open || mode !== 'history' || !data?.history_requirements || historyTried.current.has(historicalQuery)) return
    historyTried.current.add(historicalQuery)
    void loadHistory()
    // The query is attempted once automatically; remaining batches are handled by refreshHistory.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, mode, data?.history_requirements, historicalQuery])
  const shown = mode === 'history' ? data : sim
  const error = mode === 'history' ? historyError : simulationError
  const costBasis = mode === 'history' && data?.capital_basis === 'cost'
  const capitalLabel = costBasis ? 'Koszt zakupów' : 'Wpłaty'
  const valueLabel = costBasis ? (taxEnabled ? 'Wartość aktywów po podatku' : 'Wartość aktywów') : (taxEnabled ? 'Wpłaty + wynik po podatku' : 'Wpłaty + wynik')
  return <div className="portfolio-history">
    <button type="button" className="secondary-button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((value) => !value)}>{open ? 'Ukryj wykres' : 'Pokaż wykres'}</button>
    {open && <section id={id} aria-label="Wykres portfela" className="history-section">
      <div className="history-toolbar"><div role="group" aria-label="Tryb wykresu" className="portfolio-filters"><button type="button" aria-pressed={mode === 'history'} onClick={() => setMode('history')}>Historia</button><button type="button" aria-pressed={mode === 'simulation'} onClick={() => setMode('simulation')}>Symulacja</button></div>{mode === 'history' && <label>Widok<select aria-label="Widok wykresu" value={measure} onChange={(event) => setMeasure(event.target.value as 'value' | 'return')}><option value="return">Stopa zwrotu (%)</option><option value="value">Wartość (PLN)</option></select></label>}<label>Okres<select aria-label="Okres wykresu" value={years} onChange={(event) => setYears(event.target.value)}><option value="1">1 rok</option><option value="3">3 lata</option><option value="5">5 lat</option></select></label></div>
      {mode === 'simulation' && <div className="history-simulation" role="group" aria-label="Parametry symulacji"><label>Podstawa symulacji<select aria-label="Podstawa symulacji" value={initialSource} onChange={(event) => setInitialSource(event.target.value as 'portfolio' | 'manual')}><option value="portfolio">Aktualny portfel</option><option value="manual">Własny kapitał</option></select></label><label>Kapitał początkowy (PLN)<input inputMode="decimal" readOnly={initialSource === 'portfolio'} value={initialSource === 'portfolio' ? (sim?.points[0]?.contributions ?? currentValue ?? '') : initial} onChange={(event) => setInitial(event.target.value)} /></label><label>Miesięczna wpłata (PLN)<input inputMode="decimal" value={monthly} onChange={(event) => setMonthly(event.target.value)} /></label><label>Roczna stopa zwrotu (%)<input inputMode="decimal" value={annual} onChange={(event) => setAnnual(event.target.value)} /></label><label className="history-rate-slider">Zmień stopę zwrotu<input type="range" min="-99" max="100" step="0.5" value={Number.isFinite(Number(decimal(annual))) ? Math.min(100, Math.max(-99, Number(decimal(annual)))) : 15} onChange={(event) => setAnnual(event.target.value)} /></label></div>}
      <div className="history-tax-controls"><label className="history-tax-checkbox"><input type="checkbox" checked={taxEnabled} onChange={(event) => setTaxEnabled(event.target.checked)} />Uwzględnij podatek od zysku</label>{taxEnabled && <label className="history-tax-rate">Stawka podatku (%)<input inputMode="decimal" value={taxRate} onChange={(event) => setTaxRate(event.target.value)} /></label>}</div>
      {error && <p role="alert" className="portfolio-warning">{error}{mode === 'history' && <button type="button" className="text-button" onClick={() => setRetry((value) => value + 1)}>Ponów pobranie historii</button>}</p>}
      {!shown && !error && <p role="status">{mode === 'history' ? 'Pobieranie historii…' : 'Obliczanie symulacji…'}</p>}
      {shown && <><dl className="history-metrics" aria-live="polite"><div><dt>{capitalLabel}</dt><dd>{cash(shown.summary.capital !== undefined ? shown.summary.capital : shown.summary.contributions)}</dd></div><div><dt>{mode === 'simulation' ? (taxEnabled ? 'Symulowana wartość po podatku' : 'Symulowana wartość') : valueLabel}</dt><dd>{cash(shown.summary.value)}</dd></div><div><dt>{taxEnabled ? 'Wynik po podatku' : mode === 'simulation' ? 'Symulowany wynik' : 'Wynik inwestycji'}</dt><dd>{cash(shown.summary.gain)}</dd>{shown.summary.gain_percent != null && <small className="history-performance" aria-label="Wynik procentowy">{formatDecimal(shown.summary.gain_percent, 2)}%</small>}</div></dl><HistoryPlot points={shown.points} simulated={mode === 'simulation'} taxed={taxEnabled} measure={mode === 'history' ? measure : 'value'} capitalLabel={capitalLabel} valueLabel={mode === 'history' ? valueLabel : undefined} />{taxEnabled && <p className="valuation-note" role="status" aria-label="Podatek na wykresie">Szacunkowy podatek: {cash(shown.summary.tax)}. Wynik uwzględnia podaną stawkę.</p>}</>}
      {mode === 'history' && <div className="history-availability">{historyMessage && <p role="status" aria-label="Pobieranie historii" className="valuation-note">{historyMessage}</p>}{!!data?.history_requirements && <button type="button" className="text-button" disabled={refreshingHistory} onClick={() => { void loadHistory() }}>Uzupełnij historię</button>}</div>}
      {mode === 'history' && data && <>
        {costBasis && <p role="status" aria-label="Podstawa wykresu" className="valuation-note">{measure === 'return' ? 'Podstawa wyniku to koszt zakupów; brakuje pelnego rejestru wplat.' : "Brak pełnego rejestru wpłat — pierwsza linia pokazuje koszt zakupów, druga wartość aktywów z portfela. Koszt zakupów nie jest rejestrem przelewów."}</p>}
        {data.observed_points < 2 && <p role="status" className="valuation-note">Dostępny jest mniej niż dwa punkty pełnej wyceny. Historia wymaga historycznych cen i kursów walut; nie odtwarzamy jej z bieżącej stopy zwrotu.</p>}
      </>}
      {mode === 'history' && fundingData && <Disclosure label="Wpłaty na rachunki"><Contributions data={fundingData} /></Disclosure>}
      <Disclosure label="Jak czytać wykres"><p className="form-hint">Historia w widoku procentowym pokazuje wynik względem kosztu nabycia, bez annualizacji; linia odniesienia to 0%. Punkty miesięczne są wyliczone z datowanych kursów Yahoo i NBP oraz rzeczywistych zasad obligacji. Zapisane wyceny rachunków mają pierwszeństwo. Brakujące dane pozostają przerwami. Nie uwzględniamy niezaewidencjonowanych dywidend akcji ani podziałów jednostek.</p><p className="form-hint">Checkbox podatku zmienia wyłącznie prezentację wykresu i jego wyniku. Podatek to podana stawka razy dodatni wynik danego punktu, liczony w groszach; straty i wpłaty nie są opodatkowane. W symulacji kapitał rośnie brutto, a podatek jest szacowany przy zakończeniu inwestycji w danym punkcie — nie co miesiąc. Ta sama ręcznie podana stawka dotyczy całego wybranego zestawu rachunków. Nie stosujemy automatycznie zasad IKE/IKZE, odliczeń strat podatkowych z innych okresów ani podatku już pobranego. To szacunek, a nie rozliczenie podatkowe. Oryginalna historia i podsumowanie pozostają brutto.</p><p className="form-hint">Przy braku pełnych wpłat historia pokazuje koszt zakupów i wartość aktywów z podsumowania. Wynik i procent uwzględniają również należne kupony tak jak podsumowanie. Koszt historyczny wynika z zapisanych zakupów i dostępnych kursów NBP, bez odtwarzania dawnych wycen. Po zapisaniu pełnego finansowania wykres pokazuje wpłaty oraz wpłaty powiększone o wynik. Wynik korzysta z tych samych wycen i szacunkowych przeliczeń NBP co podsumowanie. Niewykorzystana część wpłat jest traktowana jako nieoprocentowana kwota w PLN; nie modelujemy tu kursu gotówki walutowej ani wypłat z rachunku. Kupony są uwzględniane tylko raz. Wycenę rachunku zapisujemy przy odświeżeniu, najnowszą danego dnia. Brakujące punkty nie stają się zerem ani historycznym kursem z dzisiejszej ceny.</p><p className="form-hint">Symulacja domyślnie startuje od aktualnej wartości aktywów wybranego portfela i filtra IKE/IKZE, z zerową dodatkową miesięczną wpłatą. Własny kapitał można ustawić osobno. Założona roczna stopa jest parametrem — bieżący wynik portfela nie jest stopą roczną. Symulacja jest hipotetyczna i nie zmienia danych portfela. Stała roczna stopa jest przeliczana na równoważną stopę miesięczną; wpłaty miesięczne następują na koniec kolejnego miesięcznego okresu. Opcjonalny podatek to szacunek przy zakończeniu inwestycji; bez opłat i korekty o inflację. Nie jest to prognoza rzeczywistych notowań.</p>{shown && <div className="purchase-table-scroll"><table className="purchase-table"><caption>Punkty wykresu</caption><thead><tr><th>Data</th><th>{capitalLabel} (PLN)</th><th>{mode === 'simulation' ? 'Symulacja' : valueLabel} (PLN)</th><th>Stopa zwrotu (%)</th>{taxEnabled && <th>Podatek (PLN)</th>}</tr></thead><tbody>{shown.points.map((point) => <tr key={point.date}><td>{formatDate(point.date)}</td><td>{cash(point.capital !== undefined ? point.capital : point.contributions)}</td><td>{cash(point.value)}</td><td>{point.gain_percent == null ? '-' : formatDecimal(point.gain_percent, 2) + '%'}</td>{taxEnabled && <td>{cash(point.tax)}</td>}</tr>)}</tbody></table></div>}</Disclosure>
    </section>}
  </div>
}

function Contributions({ data }: { data: HistoryData }) {
  const [accountId, setAccountId] = useState('')
  const [day, setDay] = useState(todayWarsaw)
  const [amount, setAmount] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [cancelling, setCancelling] = useState<Contribution | null>(null)
  const [reason, setReason] = useState('')
  const submission = useRef<{ body: string; id: string } | null>(null)
  const lock = useRef(false)
  const selected = accountId || data.accounts[0]?.id || ''
  async function save(event: FormEvent) {
    event.preventDefault()
    if (lock.current) return
    lock.current = true; setBusy(true); setError(''); setMessage('')
    const body = JSON.stringify({ account_id: selected, trade_date: day, amount: canonicalCash(amount) })
    if (submission.current?.body !== body) submission.current = { body, id: crypto.randomUUID() }
    try {
      await request('/api/accounts/' + selected + '/contributions', { method: 'POST', body: JSON.stringify({ request_id: submission.current.id, trade_date: day, amount: decimal(amount) }) })
      setAmount(''); submission.current = null; setMessage('Wpłata została zapisana.')
    } catch (failure) { setError(failure instanceof Error ? failure.message : 'Nie udało się zapisać wpłaty.') }
    finally { lock.current = false; setBusy(false) }
  }
  async function cancel(event: FormEvent) {
    event.preventDefault()
    if (!cancelling || lock.current) return
    lock.current = true; setBusy(true); setError('')
    try {
      await request(`/api/accounts/${cancelling.account_id}/contributions/${cancelling.id}/cancel`, { method: 'POST', body: JSON.stringify({ reason: reason.trim() }) })
      setCancelling(null); setReason(''); setMessage('Błędny zapis wpłaty został anulowany.')
    } catch (failure) { setError(failure instanceof Error ? failure.message : 'Nie udało się anulować wpisu.') }
    finally { lock.current = false; setBusy(false) }
  }
  return <div className="history-contributions">
    {data.accounts.length === 0 ? <p>Najpierw dodaj rachunek w sekcji Instrumenty.</p> : <form onSubmit={(event) => { void save(event) }} aria-label="Dodaj wpłatę" noValidate><fieldset disabled={busy} className="history-funding-fields"><label>Rachunek wpłaty<select value={selected} onChange={(event) => setAccountId(event.target.value)}>{data.accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}</select></label><label>Data wpłaty<input type="date" max={todayWarsaw()} value={day} onChange={(event) => setDay(event.target.value)} /></label><label>Kwota wpłaty (PLN)<input inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} /></label><button type="submit">Zapisz wpłatę</button></fieldset></form>}
    {error && <p role="alert">{error}</p>}{message && <p role="status">{message}</p>}
    {data.contributions.length > 0 && <div className="purchase-table-scroll"><table className="purchase-table"><caption>Zapisane wpłaty</caption><thead><tr><th>Data</th><th>Rachunek</th><th>Kwota (PLN)</th><th>Działania</th></tr></thead><tbody>{data.contributions.map((row) => <tr key={row.id}><td>{formatDate(row.trade_date)}</td><td>{row.account_name}</td><td>{cash(row.amount)}</td><td><button type="button" className="text-button" disabled={busy} onClick={() => { setCancelling(row); setReason('') }}>Anuluj zapis wpłaty</button></td></tr>)}</tbody></table></div>}
    {cancelling && <form aria-label="Anuluj błędną wpłatę" onSubmit={(event) => { void cancel(event) }}><label>Powód anulowania<input value={reason} maxLength={500} required onChange={(event) => setReason(event.target.value)} /></label><button type="submit" disabled={busy}>Potwierdź anulowanie</button><button type="button" disabled={busy} onClick={() => setCancelling(null)}>Zachowaj wpis</button></form>}
  </div>
}
