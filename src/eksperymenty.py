"""
Eksperymenty z modelowania (Spotkanie 6 -> Spotkanie 7).

Hipotezy, warunki porównania, metryka i próg decyzji zostały zapisane PRZED
uruchomieniem któregokolwiek wariantu (ochrona przed p-hackingiem – tak samo
jak schemat walidacji w src/modeling.py). Opis "po ludzku": docs/eksperymenty.md

1. Warunki (identyczne dla każdego wariantu):
   - te same dane i ten sam podział 80/20 (random_state=42) – funkcja
     wczytaj_i_podziel_dane() jest importowana z src/modeling.py, a nie kopiowana,
   - ten sam preprocessing (stworz_preprocessor() z src/modeling.py),
   - te same foldy walidacji krzyżowej (5-fold, shuffle, random_state=42),
   - w każdym eksperymencie wariant B różni się od wariantu A dokładnie jedną rzeczą.

2. Pomiar:
   - główna metryka: MAE [sek] (ustalona w src/modeling.py przed modelowaniem),
   - decyzję o hipotezie podejmujemy na podstawie 5-krotnej walidacji krzyżowej
     na zbiorze TRENINGOWYM (średnia ± odchylenie z foldów),
   - metryki na zbiorze testowym są zapisywane do raportu, ale NIE służą do
     wybierania wariantu (zbiór testowy był już oglądany w raporcie midterm,
     więc wybieranie na nim kolejnych wariantów zawyżałoby wyniki).

3. Reguła decyzyjna (jedna dla wszystkich hipotez):
   wariant B uznajemy za lepszy od A, jeżeli jednocześnie
   - średnie MAE z walidacji krzyżowej spada o co najmniej 1%,
   - B wygrywa z A w co najmniej 4 z 5 foldów.
   Mniejsza różnica = szum losowania, hipoteza odrzucona.

4. Tracking: Weights & Biases (uzasadnienie wyboru w docs/eksperymenty.md).
   Każdy wariant to jeden run: parametry modelu, parametry preprocessingu,
   metryki z walidacji (mean ± std), metryki testowe i opis wariantu.

Uruchomienie (z głównego katalogu repozytorium):
    python src/eksperymenty.py                        -> pełne uruchomienie z zapisem do W&B
    WANDB_MODE=disabled python src/eksperymenty.py    -> próba na sucho, bez trackera
"""

from pathlib import Path
import numpy as np
import pandas as pd
import wandb

from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold, cross_validate
from sklearn.pipeline import Pipeline

# Ten sam kod co w modelach bazowych – nic nie kopiujemy, żeby warunki były identyczne
from modeling import (
    RANDOM_STATE,
    TEST_SIZE,
    ocen_model,
    stworz_preprocessor,
    wczytaj_i_podziel_dane,
)

PROJEKT_WANDB = 'zpa-biegnij-warszawo'
GRUPA_WANDB = 'spotkanie-6'

LICZBA_FOLDOW = 5
PROG_POPRAWY_PROC = 1.0       # minimalny spadek MAE (w %), żeby uznać poprawę
MIN_WYGRANYCH_FOLDOW = 4      # w ilu foldach (z 5) wariant B musi być lepszy od A

# Zestawy cech – identyczne z wariantami 1/2/3 z raportu midterm
ZESTAWY_CECH = {
    '5km': {
        'num': ['czas1_sek'],
        'kat': [],
    },
    '5km+demografia': {
        'num': ['czas1_sek'],
        'kat': ['plec', 'katw'],
    },
    'pelne': {
        'num': ['czas1_sek', 'wiek_numeryczny', 'czy_lokals'],
        'kat': ['plec', 'katw', 'koszyk_startowy'],
    },
}

# Parametry Gradient Boosting – dokładnie te z notebooks/modeling.py (raport midterm),
# żeby wariant 'GB-pelne' był tym samym modelem co 'GB 3: Pełne cechy' u Natalii i Oliwii
PARAMETRY_GB = {
    'n_estimators': 200,
    'learning_rate': 0.05,
    'max_depth': 3,
    'min_samples_leaf': 20,
    'loss': 'absolute_error',
    'random_state': RANDOM_STATE,
}

WARIANTY = [
    {
        'nazwa': 'naiwny-2x5km',
        'rodzina': 'baseline',
        'cechy': None,
        'cel': 'czas_netto',
        'opis': 'Punkt odniesienia: czas na mecie = 2 x czas na 5 km (bez uczenia)',
    },
    {
        'nazwa': 'LR-pelne',
        'rodzina': 'LinearRegression',
        'cechy': 'pelne',
        'cel': 'czas_netto',
        'opis': 'Regresja liniowa, pełny zestaw cech (LR 3 z midterm)',
    },
    {
        'nazwa': 'GB-5km',
        'rodzina': 'GradientBoostingRegressor',
        'cechy': '5km',
        'cel': 'czas_netto',
        'opis': 'Gradient Boosting, tylko czas na 5 km (GB 1 z midterm)',
    },
    {
        'nazwa': 'GB-5km-demografia',
        'rodzina': 'GradientBoostingRegressor',
        'cechy': '5km+demografia',
        'cel': 'czas_netto',
        'opis': 'Gradient Boosting, czas na 5 km + płeć + kategoria wiekowa (GB 2 z midterm)',
    },
    {
        'nazwa': 'GB-pelne',
        'rodzina': 'GradientBoostingRegressor',
        'cechy': 'pelne',
        'cel': 'czas_netto',
        'opis': 'Gradient Boosting, pełny zestaw cech (GB 3 z midterm)',
    },
    {
        'nazwa': 'GB-pelne-cel-odchylenie',
        'rodzina': 'GradientBoostingRegressor',
        'cechy': 'pelne',
        'cel': 'odchylenie_od_naiwnego',
        'opis': 'Gradient Boosting, pełny zestaw cech, ale model uczy się odchylenia od 2 x czas na 5 km',
    },
]

# Hipotezy: A = wariant odniesienia, B = wariant z jedną zmianą.
# Każda hipoteza brzmi: "B obniży MAE względem A o co najmniej PROG_POPRAWY_PROC %".
EKSPERYMENTY = [
    {
        'id': 'E1',
        'A': 'GB-5km',
        'B': 'GB-5km-demografia',
        'zmiana': 'zestaw cech: + plec, katw',
        'hipoteza': 'Dodanie płci i kategorii wiekowej obniży MAE o co najmniej 1% (H2 projektu z progiem)',
    },
    {
        'id': 'E2',
        'A': 'GB-5km-demografia',
        'B': 'GB-pelne',
        'zmiana': 'zestaw cech: + wiek_numeryczny, czy_lokals, koszyk_startowy',
        'hipoteza': 'Dodanie cech z inżynierii cech obniży MAE o co najmniej 1%',
    },
    {
        'id': 'E3',
        'A': 'LR-pelne',
        'B': 'GB-pelne',
        'zmiana': 'rodzina modelu: regresja liniowa -> Gradient Boosting',
        'hipoteza': 'Model nieliniowy (GB) obniży MAE względem regresji liniowej o co najmniej 1%',
    },
    {
        'id': 'E4',
        'A': 'GB-pelne',
        'B': 'GB-pelne-cel-odchylenie',
        'zmiana': 'zmienna docelowa: czas netto -> odchylenie od 2 x czas na 5 km',
        'hipoteza': 'Uczenie GB odchylenia od estymacji naiwnej obniży MAE o co najmniej 1% '
                    '(sprawdzenie założenia ze słownika zmiennych)',
    },
]


class ModelNaiwny(RegressorMixin, BaseEstimator):
    """
    Punkt odniesienia w formie 'modelu' sklearn: niczego się nie uczy,
    zwraca 2 x czas na 5 km. Dzięki temu przechodzi przez tę samą walidację
    krzyżową co pozostałe warianty.
    """

    def fit(self, X, y=None):
        self.dopasowany_ = True
        return self

    def predict(self, X):
        return X['estymacja_naiwna'].to_numpy()


class RegresorOdchyleniaOdNaiwnego(RegressorMixin, BaseEstimator):
    """
    Opakowanie zmieniające WYŁĄCZNIE zmienną docelową: model w środku uczy się,
    o ile sekund biegacz odbiegnie od równego tempa (czas netto - 2 x czas na 5 km),
    a predykcja końcowa to: estymacja naiwna + przewidziane odchylenie.
    Metryki liczymy więc nadal na czasie netto – tak samo jak w pozostałych wariantach.
    """

    def __init__(self, model):
        self.model = model

    def fit(self, X, y):
        self.model_ = clone(self.model)
        self.model_.fit(X, y - X['estymacja_naiwna'])
        return self

    def predict(self, X):
        return X['estymacja_naiwna'].to_numpy() + self.model_.predict(X)


def znajdz_katalog_wynikow() -> Path:
    if '__file__' in globals():
        #---VS CODE / PYCHARM---
        project_root = Path(__file__).resolve().parent.parent
    else:
        #---COLAB (kod wklejony do komórki)---
        project_root = Path('/content')

    katalog = project_root / 'reports' / 'eksperymenty'
    katalog.mkdir(parents=True, exist_ok=True)
    return katalog


def zbuduj_model(wariant: dict):
    """Składa model dla danego wariantu (preprocessing + estymator w jednym Pipeline)."""
    if wariant['rodzina'] == 'baseline':
        return ModelNaiwny()

    cechy = ZESTAWY_CECH[wariant['cechy']]
    if wariant['rodzina'] == 'LinearRegression':
        estymator = LinearRegression()
    elif wariant['rodzina'] == 'GradientBoostingRegressor':
        estymator = GradientBoostingRegressor(**PARAMETRY_GB)
    else:
        raise ValueError(f"Nieznana rodzina modelu: {wariant['rodzina']}")

    model = Pipeline([
        ('prep', stworz_preprocessor(cechy_num=cechy['num'], cechy_kat=cechy['kat'])),
        ('model', estymator),
    ])

    if wariant['cel'] == 'odchylenie_od_naiwnego':
        model = RegresorOdchyleniaOdNaiwnego(model)
    return model


def wytrenuj_wariant(nazwa: str):
    """
    Pomocnicze dla części XAI: zwraca wariant wytrenowany na zbiorze treningowym
    oraz ten sam podział danych, na którym liczone były eksperymenty.
    Użycie: model, X_train, X_test, y_train, y_test = wytrenuj_wariant('GB-pelne')
    """
    wariant = next(w for w in WARIANTY if w['nazwa'] == nazwa)
    X_train, X_test, y_train, y_test, _ = wczytaj_i_podziel_dane()
    model = zbuduj_model(wariant).fit(X_train, y_train)
    return model, X_train, X_test, y_train, y_test


def opisz_konfiguracje(wariant: dict, info: dict) -> dict:
    """Wszystko, co trzeba wiedzieć, żeby odtworzyć run – trafia do zakładki Config w W&B."""
    cechy = ZESTAWY_CECH.get(wariant['cechy'], {'num': [], 'kat': []})
    konfiguracja = {
        'wariant': wariant['nazwa'],
        'opis': wariant['opis'],
        'rodzina_modelu': wariant['rodzina'],
        'zmienna_docelowa': wariant['cel'],
        'zestaw_cech': wariant['cechy'],
        'cechy_num': cechy['num'],
        'cechy_kat': cechy['kat'],
        # preprocessing (wspólny, z src/modeling.py)
        'imputacja_num': 'median',
        'imputacja_kat': 'most_frequent',
        'skalowanie': 'StandardScaler',
        'kodowanie_kat': 'OneHotEncoder',
        # walidacja
        'test_size': TEST_SIZE,
        'random_state': RANDOM_STATE,
        'cv_liczba_foldow': LICZBA_FOLDOW,
        'train_n': info['train_n'],
        'test_n': info['test_n'],
    }
    if wariant['rodzina'] == 'GradientBoostingRegressor':
        konfiguracja.update({f'gb_{nazwa}': wartosc for nazwa, wartosc in PARAMETRY_GB.items()})
    return konfiguracja


def ocen_wariant(wariant: dict, X_train, X_test, y_train, y_test, cv) -> dict:
    """
    Pomiar jednego wariantu:
    1) walidacja krzyżowa na zbiorze treningowym (podstawa decyzji),
    2) trening na całym zbiorze treningowym i jednorazowa ocena na zbiorze testowym (do raportu).
    """
    model = zbuduj_model(wariant)

    wyniki_cv = cross_validate(
        model, X_train, y_train, cv=cv,
        scoring={
            'mae': 'neg_mean_absolute_error',
            'rmse': 'neg_root_mean_squared_error',
            'r2': 'r2',
            'mape': 'neg_mean_absolute_percentage_error',
        },
    )
    mae_foldy = -wyniki_cv['test_mae']
    rmse_foldy = -wyniki_cv['test_rmse']
    r2_foldy = wyniki_cv['test_r2']
    mape_foldy = -wyniki_cv['test_mape'] * 100.0

    model.fit(X_train, y_train)
    test = ocen_model(y_test, model.predict(X_test), wariant['nazwa'])

    return {
        'wariant': wariant['nazwa'],
        'mae_foldy': mae_foldy,
        'metryki': {
            'cv_mae_mean': round(float(mae_foldy.mean()), 2),
            'cv_mae_std': round(float(mae_foldy.std()), 2),
            'cv_rmse_mean': round(float(rmse_foldy.mean()), 2),
            'cv_rmse_std': round(float(rmse_foldy.std()), 2),
            'cv_r2_mean': round(float(r2_foldy.mean()), 4),
            'cv_r2_std': round(float(r2_foldy.std()), 4),
            'cv_mape_mean': round(float(mape_foldy.mean()), 2),
            'cv_mape_std': round(float(mape_foldy.std()), 2),
            'test_mae_sek': test['MAE [sek]'],
            'test_mae_min': test['MAE [min]'],
            'test_rmse_sek': test['RMSE [sek]'],
            'test_r2': test['R2'],
            'test_mape': test['MAPE [%]'],
        },
    }


def zaloguj_wariant(wariant: dict, wynik: dict, info: dict) -> None:
    """Zapisuje jeden wariant jako jeden run w W&B."""
    # tagi = identyfikatory eksperymentów, w których wariant bierze udział
    tagi = [e['id'] for e in EKSPERYMENTY if wariant['nazwa'] in (e['A'], e['B'])]
    if wariant['rodzina'] == 'baseline':
        tagi.append('punkt-odniesienia')

    run = wandb.init(
        project=PROJEKT_WANDB,
        group=GRUPA_WANDB,
        job_type='wariant',
        name=wariant['nazwa'],
        notes=wariant['opis'],
        tags=tagi,
        config=opisz_konfiguracje(wariant, info),
    )
    # MAE z każdego foldu osobno – na wykresie widać rozrzut, a nie tylko średnią
    for numer, mae in enumerate(wynik['mae_foldy'], start=1):
        run.log({'fold': numer, 'cv_mae_fold': float(mae)})
    for nazwa, wartosc in wynik['metryki'].items():
        run.summary[nazwa] = wartosc
    run.finish()


def zweryfikuj_hipotezy(wyniki: dict) -> pd.DataFrame:
    """Stosuje ustaloną z góry regułę decyzyjną do każdej pary A/B."""
    wiersze = []
    for eksperyment in EKSPERYMENTY:
        a = wyniki[eksperyment['A']]
        b = wyniki[eksperyment['B']]

        mae_a = a['mae_foldy'].mean()
        mae_b = b['mae_foldy'].mean()
        poprawa_sek = mae_a - mae_b
        poprawa_proc = poprawa_sek / mae_a * 100.0
        wygrane_foldy = int((b['mae_foldy'] < a['mae_foldy']).sum())

        potwierdzona = (poprawa_proc >= PROG_POPRAWY_PROC) and (wygrane_foldy >= MIN_WYGRANYCH_FOLDOW)
        wiersze.append({
            'Eksperyment': eksperyment['id'],
            'Zmiana (A -> B)': eksperyment['zmiana'],
            'Wariant A': eksperyment['A'],
            'Wariant B': eksperyment['B'],
            'CV MAE A [sek]': round(float(mae_a), 2),
            'CV MAE B [sek]': round(float(mae_b), 2),
            'Poprawa [sek]': round(float(poprawa_sek), 2),
            'Poprawa [%]': round(float(poprawa_proc), 2),
            'Wygrane foldy B': f'{wygrane_foldy}/{LICZBA_FOLDOW}',
            'Test MAE A [sek]': a['metryki']['test_mae_sek'],
            'Test MAE B [sek]': b['metryki']['test_mae_sek'],
            'Werdykt': 'POTWIERDZONA' if potwierdzona else 'ODRZUCONA',
        })
    return pd.DataFrame(wiersze)


def zaloguj_podsumowanie(df_warianty: pd.DataFrame, df_werdykty: pd.DataFrame) -> None:
    """Osobny run z tabelami zbiorczymi – jedno miejsce do pokazania na spotkaniu."""
    run = wandb.init(
        project=PROJEKT_WANDB,
        group=GRUPA_WANDB,
        job_type='podsumowanie',
        name='podsumowanie-hipotez',
        notes='Tabela wariantów i werdykty hipotez E1-E4',
        config={
            'prog_poprawy_proc': PROG_POPRAWY_PROC,
            'min_wygranych_foldow': MIN_WYGRANYCH_FOLDOW,
            'cv_liczba_foldow': LICZBA_FOLDOW,
        },
    )
    run.log({
        'warianty': wandb.Table(dataframe=df_warianty),
        'werdykty_hipotez': wandb.Table(dataframe=df_werdykty),
    })
    run.finish()


if __name__ == '__main__':
    pd.set_option('display.max_columns', None)
    pd.set_option('display.width', 200)

    X_train, X_test, y_train, y_test, info = wczytaj_i_podziel_dane()
    print(f"Źródło danych: {info['sciezka']}")
    print(f"Obserwacje do modelowania: {info['wiersze_po_filtrze']} "
          f"(train 80%: {info['train_n']}, test 20%: {info['test_n']})")
    print(f"Reguła decyzyjna: spadek CV MAE >= {PROG_POPRAWY_PROC}% "
          f"oraz >= {MIN_WYGRANYCH_FOLDOW}/{LICZBA_FOLDOW} wygranych foldów\n")

    # Jeden obiekt KFold dla wszystkich wariantów = identyczne foldy
    cv = KFold(n_splits=LICZBA_FOLDOW, shuffle=True, random_state=RANDOM_STATE)

    wyniki = {}
    for wariant in WARIANTY:
        print(f"Liczę wariant: {wariant['nazwa']} ...")
        wynik = ocen_wariant(wariant, X_train, X_test, y_train, y_test, cv)
        zaloguj_wariant(wariant, wynik, info)
        wyniki[wariant['nazwa']] = wynik

    df_warianty = pd.DataFrame(
        [{'Wariant': nazwa, **wynik['metryki']} for nazwa, wynik in wyniki.items()]
    )
    df_werdykty = zweryfikuj_hipotezy(wyniki)
    zaloguj_podsumowanie(df_warianty, df_werdykty)

    # Kopia wyników w repozytorium – do raportu końcowego i dla osób bez konta W&B
    katalog_wynikow = znajdz_katalog_wynikow()
    df_warianty.to_csv(katalog_wynikow / 'wyniki_wariantow.csv', index=False, encoding='utf-8')
    df_werdykty.to_csv(katalog_wynikow / 'werdykty_hipotez.csv', index=False, encoding='utf-8')

    print("\n=== WARIANTY (CV na zbiorze treningowym + zbiór testowy 20%) ===")
    print(df_warianty.to_string(index=False))

    print("\n=== WERYFIKACJA HIPOTEZ ===")
    for eksperyment, (_, wiersz) in zip(EKSPERYMENTY, df_werdykty.iterrows()):
        print(f"{eksperyment['id']}: {eksperyment['hipoteza']}")
        print(f"    {wiersz['Wariant A']} -> {wiersz['Wariant B']}: "
              f"CV MAE {wiersz['CV MAE A [sek]']} -> {wiersz['CV MAE B [sek]']} sek "
              f"({wiersz['Poprawa [%]']:+.2f}%, wygrane foldy: {wiersz['Wygrane foldy B']}) "
              f"=> {wiersz['Werdykt']}")

    print(f"\nZapisano tabele do: {katalog_wynikow}")
