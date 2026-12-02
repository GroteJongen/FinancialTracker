import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { quoteTime, refreshMarket } from './market'
import { refreshFxRates } from './fx'
import { refreshBondData } from './bonds'
import YahooMapping from './YahooMapping'
import PortfolioPicker from './PortfolioPicker'
import PortfolioHistory from './PortfolioHistory'
import AnnualReturns from './AnnualReturns'
import Disclosure from './Disclosure'
import type { Account } from '../shared/api'
import type { FormEvent } from 'react'
import { formatDate, formatDecimal, request, todayWarsaw } from '../shared/api'

type Allocation = { asset_class: string; amount: string; percent: string; start: string; end: string }
type Totals = { earned_interest?: string | null; known_earned_interest?: string; cost: string | null; value: string | null; paid_income: string | null; gain: string | null; gain_percent: string | null; known_value: string; complete: boolean; allocation_value: Allocation[]; allocation_cost: Allocation[] }
type Position = {
  account_id: string; account_name: string; account_kind: string; label: string; asset_class: string
  earned_interest?: string | null; currency: string; native_cost: string | null; native_value: string | null; native_gain?: string | null; native_gain_percent?: string | null; cost_pln: string | null
  value_pln: string | null; gain_pln: string | null; paid_income: string | null; reasons: string[]
  observed_on: string | null; purchase_id?: string; purchase_revision?: number
  price_source?: string | null; quoted_at?: string | null; fetched_at?: string | null; stale_price?: boolean
  yahoo?: { symbol: string; failed: boolean; attempted_at: string | null; quoted_at: string | null; fetched_at: string | null } | null
  bond_calculation?: string | null; bond_missing_data?: string | null; bond_nominal_value?: string | null; bond_interest_mode?: string; bond_current_rate?: string | null; bond_accrued_interest?: string | null; bond_capitalized_interest?: string | null;
  quantity: string; mark_id?: string | null; trade_date?: string; listing_id?: string
  unit_price?: string | null; gain_percent?: string | null; symbol?: string; mic?: string; average_cost?: string | null
}
type Snapshot = { bond_requirements?: string[]; portfolio_id?: string | null; scope: string; as_of: string; account_count: number; position_count: number; totals: Totals; positions: Position[]; estimated_fx: boolean; excluded_quote_count?: number; quote_before_purchase_count?: number; missing_fx: { currency: string; requested_on: string }[]; fx_rates: { currency: string; requested_on: string; effective_on: string; rate: string; table_number: string }[] }
const labels: Record<string, string> = { BOND: 'Obligacje', ETF: 'ETF-y', STOCK: 'Akcje', REIT: 'REIT-y', PPK: 'PPK' }
const colors: Record<string, string> = { BOND: '#b58a36', ETF: '#426e42', STOCK: '#387e87', REIT: '#8566a5', PPK: '#5874ad' }
const reasons: Record<string, string> = { missing_ppk_balance: 'Zapisz saldo w sekcji PPK', missing_ppk_funding: 'Uzupełnij historię pensji lub wpłaty PPK z raportu', missing_price: 'Brak ceny', outdated_price: 'Nieaktualny kurs', quote_before_purchase: 'Kurs sprzed ostatniego zakupu; wycena orientacyjna', missing_fx: 'Brak kursu NBP', missing_bond_valuation: 'Uzupełnij wycenę obligacji' }
const scopes = [['ALL', 'Wszystkie'], ['STANDARD', 'Zwykłe'], ['IKE', 'IKE'], ['IKZE', 'IKZE'], ['RETIREMENT', 'IKE + IKZE']]
const amount = (value: string | null | undefined) => value == null ? '—' : formatDecimal(value, 2) + ' PLN'

export default function Portfolio({ accounts = [], onOpenAsset, onQueryChange, onMarketDetails, includePpk = false }: { includePpk?: boolean; accounts?: Account[]; onOpenAsset?: (listingId: string, accountId: string) => void; onQueryChange?: (query: string) => void; onMarketDetails?: (content: ReactNode) => void }) {
  const [portfolioId, setPortfolioId] = useState('')
  const [scope, setScope] = useState('ALL')
  const [version, setVersion] = useState(0)
  const [loaded, setLoaded] = useState<{ key: string; data: Snapshot } | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [marketMessage, setMarketMessage] = useState('')
  const [marketBusy, setMarketBusy] = useState(false)
  const [marketProblem, setMarketProblem] = useState(false)
  const marketLock = useRef(false)
  const [basis, setBasis] = useState<'value' | 'cost'>('value')
  const [busy, setBusy] = useState(false)
  const bondTried = useRef(new Set<string>())
  const bondRun = useRef(0)
  const [bondState, setBondState] = useState<{ query: string; text: string; busy: boolean; warning?: boolean } | null>(null)
  const fxTried = useRef(new Set<string>())
  const fxStarted = useRef(new Set<string>())
  const fxRun = useRef(0)
  const [fxState, setFxState] = useState<{ query: string; busy: boolean; text: string; warning?: boolean } | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const key = scope + '/' + portfolioId + '/' + version + '/' + includePpk
  const query = 'scope=' + scope + (portfolioId ? '&portfolio_id=' + portfolioId : '') + '&include_ppk=' + (includePpk && scope === 'ALL')
  const data = loaded?.key === key ? loaded.data : null

  useEffect(() => {
    onQueryChange?.(query)
  }, [onQueryChange, query])

  useEffect(() => {
    const refresh = () => setVersion((value) => value + 1)
    window.addEventListener('financialtracker:updated', refresh)
    return () => window.removeEventListener('financialtracker:updated', refresh)
  }, [])
  useEffect(() => {
    let active = true
    const controller = new AbortController()
    void request<Snapshot>('/api/portfolio?' + query, { signal: controller.signal })
      .then((result) => { if (active) { setLoaded({ key, data: result }); setError('') } })
      .catch(() => { if (active) setError('Nie udało się pobrać podsumowania portfela.') })
    return () => { active = false; controller.abort() }
  }, [scope, key, query])

  async function fetchMarket() {
    if (marketLock.current) return
    marketLock.current = true; setMarketBusy(true); setMarketMessage('Pobieranie kursów Yahoo Finance...')
    try {
      const result = await refreshMarket()
      setMarketProblem(!!result.failed)
      setMarketMessage('Yahoo Finance: odświeżono ' + result.updated + ' notowań.' + (result.failed ? ' Nie pobrano ' + result.failed + '; zachowano ostatnie poprawne ceny.' : ' Zapytania najwyżej raz na 5 minut dla każdego notowania.'))
    } catch { setMarketProblem(true); setMarketMessage('Nie udało się odświeżyć Yahoo. Zachowano poprzednie ceny; możesz wpisać cenę ręcznie.') }
    finally { marketLock.current = false; setMarketBusy(false) }
  }
  useEffect(() => {
    let active = true
    void refreshMarket().then((result) => {
      if (active) setMarketProblem(!!result.failed)
      if (active) setMarketMessage(result.failed ? 'Yahoo: nie pobrano ' + result.failed + ' notowań. Zachowano poprzednie ceny.' : 'Yahoo Finance: sprawdzono dostępne kursy. Zapytania najwyżej raz na 5 minut.')
    }).catch(() => { if (active) setMarketProblem(true); if (active) setMarketMessage('Yahoo jest niedostępne. Zachowano poprzednie ceny.') })
    return () => { active = false }
  }, [])

  const fetchFx = useCallback(async (onlyMissing = false) => {
    const run = ++fxRun.current
    setFxState({ query, busy: true, text: 'Pobieranie kursów NBP do przeliczenia portfela na PLN…' })
    try {
      const result = await refreshFxRates(query, onlyMissing)
      if (run === fxRun.current) setFxState({ query, busy: false, warning: !!(result.failed || result.remaining),
        text: 'Kursy NBP: odświeżono ' + result.updated + '. Brakujących kursów: ' + result.remaining + '.' + (result.failed ? ' Część zapytań nie powiodła się; zachowano poprzednie dane. Wartości w walucie instrumentu pozostają widoczne.' : result.remaining ? ' Kliknij Pobierz kursy NBP, aby pobrać kolejną partię.' : ''),
      })
    } catch {
      if (run === fxRun.current) setFxState({ query, busy: false, warning: true, text: 'Nie udało się pobrać kursów NBP. Zachowano poprzednie dane; znane wartości pokazujemy w walucie instrumentu. Ponów przyciskiem Pobierz kursy NBP.' })
    }
  }, [query])
  useEffect(() => {
    if (!data) return
    const onOpen = data.estimated_fx && !fxStarted.current.has(query)
    const missing = data.missing_fx.some((key) => !fxTried.current.has(query + '/' + key.currency + '/' + key.requested_on))
    if (!onOpen && !missing) return
    fxStarted.current.add(query)
    for (const key of data.missing_fx) fxTried.current.add(query + '/' + key.currency + '/' + key.requested_on)
    void fetchFx(!onOpen)
  }, [data, query, fetchFx])
  const fetchBonds = useCallback(async () => {
    const run = ++bondRun.current
    setBondState({ query, text: 'Pobieranie warunków emisji i inflacji GUS…', busy: true })
    try {
      const result = await refreshBondData(query)
      if (run === bondRun.current) setBondState({ query, busy: false, warning: !!(result.failed || result.remaining), text: result.failed || result.remaining
        ? 'Nie udało się uzupełnić wszystkich danych obligacji. Zachowano dostępne dane; brakujące odsetki nie są zgadywane. Możesz ponowić pobranie.'
        : 'Dane obligacji uzupełnione. Wycena uwzględnia naliczone odsetki brutto.' })
    } catch {
      if (run === bondRun.current) setBondState({ query, busy: false, warning: true, text: 'Nie udało się pobrać danych obligacji. Zachowano poprzednie dane.' })
    }
  }, [query])
  useEffect(() => {
    if (!data?.bond_requirements?.some((key) => !bondTried.current.has(query + '/' + key))) return
    for (const key of data.bond_requirements) bondTried.current.add(query + '/' + key)
    void fetchBonds()
  }, [data, query, fetchBonds])
  const currentBonds = bondState?.query === query ? bondState : null
  const currentFx = fxState?.query === query ? fxState : null
  const fxBusy = currentFx?.busy ?? false
  const totals = data?.totals
  const allocation = (basis === 'value' ? totals?.allocation_value : totals?.allocation_cost) ?? []
  const gradient = allocation.map((item) => `${colors[item.asset_class]} ${item.start}% ${item.end}%`).join(', ')
  const cards = [
    ['Koszt zakupów', amount(totals?.cost)], ['Wartość aktywów', amount(totals?.value)],
    ['Odsetki zarobione', amount(totals?.earned_interest)], ['Łączny zysk / strata', amount(totals?.gain)],
    ['Wynik względem kosztu', totals?.gain_percent == null ? '—' : formatDecimal(totals.gain_percent, 2) + '%'],
  ]
  const bondData = data ?? (loaded?.data.scope === scope && (loaded.data.portfolio_id ?? '') === portfolioId ? loaded.data : null)
  const bond = bondData?.positions.find((item) => item.purchase_id === editing)
  const marketDetails = useMemo(() => <>
    <div className="market-data-actions">
      <button type="button" className="secondary-button" disabled={busy || fxBusy || !data} onClick={() => { void fetchFx() }}>{fxBusy ? 'Pobieranie NBP…' : 'Pobierz kursy NBP'}</button>
    </div>
    {currentFx?.warning && <p role="status" aria-label="Kursy NBP" className="valuation-note">{currentFx.text}</p>}
    {currentBonds?.warning && <p role="status" aria-label="Dane obligacji" className="valuation-note">{currentBonds.text}</p>}
    {marketMessage && marketProblem && <p role="status" aria-label="Stan Yahoo" className="valuation-note">{marketMessage}</p>}
    <Disclosure label="Informacje o wycenie">
      {data?.positions.some((item) => item.asset_class === 'BOND') && <div className="valuation-tools"><button type="button" className="text-button" disabled={busy || !!currentBonds?.busy} onClick={() => { void fetchBonds() }}>{currentBonds?.busy ? 'Odświeżanie danych obligacji…' : 'Odśwież dane obligacji'}</button></div>}
      {currentFx && !currentFx.warning && <p role="status" aria-label="Kursy NBP" className="valuation-note">{currentFx.text}</p>}
      {currentBonds && !currentBonds.warning && <p role="status" aria-label="Dane obligacji" className="valuation-note">{currentBonds.text}</p>}
      {marketMessage && !marketProblem && <p role="status" aria-label="Stan Yahoo" className="valuation-note">{marketMessage}</p>}
      <p className="valuation-note">Obligacje w PLN nie wymagają kursu NBP. Wartość naliczamy z oprocentowania; inflacja i marża dotyczą COI/EDO.</p>
      <p className="form-hint">Yahoo Finance: notowania mogą być opóźnione; Xetra około 15 minut. Czas notowania nie jest czasem pobrania. Nowsza cena ręczna ma pierwszeństwo do pojawienia się późniejszego notowania. Brakujące kursy NBP pobieramy automatycznie. Jedno odświeżenie obejmuje do 8 notowań; przy większym portfelu powtórz odświeżenie.</p>
      {data?.estimated_fx && <p className="valuation-note">Kwoty walutowe są przeliczane na PLN. Koszt historyczny jest szacunkiem po kursie NBP z dnia zakupu lub ostatniej wcześniejszej publikacji; bieżąca wartość korzysta z ostatniego dostępnego kursu dla dnia podsumowania.</p>}
      <p className="form-hint">Odsetki zarobione to suma odsetek narosłych w bieżącym okresie, skapitalizowanych i należnych kuponów od początku inwestycji, także dla TOS. Kwota jest już uwzględniona w łącznym wyniku — nie dodajemy jej ponownie. To wartość brutto, bez podatków i opłat za wcześniejszy wykup; nie oznacza wypłaty na rachunek. Rabat przy zakupie nie jest odsetkami.</p>
      <p className="form-hint">Wartość i wynik są w PLN, cena jednostki w walucie notowania. Do uzupełnienia kursów NBP pokazujemy znane kwoty i wynik w walucie instrumentu z oznaczeniem braku przeliczenia. Dla obligacji cena jednostki to naliczona lub ręcznie podana wartość partii podzielona przez liczbę sztuk. Rachunek jest widoczny w szczegółach aktywa; to samo aktywo na różnych rachunkach ma osobne wiersze.</p>
    </Disclosure>
    {bondData && bondData.positions.some((item) => item.listing_id) && <details className="portfolio-fx"><summary>Automatyczne kursy Yahoo Finance</summary>
      <p className="form-hint">IUSQ ma domyślnie symbol IUSQ.DE. Dla akcji przypisz symbol z Yahoo dla tej samej giełdy i waluty. Obsługiwane giełdy: XETR, XNAS, XNYS, XWAR. Odpowiedź dostawcy musi potwierdzić giełdę, walutę i typ aktywa. Symbol innej spółki na tej samej giełdzie wymaga Twojej kontroli.</p>
      {[...new Map(bondData.positions.filter((item) => item.listing_id).map((item) => [item.listing_id, item])).values()].map((item) =>
        <YahooMapping key={item.listing_id} listingId={item.listing_id!} label={item.label} current={item.yahoo?.symbol ?? null} />)}
    </details>}
    {data && data.fx_rates.length > 0 && <details className="portfolio-fx"><summary>Kursy NBP użyte w podsumowaniu</summary>
      <div className="purchase-table-scroll"><table className="purchase-table"><caption className="sr-only">Kursy przeliczenia portfela</caption>
        <thead><tr><th>Waluta</th><th>Dla dnia</th><th>Data tabeli</th><th>PLN / jednostkę</th><th>Tabela NBP</th></tr></thead>
        <tbody>{data.fx_rates.map((rate) => <tr key={rate.currency + rate.requested_on}><td>{rate.currency}</td><td>{formatDate(rate.requested_on)}</td><td>{formatDate(rate.effective_on)}</td><td>{formatDecimal(rate.rate)}</td><td>{rate.table_number}</td></tr>)}</tbody>
      </table></div></details>}
  </>, [busy, bondData, currentBonds, currentFx, data, fetchBonds, fetchFx, fxBusy, marketMessage, marketProblem])
  useEffect(() => { onMarketDetails?.(marketDetails) }, [marketDetails, onMarketDetails])
  return <section className="portfolio-section" aria-labelledby="portfolio-title">
    <div className="section-heading"><h2 id="portfolio-title">Mój portfel</h2><span>WSPÓLNE PODSUMOWANIE · PLN</span></div>
    <PortfolioPicker disabled={busy} accounts={accounts} value={portfolioId} onChange={(id) => { setPortfolioId(id); setEditing(null); setMessage('') }} />
    <div className="portfolio-filters" role="group" aria-label="Filtr portfela">
      {scopes.map(([value, label]) => <button key={value} type="button" aria-pressed={scope === value} disabled={busy}
        onClick={() => { setScope(value); setEditing(null); setMessage('') }}>{label}</button>)}
    </div>
    <dl className="portfolio-cards">{cards.map(([label, value]) => <div key={label} className={label === 'Łączny zysk / strata' && totals?.gain?.startsWith('-') ? 'portfolio-loss' : ''}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    <AnnualReturns key={scope + '/' + portfolioId} query={query} version={version} ready={!!data} />
    <PortfolioHistory key={scope + '/' + portfolioId} query={query} version={version} ready={!!data} currentValue={totals?.value ?? null} />
        <div className="portfolio-chart-panel"><div>
          <h3>Struktura portfela</h3>
          <div className="portfolio-filters" role="group" aria-label="Podstawa wykresu">
            <button type="button" aria-pressed={basis === 'value'} onClick={() => setBasis('value')}>Według wartości</button>
            <button type="button" aria-pressed={basis === 'cost'} onClick={() => setBasis('cost')}>Według kosztu</button>
          </div>
          {allocation.length > 0 ? <ul className="portfolio-legend">{allocation.map((item) => <li key={item.asset_class}>
            <span className="portfolio-dot" style={{ background: colors[item.asset_class] }} />
            <span>{labels[item.asset_class]}</span><strong>{formatDecimal(item.percent, 2)}%</strong><span>{amount(item.amount)}</span>
          </li>)}</ul> : <p className="valuation-note">{data?.excluded_quote_count ? 'Brak dostępnych wycen do struktury portfela. Pozycje bez kursu są pomijane.' : data?.position_count === 0 ? 'Dodaj pierwsze aktywa, aby zobaczyć proporcje.' : 'Wykres wymaga kompletu wycen i kursów dla wybranej podstawy.'}</p>}
        </div>{allocation.length > 0 && <div className="portfolio-pie" role="img"
          aria-label={'Udziały portfela: ' + allocation.map((item) => labels[item.asset_class] + ' ' + formatDecimal(item.percent, 2) + '%').join(', ')}
          style={{ background: `conic-gradient(${gradient})` }} />}</div>
    <div className="portfolio-actions"><button type="button" className="text-button" disabled={busy || marketBusy} onClick={() => { setVersion((value) => value + 1); void fetchMarket(); void fetchFx(); if (data?.positions.some((item) => item.asset_class === 'BOND')) void fetchBonds() }}>Odśwież podsumowanie</button></div>
    {!data && !error && <p role="status">Pobieranie podsumowania portfela…</p>}
    {error && <p role="alert" className="portfolio-warning">{error}</p>}
    {message && <p role="status" aria-label="Informacja portfela" className="valuation-note">{message}</p>}

    {data && (data.quote_before_purchase_count ?? 0) > 0 && <p className="valuation-note" role="status" aria-label="Kurs sprzed zakupu">
      Dla {data.quote_before_purchase_count} pozycji ostatni dostępny kurs pochodzi sprzed ostatniego zakupu. Pokazana wartość i wynik są orientacyjne i korzystają z tego kursu.
    </p>}
    {data && !totals?.complete && <p className="portfolio-warning" role="status" aria-label="Kompletność portfela">
      Podsumowanie jest niepełne. Wartość pozycji z dostępną wyceną w PLN: {amount(totals?.known_value)}.
      Braki nie są traktowane jako zero.
      {(data.excluded_quote_count ?? 0) > 0 && <> Pominięto {data.excluded_quote_count} pozycji bez aktualnego kursu w podsumowaniu i wykresie.</>}
      {data.missing_fx.length > 0 && <> Brakuje kursów NBP do walut obcych.</>}
      {data.positions.some((item) => item.reasons.includes('missing_bond_valuation')) && <> Brakuje oprocentowania, marży lub inflacji do naliczenia obligacji; nie jest to brak kursu NBP.</>}</p>}

    {data && totals?.earned_interest == null && <p className="valuation-note" role="status" aria-label="Kompletność odsetek">Brakuje danych do pełnej sumy odsetek. Znane odsetki zarobione: {amount(totals?.known_earned_interest)}.</p>}
    {bond && <BondMark key={bond.purchase_id + ':' + bond.purchase_revision + ':' + bond.mark_id} position={bond} onBusy={setBusy}
      onSaved={() => { setEditing(null); setMessage('Wycena obligacji została zapisana.') }} onCancel={() => setEditing(null)} />}
    <Disclosure label={data ? 'Zakupione aktywa · ' + data.position_count + ' pozycji' : 'Zakupione aktywa'} name="Zakupione aktywa">
      {!data && <p role="status">Ładowanie zakupionych aktywów…</p>}
          {data?.position_count === 0 && <p className="empty-purchases">Brak zakupionych aktywów w wybranym filtrze.</p>}
          {data && data.positions.length > 0 && <>
            <div className="purchase-table-scroll portfolio-assets-scroll" role="region" aria-label="Zakupione aktywa" tabIndex={0}><table className="purchase-table portfolio-table">
            <caption className="sr-only">Wszystkie aktywa wybranego portfela</caption>
            <thead><tr><th>Liczba jednostek</th><th>Nazwa</th><th>Średnia cena zakupu</th><th>Aktualna cena jednostki</th><th>Koszt zakupu</th><th>Wartość teraz</th><th>Zysk / strata</th><th>Zysk / strata (%)</th></tr></thead>
            <tbody>{data.positions.map((item) => <tr key={item.account_id + '/' + (item.purchase_id ?? item.listing_id)}>
              <td>{item.asset_class === 'PPK' ? '—' : formatDecimal(item.quantity)}</td>
              <td>{item.listing_id && onOpenAsset ? <button type="button" className="text-button portfolio-asset-name" onClick={() => onOpenAsset(item.listing_id!, item.account_id)}>{item.label}</button> : <strong>{item.label}</strong>}
                {item.stale_price && <small>Cena starsza niż 4 dni</small>}
                {item.yahoo?.failed && <small>Ostatnia próba Yahoo nieudana; poprzednia cena zachowana</small>}
                {item.reasons.map((reason) => <small key={reason}>{reasons[reason]}</small>)}
                {item.bond_missing_data && <small>{({ missing_bond_rate: 'Brak oprocentowania', missing_bond_margin: 'Brak marży emisji', missing_bond_inflation: 'Brak właściwego wskaźnika inflacji GUS' } as Record<string, string>)[item.bond_missing_data]}</small>}
                <Disclosure label="Szczegóły" name={'Szczegóły aktywa: ' + item.label + ' — ' + item.account_name}>
                <small>{labels[item.asset_class]}{item.symbol ? ' · ' + item.symbol : ''}{item.mic ? ' · ' + item.mic : ''}</small>
                <small>{item.account_name} · {item.account_kind === 'STANDARD' ? 'Zwykły' : item.account_kind}</small>
                {item.average_cost && <small>Średni koszt jednostki: {formatDecimal(item.average_cost, 2)} {item.currency}</small>}
                {item.observed_on && <small>Wycena: {formatDate(item.observed_on)}</small>}
                {item.price_source && <small>{item.price_source === 'PPK_MANUAL' ? 'Ręczne saldo PPK' : item.price_source === 'YAHOO' ? 'Yahoo Finance' : 'Cena ręczna'}</small>}
                {item.quoted_at && <small>Notowanie: {quoteTime(item.quoted_at)}</small>}
                {item.price_source === 'YAHOO' && item.fetched_at && <small>Pobrano: {quoteTime(item.fetched_at)}</small>}
                  {item.asset_class === 'BOND' && <small>Odsetki zarobione: {amount(item.earned_interest)}</small>}
                {item.bond_calculation === 'ACCRUED' && <small>Naliczone brutto · {item.bond_interest_mode === 'PAYOUT' ? 'wypłata co roku' : 'kapitalizacja co roku'}{item.bond_current_rate != null ? ' · ' + formatDecimal(item.bond_current_rate) + '%' : ''}</small>}
                {item.purchase_id && <button type="button" className="text-button" disabled={busy} onClick={() => setEditing(item.purchase_id!)}>Wycena obligacji</button>}
                  {item.currency !== 'PLN' && item.native_value !== null && <small>Wartość w walucie: {formatDecimal(item.native_value, 2)} {item.currency}</small>}
                </Disclosure>
              </td>
              <td>{item.average_cost == null ? '—' : formatDecimal(item.average_cost, 2) + ' ' + item.currency}</td>
              <td>{item.unit_price == null ? '—' : formatDecimal(item.unit_price, 2) + ' ' + item.currency}</td>
              <td>{item.native_cost == null ? '—' : formatDecimal(item.native_cost, 2) + ' ' + item.currency}</td>
              <td>{item.asset_class === 'BOND' && item.value_pln == null && item.bond_nominal_value != null ? <>{amount(item.bond_nominal_value)}<small>Sam nominał — bez brakujących odsetek; nie jest pełną wyceną</small></> : item.value_pln == null && item.native_value != null ? formatDecimal(item.native_value, 2) + ' ' + item.currency : amount(item.value_pln)}</td>
              <td className={(item.gain_pln ?? item.native_gain)?.startsWith('-') ? 'position-loss' : (item.gain_pln ?? item.native_gain) == null ? '' : 'position-gain'}>{item.gain_pln != null ? amount(item.gain_pln) : item.native_gain == null ? '—' : formatDecimal(item.native_gain, 2) + ' ' + item.currency}
                {item.gain_pln == null && item.native_gain != null && <small>Brak przeliczenia na PLN</small>}</td>
              <td className={(item.gain_percent ?? item.native_gain_percent)?.startsWith('-') ? 'position-loss' : (item.gain_percent ?? item.native_gain_percent) == null ? '' : 'position-gain'}>{(item.gain_percent ?? item.native_gain_percent) == null ? '—' : formatDecimal((item.gain_percent ?? item.native_gain_percent)!, 2) + '%'}
                {item.gain_percent == null && item.native_gain_percent != null && <small>Wynik w {item.currency}</small>}</td>
            </tr>)}</tbody></table></div>
          </>}
    </Disclosure>
  </section>
}

function BondMark({ position, onBusy, onSaved, onCancel }: { position: Position; onBusy: (value: boolean) => void; onSaved: () => void; onCancel: () => void }) {
  const [value, setValue] = useState(position.native_value ?? '')
  const [paid, setPaid] = useState(position.paid_income ?? '0')
  const [day, setDay] = useState(todayWarsaw)
  const [saving, setSaving] = useState(false)
  const savingRef = useRef(false)
  const submission = useRef<{ fingerprint: string; requestId: string } | null>(null)
  const [error, setError] = useState('')
  async function save(event: FormEvent) {
    event.preventDefault()
    if (savingRef.current) return
    const body = { purchase_revision: position.purchase_revision, value: value.trim().replace(',', '.'), paid_interest: paid.trim().replace(',', '.'), observed_on: day }
    const canonical = (text: string) => {
      const [whole, fraction = ''] = text.split('.')
      const digits = fraction.replace(/0+$/, '')
      return whole.replace(/^0+(?=[0-9])/, '') + (digits ? '.' + digits : '')
    }
    const fingerprint = JSON.stringify({ ...body, value: canonical(body.value), paid_interest: canonical(body.paid_interest) })
    if (submission.current?.fingerprint !== fingerprint) submission.current = { fingerprint, requestId: crypto.randomUUID() }
    savingRef.current = true; setSaving(true); onBusy(true); setError('')
    try {
      await request(`/api/accounts/${position.account_id}/bonds/${position.purchase_id}/valuations`, { method: 'POST', body: JSON.stringify({ ...body, request_id: submission.current.requestId }) })
      onSaved()
    } catch (failure) { setError(failure instanceof Error ? failure.message : 'Nie udało się zapisać wyceny.') }
    finally { savingRef.current = false; setSaving(false); onBusy(false) }
  }
  return <form className="purchases-section purchase-panel portfolio-bond-form" aria-label="Wycena partii obligacji" noValidate onSubmit={(event) => { void save(event) }}>
    <h3>Wycena {position.label} · {formatDecimal(position.quantity)} szt.</h3>
    <p className="valuation-note">Rachunek: {position.account_name}. Zakup: {position.trade_date && formatDate(position.trade_date)}. Wpisz rzeczywiste dane dla tej partii obligacji.</p>
    <fieldset disabled={saving}><div className="purchase-form-grid">
      <label htmlFor="portfolio-bond-value">Bieżąca wartość obligacji (PLN)<input id="portfolio-bond-value" inputMode="decimal" required value={value} onChange={(event) => setValue(event.target.value)} /></label>
      <label htmlFor="portfolio-bond-paid">Łączne wypłacone odsetki brutto (PLN)<input id="portfolio-bond-paid" inputMode="decimal" required value={paid} onChange={(event) => setPaid(event.target.value)} /></label>
      <label htmlFor="portfolio-bond-day">Data wyceny obligacji<input id="portfolio-bond-day" type="date" required min={position.trade_date} max={todayWarsaw()} value={day} onChange={(event) => setDay(event.target.value)} /></label>
    </div><p className="form-hint">Wartość obejmuje kapitał i odsetki pozostające w obligacjach. Nie dodawaj do niej już wypłaconych odsetek — wpisz je osobno jako sumę od zakupu, nie nową pojedynczą wypłatę. Podaj kwoty brutto, przed podatkiem. Dane są ręczne.</p>
    <div className="form-actions"><button type="submit" className="primary-button">Zapisz wycenę obligacji</button><button type="button" className="secondary-button" onClick={onCancel}>Anuluj wycenę obligacji</button></div></fieldset>
    {error && <p role="alert" className="purchase-message message-error">{error}</p>}
  </form>
}
