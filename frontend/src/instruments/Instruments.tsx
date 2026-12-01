import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { request, todayWarsaw } from '../shared/api'
import type { Account, Listing } from '../shared/api'
import PurchaseHistory from './PurchaseHistory'
import Bonds from '../bonds/Bonds'

const initial = () => ({ name: '', symbol: '', mic: '', currency: 'PLN', isin: '', kind: 'STOCK', quantity: '', unit_price: '', trade_date: todayWarsaw() })
const kinds: Record<string, string> = { STANDARD: 'Zwykły', IKE: 'IKE', IKZE: 'IKZE' }
type YahooCandidate = { symbol: string; name: string; exchange: string; mic: string | null; currency: string | null; kind: string }
type YahooSearch = { term: string; items: YahooCandidate[]; error: string }
type YahooQuote = { symbol: string; price: string; currency: string; quoted_at: string }

export default function Instruments({ accounts, onAccountsChanged, focus }: { accounts: Account[]; onAccountsChanged: () => void; focus?: { listingId: string; accountId: string } | null }) {
  const [refresh, setRefresh] = useState(0)
  const [catalogue, setCatalogue] = useState<{ version: number; items: Listing[] } | null>(null)
  const [loadError, setLoadError] = useState('')
  const [listingId, setListingId] = useState(focus?.listingId ?? '')
  const [accountId, setAccountId] = useState(focus?.accountId ?? '')
  const [instrumentAccountId, setInstrumentAccountId] = useState('')
  const [createStock, setCreateStock] = useState(false)
  const [createAccount, setCreateAccount] = useState(false)
  const [stockForm, setStockForm] = useState(initial)
  const [searchTerm, setSearchTerm] = useState('')
  const [yahooSearch, setYahooSearch] = useState<YahooSearch | null>(null)
  const [accountForm, setAccountForm] = useState({ name: 'Rachunek instrumentu', kind: 'STANDARD', currency: 'PLN' })
  const [saving, setSaving] = useState(false)
  const savingRef = useRef(false)
  const purchaseSubmission = useRef<{ fingerprint: string; requestId: string } | null>(null)
  const [ledgerBusy, setLedgerBusy] = useState(false)
  const [message, setMessage] = useState<{ text: string; error: boolean; warning?: string } | null>(null)
  const current = catalogue?.version === refresh ? catalogue : null
  const listings = current?.items ?? []
  const listing = listings.find((item) => item.id === listingId) ?? listings[0]
  const eligible = accounts.filter((item) => item.kind in kinds)
  const account = eligible.find((item) => item.id === accountId) ?? eligible.find((item) => listing?.account_ids?.includes(item.id)) ?? eligible[0]
  const draftAccountId = instrumentAccountId || account?.id || ''
  const draftAccount = eligible.find((item) => item.id === draftAccountId)
  const blocked = saving || ledgerBusy
  const showStockForm = createStock || (!!current && listings.length === 0)
  const canSearchYahoo = showStockForm && stockForm.kind !== 'BOND'

  useEffect(() => {
    const term = searchTerm.trim()
    if (!canSearchYahoo || term.length < 2) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      void request<YahooCandidate[]>('/api/yahoo/search?q=' + encodeURIComponent(term), { signal: controller.signal })
        .then((items) => setYahooSearch({ term, items, error: '' }))
        .catch((failure) => {
          if (!(failure instanceof DOMException && failure.name === 'AbortError')) {
            setYahooSearch({ term, items: [], error: failure instanceof Error ? failure.message : 'Nie udało się przeszukać Yahoo Finance.' })
          }
        })
    }, 350)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [canSearchYahoo, searchTerm])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    void request<Listing[]>('/api/listings?kind=ALL', { signal: controller.signal })
      .then((items) => { if (active) { setCatalogue({ version: refresh, items }); setLoadError('') } })
      .catch(() => { if (active) setLoadError('Nie udało się pobrać katalogu instrumentu.') })
    return () => { active = false; controller.abort() }
  }, [refresh])

  async function save(event: FormEvent, mode: 'stock' | 'account') {
    event.preventDefault()
    if (savingRef.current || ledgerBusy) return
    if (mode === 'stock' && !draftAccount) {
      setMessage({ text: eligible.length ? 'Wybrany rachunek nie istnieje lub jest niedostępny. Wybierz istniejący rachunek.' : 'Najpierw dodaj rachunek, aby zapisać instrument.', error: true }); return
    }
    const hasPurchase = mode === 'stock' && !!(stockForm.quantity.trim() || stockForm.unit_price.trim())
    if (hasPurchase && (!stockForm.quantity.trim() || !stockForm.unit_price.trim() || !stockForm.trade_date)) {
      setMessage({ text: 'Aby zapisać zakup, podaj liczbę jednostek, cenę i datę zakupu.', error: true }); return
    }
    savingRef.current = true; setSaving(true); setMessage(null)
    try {
      if (mode === 'stock') {
        setMessage({ text: 'Sprawdzam notowanie w Yahoo Finance przed dodaniem instrumentu…', error: false })
        const { quantity: initialQuantity, unit_price: initialUnitPrice, trade_date: initialTradeDate, ...instrumentForm } = stockForm
        const yahooSymbol = stockForm.symbol.trim().toUpperCase()
        const quoteParams = new URLSearchParams({
          symbol: yahooSymbol,
          mic: stockForm.mic.trim().toUpperCase(),
          currency: stockForm.currency,
          kind: stockForm.kind,
        })
        let verifiedQuote: YahooQuote | null = null
        let yahooWarning = ''
        try {
          verifiedQuote = await request<YahooQuote>('/api/yahoo/verify?' + quoteParams.toString())
        } catch (failure) {
          yahooWarning = failure instanceof Error ? failure.message : 'Yahoo Finance nie zwróciło notowania.'
        }
        const securityData = {
          ...instrumentForm,
          account_id: draftAccountId,
          name: stockForm.name.trim(),
          symbol: yahooSymbol,
          mic: stockForm.mic.trim().toUpperCase(),
          isin: stockForm.isin.trim().toUpperCase() || null,
          ...(verifiedQuote ? { yahoo_symbol: verifiedQuote.symbol } : {}),
        }
        const saved = await request<Listing>('/api/securities', {
          method: 'POST',
          body: JSON.stringify(securityData),
        })
        if (hasPurchase) {
          const purchaseFingerprint = JSON.stringify({
            account_id: draftAccountId, listing_id: saved.id, trade_date: initialTradeDate,
            quantity: initialQuantity.trim().replace(',', '.'), unit_price: initialUnitPrice.trim().replace(',', '.'),
            currency: stockForm.currency,
          })
          if (purchaseSubmission.current?.fingerprint !== purchaseFingerprint) {
            purchaseSubmission.current = { fingerprint: purchaseFingerprint, requestId: crypto.randomUUID() }
          }
          await request('/api/accounts/' + draftAccountId + '/purchases', { method: 'POST', body: JSON.stringify({
            request_id: purchaseSubmission.current.requestId, listing_id: saved.id, trade_date: initialTradeDate,
            quantity: initialQuantity.trim().replace(',', '.'), unit_price: initialUnitPrice.trim().replace(',', '.'),
            commission: '0', currency: stockForm.currency,
          }) })
        }
        purchaseSubmission.current = null
        setAccountId(draftAccountId); setListingId(saved.id); setCreateStock(false); setStockForm(initial()); setSearchTerm(''); setYahooSearch(null); setRefresh((value) => value + 1)
        const savedMessage = hasPurchase
          ? 'Instrument i zakup zostały zapisane w portfelu.'
          : 'Instrument został zapisany w katalogu. Uzupełnij dane zakupu, aby dodać go do portfela.'
        setMessage({
          text: savedMessage + (verifiedQuote
            ? ' Notowanie Yahoo zostało potwierdzone i dodane do wykresu.'
            : ''),
          error: false,
          warning: verifiedQuote ? undefined : 'Nie udało się pobrać kursu Yahoo. Instrument zapisano bez mapowania wyceny, więc wykres może pokazywać niepełną wycenę. ' + yahooWarning,
        })
      } else {
        const saved = await request<Account>('/api/investment-accounts', { method: 'POST', body: JSON.stringify({ ...accountForm, name: accountForm.name.trim() }) })
        setAccountId(saved.id); setInstrumentAccountId(saved.id); setCreateAccount(false); onAccountsChanged()
        setMessage({ text: 'Rachunek inwestycyjny został zapisany.', error: false })
      }
    } catch (failure) {
      setMessage({ text: failure instanceof Error ? failure.message : 'Nie udało się zapisać danych.', error: true })
    } finally { savingRef.current = false; setSaving(false) }
  }

  return <section id="security-operations" className="purchases-section stocks-section" aria-labelledby="stocks-title">
    <div className="section-heading"><h2 id="stocks-title">Instrumenty</h2><span>KATALOG I POZYCJE</span></div>
    <p className="valuation-note">Wybierz rodzaj aktywa: akcje, ETF, REIT lub obligacje. Formularz dopasuje się do wybranego rodzaju.
      Instrument możesz znaleźć w Yahoo Finance; cenę zakupu wpisujesz ręcznie.</p>
    <div className="form-actions stock-toolbar">
      <button type="button" className="secondary-button" disabled={blocked} aria-expanded={createStock || listings.length === 0}
        onClick={() => setCreateStock((value) => !value)}>Dodaj instrument</button>
      {stockForm.kind !== 'BOND' && <button type="button" className="secondary-button" disabled={blocked} aria-expanded={createAccount || !account}
        onClick={() => setCreateAccount((value) => !value)}>Dodaj rachunek instrumentu</button>}
    </div>
    {showStockForm && <div className="purchase-panel stock-catalogue-form">
      <div className="purchase-form-grid"><div className="bond-select-field"><label htmlFor="security-kind">Rodzaj aktywa</label>
        <select id="security-kind" disabled={blocked} value={stockForm.kind} onChange={(event) => { setStockForm({ ...stockForm, kind: event.target.value }); setMessage(null) }}>
          <option value="STOCK">Akcje</option><option value="ETF">ETF</option><option value="REIT">REIT giełdowy</option><option value="BOND">Obligacje</option>
        </select></div></div>
      {stockForm.kind !== 'BOND' && <div className="yahoo-instrument-search">
        <label htmlFor="yahoo-instrument-search">Sprawdź instrument w Yahoo Finance po nazwie lub tickerze
          <input id="yahoo-instrument-search" type="search" minLength={2} maxLength={100} value={searchTerm} placeholder="np. Kęty lub KTY.WA" onChange={(event) => setSearchTerm(event.target.value)} />
        </label>
        {yahooSearch?.term === searchTerm.trim() && (yahooSearch.error
          ? <p role="alert" className="message-error">{yahooSearch.error}</p>
          : yahooSearch.items.length > 0
            ? <ul className="yahoo-search-results">{yahooSearch.items.map((item) => <li key={item.symbol + item.exchange}>
              <span><strong>{item.name}</strong> · {item.symbol} · {item.exchange}{item.currency ? ' · ' + item.currency : ''}</span>
              <button type="button" className="secondary-button" onClick={() => setStockForm((previous) => ({
                ...previous,
                name: item.name,
                symbol: item.symbol,
                mic: item.mic ?? previous.mic,
                currency: item.currency ?? previous.currency,
                kind: item.kind === 'ETF' ? 'ETF' : previous.kind,
              }))}>Użyj danych</button>
            </li>)}</ul>
            : <p className="form-hint">Brak wyników Yahoo Finance dla „{searchTerm.trim()}”.</p>)}
      </div>}
      {stockForm.kind === 'BOND' ? <Bonds accounts={accounts} onAccountsChanged={onAccountsChanged} onBusyChange={setLedgerBusy} /> :
        eligible.length === 0 ? <p role="status" aria-label="Wymagany rachunek">Nie masz rachunku dla tego rodzaju instrumentu. Najpierw dodaj rachunek w formularzu poniżej.</p> : <form aria-label="Nowy instrument" noValidate onSubmit={(event) => { void save(event, 'stock') }}>
      <fieldset disabled={blocked}><div className="purchase-form-grid">
        <div className="bond-select-field"><label htmlFor="instrument-account">Rachunek dla nowego instrumentu</label>
          <select id="instrument-account" required value={draftAccountId} onChange={(event) => { setInstrumentAccountId(event.target.value); setMessage(null) }}>
            {!draftAccount && <option value={draftAccountId}>Wybierz istniejący rachunek</option>}
            {eligible.map((item) => <option key={item.id} value={item.id}>{item.name} · {kinds[item.kind]}</option>)}
          </select></div>
        <label className="instrument-field" htmlFor="stock-company-name">Nazwa instrumentu<input id="stock-company-name" required maxLength={200} value={stockForm.name} onChange={(event) => setStockForm((previous) => ({ ...previous, name: event.target.value }))} /></label>
        <label htmlFor="stock-symbol">Ticker instrumentu<input id="stock-symbol" required maxLength={30} value={stockForm.symbol} onChange={(event) => setStockForm((previous) => ({ ...previous, symbol: event.target.value }))} /></label>
        <label htmlFor="stock-mic">Giełda instrumentu (MIC)<input id="stock-mic" required maxLength={4} placeholder="np. XWAR" value={stockForm.mic} onChange={(event) => setStockForm((previous) => ({ ...previous, mic: event.target.value }))} /></label>
        <div className="bond-select-field"><label htmlFor="stock-currency">Waluta notowania instrumentu</label>
          <select id="stock-currency" value={stockForm.currency} onChange={(event) => setStockForm((previous) => ({ ...previous, currency: event.target.value }))}>
            {['PLN', 'EUR', 'USD'].map((currency) => <option key={currency} value={currency}>{currency}</option>)}
          </select></div>
        <label htmlFor="stock-isin">ISIN instrumentu — opcjonalnie<input id="stock-isin" maxLength={12} value={stockForm.isin} onChange={(event) => setStockForm((previous) => ({ ...previous, isin: event.target.value }))} /></label>
        <label htmlFor="stock-quantity">Liczba zakupionych jednostek<input id="stock-quantity" inputMode="decimal" placeholder="np. 10" value={stockForm.quantity} onChange={(event) => setStockForm((previous) => ({ ...previous, quantity: event.target.value }))} /></label>
        <label htmlFor="stock-purchase-price">Cena zakupu jednej jednostki ({stockForm.currency})<input id="stock-purchase-price" inputMode="decimal" placeholder="np. 100,00" value={stockForm.unit_price} onChange={(event) => setStockForm((previous) => ({ ...previous, unit_price: event.target.value }))} /></label>
        <label htmlFor="stock-purchase-date">Data zakupu<input id="stock-purchase-date" type="date" max={todayWarsaw()} value={stockForm.trade_date} onChange={(event) => setStockForm((previous) => ({ ...previous, trade_date: event.target.value }))} /></label>
      </div><p className="form-hint">Ticker nie wystarcza do identyfikacji. Podaj giełdę i walutę z potwierdzenia transakcji.</p>
      <p className="form-hint">Podaj liczbę jednostek, cenę i datę zakupu, aby utworzyć pozycję portfela. Jeśli pola zakupu zostaną puste, zapiszemy tylko instrument w katalogu. Prowizja przy pierwszym zakupie wynosi 0 PLN.</p>
      <button className="primary-button" type="submit">Zapisz instrument</button></fieldset>
    </form>}
    </div>}
    {stockForm.kind !== 'BOND' && (createAccount || !account) && <form className="purchase-panel stock-catalogue-form" aria-label="Nowy rachunek instrumentu" noValidate onSubmit={(event) => { void save(event, 'account') }}>
      <fieldset disabled={blocked}><div className="purchase-form-grid">
        <label htmlFor="stock-account-name">Nazwa rachunku instrumentu<input id="stock-account-name" required maxLength={120} value={accountForm.name} onChange={(event) => setAccountForm((previous) => ({ ...previous, name: event.target.value }))} /></label>
        <div className="bond-select-field"><label htmlFor="stock-account-kind">Typ rachunku instrumentu</label>
          <select id="stock-account-kind" value={accountForm.kind} onChange={(event) => setAccountForm((previous) => ({ ...previous, kind: event.target.value }))}>
            {Object.entries(kinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></div>
        <div className="bond-select-field"><label htmlFor="stock-account-currency">Waluta bazowa rachunku instrumentu</label>
          <select id="stock-account-currency" value={accountForm.currency} onChange={(event) => setAccountForm((previous) => ({ ...previous, currency: event.target.value }))}>
            {['PLN', 'EUR', 'USD'].map((currency) => <option key={currency} value={currency}>{currency}</option>)}
          </select></div>
      </div><p className="form-hint">Typ rachunku nie nalicza podatków ani limitów IKE/IKZE. Kwoty pozycji pozostają w walucie notowania.</p>
      <button className="primary-button" type="submit">Zapisz rachunek instrumentu</button></fieldset>
    </form>}
    {message && <p role={message.error ? 'alert' : 'status'} aria-label="Zapis katalogu instrumentu" className={'purchase-message ' + (message.error ? 'message-error' : 'message-success')}>{message.text}</p>}
    {message?.warning && <p role="alert" className="purchase-message message-error">{message.warning}</p>}
    {!current && !loadError && <p role="status">Pobieranie katalogu instrumentu…</p>}
    {loadError && <div role="alert"><p>{loadError}</p><button onClick={() => setRefresh((value) => value + 1)}>Ponów odczyt katalogu instrumentu</button></div>}
    {current && listings.length === 0 && <p className="empty-purchases">Katalog instrumentu jest pusty. Dodaj pierwszy instrument.</p>}
    {stockForm.kind !== 'BOND' && listing && <section className="purchase-panel instrument-history" aria-label="Historia zakupów instrumentu">
      <div className="history-heading"><h3>Historia zakupów instrumentu</h3></div>
      <p className="valuation-note">Wybierz instrument i rachunek, aby zobaczyć ich historię zakupów.</p>
      <div className="history-controls">
        <div className="purchase-account-picker"><label htmlFor="stock-listing">Wybierz instrument</label>
          <select id="stock-listing" value={listing.id} disabled={blocked} onChange={(event) => { setListingId(event.target.value); setAccountId(''); setMessage(null) }}>
            {listings.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.symbol} · {item.mic} · {item.currency}</option>)}
          </select></div>
        {account && <div className="purchase-account-picker"><label htmlFor="stock-account">Rachunek instrumentu</label>
          <select id="stock-account" value={account.id} disabled={blocked} onChange={(event) => { setAccountId(event.target.value); setMessage(null) }}>
            {eligible.map((item) => <option key={item.id} value={item.id}>{item.name} · {kinds[item.kind]}</option>)}
          </select></div>}
      </div>
      {account ? <PurchaseHistory key={account.id + '/' + listing.id} accountId={account.id} accountName={account.name} listing={listing} onBusy={setLedgerBusy}
        disabled={saving || (!!accountId && !eligible.some((item) => item.id === accountId))} /> : <p className="empty-purchases">Dodaj rachunek inwestycyjny, aby przeglądać historię zakupów.</p>}
    </section>}
  </section>
}
