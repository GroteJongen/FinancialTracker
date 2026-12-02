# PPK — FT-029

Reguly zweryfikowano 2026-11-29. Modul przechowuje laczne PPK jednej osoby, a nie wycene instrumentu gieldowego. Wynagrodzenia nie sa wysylane do dostawcow danych.

## Saldo i historia wynagrodzenia

Saldo wpisane z instytucji jest reczne, datowane i niezmienne po zapisie. Gdy pensja i historia wplat sa kompletne, system zapisuje tez osobno biezace saldo szacunkowe wyliczone jako wplaty pracownika, pracodawcy i doplaty panstwa. To saldo bazowe nie obejmuje wyniku inwestycyjnego. Przelacznik uwzgledniania PPK w portfelu i na wykresie jest aktywny, gdy znamy saldo z instytucji albo kompletne dane pozwalaja zapisac saldo szacunkowe. Korekta to kolejny zapis, najnowszy w danym dniu ma pierwszenstwo. Wplaty wyliczamy osobno z poczatkowej pensji i zmian obowiazujacych od pierwszego dnia wskazanego miesiaca. Przerwa wstrzymuje wplaty; kolejna zmiana moze je wznowic. Jeden transfer miesieczny przypada na dzien wynikajacy z daty pierwszej wplaty, z ograniczeniem do ostatniego dnia krotszego miesiaca. To jawne zalozenie kalendarza przelewow, nie odtworzenie listy plac. Dodatki do pensji i opoznienia mozna odzwierciedlic zmianami lub podac rzeczywiste sumy z instytucji.

Wplaty pracownika i pracodawcy sa osobno zaokraglane do groszy. Podstawowa stawka pracownika wynosi od 0,5% do 2%, dodatkowa od 0% do 2%, pracodawcy lacznie od 1,5% do 4%. Do oceny obnizonej wplaty sluzy wynagrodzenie z tego PPK oraz pole pozostalego wynagrodzenia. Samo saldo bez pensji jest dozwolone: wartosc jest znana, koszt i wynik pozostaja nieznane.

Wspolne podsumowanie domyslnie pomija PPK. Dopiero include_ppk=true uwzglednia je w wartosci, alokacji, historii i podstawie symulacji. Pozostale filtry nadal dzialaja: PPK nie jest IKE, IKZE ani zwyklym rachunkiem. Wlasna grupa musi zawierac rachunek PPK. Jedno konto jest liczone raz. Wplaty i doplaty sa juz zawarte we wpisanym saldzie, nie doliczamy ich ponownie. Koszt PPK to calosc finansowania, nie tylko potracenia z pensji; zysk inwestycyjny jest roznica salda i finansowania. Ostatnie saldo moze byc starsze niz dzien odczytu — data jest widoczna. Historia nie cofa dzisiejszego salda wstecz ani nie udaje kursow funduszu. Przy braku salda z instytucji wykres pokazuje szacowane wplaty bez zysku inwestycyjnego.

## Symulacja potencjalnego wyniku inwestycyjnego

Osobny, domyslnie wylaczony checkbox w panelu PPK pokazuje symulacje zysku, nie zmienia zapisanej wartosci salda ani wykresu portfela. Wybiera sie jeden z trzech profili opartych o grupy funduszy zdefiniowanej daty (FZD): konserwatywny — FZD 2020/2025/2030, zbalansowany — FZD 2035/2040/2045, agresywny — FZD 2050/2055/2060/2065. To przyblizenie profilu wieku, a nie deklaracja o faktycznym funduszu uczestnika.

Stopy sa annualizowanymi srednimi z piecioletnich skumulowanych wynikow grup PPK opublikowanych przez Analizy Online/Bankier wedlug stanu na 30.11.2026: 6,80%, 11,50% i 13,40% rocznie. W kazdym profilu najpierw annualizujemy wynik kazdej grupy docelowej, potem usredniamy grupy w koszyku i zaokraglamy stope do 0,1 p.p. Sa to dane historyczne, nie prognoza ani gwarancja. Ryzyko FZD zwykle spada w miare zblizania sie do 60. roku zycia, a stopy z ostatnich pieciu lat moga nie powtorzyc sie.

Kazda miesieczna wplate pracownika i pracodawcy oraz doplate panstwa modelujemy od jej daty, z kapitalizacja miesieczna: f=(1+r/100)^(1/12). W wariancie bez salda z instytucji symulacja zaczyna sie od pierwszej wyliczonej wplaty. Jesli zapisano saldo reczne, jest ono kapitalem poczatkowym na swojej dacie; starszych wplat i doplat nie dodajemy do niego ponownie, a modelujemy tylko jego wzrost oraz znane wplaty po tej dacie. Nieznana pensja w symulowanym okresie daje brak wyniku zamiast zera. Obliczenie odbywa sie w backendzie Decimal, do groszy zaokraglamy dopiero wynik prezentacyjny. Symulacja nie modyfikuje salda, nie jest uzywana w glownym portfelu ani w symulacji zwrotu przed 60. rokiem zycia.

## Doplaty

Wariant szacowany zaklada brak wczesniejszych zwrotow/transferow, jedna laczna historie PPK oraz brak rozpoczecia wyplat emerytalnych. Powitalne 250 PLN jest jednokrotne. Warunkiem sa trzy pelne miesiace kalendarzowe uczestnictwa i co najmniej trzy miesiace z dodatnia wplata pracownika. Model przyjmuje ostatni termin ewidencji: 45 dni po zakonczeniu kwartalu spelnienia warunkow. Nie traktuje trzech dowolnych dat przelewow jako trzech pelnych miesiecy uczestnictwa.

Doplata roczna 240 PLN wymaga odpowiedniej sumy wplat pracownika i pracodawcy w danym roku. Prog to 3,5% szesciokrotnosci minimalnego wynagrodzenia z poczatku danego roku. Przy obnizonej podstawowej stawce pracownika stosujemy 25% progu, zaokraglone do groszy. Przekroczenie 120% miesiecznego minimum ze wszystkich wynagrodzen przy obnizonej stawce wyklucza szacowana doplate za ten rok. Przerwy i zmiany pensji uwzgledniamy osobno. Nie przyznajemy doplaty za nieznany rok ani przy niepelnych danych o wpłatach w danym roku.

| Rok | Minimum do rocznego progu (PLN) | Prog zwykly (PLN) |
| --- | ---: | ---: |
| 2019 | 2250 | 472,50 |
| 2020 | 2600 | 546,00 |
| 2021 | 2800 | 588,00 |
| 2022 | 3010 | 632,10 |
| 2023 | 3490 | 732,90 |
| 2024 | 4242 | 890,82 |
| 2025 | 4666 | 979,86 |
| 2026 | 4806 | 1009,26 |

Dla miesiecznego limitu obnizonej wplaty uwzgledniamy takze minimum z lipca 2023 (3600 PLN) i lipca 2024 (4300 PLN). Doplata za rok jest w modelu ksiegowana 15 kwietnia nastepnego roku, nie na poczatku roku oszczedzania. Wczesniejsze rzeczywiste terminy oraz brak doplaty mimo prognozy mozna zapisac w wariancie Tylko otrzymane doplaty. Raz otrzymana powitalna na innym koncie nie przysluguje ponownie. Gdy rozpoczeto wyplaty po 60 lat, wariant automatycznych doplat jest zachowawczy; otrzymane wczesniej doplaty nalezy potwierdzic rzeczywistymi datami.

## Symulacja pelnego zwrotu przed 60 lat

To obliczenie hipotetyczne, bez zlecania przelewu i bez zmiany salda. Przy braku podanego rozbicia instytucji obecne saldo dzielimy proporcjonalnie do lacznych wplat pracownika, pracodawcy i panstwa. Ten sam procentowy wynik wszystkich zrodel jest zalozeniem; rzeczywiste daty nabycia jednostek moga dac inny wynik. Mozna podac rzeczywiste sumy finansowania i biezace skladowe salda pracodawcy oraz panstwa, a czesc pracownika jest reszta.

Do ZUS trafia 30% biezacej czesci pracodawcy, wraz z przypadajacym na nia wynikiem. Czesc panstwowa wraz z wynikiem wraca do panstwa. Dla pozostalej czesci obliczamy dodatnia roznice wzgledem kosztu wlasnych jednostek i 70% kosztu jednostek pracodawcy; szacowany podatek to 19% tej roznicy. Strata nie powoduje ujemnego podatku. Wynik netto oraz pozostale trzy czesci sumuja sie do podanego salda. Kwoty symulacji zaokraglamy do groszy; ostateczny podatek, koszty jednostek i rozliczenie ustala instytucja. Nie uwzgledniamy PIT od wplat pracodawcy potraconego wczesniej z pensji, szczegolnych wyplat zdrowotnych/mieszkaniowych ani rozliczania transferow i wczesniejszych zwrotow z samych zalozen pensji. Tych sytuacji nie nalezy traktowac jak prostej historii regularnych wplat.

Ogolny checkbox podatku na wykresie pozostaje hipotetycznym szacunkiem od zysku wybranych aktywow; nie uruchamia tej symulacji zwrotu PPK ani nie odejmuje jej potracen od wartosci brutto portfela.

## Zrodla pierwotne

- [Bankier / Analizy Online: srednie stopy zwrotu grup PPK](https://www.bankier.pl/ppk/srednie-stopy-zwrotu) — dane uzyte dla symulacji, stan 30.11.2026
- [PFR: jak zmienia sie polityka FZD wraz z wiekiem](https://www.mojeppk.pl/poznaj-ppk)
- [PFR: potracenia przy zwrocie](https://www.mojeppk.pl/faq/pracownik/dysponowanie-srodkami_jakich-pomniejszen-i-w-jakiej-kolejnosco-dokonuje-sie-w-przypadku-zwrotu-srodkow.html)
- [PFR: warunki doplat](https://www.mojeppk.pl/faq/pracodawca/doplaty-od-panstwa_czy-trzeba-spelnic-jakies-watunki-aby-otrzymac-doplaty-od-panstwa.html)
- [PFR: termin doplaty rocznej](https://www.mojeppk.pl/faq/pracodawca/doplaty-od-panstwa_kiedy-na-rachunek-uczestnika-zostanie-przekazana-doplata-roczna.html)
- [PFR: slownik, termin powitalnej](https://www.mojeppk.pl/slownik.html)
- [PFR: prog za 2020](https://www.mojeppk.pl/aktualnosci/PFR_przekazal_kolejne_doplaty_roczne_dla_uczestnikow_PPK.html)
- [PFR: prog za 2021](https://www.mojeppk.pl/aktualnosci/roczne-doplaty-dla-uczestnikow-ppk.html)
- [PFR: prog za 2022](https://www.mojeppk.pl/aktualnosci/wplata_uprawniajaca_do_doplaty_rocznej_2022.html)
- [PFR: prog za 2023](https://www.mojeppk.pl/aktualnosci/doplata_roczna_2023.html)
- [PFR: prog za 2024](https://www.mojeppk.pl/aktualnosci/doplaty_roczne_za_2024_rok.html)
- [PFR: prog za 2025](https://www.mojeppk.pl/aktualnosci/doplaty-roczne-PPK-za-2025.html)
- [PFR: minimum w 2026](https://www.mojeppk.pl/aktualnosci/Nowy_limit_w_PPK_od_2026.html)
- [PFR: zmiana minimum w lipcu 2023](https://www.mojeppk.pl/aktualnosci/1-lipiec-wzrost-minimalnej-2023.html)
- [PFR: zmiana minimum w lipcu 2024](https://www.mojeppk.pl/aktualnosci/od-1-lipca-wzrasta-minimalne-wynagrodzenie-0624.html)
- [MF, interpretacja dotyczaca podstawy podatku](https://eureka.mf.gov.pl/informacje/podglad/626102)
