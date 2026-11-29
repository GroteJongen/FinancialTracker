# Architektura i model danych

## Układ docelowy

- frontend/: React, TypeScript, Vite.
- backend/app/domain/: typy i czyste obliczenia finansowe.
- backend/app/application/: przypadki użycia, transakcje bazodanowe i autoryzacja.
- backend/app/infrastructure/: SQLAlchemy, dostawcy danych i konfiguracja.
- backend/app/api/: FastAPI, walidacja wejścia i odpowiedzi.
- backend/migrations/: Alembic.
- backend/tests/ i frontend/: testy odpowiednich warstw.
- e2e/: testy Playwright.
- docs/: źródło zakresu i decyzji; compose.yaml: środowisko lokalne.

FT-001 wdraża frontend, API, odczyt rachunków i modele Owner/Account. FT-002 dodaje Instrument, Listing, Operation, PurchaseDetails i AuditEvent, migrację 0002 oraz formularz i historię zakupów. Moduł domain waliduje liczby i daty bez zależności od HTTP lub ORM; kontrakty wejścia i wyjścia są w application/purchase_contracts.py. Pozostałe moduły twórz wraz z implementacją.

## Kontrakt zakupów FT-002

| Metoda i ścieżka | Zachowanie |
|---|---|
| GET /api/listings | Katalog IUSQ: ISIN, XETR i EUR |
| GET /api/accounts/{id}/purchases | Zakupy własnego rachunku, od najnowszej daty |
| POST /api/accounts/{id}/purchases | Zapis i audyt CREATE, 201; identyczne ponowienie 200 |
| PUT /api/accounts/{id}/purchases/{purchase_id} | Korekta z powodem i expected_revision, audyt CORRECT |
| GET /api/accounts/{id}/purchases/{purchase_id}/audit | Chronologiczne wersje z wartościami przed i po |

Kwoty i ilość są tekstem dziesiętnym w JSON, bez zapisu wykładniczego. Wejście API wymaga kropki; przecinek normalizuje interfejs. Baza stosuje NUMERIC(18,8), wejście odrzuca nadmiar cyfr. Daty transakcji są datami kalendarzowymi, a dzień bieżący wynika z Europe/Warsaw.

Klucz request_id jest unikalny dla rachunku i związany ze skrótem pierwotnej treści. Rzeczywisty nowy zakup otrzymuje nowy klucz. Ponowienie po utracie odpowiedzi zachowuje klucz; odmienna treść z istniejącym kluczem zwraca 409. Korekta sprawdza rewizję pod blokadą wiersza operacji, więc równoczesne zapisy nie nadpisują się. Dane zakupu i zdarzenie audytu zatwierdzane są razem. Brak zapisu audytu wycofuje całą operację. Właściciel pochodzi wyłącznie z konfiguracji serwera.

AuditEvent jest dopisywany przez aplikację; API nie oferuje zmiany ani usunięcia zdarzenia. Nie jest to zewnętrzny, odporny na działania administratora dziennik. Odczyt audytu jest chroniony tak samo jak odczyt zakupu. Cena zakupu nie jest ceną aktualnej wyceny.

## Wycena FT-003

PriceObservation przechowuje prywatną cenę ręczną rachunku i notowania, datę ceny, źródło MANUAL i czas zapisu UTC. Obserwacje są dopisywane, nie aktualizowane. Klucz ponowienia jest unikalny w rachunku i zapobiega duplikatom po utracie odpowiedzi.

POST /api/accounts/{id}/prices zapisuje obserwację, a GET /api/accounts/{id}/valuation?listing_id=... zwraca obliczenia, wartości prezentacyjne, wybraną cenę i historię. Obie ścieżki sprawdzają właściciela. Ręczna cena z jednego rachunku nie jest używana na innym. Porządek wyboru ceny to observed_on, recorded_at i identyfikator, malejąco. recorded_at korzysta z clock_timestamp(), aby odzwierciedlać czas rzeczywistego zapisu po uzyskaniu blokady.

Odczyt wyceny i zapisy zakupów, korekt oraz cen synchronizują się przez wiersz rachunku. Podsumowanie nie łączy ilości sprzed korekty z kosztem po korekcie. Czyste funkcje domain/valuation.py obliczają wynik bez HTTP i bazy. Gdy cena jest wcześniejsza niż najpóźniejszy zakup, wycena ma status outdated i nie zwraca wartości pozycji ani wyniku. Nie usuwamy wtedy historii cen ani zakupów.

Frontend i backend pozostają w jednym repozytorium, z odrębnymi obrazami i zadaniami CI. Podział repozytoriów wymagałby później wersjonowanego kontraktu API i uzgodnienia zgodności wydań; obecna zmiana tego podziału nie wprowadza.

## Encje

| Encja | Rola |
|---|---|
| Owner | Właściciel rachunków, początkowo lokalny użytkownik demonstracyjny |
| Account | Rachunek właściciela; rodzaj IKE lub inny, waluta bazowa |
| Instrument | Tożsamość aktywa, typ i opcjonalny ISIN |
| Listing | Instrument, giełda/MIC i waluta notowania |
| ProviderSymbol | Mapowanie notowania na symbol konkretnego dostawcy |
| Operation | Rachunek, instrument/notowanie, data i typ operacji |
| PurchaseDetails | Liczba jednostek, cena, prowizja i waluty; na start EUR |
| PriceObservation | Notowanie, cena, waluta, data/czas notowania, moment pobrania i źródło |
| AuditEvent | Właściciel, identyfikator operacji, rodzaj korekty i czas zmiany |
| BondIssue — później | Seria, warunki, okresy i referencja do dokumentu emisji |
| BondPurchase — później | Rachunek, emisja, dzień zakupu, ilość i faktyczny koszt |
| FxObservation — później | Para walutowa, kurs, data i źródło |

ISIN jest opcjonalny: przyszłe aktywa mogą go nie mieć. Sam ticker nie jest globalnym identyfikatorem. Ilość jest stanem wyliczanym z operacji. Korekty muszą być atomowe i audytowalne; usuwanie lub anulowanie to jawna operacja, nie niezauważalna zmiana historii.

## Rozszerzalność

Każda klasa aktywów otrzymuje własne walidacje i sposób wyceny. Wspólny rezultat zawiera kwotę, walutę, moment wyceny, źródła i informację, czy jest prognozą. Nie narzucaj jednej struktury cenowej obligacjom detalicznym i aktywom giełdowym.

Cena rynkowa, wartość nominalna, odsetki naliczone, wypłacone i kwota wcześniejszego wykupu są oddzielnymi pojęciami. Szczegółowe parametry przechowuj w tabelach właściwych dla klasy aktywów. JSON służy tylko pomocniczym metadanym lub surowym odpowiedziom.

Portfele i operacje są prywatne. Obserwacje publicznych notowań mogą być współdzielone, jeśli warunki źródła na to pozwalają. Dostawca zwraca dane do modelu wewnętrznego; jego odpowiedź nie staje się kontraktem API aplikacji.

## Lokalna izolacja i przyszłe konta

Domyślnie porty związane z aplikacją i bazą wiążemy z 127.0.0.1. Identyfikator właściciela pochodzi z serwera. Każde wyszukiwanie i zmiana operacji sprawdzają właściciela rachunku. Relacje bazodanowe i unikalność wspierają te ograniczenia. Przed dostępem sieciowym potrzebne są rzeczywiste uwierzytelnianie i ponowny przegląd dostępu.

## Integracje później

IUSQ.DE jest kandydatem do pobierania dziennych cen. Dostępność i format wymagają testu integracji. Zapisuj walutę i źródło; nie zastępuj braku notowania ceną innej giełdy bez jawnej decyzji. Odświeżanie ma timeout, ograniczone ponowienia i ochronę przed duplikatami. Brak sieci nie kasuje ostatniej ceny. Licencje komercyjne pozostają osobną decyzją przed ewentualnym udostępnieniem produktu.

## Dystrybucja GHCR - FT-012

compose.yaml pozostaje srodowiskiem budowanym ze zrodel. compose.ghcr.yaml jest samodzielnym srodowiskiem z obrazow, z tym samym wolumenem PostgreSQL i lokalnymi portami. CI posiada osobny job publish-images zależny od testow, a scripts/update.ps1 obsluguje wyłącznie reczne pobieranie i uruchamianie. Nie zmienia modelu finansowego, schematu bazy ani obslugi wlascicieli. Szczegoly: ghcr.md.

## Zakupy obligacji FT-009

BondIssue, BondPurchase i BondAuditEvent dodaje migracja 0004. Warstwa domain/bonds.py nie zależy od HTTP ani ORM. Endpointy, prywatność, wersjonowanie i semantykę ponowień opisuje [bonds.md](bonds.md). Wszystkie zapisy obligacji blokują wiersz właściciela, następnie rachunku, co serializuje dobór wersji parametrów i równoczesne korekty. Dane ręczne nie służą jeszcze do wyliczania odsetek.

## Akcje FT-010

Migracja 0005 wprowadza prywatny katalog Instrument.owner_id oraz obsługę PLN/EUR/USD we wspólnych zakupach i cenach. Warstwa application/stocks.py odpowiada za tożsamość katalogu i rejestrację, a purchases.py i valuations.py zachowują wspólne obliczenia i audyt. Frontend rozdziela widoki ETF i akcji; domyślny GET /listings nadal pokazuje ETF. Kontrakt i ograniczenia opisuje stocks.md.

## Portfel FT-011

Agregacja jest odrębnym przypadkiem użycia application/portfolio.py, z czystym sumowaniem domain/portfolio.py i osobnym adapterem infrastructure/nbp.py. BondValuation przechowuje niezmienne, ręczne obserwacje dla rewizji zakupu. FxRate przechowuje publiczne kursy NBP dla dat wymaganych przez portfel. GET nie wykonuje HTTP do dostawcy. Kontrakt, spójność odczytu i zasady niepełnych danych: portfolio.md.

## Automatyczne ceny FT-005

Migracja 0007 dodaje YahooListing: jawny symbol i ostatni poprawny kurs z czasem notowania, pobrania, proby i tokenem. application/market_prices.py wybiera cene wspolnie dla dashboardu i pojedynczych pozycji. infrastructure/yahoo.py izoluje nieoficjalne API. Domenowe wzory sie nie zmieniaja. Szczegoly: yahoo.md.

## Portfele mieszane FT-014

PortfolioGroup/PortfolioAccount grupuja rachunki wlasciciela bez przenoszenia operacji; API czyta konto/rodzaj rachunku niezaleznie od klasy aktywow. Prywatne ETF/REIT korzystaja ze wspolnego rejestru papierow i walidacji metadanych dostawcy; obligacje zachowuja osobny model wyceny. Definicje, zgodnosc i ograniczenia: portfolios.md.

FT-018 usuwa frontendowe operacje ETF EUR: moduł instruments zawiera wspólny katalog i pozycję, shared zawiera klienta API/formatowanie i audyt. Backend zachowuje wspólne przypadki użycia purchases/valuations, ponieważ obsługują wszystkie instrumenty; GET valuation wymaga listing_id. Seed IUSQ i jego mapowanie Yahoo pozostają danymi katalogu, a nie osobnym przepływem UI.

## Historia i symulacja FT-024

account_contributions zawiera rzeczywiste wpłaty użytkownika w PLN, request_id i nieusuwalny ślad anulowania. account_observations przechowuje surowe sumy kosztu, wartości i kuponów dla rachunku/dnia w NUMERIC(78,24), aby nie zaokrąglać kont przed zsumowaniem. GET portfolio aktualizuje najnowszą obserwację bieżącego dnia w tej samej transakcji i pod blokadą właściciela. Historia łączy tylko aktualnie wybrane rachunki; grupa nie kopiuje ani nie sumuje innych grup.

domain/portfolio_history.py liczy historię i miesięczną symulację Decimal. application/portfolio_history.py sprawdza właściciela i przeprowadza transakcje bez sieci. Frontend PortfolioHistory jest ładowany na żądanie; HistoryPlot przelicza liczby wyłącznie na współrzędne SVG. POST simulation jest obliczeniem tylko do odczytu i nie emituje zdarzenia aktualizacji danych.

## FT-027 - Historia z datowanych zrodel

application/historical_portfolio.py odtwarza miesieczne sumy z zakupow, datowanych kursow oraz istniejacej domeny obligacji. infrastructure/yahoo_history.py waliduje dzienne zamkniecia i metadane notowania. POST portfolio/history/refresh uzupelnia cache poza transakcjami; GET history korzysta z cache bez sieci. HistoryPlot dostaje gotowe wartosci i procenty Decimal jako tekst. POST simulation dla use_portfolio=true weryfikuje wlasciciela, scope i portfolio_id i odczytuje aktualne aktywa serwerowo; ten odczyt moze odswiezyc dzisiejsza obserwacje, tak samo jak dashboard. Manualna symulacja pozostaje bez zapisu. Zadne obliczenie nie tworzy transakcji ani fikcyjnych wplat.

## PPK FT-029

Migracja 0013 dodaje typ Account PPK oraz ppk_profiles (jeden agregat na wlasciciela), ppk_periods (zmiany pensji/stawek/przerw od miesiaca), ppk_balances (niemutowalne datowane salda i opcjonalne dane instytucji) i ppk_audits (wersje konfiguracji). Kwoty i stawki sa NUMERIC, w JSON tekstem. POST salda ma request_id; konfiguracja revision i blokade wlasciciela. Zmiana konfiguracji uniewaznia pochodne obserwacje PPK, zachowujac rzeczywiste salda i audyt.

domain/ppk.py liczy wplaty, doplaty i szacunek zwrotu bez HTTP/ORM. application/ppk.py sprawdza wlasciciela i zapisuje dane. include_ppk domyslnie false jest jawne w dashboardzie, historii i symulacji. Rachunek PPK korzysta z istniejacych grup, ale jest wykluczony z zakupow gieldowych, obligacji oraz recznych przelewow w modulach innych aktywow. Historia PPK wykorzystuje wylacznie datowane salda i obserwacje; nie odtwarza notowan funduszu z biezacego salda.
