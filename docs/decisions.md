# Decyzje projektowe

Stan: uzgodniony kierunek z rozmowy; szczegóły implementacji potwierdzamy podczas FT-001.

| ID | Decyzja | Powód i konsekwencja |
|---|---|---|
| ADR-001 | PostgreSQL od początku | Jeden silnik lokalnie i w przyszłym wdrożeniu; większy koszt startu niż SQLite, mniej różnic później |
| ADR-002 | React/TypeScript/Vite i FastAPI/Python | Interaktywny interfejs i osobny moduł obliczeń oraz integracji; dwa środowiska uruchomieniowe |
| ADR-003 | Jeden backend z modułami | Prosty rozwój i wdrożenie; granice wewnątrz kodu umożliwiają późniejszą rozbudowę |
| ADR-004 | Decimal i NUMERIC, wartości dziesiętne w JSON jako tekst | Dokładność i jawne zaokrąglenia; frontend odpowiada za prezentację |
| ADR-005 | Oddzielnie instrument, notowanie, rachunek, operacja i wycena | Obsługa wielu giełd, rachunków i różnych sposobów wyceny |
| ADR-006 | Najpierw ręczna cena i zakupy IUSQ | Sprawdzenie kompletnego przepływu bez zależności od dostępności dostawcy |
| ADR-007 | Właściciel danych od pierwszej migracji | Przygotowanie kontroli dostępu; nie zastępuje rzeczywistego uwierzytelniania |
| ADR-008 | Wersjonowanie reguł obligacji według emisji | Unikanie stosowania aktualnych warunków do dawnych zakupów |
| ADR-009 | Prywatny tryb lokalny w pierwszym wydaniu | Brak publicznego wdrożenia i płatności; porty tylko lokalne |
| ADR-010 | Python 3.13, Node 24 i PostgreSQL 17 w kontenerach | Zgodność środowiska CI i Compose bez zależności od starego lokalnego Node |
| ADR-011 | Interfejs korzysta z proxy /api | Jeden origin, brak CORS i kluczy w przeglądarce |
| ADR-012 | Demonstracja jawną komendą | Pierwszy start nie udaje prawdziwego portfela |
| ADR-013 | Lockfile wygenerowane przez CI na gałęzi FT-001 | Bootstrap został usunięty; standardowe CI ma wyłącznie odczyt repozytorium |
| ADR-014 | Zakupy: NUMERIC(18,8), JSON jako tekst | Do 10 cyfr całkowitych i 8 ułamkowych; walidacja odrzuca nadmiar zamiast zaokrąglać |
| ADR-015 | Operation i PurchaseDetails rozdzielone | Wspólna tożsamość operacji, osobne dane zakupu; instrument oddzielony od notowania |
| ADR-016 | Powód korekty, rewizja i audyt w jednej transakcji | Zachowujemy wartości przed i po; konflikt wersji zwraca 409, nie nadpisuje cudzego zapisu |
| ADR-017 | Klucz ponowienia unikalny dla rachunku | Ponowienie identycznego zakupu nie tworzy duplikatu; inna treść z tym kluczem zwraca 409 |
| ADR-018 | Dzień transakcji względem Europe/Warsaw | Backend odrzuca przyszłe daty; kontener instaluje systemowe dane stref czasowych |
| ADR-019 | Cena ręczna prywatna dla rachunku i notowania | Zapis ceny nie zmienia wycen na innych rachunkach; historia jest dopisywana |
| ADR-020 | Cena co najmniej z dnia ostatniego zakupu | Późniejszy zakup lub korekta daty unieważnia użycie wcześniejszej ceny; koszt i ilość nadal są widoczne |
| ADR-021 | Obliczenia Decimal, prezentacja HALF_UP do 2 miejsc | Nie zaokrąglamy średniego kosztu przed obliczeniem wyniku; kwoty w API są tekstem |
| ADR-022 | Frontend i backend pozostają w jednym repozytorium | Oddzielne moduły, obrazy i zadania CI; wspólne zmiany kontraktu są atomowe. Podział repo rozważymy przy niezależnych cyklach wydań lub zespołach |
| ADR-027 | GHCR po zielonym main, reczne pobranie wspolnego wydania SHA | Osobny Compose bez build; pakiety domyslnie prywatne, packages:write tylko dla publikatora, zachowany wolumen i lokalne porty. Brak harmonogramu; zasady migracji i pierwszego pobrania w ghcr.md |

## Źródła identyfikacji i integracji

- BlackRock, instrument i notowania: https://www.blackrock.com/de/privatanleger/produkt/251850/ishares-msci-acwi-ucits-etf
- Yahoo, symbol do testu: https://finance.yahoo.com/quote/IUSQ.DE/
- yfinance, charakter integracji i warunki: https://github.com/ranaroussi/yfinance
- NBP API: https://api.nbp.pl/
- Obligacje, oferta: https://www.obligacjeskarbowe.pl/oferta/
- Dokumenty emisji i tabele należy wybrać dla wskazanych przez użytkownika serii; nie przyjmujemy stawek z bieżącej oferty jako parametrów wszystkich zakupów.

Źródła służą weryfikacji implementacji; projekt nie gwarantuje stałej dostępności ani prawa do komercyjnej redystrybucji danych. Przed doborem wersji bibliotek agent sprawdza ich oficjalną dokumentację i kompatybilność.

## Otwarta lista decyzji

Broker, serie i rachunek obligacji; dopuszczalna precyzja wejścia; nazwa i waluta prezentacji rachunku; przyszła metoda rozliczenia sprzedaży; priorytet ceny ręcznej; dostawca logowania i sposób hostingu. Nie wdrażaj domyślnych zasad podatkowych na podstawie samej etykiety IKE.

## ADR-023 — Zakupy obligacji przed wyceną

Na prośbę użytkownika FT-009 wdraża samą ewidencję COI/TOS/EDO przed FT-007/FT-008. BondPurchase jest osobną encją bez fikcyjnego giełdowego Listing. BondIssue przechowuje prywatny, niezmienny snapshot parametrów ręcznych i referencję do dokumentu; wersja jest skrótem kanonicznych pól. Nie jest zweryfikowanym modelem reguł. Brak stopy to null, nie 0%. Cena zakupu PLN ma NUMERIC(12,2), stopy NUMERIC(11,8), sztuki są całkowite. Typ rachunku zwykły/IKE/IKZE jest metadanymi i nie wdraża zasad podatkowych ani nie potwierdza dostępności produktu u brokera.

## ADR-024 — Prywatny katalog akcji i wspólny rejestr papierów

Akcje używają istniejących Instrument/Listing, Operation/PurchaseDetails, AuditEvent i PriceObservation. Instrument.owner_id izoluje prywatne dane katalogu; publiczny IUSQ ma owner_id null. ISIN jest unikalny w katalogu właściciela, a publiczny katalog zachowuje własną unikalność. Identyczne rejestracje są rozpoznawane po tickerze/MIC/walucie pod blokadą właściciela, bez automatycznego pobierania danych. Zakupy i wyceny są w walucie notowania; rachunek bazowy nie uruchamia przeliczenia FX. Korekta nie zmienia notowania zakupu.

## ADR-025 — Wspólny dashboard w PLN

Koszt walutowy przeliczamy historycznie jako jawny szacunek NBP, a wartość aktualnym dostępnym kursem referencyjnym. Wypłacone odsetki są skumulowanym dochodem, nie kolejnym aktywem ani kolejnymi wpłatami. Brak pełnej wyceny daje null i blokuje pełny wykres wartości. Ręczna wycena partii obligacji nie udaje automatycznego silnika reguł emisji. Konto IKE_BONDS należy do filtra IKE. Blokadę właściciela zmieniono na FOR NO KEY UPDATE, aby umożliwić równoczesne kontrole klucza obcego podczas zapisu zakupów/audytu; test wymusza tę kolejność współbieżną.

## ADR-026 - Yahoo jako wymienny adapter i trwaly cache

Nieoficjalny endpoint chart, bez nowej zaleznosci, sluzy prywatnej aplikacji. Surowy JSON jest parsowany do Decimal, bez float. Tylko zweryfikowane symbol/gielda/waluta/typ trafiaja do oddzielnego cache YahooListing. Reczne ceny pozostaja niezmienne i prywatne dla rachunku; nowszy dzien/czas wyceny wygrywa, a uzytkownik moze wylaczyc Yahoo. Rezerwacja proby trwa 5 minut i jest zatwierdzana przed HTTP; token chroni przed zapisem po zmianie mapowania. Brak automatycznego zgadywania symboli akcji. Dokumentacja: yahoo.md.

## ADR-028 - Portfel jako prywatna grupa rachunkow

PortfolioGroup i PortfolioAccount tworza relacje wiele-do-wielu; portfel prezentacyjny nie przenosi zakupow ani historii. Suma wszystkich rachunkow nie laczy wynikow grup, wiec ich przeciecia nie duplikuja kapitalu. Rachunki/tax wrapper i instrumenty/notowania pozostaja oddzielne. Prywatny katalog dopuszcza ETF/akcje/gieldowe REIT, a obligacje zachowuja odrebna wycene. Pozycje sa rozdzielone rachunkiem, by nie mieszac prywatnych cen. Bez zgadywania regul dla przyszlych klas aktywow.

## ADR-029 - Rejestracja instrumentu na rachunku

Przypisanie notowania do rachunku jest osobną relacją account_listings, bez tworzenia zerowych lub fikcyjnych zakupów. Walidacja rachunku i zapis instrumentu oraz przypisania odbywają się w jednej transakcji, pod istniejącą blokadą właściciela. Katalog odczytuje także rachunki z rzeczywistych operacji; nie przenosimy historii ani nie zmieniamy wycen. Właściciela ustala serwer. Usunięcie rachunku/notowania usuwa jedynie metadata przypisania przez FK CASCADE; operacje finansowe nadal mają dotychczasowe ograniczenia.

## ADR-030 - Wspólne operacje zamiast osobnego ETF EUR

Usuwamy zduplikowany interfejs ograniczony do EUR i domyślną wycenę IUSQ w API. Instrument jest zawsze wskazany jawnie. Logika finansowa, historia i integracje pozostają wspólne. Nie usuwamy seedów, notowań ani danych IUSQ, ponieważ jest pełnoprawnym instrumentem w katalogu. Testy dotychczasowego widoku przechodzą przez wspólną pozycję instrumentu.

## ADR-031 - Naliczanie obligacji i jawne braki danych

Czysty modul domenowy liczy TOS/COI/EDO od nominalu, zgodnie z listami emisyjnymi. Tryb wyplaty wynika z produktu i jest walidowany. Publiczne warunki konkretnej emisji i historyczne CPI sa oddzielnym cache, bez zmiany niezmiennych snapshotow uzytkownika. Pobieranie odbywa sie poza transakcjami; brak danych pozostawia niepelna wycene. Reczne wyceny dla aktualnej rewizji maja pierwszenstwo. Nalezne kupony sa oznaczone jako nalezne, bez potwierdzenia przelewu. Nowe pole trybu nie zmienia hashy idempotencji istniejacych zakupow.

## ADR-032 - Zarobione odsetki niezależne od wypłat

earned_interest to osobna informacja w pozycji, sumie portfela i podziale na klasy. Obejmuje kapitał odsetkowy pozostający w obligacjach i kupony, z wyłączeniem nominału i rabatu zakupowego. Zysk nadal wynika z wartości i paid_income; prezentacja earned_interest nie zmienia sum aktywów, wyniku ani wykresu. Brakujące kwoty pozostają null, a API podaje known_earned_interest jako jawnie częściową sumę. Ręczna wycena poniżej nominału nie pozwala ustalić zarobionych odsetek bez dodatkowych danych. Bez zmiany schematu i historii finansowej.

## ADR-033 - Szczegóły na żądanie

Rozdzielamy podstawowe kwoty od opisów pomocniczych przy użyciu wspólnego komponentu Disclosure. Każdy przycisk ma własny stan, aria-expanded, aria-controls i stabilny identyfikator useId. Treść jest domyślnie ukryta atrybutem hidden. Wyniki odświeżeń są oznaczane jako ostrzeżenia na podstawie odpowiedzi API; błędy pozostają na zewnątrz zwiniętej sekcji. Nie klasyfikujemy błędów na podstawie przeszukiwania tekstu komunikatu. Bez zmian reguł finansowych, API i migracji.

## ADR-034 - Wpłaty i obserwacje zamiast pozornej historii

Nie utożsamiamy kosztu zakupów z przelewami inwestora. Rejestr wpłat jest osobny, przypisany do istniejącego rachunku i właściciela z serwera; anulowanie błędu zachowuje kwotę, datę, powód i czas. Wykres faktycznej historii powstaje z obserwacji, które aplikacja rzeczywiście zapisała, bez kopiowania obecnego kursu wstecz. Przed wdrożeniem nie istniał rejestr wpłat ani pełna historia notowań, więc brakujące punkty pozostają jawne. Pobrane dane są buforowane przez dotychczasowe integracje; wykres nie inicjuje dodatkowego pobierania cen ani płatnego API.

Symulacja jest osobnym trybem obliczeń bez trwałych zmian portfela i bez automatycznego prognozowania rzeczywistych notowań. Obliczenia pieniężne są na backendzie, Numbers służą tylko do narysowania wykresu. Moduł nie ewidencjonuje wypłat z rachunku ani gotówki walutowej; druga linia jest wpłatami powiększonymi o wynik aktywów z podsumowania.

## ADR-035 - Szacunek podatku jako prezentacja wykresu

Opcjonalny podatek jest parametrem odczytu historii oraz symulacji, a nie trwałą operacją finansową. Stawka jest ręczna, bez automatycznej interpretacji rodzaju rachunku. Domyślny wynik pozostaje brutto. Szacowany podatek dotyczy dodatniego wyniku w groszach przy zakończeniu inwestycji w danym punkcie. Kapitał symulacji rośnie brutto, bez cyklicznego pobierania podatku. Model zachowuje dane brutto, nie zmienia wpłat ani obserwacji i nie traktuje braków jako zera. Całość liczy Decimal w domenie; frontend przekazuje wyłącznie parametry i rysuje wartości otrzymane z API.

## ADR-036 - Wycena niezależna od rejestru wpłat

Usuwamy blokadę uzależniającą pokazanie aktywów od wpłat. Dla pustego lub niepełnego rejestru używamy kosztu zakupów jako wyraźnie nazwanego odniesienia, bez wpisywania fikcyjnych przelewów. Wartość aktywów i procent wyniku dla bieżącego punktu odpowiadają podsumowaniu tego samego zestawu rachunków. Faktyczne wpłaty pozostają odrębnymi danymi; po ich uzupełnieniu wraca tryb sumy wpłat z wynikiem. Nie zgadujemy historycznych cen; rekonstruujemy jedynie koszt z istniejących transakcji i dostępnych kursów kosztowych. Bez migracji.

## ADR-037 - Rekonstrukcja wycen i podstawa symulacji

Odchodzimy od samego zbierania obserwacji od chwili instalacji. Dla okresow bez zapisanej obserwacji rekonstruujemy miesieczne punkty na podstawie zakupow istniejacych w danym dniu, niekorygowanych dziennych cen zamkniecia tego samego notowania, datowanych NBP i domenowych zasad obligacji. Dane pochodne nie trafiaja do account_observations; dzisiejszy punkt zawsze pochodzi z dashboardu. Zapisane obserwacje maja pierwszenstwo. Cena zamkniecia moze pochodzic z poprzedniej sesji, maksymalnie 7 dni wstecz; brak ceny pozostawia luke. Wystapienie podzialu jednostek blokuje historie notowania do wdrozenia operacji podzialow. Nie dopisujemy dywidend.

Migracja 0012 dodaje wylacznie cache historical_quotes i rezerwacje history_downloads. Pobranie obejmuje publiczny symbol i staly zakres 5 lat; prywatne rachunki i transakcje nie sa wysylane do Yahoo. Maksymalnie 2 notowania i 8 zadan dostawcow w partii, ponowienie Yahoo po 5 minutach, walidacja tokenu oraz wersji mapowania, HTTP poza transakcja. Frontend laczy najwyzej 30 partii po rozwinieciu wykresu, przerwanie przy bledzie lub braku postepu. Pozostale braki mozna uzupelnic recznie przyciskiem.

Widok procentowy oznacza laczny wynik wzgledem kosztu, zgodnie z dashboardem, bez annualizacji i bez deklarowania TWR/IRR. W symulacji wartosc poczatkowa pochodzi z serwerowego odczytu wybranego portfela oraz zakresu IKE/IKZE. Niepelna wycena blokuje ten tryb. Wynik historyczny nie staje sie roczna stopa prognozy. Manualny kapital pozostaje niezaleznym wariantem.

## ADR-038 - Kwoty na osi, procent w szczegolach punktu

Doprecyzowanie FT-027: os pionowa zawsze przedstawia PLN, pierwsza linia wplaty (lub jawnie oznaczony koszt nabycia przy niepelnym rejestrze), druga wartosc z wynikiem. Procent nie zastepuje linii kapitalu. Dymek prezentuje date i gotowe z API kwoty oraz gain_percent; nie wylicza stop frontendowo i nie interpoluje danych finansowych miedzy punktami. Wybierany jest najblizszy dostepny punkt datowany, braki pozostaja jawne. Identyczne zasady prezentacji dla historii, symulacji i szacunku podatku.

## ADR-039 - PPK jako dobrowolnie wlaczany agregat

Jedno laczne PPK na wlasciciela zapobiega wielokrotnemu przyznaniu jednorazowej wplaty powitalnej i doplat rocznych. Wspolny Account umozliwia przypisanie do grup portfeli, odrebne modele oddzielaja wynagrodzenia od instrumentow i rzeczywistych przelewow. Zapisane saldo jest wartoscia aktywow; szacunek finansowania sluzy odniesieniu kosztowemu, nie powieksza salda. Wybor include_ppk jest domyslnie wylaczony w API, a filtr IKE/IKZE nie moze objac PPK.

Zmiany pensji i przerwy obowiazuja od wskazanego miesiaca wplaty. Jeden przyjety dzien miesiaca wyznacza pierwsza wplata; nie zgadujemy listy plac ani rzeczywistej daty przelewu pracodawcy. Szacunki sa jawne, a doplaty mozna zastapic otrzymanymi datami. Bez danych o biezacej wartosci wedlug zrodla przyjmujemy proporcjonalny wzrost/spadek wszystkich zrodel, co nie jest gwarancja rzeczywistej kwoty zwrotu. Opcjonalne dane instytucji maja pierwszenstwo. Zwrot to tylko odczyt, nie modyfikuje portfela.


## ADR-040 - Odtwarzanie historii po późno zapisanych transakcjach

Rzeczywista data zakupu pozostaje źródłem daty posiadania aktywa. Jeśli zakup lub korekta został zapisany po wycenie dziennej, wcześniejszy snapshot od dnia transakcji nie jest już wiarygodny dla aktualnego rejestru i zastępujemy go wyliczonym punktem historii. Odtworzenie korzysta z istniejących danych historycznych; brak wyceny pozostaje jawny. Snapshoty w bazie są niezmienne i nie wymagamy migracji.


## ADR-041 - Symulacja historycznego zwrotu PPK jako podglad

Stopy dla trzech profili sa wyprowadzone z piecioletnich wynikow historycznych grup funduszy zdefiniowanej daty, a nie z deklarowanej prognozy. Konserwatywny koszyk to FZD 2020-2030, zbalansowany 2035-2045, agresywny 2050-2065. Annualizujemy skumulowany wynik kazdej grupy i usredniamy roczne wyniki w koszyku; wartosci referencyjne na 30.11.2026 to odpowiednio 6,8%, 11,5% i 13,4%.

Backend Decimal symuluje kazda date wyliczonej wplaty i doplaty osobno. Przy saldzie recznym stosuje stope od dnia salda i dolicza tylko pozniejsze wplaty, aby uniknac podwojnego zliczenia. Braki wynagrodzenia w tym okresie zwracaja null. Checkbox i wybrany profil nie sa trwale zapisywane, nie zmieniaja snapshotu, historii portfela ani symulacji zwrotu przed 60. rokiem zycia. To wariant edukacyjny, nie gwarantowany wynik funduszu.


## ADR-042 - Dokupienie jako nowa partia tego samego aktywa

Dokupienie nie tworzy drugiego instrumentu ani notowania. Interfejs dodaje nową operację zakupu dla bieżącego rachunku i notowania przez istniejący endpoint tworzenia zakupu; zapis zachowuje audyt utworzenia i idempotencję request_id. Wymagane są data, liczba jednostek i cena jednostki, prowizja domyślnie wynosi zero. Istniejące obliczenia agregujące wszystkie partie aktualizują koszt, średni koszt, wynik, historię zakupów i wykres; nie potrzeba migracji.
