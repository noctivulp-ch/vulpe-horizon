"""Estadística de las ventanas de medida: mediana, IQR y si una diferencia supera el ruido.

Funciones puras, sin juego. Porqué: docs/rendimiento-como-medir.md §Estadística.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass


def cuartil(valores: list[float], q: float) -> float:
    """Cuantil con interpolación lineal (el «tipo 7» de R, el de numpy por defecto)."""
    if not valores:
        raise ValueError("sin valores")
    v = sorted(valores)
    pos = (len(v) - 1) * q
    i = int(pos)
    if i + 1 >= len(v):
        return v[-1]
    return v[i] + (v[i + 1] - v[i]) * (pos - i)


@dataclass(frozen=True)
class Resumen:
    n: int
    mediana: float
    q1: float
    q3: float
    minimo: float
    maximo: float

    @property
    def iqr(self) -> float:
        return self.q3 - self.q1

    def a_dict(self) -> dict:
        return {"n": self.n, "mediana": self.mediana, "q1": self.q1, "q3": self.q3,
                "iqr": self.iqr, "min": self.minimo, "max": self.maximo}


def resumir(valores: list[float]) -> Resumen:
    return Resumen(len(valores), statistics.median(valores), cuartil(valores, 0.25),
                   cuartil(valores, 0.75), min(valores), max(valores))


@dataclass(frozen=True)
class Diferencia:
    """B menos A en ms, con su intervalo al 95 % (bootstrap de la diferencia de medianas)."""
    delta: float
    bajo: float
    alto: float
    veredicto: str  # «más lento», «más rápido» o «dentro del ruido»

    def a_dict(self) -> dict:
        return {"delta": self.delta, "ic95": [self.bajo, self.alto], "veredicto": self.veredicto}


def diferencia(a: list[float], b: list[float], iteraciones: int = 4000, semilla: int = 1,
               minimo_ms: float = 0.0) -> Diferencia:
    """Diferencia de medianas B − A y su intervalo de bootstrap (percentil, semilla fija).

    El veredicto solo sale de «dentro del ruido» si el intervalo no contiene el 0 y la diferencia pasa de
    `minimo_ms` (lo que se considera despreciable aunque sea real).
    """
    if not a or not b:
        raise ValueError("hacen falta valores en los dos lados")
    azar = random.Random(semilla)
    deltas = []
    for _ in range(iteraciones):
        ma = statistics.median(azar.choices(a, k=len(a)))
        mb = statistics.median(azar.choices(b, k=len(b)))
        deltas.append(mb - ma)
    bajo, alto = cuartil(deltas, 0.025), cuartil(deltas, 0.975)
    delta = statistics.median(b) - statistics.median(a)
    if bajo > 0 and delta > minimo_ms:
        veredicto = "más lento"
    elif alto < 0 and -delta > minimo_ms:
        veredicto = "más rápido"
    else:
        veredicto = "dentro del ruido"
    return Diferencia(delta, bajo, alto, veredicto)


def media_por_pares(tiempos: list[float]) -> float:
    """Media de los fotogramas tomando pares enteros: el tiempo de GPU por fotograma alterna corto/largo
    (docs/rendimiento-como-medir.md §Fotogramas que alternan), y un número impar sesga la media."""
    n = len(tiempos) - len(tiempos) % 2
    if n == 0:
        raise ValueError("sin fotogramas")
    return sum(tiempos[:n]) / n
