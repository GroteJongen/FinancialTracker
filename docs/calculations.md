# Zasady obliczeń — wersja 1

## Zakres

Wyłącznie otwarte pozycje utworzone zakupami, bez sprzedaży, w EUR. Wynik jest niezrealizowany i nie obejmuje podatku, przyszłej prowizji sprzedaży ani kosztów przewalutowania. Parametry IKE nie zmieniają tych wzorów.

## Wzory

Dla zakupu i: ilość q_i, cena p_i, prowizja f_i. Dla ceny wyceny P:

- Liczba jednostek Q = suma(q_i).
- Koszt C = suma(q_i × p_i + f_i).
- Średni koszt jednostki = C / Q dla Q > 0.
- Wartość V = Q × P.
- Wynik G = V − C.
- Wynik procentowy R = G / C × 100 dla C > 0.

Gdy brak zakupów, ilość i koszt to zero, a średni koszt i procent to wartości niedostępne. Bez ceny V, G i R są niedostępne. FT-003 uwzględnia wszystkie zakupy danego notowania na rachunku i wymaga ceny co najmniej z dnia ostatniego zakupu. Jeżeli zapisana cena stała się wcześniejsza niż ostatni zakup, V, G i R są niedostępne (status outdated), a Q, C i średni koszt nadal wynikają ze wszystkich zakupów. Aktualizacja ceny przywraca wycenę. Daty przyszłe są odrzucane.

## Precyzja

Używaj Decimal z tekstu. Robocza precyzja obliczeń: co najmniej 38 cyfr, zwiększana dla sumowania dużej liczby zakupów, aby nie tracić cyfr iloczynów NUMERIC(18,8). Każda liczba wejściowa ma do 10 cyfr całkowitych i 8 ułamkowych. Nie zaokrąglaj pośrednio średniego kosztu przed liczeniem wyniku. Do prezentacji EUR zaokrąglaj do dwóch miejsc przez ROUND_HALF_UP; procent również do dwóch miejsc. Kwota i procent są liczone z wartości niezaokrąglonych. Ujemne zero prezentuj jako 0,00. To reguła prezentacji, nie uniwersalna reguła podatkowa ani obligacyjna.

## Przykłady odbioru

| Przypadek | Zakupy | Cena | Koszt | Wartość | Wynik | Wynik % |
|---|---|---|---|---|---|---|
| Prowizja | 10 × 100 + 2 EUR | 110 | 1002,00 | 1100,00 | 98,00 | 9,78% |
| Wiele zakupów | 10 × 100 + 2; 5 × 120 + 1 EUR | 110 | 1603,00 | 1650,00 | 47,00 | 2,93% |
| Strata | 10 × 100 + 2 EUR | 90 | 1002,00 | 900,00 | −102,00 | −10,18% |
| Ułamek | 0,125 × 100 + 0,10 EUR | 104 | 12,60 | 13,00 | 0,40 | 3,17% |
| Bez ceny | 10 × 100 + 2 EUR | brak | 1002,00 | brak | brak | brak |

Testuj też daty, odrzucanie ilości zerowej/ujemnej, niepoprawnej waluty i ujemnej prowizji. Sprawdź zaokrąglenia 1,005 → 1,01 oraz −1,005 → −1,01.

## IUSQ i dywidendy

Fundusz akumulujący nie tworzy w aplikacji osobnej wypłaty dywidendy na rachunek. W przyszłej integracji rozróżnij surowe ceny i serie skorygowane o zdarzenia. Podziały jednostek muszą zmieniać ilość zgodnie ze zdarzeniem; historyczne ceny skorygowane nie mogą bezpośrednio zastępować rzeczywistych kosztów transakcji.

## Rozszerzenie PLN

Koszt w PLN bazuje na rzeczywistym koszcie lub jawnie oznaczonym oszacowaniu. Bieżąca wartość w PLN korzysta z kursu wyceny z datą i źródłem. Nie przeliczaj historycznego kosztu dzisiejszym EUR/PLN. Kurs księgowy/podatkowy jest osobnym zagadnieniem.

## Obligacje — warunek rozpoczęcia

Najpierw pozyskaj list emisyjny konkretnej serii i tabele odsetkowe. Odwzoruj konwencje dni, granice okresów, stopy, kapitalizację lub wypłatę, zaokrąglenia i wcześniejszy wykup. Testy mają zawierać wartości z tabel oraz daty graniczne. Rozdziel wartość naliczoną, kwotę wykupu i prognozę. Nie wyliczaj przyszłych stóp jako znanych. Zasady rachunku/podatku ustal po potwierdzeniu rodzaju rachunku obligacji.

## FT-009 — Koszt zakupów obligacji

Koszt partii w PLN = całkowita liczba sztuk × rzeczywista cena jednej sztuki w PLN. Przykład syntetyczny: 10 × 99,90 = 999,00 PLN. To koszt, nie nominał, wycena, odsetki ani wynik. Nominału i cen wykupu nie wyprowadzamy z ceny zakupu. Typowe okresy 3/4/10 lat są metadanymi typu, bez harmonogramu lub wyliczania daty wykupu. Brakujące stopy są null; brak prognozy przyszłej inflacji i podatku. Szczegóły w bonds.md.

## FT-010 — Akcje w walucie notowania

Te same wzory kosztu, średniej, wartości i wyniku stosujemy osobno dla każdego rachunku/notowania akcji w PLN, EUR i USD. Przykład 10 × 100 + 2 prowizji przy cenie 110 daje koszt 1002, wartość 1100, wynik 98 i 9,78% w każdej z tych walut osobno. Waluta bazowa rachunku nie jest kursem przewalutowania. Nie sumujemy różnych walut, nie uwzględniamy dywidend, sprzedaży, splitów ani podatków.

## FT-011 — Suma portfela

Łączny wynik PLN = suma bieżących wartości PLN + skumulowane wypłacone odsetki brutto PLN − suma historycznych kosztów PLN. Walutowy koszt liczony jest dla każdej transakcji po historycznym kursie NBP; bieżąca wartość po aktualnym dostępnym kursie. To szacunek, bez rzeczywistego FX brokera i podatków. Przykład: koszt 175000, wartość 185000, wypłaty 0 daje wynik 10000 i 5,71%. Wartość 175000 i odsetki już wypłacone 10000 daje ten sam wynik, ale inny stan aktywów. Udziały bazują wyłącznie na wartości aktywów lub na koszcie, bez dopisywania wypłaconych kwot. Reguły braków i precyzji: portfolio.md.

## Odsetki obligacji FT-021

Koszt nabycia: liczba sztuk razy rzeczywista cena. Nominal: 100 PLN na sztuke. Wycena brutto i nalezne kupony sa liczone osobno; zysk = wycena + kupony - koszt. COI wyplaca roczne kupony, TOS i EDO kapitalizuja rocznie. Szczegoly ACT/ACT, zaokraglen i dat CPI oraz listy emisyjne: [obligacje](bonds.md#automatyczne-naliczanie-ft-021). Nie doliczamy ponownie skapitalizowanych odsetek do dochodu. Nie zgadujemy brakujacej marzy ani CPI.

## Zarobione odsetki FT-022

Odsetki zarobione = wartość obligacji + kupony za zakończone okresy - nominał (100 PLN razy liczba sztuk). Obejmują narosłe i skapitalizowane kwoty, niezależnie od wypłat. TOS/EDO mają dodatnią kwotę już w pierwszym okresie, jeśli odsetki zaokrąglone na sztukę przekroczą zero. Rabat przy nabyciu jest częścią wyniku inwestycji, ale nie odsetkami. Przykład: 10 sztuk po 99,90, wartość 1002,20 i brak kuponów oznacza 2,20 odsetek oraz 3,20 zysku.

earned_interest nie jest drugim dochodem dodawanym do wyniku ani osobnym aktywem na wykresie. paid_income zachowuje dotychczasową rolę w obliczaniu zysku. Suma zarobionych odsetek korzysta z tych samych filtrów portfela i rachunków. Niekompletna wycena daje null oraz osobną sumę znanych odsetek, bez udawania zera. Ręczna wycena ma pierwszeństwo; jeśli jej wartość wraz z kuponami jest niższa od nominału, nie da się z niej wyodrębnić odsetek i pole pozostaje nieznane. Pozostałe sumy portfela nadal korzystają z podanej wyceny.

## Wykres wpłat i wyniku FT-024

Wpłaty to rzeczywiste przelewy zapisane w PLN, niezależne od zakupów. Pierwsza linia jest ich narastającą sumą, również z okresu wcześniejszego niż wybrane okno. Druga linia = suma wpłat + zapisany wynik inwestycji, gdzie wynik = wartość aktywów + kupony - koszt. Pozostała część wpłat jest traktowana jako nieoprocentowana kwota PLN. Nie sumujemy drugi raz odsetek zarobionych ani skapitalizowanych. Przykład: wpłaty 2000, koszt 999, wartość aktywów 1002,20 => druga linia 2003,20, wynik 3,20. Odczyty NBP pozostają szacunkiem kosztu walutowego. Nie modelujemy wypłat ani zmian kursu niezainwestowanej gotówki walutowej.

Historia wymaga rzeczywistych obserwacji dla wszystkich aktywnych rachunków danego dnia. Brak pełnych wpłat uruchamia jawny tryb kosztu zakupów opisany w FT-026. Brakujące daty lub finansowanie pozostają null; istniejące ceny z dzisiaj nie zastępują starszych notowań. Jeden zapis dzienny jest zastępowany nowszą wyceną tego samego dnia. Korekty zakupów wpływają na następne obserwacje, nie przepisują dawnych zapisów. Zmiana składu grupy filtruje obserwacje bieżącego zestawu rachunków. Nowy moduł zaczyna gromadzić historię od wdrożenia; stare ceny nie są automatycznie pobierane ani wstecznie rekonstruowane.

Symulacja: miesięczny mnożnik f = (1 + r/100)^(1/12), V_0 = kapitał początkowy, V_m = V_(m-1) × f + miesięczna wpłata. Wpłata następuje na koniec kolejnego miesięcznego okresu. Wpłaty C_m = C_0 + m × miesięczna wpłata, wynik = V_m - C_m. Terminy liczymy kalendarzowo od daty startu, z obcięciem dnia do końca krótszego miesiąca. Stopa jest większa niż -100% i nie większa niż 100%; horyzont 1/3/5 lat. Zero i ujemne stopy są obsługiwane. Robocza precyzja 80 cyfr, bez zaokrąglania kapitału co miesiąc; dopiero prezentacja do grosza. Przykład: 1000 przy 15% rocznie, bez dopłat => 1150 po roku; przy -50% => 500. Wynik hipotetyczny brutto, bez opłat, podatku i inflacji.

## Opcjonalny podatek wykresu FT-025

Checkbox dotyczy wyłącznie wykresu w trybach Historia i Symulacja. Domyślnie wyłączony; przykładowa stawka 19% jest edytowalna w zakresie 0-100% i nie oznacza automatycznego doboru stawki ustawowej. Podstawa szacunku to dodatni wynik danego punktu wyrażony w groszach: G = zaokrąglony wynik brutto, T = zaokrąglij(max(G, 0) × stawka/100, 2, HALF_UP). Wartość po podatku = wartość brutto punktu w groszach - T; wynik po podatku = G - T. Wpłaty są niezmienne. Dla straty lub braku zysku T=0; dla braku wyceny T pozostaje null. 100% usuwa dodatni zysk, bez opodatkowania kapitału ani tworzenia straty.

Przykład: 1000 PLN, zysk 150 PLN, stawka 19% => podatek 28,50 PLN, wartość 1121,50 PLN i wynik 121,50 PLN. Dla stawki 12,5% podatek 18,75 PLN, wartość 1131,25 PLN. Symulacja nadal kapitalizuje brutto z roboczą precyzją 80 cyfr; oszacowanie podatku przy zakończeniu inwestycji w każdym punkcie nie jest odjęciem podatku co miesiąc lub rok. Nie zmieniamy kapitału używanego w kolejnych okresach.

Nie jest to rozliczenie podatkowe ani rekonstrukcja faktycznie pobranego podatku. Podana stawka dotyczy całego wybranego zestawu rachunków; nie stosujemy automatycznie zasad IKE/IKZE ani strat podatkowych z innych okresów. Oryginalne obserwacje, wpłaty i podsumowanie portfela pozostają brutto. API podaje gross_value, gross_gain, tax oraz value/gain dla wybranej prezentacji.

## Integracja wykresu z portfelem FT-026

Brak wpisanych przelewów nie oznacza braku aktywów. Przy pustym lub niepełnym rejestrze wpłat historia używa jawnej linii odniesienia Koszt zakupów. Aktualny punkt korzysta z zapisanej obserwacji kosztu i wartości aktywów, czyli z tych samych kwot co podsumowanie. Wartość drugiej linii w tym trybie jest wartością aktywów, bez dopisywania wypłaconych kuponów. Wynik = aktywa + kupony - koszt, a wynik procentowy = wynik / koszt × 100, tak jak w podsumowaniu. Dlatego przy wypłaconych kuponach odstęp między liniami sam w sobie nie obejmuje całego wyniku; wynik i procent są podane osobno.

Przykład regresji: koszt 43894 PLN, wartość 46825 PLN => wynik 2931 PLN i 6,68%, także bez rejestru wpłat. Opcjonalny szacunek podatku pomniejsza wartość i wynik na tych samych zasadach co wcześniej. Dane brutto są zachowane.

Koszt odniesienia dla dawnych dat pochodzi z rzeczywistych zakupów, prowizji i przechowywanych kursów NBP z dni zakupów. Brak kursu kosztowego daje null, nie zero. Na dniach z obserwacją pierwszeństwo ma koszt z tej obserwacji. Brak dawnych cen nadal jest przerwą w drugiej linii. Punkty sprzed rozpoczęcia inwestycji nie są liczone jako zebrane wyceny.

Po zapisaniu pełnych wpłat wszystkich aktywnych rachunków wykres korzysta z dotychczasowego trybu Wpłaty oraz Wpłaty + wynik; uwzględnia wtedy nieoprocentowaną resztę wpłat w PLN. Metadane capital_basis i capital odróżniają odniesienie kosztowe od rzeczywistych contributions. Nie tworzymy automatycznie wpisów przelewów.

## FT-027 - Historyczny procent i symulacja portfela

W kazdym punkcie historii ROI = (wartosc aktywow + nalezne kupony - koszt nabycia - opcjonalny szacunkowy podatek) / koszt nabycia * 100. Obliczamy z surowych sum Decimal, bez przedwczesnego zaokraglania. Koszt 0 lub niepelna wycena daje brak procentu. To laczny wynik od nabycia, nie stopa roczna. Widok PLN nadal odroznia koszt zakupow od prawdziwych wplat.

Rekonstrukcja sumuje jedynie zakupy z data <= punkt. Walutowy koszt zachowuje NBP dla dnia zakupu; wartosc korzysta z NBP dla dnia punktu, z poprzednia publikacja obslugiwana przez adapter. TOS kapitalizuje co rok; COI dolicza nalezne kupony do wyniku bez dodawania ich do wartosci aktywow; EDO kapitalizuje. COI/EDO wymagaja rzeczywistego CPI i marzy dla danego okresu. Obowiazuja pozostale reguly rozdzialu obligacji.

Symulacja Aktualny portfel rozpoczyna sie od biezacej wartosci aktywow, a nie kosztu ani przykladowych 10000 PLN. Dodatkowa miesieczna wplata domyslnie 0. Zalozona stopa roczna 15% pozostaje edytowalna. Pierwszy punkt symulacji oznacza nowy poczatek prognozy: przyszly zysk i opcjonalny podatek sa liczone wzgledem tej wartosci; historycznego zysku nie kapitalizujemy drugi raz.
