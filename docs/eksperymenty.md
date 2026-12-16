# Eksperymenty i weryfikacja hipotez

Kod: `src/eksperymenty.py`
Wyniki: `reports/eksperymenty/`
Tracker (W&B): `https://forge.coreweave.com/wandb/ania_c-university-of-economics-in-katowice/zpa-biegnij-warszawo?nw=nwuserania_c`

## 1. W skrócie

Po raporcie midterm wiemy, że "pomnóż czas z 5 km razy dwa" myli się średnio o ok. 1,5 minuty, a nasze modele są od tego lepsze tylko o 1-3 sekundy. Przy tak małych różnicach jeden podział 80/20 nie pozwala stwierdzić, co faktycznie działa, a co jest wynikiem szczęśliwego losowania. Dlatego więc zdecydowałyśmy się wykonać poniższe eksperymenty.

## 2. Check-in

| Pytanie | Nasza odpowiedź |
| :--- | :--- |
| Co testuję / jakie warianty porównuję? | Cztery pary wariantów (E1-E4): zestaw cech (x2), rodzina modelu (LR vs GB) i sposób postawienia problemu (czas netto vs odchylenie od estymacji naiwnej). |
| Z czym porównuję wyniki? | Z estymacją naiwną `2 x czas na 5 km` (kryterium sukcesu z `docs/koncepcja.md`) oraz z modelami z raportu midterm (LR 3, GB 1-3), odtworzonymi tym samym kodem. |
| Jak zmierzę, że coś działa? | MAE [sek] z 5-krotnej walidacji krzyżowej na zbiorze treningowym. Wariant B wygrywa z A, jeśli MAE spada o co najmniej 1% **i** B jest lepszy w co najmniej 4 z 5 foldów. |

## 3. Warunki porównania

- **Dane i podział:** `dane_wzbogacone_biegnij_warszawo.csv`, filtr i podział 80/20 (`random_state=42`) importowane wprost z `src/modeling.py` (train: 5284, test: 1321).
- **Preprocessing i walidacja:** wspólny `stworz_preprocessor()` (imputacja medianą/modą, `StandardScaler`, `OneHotEncoder`) dopasowywany wewnątrz `Pipeline` w każdym foldzie; te same 5 foldów (`KFold(n_splits=5, shuffle=True, random_state=42)`).
- **Metryka i zbiór testowy:** główna metryka to MAE [sek] (dodatkowo RMSE, R2, MAPE); warianty wybieramy wyłącznie na walidacji, a wyniki testowe tylko raportujemy, żeby nie opierać kolejnych decyzji na zbiorze użytym już w midterm.
- **Jedna zmiana i stałe parametry:** w każdej parze wariant B różni się od A dokładnie jedną rzeczą, a hiperparametry GB zostają jak w midterm (200 drzew, `learning_rate=0.05`, `max_depth=3`, `min_samples_leaf=20`, `loss='absolute_error'`).

## 4. Hipotezy i wyniki

Każda hipoteza ma postać: "wariant B obniży MAE względem A o co najmniej 1%".

| ID | Hipoteza | Zmiana (A -> B) | CV MAE A -> B [sek] | Poprawa | Wygrane foldy | Werdykt |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| E1 | Płeć i kategoria wiekowa poprawiają predykcję (H2 projektu z progiem) | GB: `5 km` -> `5 km + plec + katw` | 89,72 -> 89,56 | 0,16 s (0,18%) | 3/5 | **Odrzucona** |
| E2 | Cechy z inżynierii cech poprawiają predykcję | GB: `5 km + demografia` -> `+ wiek_numeryczny, czy_lokals, koszyk_startowy` | 89,56 -> 88,77 | 0,79 s (0,88%) | 5/5 | **Odrzucona** (poniżej progu) |
| E3 | Model nieliniowy jest lepszy od liniowego | pełne cechy: LR -> GB | 88,29 -> 88,77 | -0,48 s (-0,55%) | 2/5 | **Odrzucona** |
| E4 | GB uczony na odchyleniu od `2 x czas na 5 km` jest lepszy niż GB uczony na czasie netto | GB pełne cechy: cel `czasnetto_sek` -> `czasnetto_sek - estymacja_naiwna` | 88,77 -> 86,86 | 1,91 s (2,16%) | 5/5 | **Potwierdzona** |

### Wszystkie warianty

| Wariant | CV MAE [sek] (mean ± std) | CV RMSE [sek] | CV R2 | Test MAE [sek] | Test RMSE [sek] |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `naiwny-2x5km` (punkt odniesienia) | 91,69 ± 1,97 | 131,18 | 0,9636 | 96,40 | 159,76 |
| `LR-pelne` | 88,29 ± 2,33 | 126,07 | 0,9664 | 94,06 | 154,43 |
| `GB-5km` | 89,72 ± 2,12 | 128,31 | 0,9651 | 94,66 | 157,12 |
| `GB-5km-demografia` | 89,56 ± 2,21 | 128,24 | 0,9651 | 94,23 | 156,75 |
| `GB-pelne` | 88,77 ± 2,11 | 127,45 | 0,9656 | 93,32 | 155,78 |
| `GB-pelne-cel-odchylenie` | **86,86 ± 1,82** | **125,63** | **0,9666** | **92,81** | 154,96 |

Metryki testowe wariantów z midtermu zgadzają się co do setnej z raportem midterm, czyli eksperymenty liczą dokładnie te same modele.

## 5. Wnioski dla projektu

* **E1:** sama płeć i kategoria wiekowa praktycznie nic nie dodają do czasu z 5 km (0,16 s, wynik zależny od foldu). Dla H2 projektu oznacza to: efekt demografii jest zbyt mały, żeby miał znaczenie praktyczne.
* **E2:** cechy z inżynierii pomagają w każdym foldzie, ale o mniej niż sekundę, więc zgodnie z ustaloną wcześniej regułą hipotezę odrzucamy. Cechy zostają w pełnym zestawie (nie szkodzą, a część XAI już na nich pracuje), ale nie przypisujemy im istotnej poprawy.
* **E3:** Gradient Boosting uczony wprost na czasie netto nie jest lepszy od regresji liniowej (w walidacji wypada minimalnie gorzej). Sama zmiana na bardziej złożony model nie jest uzasadniona.
* **E4:** jedyna zmiana, która przekroczyła próg. GB uczony na odchyleniu od równego tempa obniża MAE o 1,91 s względem GB na czasie netto i jest lepszy we wszystkich foldach. Potwierdza to założenie zapisane w `docs/slownik_zmiennych.md` przy cesze `estymacja_naiwna`.
* **Kandydat na model końcowy:** `GB-pelne-cel-odchylenie`. Względem estymacji naiwnej: 91,69 -> 86,86 s w walidacji (5,3%, 5/5 foldów), 96,40 -> 92,81 s na teście (3,7%). Względem `LR-pelne`: 1,43 s (1,6%, 5/5 foldów) - to porównanie nie było osobną hipotezą, więc traktujemy je jako obserwację.
* **Skala praktyczna:** najlepszy wariant myli się średnio o ok. 1 min 27 s (walidacja) / 1 min 33 s (test), a model naiwny o ok. 1 min 32 s / 1 min 36 s. Zysk kilku sekund na biegacza jest mierzalny, ale dla organizatora planującego obsadę mety w przedziałach 5-minutowych różnica jest niewielka.

## 6. Tracker: Weights & Biases

Wybrałyśmy: **W&B** zamiast MLflow, ponieważ:
1. Pracujemy w dwóch środowiskach (VS Code lokalnie i Google Colab). Dashboard MLflow działa na `localhost` komputera, na którym uruchomiono eksperyment, więc reszta zespołu go nie zobaczy. W W&B wszystkie uruchomienia trafiają do jednego projektu pod jednym linkiem.
2. Dane nie są wrażliwe, a do W&B wysyłamy wyłącznie parametry i metryki.
3. Porównanie wariantów obok siebie (tabela runów, grupowanie po tagach E1-E4) jest gotowe bez dodatkowego kodu.


Co zapisujemy w każdym runie:

| Co | Gdzie w W&B | Przykład |
| :--- | :--- | :--- |
| Nazwa wariantu i opis | Name, Notes | `GB-pelne-cel-odchylenie` |
| Eksperymenty, w których wariant bierze udział | Tags | `E3`, `E4` |
| Parametry modelu | Config | `gb_n_estimators=200`, `gb_loss=absolute_error` |
| Parametry preprocessingu i lista cech | Config | `imputacja_num=median`, `cechy_kat=[plec, katw, koszyk_startowy]` |
| Parametry walidacji | Config | `test_size=0.2`, `random_state=42`, `cv_liczba_foldow=5` |
| Metryki z walidacji (mean ± std) | Summary | `cv_mae_mean`, `cv_mae_std` (+ RMSE, R2, MAPE) |
| MAE w każdym foldzie | Charts | `cv_mae_fold` |
| Metryki na zbiorze testowym | Summary | `test_mae_sek`, `test_rmse_sek`, `test_r2`, `test_mape` |

Dodatkowy run `podsumowanie-hipotez` zawiera tabelę wariantów i tabelę werdyktów.

