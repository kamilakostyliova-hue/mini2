Nazwa projektu
Chaotyczne przekształcanie obrazu cyfrowego

Opis projektu:
Projekt ma charakter dydaktyczny i służy do analizy przekształceń obrazu cyfrowego.
Celem nie jest stworzenie bezpiecznego algorytmu szyfrowania, lecz zrozumienie różnicy między wizualnym chaosem a rzeczywistym bezpieczeństwem danych.

Aplikacja umożliwia wczytanie obrazu, jego przekształcenie w trzech etapach oraz analizę wyników.

Funkcjonalność
Program umożliwia:

wczytanie obrazu (PNG / JPG / BMP)
wybór etapu (1 / 2 / 3)
wprowadzenie klucza i parametrów
wykonanie operacji Scramble
wykonanie operacji Unscramble
analizę działania dla błędnego klucza
wizualizację procesu krok po kroku
wyświetlenie histogramu i metryk
zapis wyników

Etapy algorytmu

Etap 1 – Naiwny scrambling
Przesuwanie wierszy obrazu.

Etap 2 – Permutacja pikseli
Zmiana położenia pikseli bez zmiany ich wartości.

Etap 3 – Mechanizm wzmacniający
Permutacja + substytucja wartości pikseli modulo 256.

Analiza
Aplikacja wykonuje analizę obrazu:

korelacja pikseli
entropia
procent zmienionych pikseli
histogram before/after
porównanie etapów
analiza działania błędnego klucza

Technologie
Python (Flask)
NumPy
Pillow
HTML / CSS / JavaScript

Jak uruchomić
Zainstaluj wymagane biblioteki:
pip install flask numpy pillow
Uruchom aplikację:
python app.py
Otwórz w przeglądarce:
http://127.0.0.1:5000

Uwagi
Projekt nie jest systemem kryptograficznym.
Ma charakter edukacyjny i służy do analizy działania prostych metod przekształcania obrazu.
Kod generowano za pomoca AI. 
