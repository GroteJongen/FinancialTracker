# Backlog

Statusy: Do ustalenia → Gotowe → W trakcie → Do sprawdzenia → Ukończone.
Zadanie zakończone oznacza kod, właściwe sprawdzenia, dokumentację i opis ograniczeń. Agent nie zmienia statusu na ukończone wyłącznie na podstawie wygenerowania kodu.

## FT-001 — Uruchamialny fundament

Status: Ukończone — zweryfikowane w CI. Lokalny start na Windows wymaga Docker Desktop; szczegóły w verification.md. Zależności: brak.

Zakres: lokalne Git (jeżeli brak), frontend React/TypeScript/Vite, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Docker Compose, .env.example, .gitignore i automatyczne kontrole. Początkowy model Owner oraz Account z właścicielem i typem rachunku. Dane demonstracyjne tworzone idempotentnie jawną komendą. Testowa baza oddzielona od użytkowej.

Kryteria:

- Compose buduje i uruchamia aplikację; porty dostępne lokalnie.
- Frontend po polsku potwierdza komunikację z backendem.
- Endpoint gotowości sprawdza połączenie z bazą, zwraca 503 przy jej niedostępności i nie ujawnia sekretów.
- Migracja od pustej bazy działa, dane przetrwają zwykły restart kontenerów.
- Kontrole obejmują pytest, typy TypeScript, lint i build; workflow CI wykonuje je na danych syntetycznych.
- README zawiera rzeczywiście sprawdzone komendy instalacji, migracji, startu, zatrzymania i testów. Niewykonane kontrole są wyraźnie oznaczone.
- Nie ma jeszcze pobierania kursów, płatności ani pozornego formularza logowania.

## FT-002 — Instrument i historia zakupów

Status: Ukończone — 38 testów backendu oraz testy przeglądarkowe i trwałości w CI zaliczone. Zależności: FT-001 zakończone. Szczegóły w verification.md.

Dodaj Instrument, Listing, zakup i ślad korekty. Skonfiguruj IUSQ na Xetra, EUR. Formularz i historia po polsku. Obsłuż walidację, jednostki ułamkowe, wiele zakupów i przypisanie do rachunku. Testy API i PostgreSQL obejmują zapis, korektę i odmowę dostępu do obcego rachunku. Żądanie nie wybiera właściciela. Ponowne uruchomienie nie duplikuje instrumentu ani danych demonstracyjnych.

## FT-003 — Ręczna wycena i wynik

Status: Ukończone — 73 testy backendu, 12 testów przeglądarkowych i trwałość ceny po restarcie potwierdzone w CI. Zależności: FT-002 zakończone. Szczegóły w verification.md.

Wprowadź PriceObservation, czyste funkcje obliczeń i podsumowanie. Wszystkie przykłady calculations.md przechodzą. API przekazuje wartości dziesiętne jako tekst. Brak ceny nie jest zerem. Zapisuj datę i źródło, obsłuż granice dat. Wynik po korekcie zakupu jest przeliczany.

## FT-004 — Odbiór pierwszej wersji

Status: Gotowe. Zależności: FT-003 zakończone.

Playwright: zakup 10 × 100 + 2 EUR, cena 110 EUR, wynik 98 EUR; odświeżenie strony zachowuje dane. Sprawdź niedostępną wycenę, korektę oraz jednostki ułamkowe. Przygotuj i sprawdź procedurę kopii i odtworzenia lokalnej bazy w oddzielnej bazie. Zaktualizuj dokumentację i listę znanych ograniczeń. Pierwsza wersja wymaga FT-001 do FT-004.

## FT-005 — Automatyczne ceny IUSQ

Status: Ukonczone - 196 testow backendu, 29 testow przegladarkowych, migracja i trwalosc cache potwierdzone w CI. Rzeczywisty odczyt Yahoo IUSQ.DE / XETR / EUR zaliczony osobno. Priorytet uzytkownika; szczegoly w yahoo.md i verification.md.

Zweryfikuj pobieranie IUSQ.DE i warunki użycia. Adapter, symbol dostawcy, dzienne kursy, identyfikacja zamkniętej sesji, timeout i brak duplikatów. Przycisk odświeżenia, data/źródło i zachowanie ostatniej ceny podczas awarii. Cena ręczna i automatyczna mają jawny priorytet ustalony przed implementacją. Testy bez sieci oraz osobny test rzeczywistej integracji.

## FT-006 — PLN

Status: Częściowo wdrożone w FT-011: dashboard PLN i kursy NBP. Pozostaje rzeczywisty koszt FX brokera oraz ewentualne rozszerzenie indywidualnych widoków.

NBP API, historyczny koszt i aktualna wycena według calculations.md. Ustal zachowanie w dni bez tabeli i oznaczenie szacunków. Nie implementuj rozliczeń podatkowych przy okazji wyceny.

## FT-007 — TOS

Status: Naliczanie brutto i kapitalizacja wdrozone w FT-021 wedlug listu emisyjnego. Pozostaje rozliczenie przedterminowego wykupu i szersza zgodnosc z tabelami poszczegolnych emisji.

Parametry emisji, zakup, harmonogram kapitalizacji, wycena i testy zgodności z oficjalnymi tabelami. Reguły zaokrągleń i wcześniejszy wykup wymagają weryfikacji źródłowej.

## FT-008 — COI i EDO

Status: Naliczanie brutto z historyczna inflacja, marza emisji, kuponami COI i kapitalizacja EDO wdrozone w FT-021. Prognozy, oplaty i rozliczenie przedterminowego wykupu pozostaja poza zakresem.

Oddziel wypłaty COI od kapitalizacji EDO. Dodaj znane stopy dla okresów i osobne założenia prognozy. Zweryfikuj daty graniczne i zgodność z tabelami.

## Dalszy backlog

Eksport/import, sprzedaż i rozliczenie partii, dywidendy wypłacane, podziały jednostek, transfery, kolejne klasy aktywów, rzeczywiste logowanie i wdrożenie sieciowe. Każde wymaga własnego opisu i kryteriów. Abonamenty i komercjalizacja nie są bieżącym zakresem.

## FT-009 — Ewidencja zakupów obligacji

Status: Ukończone — 105 testów backendu, 16 testów przeglądarkowych oraz migracje i trwałość Compose potwierdzone w CI. Priorytet nadany przez użytkownika przed FT-004–FT-008.

Zakres: tworzenie rachunków PLN zwykły/IKE/IKZE, zakupy TOS/COI/EDO, niezmienne wersje parametrów emisji, koszt zakupu Decimal, korekty z audytem, izolacja właścicieli, idempotencja, migracja 0004, formularz i testy. Szczegóły w bonds.md. Nie obejmuje silnika odsetek ani zasad podatkowych; FT-007 i FT-008 pozostają osobnymi zadaniami wymagającymi dokumentów źródłowych.

## FT-010 — Dodawanie i podgląd akcji

Status: Ukończone — 127 testów backendu, 21 testów przeglądarkowych oraz migracje i trwałość Compose potwierdzone w CI. Priorytet nadany przez użytkownika.

Pusty, prywatny katalog akcji, ręczna rejestracja spółki/notowania, rachunki zwykłe/IKE/IKZE, zakupy i korekty, ręczna wycena, koszt i wynik w walucie notowania PLN/EUR/USD. Migracja 0005, izolacja właścicieli, idempotencja oraz regresja ETF i obligacji. Automatyczne kursy, FX, dywidendy i sprzedaż pozostają osobnymi zadaniami. Patrz stocks.md.

## FT-011 — Dashboard całego portfela

Status: Ukończone — 161 testów backendu, 26 testów przeglądarkowych, migracje i trwałość Compose potwierdzone w CI. Priorytet użytkownika.

Agregacja obligacji, ETF i akcji w PLN, koszt i wynik, ręczne wyceny obligacji i wypłacone odsetki, filtry zwykłe/IKE/IKZE/razem, wykres wartości lub kosztu, kursy NBP bieżące i historyczne, ochrona przed brakami i podwójnym liczeniem. Migracja 0006 i testy. Nie wdraża automatycznego naliczania odsetek z listów emisyjnych ani gotówki. Patrz portfolio.md.

## FT-012 - Publikacja obrazow GHCR i reczne aktualizacje

Status: Ukonczone - konfiguracja i skrypt zweryfikowane w CI, 161 testow backendu i 26 przegladarkowych. Sprawdzone lokalnie PowerShell 5.1 i 7. Pierwsza publikacja GHCR po merge do main; nie wykonano jej z galezi. Bez harmonogramu lokalnego.

Publikacja po zielonym CI main, ograniczone packages:write tylko dla publikatora, wspolny tag SHA frontend/backend/migracje, osobny Compose bez build, zachowanie lokalnych portow i wolumenu. Reczne pobranie/uruchomienie z walidacja wersji i przerwaniem po nieudanej migracji. PR-y sprawdzaja obrazy bez publikowania. Dokumentacja, kontrola Compose, PowerShell 5.1/7 i sprawdzenie przejscia z lokalnych obrazow na prebuilt na danych syntetycznych. Pierwszy rzeczywisty push GHCR wymaga scalenia do main. Szczegoly: ghcr.md.

## FT-013 - Widoczny kurs jednostki IUSQ

Status: Ukonczone - 196 testow backendu i 29 testow przegladarkowych zaliczone w CI. Osobny kafelek w wycenie ETF i kolumna w dashboardzie, cena z wybranego zrodla w EUR, zachowane daty i oznaczenia braku/nieaktualnosci. Cena jednostkowa rozdzielona od kosztu sredniego i wartosci pakietu. Bez zmiany obliczen, pobierania kursow i schematu bazy.

## FT-014 - Wlasne portfele i rozne aktywa

Status: Ukonczone - 200 testow backendu i 31 przegladarkowych zaliczone w CI. Grupy rachunkow z filtrami IKE/IKZE, wspolna tabela o szesciu kolumnach, prywatny katalog roznych ETF/akcji/REIT oraz istniejace obligacje. Podsumowanie wybranego portfela u gory, operacje i katalog w rozwijanej sekcji, wycena zalezy od wybranego instrumentu. Migracja 0008 zachowuje stare dane. Szczegoly: portfolios.md.

## FT-015 - Automatyczne kursy NBP przy otwarciu

Status: Ukończone - 202 testy backendu i 34 przeglądarkowe zaliczone w CI. Pobranie aktualnych i brakujących historycznych kursów po otwarciu strony, partie bez ponownego pobierania wypełnionych dat, zachowanie znanych kwot i wyniku w walucie instrumentu przy awarii. Bez migracji bazy.

## FT-016 - Obligacje w formularzu Dodaj instrument

Status: Ukończone - 202 testy backendu i 35 przeglądarkowych zaliczone w CI. Wybór Obligacje przełącza formularz na istniejącą ewidencję TOS/COI/EDO z rachunkiem, parametrami emisji i zakupem. Jedno miejsce dodawania, bez zagnieżdżania formularzy i duplikowania pól. Zachowana walidacja, korekty i historia. Bez zmian API i migracji.

## FT-017 - Rachunek wymagany przy dodaniu instrumentu

Status: Ukończone - 207 testów backendu i 38 przeglądarkowych zaliczone w CI. Wybór istniejącego rachunku, walidacja właściciela i typu na serwerze, trwałe przypisania katalogu bez fikcyjnych zakupów. Brak rachunków prowadzi do utworzenia rachunku przed wprowadzeniem instrumentu. Migracja 0009 zachowuje operacje i odczytuje ich dotychczasowe przypisania.

## FT-018 - Usunięcie osobnych operacji ETF EUR

Status: Ukończone - 208 testów backendu i 39 przeglądarkowych zaliczone w CI. Jeden widok Instrumenty dla ETF, akcji i REIT, z historią cen i zakupów oraz korektami. Usunięte komponenty Purchases i Valuation ograniczone do EUR, wspólne API i audyt w shared. Wycena backendu wymaga jawnego listing_id, bez domyślnego IUSQ. Bez zmian schematu i usuwania danych.

## FT-019 - Wyłącznie historia zakupów instrumentu

Status: Ukończone - 208 testów backendu i 35 przeglądarkowych zaliczone w CI. Usunięcie całego panelu Pozycja i formularzy ceny oraz nowego zakupu. Pozostaje historia zakupów, korekta wybranego wpisu i audyt. Bez pobierania wyceny przez historię, bez zmian backendu i usuwania danych.

## FT-020 - Zintegrowana historia, wyszukiwanie i sortowanie

Status: Ukonczone - 230 testow backendu i 39 przegladarkowych zaliczone w CI. Jedna karta historii z wyborem instrumentu i rachunku, bez powtórzonego opisu instrumentu. Wyszukiwanie w bieżącej historii, licznik wyników i sortowanie daty zakupu w obu kierunkach. Zachowane korekty i audyt; bez zmian backendu.

## FT-021 - Rzeczywiste odsetki obligacji i pełny koszt zakupu

Status: Ukonczone - 230 testow backendu i 39 przegladarkowych zaliczone w CI. TOS/COI/EDO z naliczaniem brutto, roczną kapitalizacją lub należnymi kuponami, marżą konkretnej serii i historyczną inflacją GUS. Cache publicznych danych w migracji 0010; ręczne wyceny zachowane. Koszt historii akcji/ETF/REIT obejmuje jednostki × cenę + prowizję i jest liczony przez backend Decimal. NBP służy tylko przeliczeniu walut.

## FT-022 - Wszystkie zarobione odsetki

Status: Ukonczone - 236 testow backendu i 39 przegladarkowych zaliczone w CI. Kafelek Odsetki zarobione pokazuje narosłe i skapitalizowane odsetki oraz należne kupony, także przed pierwszą wypłatą TOS/COI/EDO. Osobne pole earned_interest w API jest informacją, bez ponownego dodawania do wyniku i wykresu. Kwota podlega filtrom portfela i IKE/IKZE. Rabat zakupowy nie jest odsetkami. Braki pozostają jawne; dane i wypłaty są zachowane, bez migracji.

## FT-023 - Zwijane informacje w portfelu

Status: Ukonczone - 41 testow przegladarkowych oraz TypeScript/ESLint/build zaliczone w CI. Opisy zasad, źródeł i udanych odświeżeń pod przyciskiem Informacje o wycenie. Metadane pozycji, średni koszt, daty notowania i pobrania, naliczanie odsetek oraz ręczna wycena obligacji pod osobnym przyciskiem Szczegóły. Domyślnie zwinięte, sterowanie myszą i klawiaturą, aria-expanded i aria-controls. Główne kolumny, kwoty i ostrzeżenia pozostają widoczne. Bez zmian backendu i danych.

## FT-024 - Wykres wpłat, wyniku i symulacja

Status: Ukonczone - 255 testow backendu i 43 przegladarkowe zaliczone w CI. Domyślnie zwinięty wykres dwóch linii, historia i osobna symulacja, okresy 1/3/5 lat. Jawny rejestr rzeczywistych wpłat PLN na istniejące rachunki z idempotencją i audytowalnym anulowaniem błędów. Dzienna historia wycen zapisywana przy odświeżaniu portfela, filtry portfela/IKE/IKZE. Decimal na backendzie, hipotetyczna stopa roczna z miesięczną kapitalizacją i wpłatami. Migracja 0011 zachowuje istniejące aktywa. Brak rekonstrukcji starych kursów z obecnej ceny, brak pozornej historii.

## FT-025 - Opcjonalny podatek na wykresie

Status: Ukonczone - 267 testow backendu i 45 przegladarkowych zaliczone w CI. Checkbox Uwzględnij podatek od zysku, domyślnie wyłączony, z ręcznie definiowaną stawką 0-100%. Oba tryby wykresu liczą szacunek tylko od dodatniego wyniku, bez zmiany linii wpłat. Osobne pola brutto i kwota podatku, zachowanie braków danych, cofnięcie do brutto po odznaczeniu. Bez zmiany obserwacji i rejestru wpłat. Rozszerzenie otwartego PR #19.

## FT-026 - Wykres zgodny z istniejącym portfelem

Status: Ukonczone - 273 testy backendu i 46 przegladarkowych zaliczone w CI. Brak ręcznych wpłat nie blokuje wyceny. Gdy rejestr jest niepełny, pierwsza linia jest jawnie Kosztem zakupów, druga Wartością aktywów zgodną z podsumowaniem. Procent wyniku pochodzi z tych samych wartości i kosztu, także z kuponami. Koszt dawnych zakupów wynika z zapisanych transakcji i kursów NBP; brakujących wycen nie odtwarzamy. Żadne wpłaty nie są dopisywane do bazy.

## FT-027 - Historyczna stopa zwrotu i symulacja aktualnego portfela

Status: Implementacja gotowa do przegladu w PR.

Historia ma domyslny widok procentowego wyniku od nabycia i alternatywny widok PLN. Uzupelnia miesieczne wyceny z dziennych cen zamkniecia Yahoo, historycznych NBP i rzeczywistych regul TOS/COI/EDO. Zapisane obserwacje maja pierwszenstwo. Braki nie sa interpolowane z dzisiejszej ceny. Symulacja domyslnie bazuje na biezacej wartosci wybranej grupy i filtra rachunkow, dodatkowa wplata wynosi 0. Wlasny kapital pozostaje opcja.

Kryteria: zgodny biezacy wynik i procent z dashboardem, krzywa miesieczna obligacji, brak przyszlych cen w przeszlosci, rzeczywiste CPI/kapitalizacja, walidacja wlasciciela i pelnosci wyceny, przejscie miedzy widokami, zachowany szacunek podatku i zwijanie wykresu.

## FT-028 - Kwotowa os wykresu i szczegoly punktu

Status: Implementacja gotowa do przegladu w PR.

Historia i symulacja zawsze pokazuja kwoty PLN oraz dwie rzeczywiste serie kapitalu i wartosci; usunieto przelacznik osi procentowej. Dymek po najechaniu, dotknieciu lub wyborze klawiatura pokazuje dokladna date, obie kwoty oraz zysk/strate w PLN i procentach. Zachowane filtry, podatek, symulacja i jawny koszt zakupow zamiast fikcyjnych wplat przy niepelnym rejestrze. Bez zmian backendu, migracji i obliczen finansowych.

## FT-029 - PPK, historia pensji i przerw

Status: Implementacja, weryfikacja w CI.

Osobna sekcja PPK obok rachunkow, reczne saldo z data, historia pensji i stawek z przerwami oraz wznowieniami. Wplaty pracownika i pracodawcy oraz doplaty panstwa liczone osobno; nie dodajemy ich do recznego salda. Opt-in do sum/diagramu/historii/symulacji portfela, domyslnie false i serwerowo wlascicielskie. Wlasne portfele moga grupowac PPK, filtry IKE/IKZE go wykluczaja. Symulacja zwrotu przed 60 lat oddziela ZUS, zwrot panstwu i szacunkowy podatek. Bez rzeczywistego zlecania zwrotu.

Kryteria: zmiany pensji, przerwy i wznowienia liczone wedlug okresow; bonus raz i nie przed terminem; obnizona wplata i roczne progi; brak podwojenia salda; checkbox spina sumy i wykres; historia nie cofa dzisiejszego salda w przeszlosc; brak danych nie daje fikcyjnego wyniku; idempotencja, audyt i izolacja wlascicieli.


## FT-031 - Symulacja potencjalnego zwrotu PPK

Status: Implementacja w PR.

Dodaje domyslnie wylaczony checkbox w panelu PPK i profil agresywny/zbalansowany/konserwatywny. Profile mapuja grupy FZD zalezne od daty docelowej i korzystaja z annualizowanych srednich wynikow piecioletnich. Backend liczy wynik Decimal na podstawie datowanych wplat, doplat panstwa i — jesli zapisano saldo z instytucji — salda od dnia jego wyceny. Symulacja jest tylko podgladem i nie zmienia zapisanego salda, wykresu ani zwrotu przed 60. rokiem zycia.

## FT-030 - Historia zgodna z zakupami z datą wsteczną

Status: Ukończone — CI zaliczyło 304 testy backendu, 50 testów przeglądarkowych, typy, lint, formatowanie, build, migracje i testy Compose.

Gdy zakup lub korekta zostanie dodana po zapisanej dziennej wycenie, punkt wyceny z dnia transakcji lub późniejszy staje się nieaktualny i powinien zostać odtworzony z aktualnego rejestru. Zachowujemy rzeczywistą datę zakupu i nie zmieniamy danych obserwacji w bazie. Dotyczy zakupów instrumentów, obligacji oraz wpłat. Regresja sprawdza, że późno wprowadzona obligacja z wcześniejszą datą jest widoczna w historii, a punkt nie korzysta ze snapshotu sprzed zakupu. Brak danych historycznych pozostaje jawny. Bez migracji.


## FT-032 - Dokupienie posiadanego aktywa

Status: Implementacja w PR.

Dodaj działanie „Dokup” przy istniejącym zakupie instrumentu. Formularz zapisuje nową partię dla tego samego rachunku i notowania, wymagając daty, liczby jednostek i ceny jednostki, z prowizją domyślną 0. Historia, koszt, średnia cena, wynik i wykres korzystają z istniejącego rejestru zakupów. Zachowujemy obsługę ponowienia bez tworzenia duplikatu. Bez zmian modelu bazy i migracji.
