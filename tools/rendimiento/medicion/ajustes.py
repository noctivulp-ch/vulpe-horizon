"""Los ajustes del juego para medir: los del dueño (copiados de vulpe-pruebas) con lo que fija la medida.

`options.txt` y `horizon-graphics.txt` son líneas `clave:valor`. Porqué: docs/rendimiento-como-medir.md §Ajustes.
"""
from __future__ import annotations

from pathlib import Path

ARCHIVOS = ("options.txt", "horizon-graphics.txt")

# Lo que la medida fija siempre, encima de los ajustes del dueño.
FIJOS = {
    "options.txt": {"enableVsync": "false", "pauseOnLostFocus": "false",
                    "inactivityFpsLimit": '"minimized"'},
    "horizon-graphics.txt": {"resolutionScale": "100", "dynamicResolution": "false"},
}


def leer(texto: str) -> list[tuple[str, str]]:
    """Las parejas en orden; las líneas sin `:` se ignoran."""
    pares = []
    for linea in texto.splitlines():
        if ":" in linea:
            clave, valor = linea.split(":", 1)
            pares.append((clave, valor))
    return pares


def escribir(pares: list[tuple[str, str]]) -> str:
    return "".join(f"{c}:{v}\n" for c, v in pares)


def aplicar(pares: list[tuple[str, str]], cambios: dict[str, str]) -> list[tuple[str, str]]:
    """Sustituye las claves que existen y añade al final las que faltan."""
    vistos = set()
    salida = []
    for c, v in pares:
        if c in cambios:
            v = cambios[c]
            vistos.add(c)
        salida.append((c, v))
    salida += [(c, v) for c, v in cambios.items() if c not in vistos]
    return salida


def repartir(extra: dict[str, str], conocidos: dict[str, set[str]]) -> dict[str, dict[str, str]]:
    """Reparte los `--ajuste clave=valor` por archivo según dónde está la clave. `graficos:clave` o
    `options:clave` lo fuerzan; una clave que no está en ninguno es un error."""
    cambios: dict[str, dict[str, str]] = {a: dict(FIJOS[a]) for a in ARCHIVOS}
    for clave, valor in extra.items():
        if clave.startswith("graficos:"):
            cambios["horizon-graphics.txt"][clave[9:]] = valor
        elif clave.startswith("options:"):
            cambios["options.txt"][clave[8:]] = valor
        else:
            dueños = [a for a in ARCHIVOS if clave in conocidos.get(a, set())]
            if not dueños:
                raise KeyError(f"el ajuste {clave} no está en {' ni '.join(ARCHIVOS)}; "
                               "usa options:CLAVE o graficos:CLAVE")
            cambios[dueños[0]][clave] = valor
    return cambios


def preparar(origen: Path, destino: Path, extra: dict[str, str]) -> dict[str, dict[str, str]]:
    """Copia los ajustes de `origen` a `destino` con los cambios. Devuelve los ajustes que quedan
    (para el informe)."""
    leidos = {a: leer((origen / a).read_text()) for a in ARCHIVOS}
    cambios = repartir(extra, {a: {c for c, _ in p} for a, p in leidos.items()})
    quedan = {}
    for a in ARCHIVOS:
        pares = aplicar(leidos[a], cambios[a])
        (destino / a).write_text(escribir(pares))
        quedan[a] = dict(pares)
    return quedan
