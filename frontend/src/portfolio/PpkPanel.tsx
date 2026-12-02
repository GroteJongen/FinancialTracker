import { useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import Disclosure from './Disclosure'
import { formatDate, formatDecimal, request, todayWarsaw } from '../shared/api'

type Rates = { salary: string | null; employee_rate: string; employee_extra: string; employer_rate: string; other_income: string; paused: boolean }
type Period = Rates & { effective_from: string }
type Config = Rates & { name: string; expected_revision: number; started_on: string; first_payment_on: string; periods: Period[]; bonus_mode: 'ESTIMATE' | 'CONFIRMED'; welcome_elsewhere: boolean; welcome_on: string | null; annual_bonuses: { year: number; received_on: string }[]; retirement_started: boolean }
type Funding = { employee: string | null; employer: string | null; state: string; total: string | null; invalid_reduced_years: number[]; bonuses: { kind: string; year: number | null; received_on: string; amount: string }[] }
type Withdrawal = { net: string; zus: string; tax: string; state_return: string; allocation: string }
type Ppk = { account_id: string; config: Config; estimated_funding: Funding; snapshot: { value: string | null; cost: string | null; gain: string | null; observed_on: string | null; withdrawal: Withdrawal | null; estimated?: boolean; source?: 'MANUAL' | 'CONTRIBUTIONS_ESTIMATE' }; balances: { id: string; observed_on: string; value: string }[] }
const cash = (v: string | null | undefined) => v == null ? 'Brak danych' : formatDecimal(v, 2) + ' PLN'
const decimal = (v: string) => v.trim().replace(',', '.')
const baseRates: Rates = { salary: null, employee_rate: '2', employee_extra: '0', employer_rate: '1.5', other_income: '0', paused: false }
const initial = (): Config => ({ ...baseRates, name: 'Moje PPK', expected_revision: 0, started_on: todayWarsaw(), first_payment_on: todayWarsaw(), periods: [], bonus_mode: 'ESTIMATE', welcome_elsewhere: false, welcome_on: null, annual_bonuses: [], retirement_started: false })
const ratesBody = (r: Rates) => ({ ...r, salary: r.salary?.trim() ? decimal(r.salary) : null, employee_rate: decimal(r.employee_rate), employee_extra: decimal(r.employee_extra), employer_rate: decimal(r.employer_rate), other_income: decimal(r.other_income) })
type ReturnProfile = 'AGGRESSIVE' | 'BALANCED' | 'CONSERVATIVE'
const returnProfiles: Record<ReturnProfile, { label: string; rate: number }> = {
  AGGRESSIVE: { label: 'Agresywna · FZD 2050–2065', rate: 13.4 },
  BALANCED: { label: 'Zbalansowana · FZD 2035–2045', rate: 11.5 },
  CONSERVATIVE: { label: 'Konserwatywna · FZD 2020–2030', rate: 6.8 },
}
const dateUtc = (day: string) => new Date(day + 'T00:00:00Z')
function monthlyDate(first: string, index: number) {
  const base = dateUtc(first)
  const monthIndex = base.getUTCMonth() + index
  const year = base.getUTCFullYear() + Math.floor(monthIndex / 12)
  const month = (monthIndex % 12 + 12) % 12
  const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate()
  return new Date(Date.UTC(year, month, Math.min(base.getUTCDate(), lastDay)))
}
function grow(value: number, annualRate: number, from: Date, until: Date) {
  const days = Math.max(0, (until.getTime() - from.getTime()) / 86400000)
  return value * Math.pow(1 + annualRate / 100, days / 365.2425)
}
function simulatePpkValue(data: Ppk, annualRate: number): number | null {
  const today = dateUtc(todayWarsaw())
  const manual = data.snapshot.source === 'MANUAL' && !data.snapshot.estimated
  const observedOn = data.snapshot.observed_on
  const initial = Number(data.snapshot.value)
  if (!Number.isFinite(initial) || !data.snapshot.value || (manual && !observedOn)) return null
  let value = manual ? grow(initial, annualRate, dateUtc(observedOn!), today) : 0
  const markDay = manual ? observedOn! : ''
  const periods = [...data.config.periods].sort((a, b) => a.effective_from.localeCompare(b.effective_from))
  for (let month = 0; month < 1200; month++) {
    const paidOn = monthlyDate(data.config.first_payment_on, month)
    if (paidOn > today) break
    const paidDate = paidOn.toISOString().slice(0, 10)
    if (manual && paidDate <= markDay) continue
    const settings = [...periods].reverse().find((period) => period.effective_from <= paidDate) ?? data.config
    if (settings.paused) continue
    if (settings.salary == null || settings.salary.trim() === '') return null
    const salary = Number(decimal(settings.salary))
    const employeeRate = Number(decimal(settings.employee_rate)) + Number(decimal(settings.employee_extra))
    const employerRate = Number(decimal(settings.employer_rate))
    if (![salary, employeeRate, employerRate].every(Number.isFinite)) return null
    const employee = Math.round(salary * employeeRate) / 100
    const employer = Math.round(salary * employerRate) / 100
    value += grow(employee + employer, annualRate, paidOn, today)
  }
  for (const bonus of data.estimated_funding.bonuses) {
    const received = dateUtc(bonus.received_on)
    if (received <= today && (!manual || bonus.received_on > markDay)) {
      value += grow(Number(bonus.amount), annualRate, received, today)
    }
  }
  return Math.round(value * 100) / 100
}


export default function PpkPanel({ included, onInclude, onChanged }: { included: boolean; onInclude: (value: boolean) => void; onChanged: () => void }) {
  const [data, setData] = useState<Ppk | null>(null)
  const [ready, setReady] = useState(false)
  const [version, setVersion] = useState(0)
  const [draft, setDraft] = useState<Config | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [day, setDay] = useState(todayWarsaw)
  const [value, setValue] = useState('')
  const [details, setDetails] = useState({ employee_paid: '', employer_paid: '', state_paid: '', employer_value: '', state_value: '' })
  const [includeReturn, setIncludeReturn] = useState(false)
  const [returnProfile, setReturnProfile] = useState<ReturnProfile>('BALANCED')
  const submission = useRef<{ body: string; id: string } | null>(null)
  const lock = useRef(false)
  useEffect(() => {
    const controller = new AbortController()
    void request<Ppk | null>('/api/ppk', { signal: controller.signal }).then((row) => { setData(row); setReady(true); setError('') }).catch((failure) => { if (!controller.signal.aborted) { setReady(false); setError(failure instanceof Error ? failure.message : 'Nie udało się pobrać PPK.') } })
    return () => controller.abort()
  }, [version])
  const canInclude = ready && data?.snapshot.value != null
  useEffect(() => {
    if (ready && !canInclude && included) onInclude(false)
  }, [ready, canInclude, included, onInclude])
  async function saveConfig(event: FormEvent) {
    event.preventDefault()
    if (!draft || lock.current) return
    lock.current = true; setBusy(true); setError(''); setMessage('')
    try {
      await request('/api/ppk', { method: 'PUT', body: JSON.stringify({ ...draft, ...ratesBody(draft), periods: draft.periods.map((row) => ({ ...row, ...ratesBody(row) })) }) })
      setDraft(null); setVersion((v) => v + 1); onChanged(); setMessage('Ustawienia PPK zapisane.')
    } catch (failure) { setError(failure instanceof Error ? failure.message : 'Nie udało się zapisać PPK.') }
    finally { lock.current = false; setBusy(false) }
  }
  async function saveBalance(event: FormEvent) {
    event.preventDefault()
    if (lock.current) return
    lock.current = true; setBusy(true); setError(''); setMessage('')
    const fields = { observed_on: day, value: decimal(value), ...Object.fromEntries(Object.entries(details).map(([key, value]) => [key, value.trim() ? decimal(value) : null])) }
    const body = JSON.stringify(fields)
    if (submission.current?.body !== body) submission.current = { body, id: crypto.randomUUID() }
    try {
      await request('/api/ppk/balances', { method: 'POST', body: JSON.stringify({ request_id: submission.current.id, ...fields }) })
      setValue(''); setDetails({ employee_paid: '', employer_paid: '', state_paid: '', employer_value: '', state_value: '' }); submission.current = null
      setVersion((v) => v + 1); onChanged(); setMessage('Saldo PPK zapisane.')
    } catch (failure) { setError(failure instanceof Error ? failure.message : 'Nie udało się zapisać salda.') }
    finally { lock.current = false; setBusy(false) }
  }
  const w = data?.snapshot.withdrawal
  const returnSimulation = useMemo(() => data ? { base: simulatePpkValue(data, 0), projected: simulatePpkValue(data, returnProfiles[returnProfile].rate) } : null, [data, returnProfile])
  const canSimulateReturn = returnSimulation?.base != null && returnSimulation.projected != null
  return <section className="ppk-panel" aria-label="PPK">
    <div className="section-heading"><h2>PPK</h2><span>PRACOWNICZY PLAN KAPITAŁOWY</span></div>
    <label className="ppk-checkbox"><input type="checkbox" checked={included} disabled={!canInclude} onChange={(e) => onInclude(e.target.checked)} />Uwzględnij PPK w portfelu i na wykresie</label>
    {ready && !canInclude && <p className="form-hint" role="status">Uzupełnij historię pensji i wpłat albo zapisz saldo z instytucji, aby dodać PPK do portfela i wykresu.</p>}
    <p className="form-hint">PPK jest uwzględniane w widoku „Wszystkie”. Dla własnego portfela przypisz do niego rachunek PPK przez „Edytuj portfel”.</p>
    {!ready && !error && <p role="status">Pobieranie PPK.</p>}
    {error && <p role="alert">{error}<button type="button" className="text-button" onClick={() => setVersion((v) => v + 1)}>Odśwież PPK</button></p>}
    {message && <p role="status">{message}</p>}
    {ready && <button type="button" className="secondary-button" disabled={busy} onClick={() => setDraft(data ? structuredClone(data.config) : initial())}>{data ? 'Ustawienia PPK i historia pensji' : 'Dodaj PPK'}</button>}
    {draft && <form aria-label="Ustawienia PPK" onSubmit={(e) => { void saveConfig(e) }} noValidate>
      <fieldset disabled={busy} className="ppk-fields"><label>Nazwa PPK<input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label><label>Data rozpoczęcia PPK<input type="date" value={draft.started_on} max={todayWarsaw()} onChange={(e) => setDraft({ ...draft, started_on: e.target.value })} /></label><label>Data pierwszej wpłaty<input type="date" value={draft.first_payment_on} onChange={(e) => setDraft({ ...draft, first_payment_on: e.target.value })} /></label>
        <RatesFields value={draft} onChange={(rates) => setDraft({ ...draft, ...rates })} />
        <p className="form-hint">Jedna miesięczna wpłata w dniu miesiąca wynikającym z daty pierwszej wpłaty. Zmiany niżej obowiązują od miesiąca wpłaty, a nie miesiąca rozliczenia pensji. Pensję można zostawić pustą, aby zapisać samo saldo.</p>
        <h3>Historia pensji i przerw</h3>
        {draft.periods.map((period, i) => <fieldset key={i} className="ppk-period"><legend>Zmiana {i + 1}</legend><label>Zmiana {i + 1} — od miesiąca<input type="month" value={period.effective_from.slice(0, 7)} onChange={(e) => setDraft({ ...draft, periods: draft.periods.map((row, n) => n === i ? { ...row, effective_from: e.target.value + '-01' } : row) })} /></label><RatesFields prefix={'Zmiana ' + (i + 1) + ' — '} value={period} onChange={(rates) => setDraft({ ...draft, periods: draft.periods.map((row, n) => n === i ? { ...row, ...rates } : row) })} /><button type="button" className="text-button" onClick={() => setDraft({ ...draft, periods: draft.periods.filter((_, n) => n !== i) })}>Usuń zmianę {i + 1}</button></fieldset>)}
        <button type="button" className="secondary-button" onClick={() => setDraft({ ...draft, periods: [...draft.periods, { ...baseRates, effective_from: todayWarsaw().slice(0, 7) + '-01' }] })}>Dodaj zmianę pensji lub przerwę</button>
        <h3>Dopłaty państwowe</h3><label>Sposób uwzględniania dopłat<select value={draft.bonus_mode} onChange={(e) => setDraft({ ...draft, bonus_mode: e.target.value as Config['bonus_mode'] })}><option value="ESTIMATE">Szacuj według warunków i terminów</option><option value="CONFIRMED">Tylko otrzymane dopłaty</option></select></label>
        <label className="ppk-checkbox"><input type="checkbox" checked={draft.welcome_elsewhere} onChange={(e) => setDraft({ ...draft, welcome_elsewhere: e.target.checked, welcome_on: e.target.checked ? null : draft.welcome_on })} />Wpłata powitalna była już przyznana poza tym zestawieniem</label>
        {draft.bonus_mode === 'CONFIRMED' && <><label>Data otrzymania wpłaty powitalnej<input type="date" disabled={draft.welcome_elsewhere} value={draft.welcome_on ?? ''} max={todayWarsaw()} onChange={(e) => setDraft({ ...draft, welcome_on: e.target.value || null })} /></label>{draft.annual_bonuses.map((bonus, i) => <div className="ppk-period" key={i}><label>Rok dopłaty {i + 1}<input type="number" value={bonus.year} onChange={(e) => setDraft({ ...draft, annual_bonuses: draft.annual_bonuses.map((b, n) => n === i ? { ...b, year: Number(e.target.value) } : b) })} /></label><label>Data otrzymania dopłaty {i + 1}<input type="date" value={bonus.received_on} max={todayWarsaw()} onChange={(e) => setDraft({ ...draft, annual_bonuses: draft.annual_bonuses.map((b, n) => n === i ? { ...b, received_on: e.target.value } : b) })} /></label><button type="button" className="text-button" onClick={() => setDraft({ ...draft, annual_bonuses: draft.annual_bonuses.filter((_, n) => n !== i) })}>Usuń dopłatę {i + 1}</button></div>)}<button type="button" className="secondary-button" onClick={() => setDraft({ ...draft, annual_bonuses: [...draft.annual_bonuses, { year: Number(todayWarsaw().slice(0, 4)) - 1, received_on: todayWarsaw() }] })}>Dodaj otrzymaną dopłatę roczną</button></>}
        <label className="ppk-checkbox"><input type="checkbox" checked={draft.retirement_started} onChange={(e) => setDraft({ ...draft, retirement_started: e.target.checked })} />Rozpoczęto wypłaty po 60. roku życia</label>
        <div className="form-actions"><button type="submit">Zapisz ustawienia PPK</button><button type="button" className="text-button" onClick={() => setDraft(null)}>Anuluj ustawienia PPK</button></div>
      </fieldset>
    </form>}
    {data && <>
      <dl className="ppk-metrics"><div><dt>{data.snapshot.estimated ? 'Szacowane saldo z wpłat' : 'Saldo PPK'}</dt><dd>{cash(data.snapshot.value)}</dd>{data.snapshot.observed_on && <small>{data.snapshot.estimated ? 'Wyliczono na ' : 'Stan na '}{formatDate(data.snapshot.observed_on)}</small>}</div><div><dt>Szacowane wpłaty pracownika</dt><dd>{cash(data.estimated_funding.employee)}</dd></div><div><dt>Szacowane wpłaty pracodawcy</dt><dd>{cash(data.estimated_funding.employer)}</dd></div><div><dt>Dopłaty państwowe{data.config.bonus_mode === 'ESTIMATE' ? ' — szacunek' : ''}</dt><dd>{cash(data.estimated_funding.state)}</dd></div><div><dt>Łączne zasilenia — szacunek do dziś</dt><dd>{cash(data.estimated_funding.total)}</dd></div></dl>
      {data.snapshot.estimated && <p className="form-hint" role="status">Saldo szacunkowe jest zapisywane z wpłat pracownika, pracodawcy i dopłat państwa. Nie uwzględnia zysków ani strat funduszu.</p>}
      <div className="ppk-return-box">
        <label className="ppk-checkbox"><input type="checkbox" checked={includeReturn} disabled={!canSimulateReturn} onChange={(e) => setIncludeReturn(e.target.checked)} />Uwzględnij potencjalny zwrot z wpłat</label>
        {includeReturn && canSimulateReturn && <div className="ppk-return-content">
          <label>Profil funduszu<select value={returnProfile} onChange={(e) => setReturnProfile(e.target.value as ReturnProfile)}>
            <option value="AGGRESSIVE">Agresywna · FZD 2050–2065 · 13,4% rocznie</option>
            <option value="BALANCED">Zbalansowana · FZD 2035–2045 · 11,5% rocznie</option>
            <option value="CONSERVATIVE">Konserwatywna · FZD 2020–2030 · 6,8% rocznie</option>
          </select></label>
          <dl className="ppk-metrics ppk-return-metrics" aria-label="Symulacja potencjalnego zwrotu z wpłat">
            <div><dt>Wartość z potencjalnym zwrotem</dt><dd>{cash(returnSimulation.projected!.toFixed(2))}</dd></div>
            <div><dt>Szacowany zysk z inwestowania</dt><dd>{cash((returnSimulation.projected! - returnSimulation.base!).toFixed(2))}</dd></div>
            <div><dt>Przyjęta stopa roczna</dt><dd>{formatDecimal(returnProfiles[returnProfile].rate, 1)}%</dd></div>
          </dl>
          <p className="form-hint">To osobna symulacja do dziś na podstawie dat wpłat oraz dopłat. Nie zapisuje nowego salda, nie zmienia wykresu portfela ani symulacji zwrotu przed 60. rokiem życia. Stopy to annualizowane średnie wyników funduszy PPK z pięciu lat, według stanu na 30.11.2026; przyszłe wyniki mogą być niższe lub ujemne. FZD o dalszej dacie docelowej zwykle mają większy udział akcji, a ryzyko zmniejsza się w miarę zbliżania się do 60. roku życia.</p>
          <a href="https://www.bankier.pl/ppk/srednie-stopy-zwrotu" target="_blank" rel="noreferrer">Wyniki PPK</a> · <a href="https://www.mojeppk.pl/poznaj-ppk" target="_blank" rel="noreferrer">Jak zmienia się strategia funduszu</a>
        </div>}
        {!canSimulateReturn && <p className="form-hint">Uzupełnij historię pensji i wpłat po dacie salda, aby obliczyć symulację zwrotu.</p>}
      </div>
      {!!data.estimated_funding.invalid_reduced_years.length && <p role="status" className="portfolio-warning">Przekroczony limit przy obniżonej wpłacie w latach: {data.estimated_funding.invalid_reduced_years.join(', ')}. Dopłaty roczne za te lata nie są doliczane.</p>}
      <Disclosure label="Zapisz saldo PPK"><form aria-label="Saldo PPK" onSubmit={(e) => { void saveBalance(e) }} noValidate><fieldset disabled={busy} className="ppk-fields"><label>Saldo PPK (PLN)<input inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} /></label><label>Data salda PPK<input type="date" value={day} max={todayWarsaw()} onChange={(e) => setDay(e.target.value)} /></label><Disclosure label="Rozbicie z instytucji — opcjonalnie"><p className="form-hint">Jeżeli podajesz wpłaty, uzupełnij wszystkie trzy źródła. Dwie składowe bieżącego salda pozwalają zastąpić szacunek proporcji.</p>{([['employee_paid', 'Wpłaty pracownika z raportu (PLN)'], ['employer_paid', 'Wpłaty pracodawcy z raportu (PLN)'], ['state_paid', 'Dopłaty państwa z raportu (PLN)'], ['employer_value', 'Saldo pochodzące od pracodawcy (PLN)'], ['state_value', 'Saldo pochodzące od państwa (PLN)']] as const).map(([key, label]) => <label key={key}>{label}<input inputMode="decimal" value={details[key]} onChange={(e) => setDetails({ ...details, [key]: e.target.value })} /></label>)}</Disclosure><button type="submit">Zapisz saldo PPK</button></fieldset></form></Disclosure>
      <Disclosure label="Symulacja zwrotu PPK przed 60. rokiem życia">{w ? <><p className="form-hint">Szacunek pełnego zwrotu według zapisanego salda. {w.allocation === 'PROPORTIONAL_ESTIMATE' ? 'Źródła bieżącego salda oszacowano proporcjonalnie do wpłat. Rzeczywisty wynik instytucji może się różnić.' : 'Rozbicie salda pochodzi z podanych danych instytucji.'}</p><dl className="ppk-metrics" aria-label="Symulacja zwrotu PPK"><div><dt>Szacunkowo na Twoje konto</dt><dd>{cash(w.net)}</dd></div><div><dt>Przekazanie do ZUS</dt><dd>{cash(w.zus)}</dd></div><div><dt>Zwrot dopłat i ich wyniku do państwa</dt><dd>{cash(w.state_return)}</dd></div><div><dt>Szacowany podatek od zysku</dt><dd>{cash(w.tax)}</dd></div></dl><p className="form-hint">To symulacja, nie dyspozycja wypłaty. Nie zmienia salda ani portfela.</p></> : <p>Uzupełnij saldo i historię wpłat albo dane z instytucji. Ten wariant dotyczy zwrotu przed 60. rokiem życia.</p>}</Disclosure>
      <Disclosure label="Historia salda i zasady PPK"><p className="form-hint">Wpłaty są szacunkiem z historii pensji i przerw, a nie rejestrem przelewów. Saldo podajesz osobno — wpłaty i dopłaty nie są dodawane do niego ponownie. Wartość portfela korzysta z ostatniego salda i kosztu na jego datę. Gdy nie ma salda z instytucji, wykres pokazuje wpłaty jako szacowaną wartość bez zakładanego zysku inwestycyjnego. Zapisane saldo instytucji zastępuje tę estymację. Symulacja potencjalnego zwrotu powyżej nie zmienia danych zapisywanych ani wykresu.</p><p className="form-hint">Szacowane dopłaty: 250 PLN raz, po spełnieniu warunków trzech pełnych miesięcy i trzech wpłat, z terminem 45 dni po kwartale; 240 PLN za kwalifikujący rok, z terminem 15 kwietnia następnego roku. Wybierz otrzymane dopłaty, jeśli znasz rzeczywiste daty. Szacunek zakłada brak wcześniejszych zwrotów i transferów oraz łączne PPK jednej osoby. Obniżona wpłata wymaga uwzględnienia wynagrodzenia ze wszystkich źródeł.</p><p className="form-hint">Zwrot: 30% bieżącej części pracodawcy do ZUS, część państwowa wraz z jej wynikiem do państwa, szacunkowo 19% od dodatniego zysku części zwracanej uczestnikowi. To odrębny mechanizm od ogólnego checkboxa podatku na wykresie. Pomijamy PIT od wpłat pracodawcy potrącany wcześniej z wynagrodzenia i wypłaty w szczególnych sytuacjach.</p><a href="https://www.mojeppk.pl/faq/pracownik/dysponowanie-srodkami_jakich-pomniejszen-i-w-jakiej-kolejnosco-dokonuje-sie-w-przypadku-zwrotu-srodkow.html" target="_blank" rel="noreferrer">Oficjalne zasady zwrotu PPK</a><ul>{data.estimated_funding.bonuses.map((b, i) => <li key={i}>{b.kind === 'WELCOME' ? 'Wpłata powitalna' : 'Dopłata za ' + b.year}: {cash(b.amount)} — {formatDate(b.received_on)}</li>)}</ul><ul>{data.balances.map((b) => <li key={b.id}>{formatDate(b.observed_on)}: {cash(b.value)}</li>)}</ul></Disclosure>
    </>}
  </section>
}

function RatesFields({ value, onChange, prefix = '' }: { value: Rates; onChange: (value: Rates) => void; prefix?: string }) {
  return <><label>{prefix}Pensja brutto (PLN)<input inputMode="decimal" value={value.salary ?? ''} onChange={(e) => onChange({ ...value, salary: e.target.value || null })} /></label><label>{prefix}Twoja wpłata podstawowa (%)<input inputMode="decimal" value={value.employee_rate} onChange={(e) => onChange({ ...value, employee_rate: e.target.value })} /></label><label>{prefix}Twoja wpłata dodatkowa (%)<input inputMode="decimal" value={value.employee_extra} onChange={(e) => onChange({ ...value, employee_extra: e.target.value })} /></label><label>{prefix}Wpłata pracodawcy łącznie (%)<input inputMode="decimal" value={value.employer_rate} onChange={(e) => onChange({ ...value, employer_rate: e.target.value })} /></label><label>{prefix}Pozostałe wynagrodzenie brutto (PLN)<input inputMode="decimal" value={value.other_income} onChange={(e) => onChange({ ...value, other_income: e.target.value })} /></label><label className="ppk-checkbox"><input type="checkbox" checked={value.paused} onChange={(e) => onChange({ ...value, paused: e.target.checked })} />{prefix}Przerwa we wpłatach</label></>
}
