"""Registro del estado de la GPU (nvidia-smi) durante la corrida y su resumen por ventana.

Porqué: docs/rendimiento-como-medir.md §Reloj de la GPU.
"""
from __future__ import annotations

import statistics
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

CAMPOS = ("timestamp", "clocks.gr", "clocks.mem", "power.draw", "temperature.gpu",
          "clocks_event_reasons.active", "utilization.gpu", "pstate")

MOTIVOS = {0x1: "inactiva", 0x2: "reloj de aplicación", 0x4: "tope de potencia (sw)",
           0x8: "freno hw", 0x10: "sync boost", 0x20: "freno térmico sw", 0x40: "freno térmico hw",
           0x80: "freno de potencia hw", 0x100: "reloj de pantalla"}
# Los que invalidan una ventana: la GPU va más lenta por calor o por el hardware, no por la carga.
FRENO = 0x8 | 0x20 | 0x40 | 0x80


@dataclass(frozen=True)
class Muestra:
    t: float
    reloj: float
    memoria: float
    potencia: float
    temperatura: float
    motivos: int
    uso: float


def _num(texto: str) -> float:
    try:
        return float(texto)
    except ValueError:
        return float("nan")


def leer_csv(texto: str) -> list[Muestra]:
    """Las líneas de `nvidia-smi --format=csv,noheader,nounits`; las que no se entienden se saltan."""
    muestras = []
    for linea in texto.splitlines():
        partes = [p.strip() for p in linea.split(",")]
        if len(partes) < 7:
            continue
        try:
            t = datetime.strptime(partes[0], "%Y/%m/%d %H:%M:%S.%f").timestamp()
            motivos = int(partes[5], 16)
        except ValueError:
            continue
        muestras.append(Muestra(t, _num(partes[1]), _num(partes[2]), _num(partes[3]),
                                _num(partes[4]), motivos, _num(partes[6])))
    return muestras


def nombres_motivos(bits: int) -> list[str]:
    return [n for b, n in MOTIVOS.items() if bits & b]


def resumir_ventana(muestras: list[Muestra], t0: float, t1: float,
                    reloj_referencia: float | None = None, tolerancia: float = 0.08) -> dict:
    """Reloj, potencia, temperatura y motivos de freno entre t0 y t1. `frenada` si hubo un motivo de FRENO
    o si el reloj mediano quedó más de `tolerancia` por debajo de la referencia de la corrida."""
    dentro = [m for m in muestras if t0 <= m.t <= t1]
    if not dentro:
        return {"muestras": 0, "frenada": None}
    bits = 0
    for m in dentro:
        bits |= m.motivos
    reloj = statistics.median(m.reloj for m in dentro)
    lenta = reloj_referencia is not None and reloj < reloj_referencia * (1 - tolerancia)
    tope = sum(1 for m in dentro if m.motivos & 0x4) / len(dentro)
    return {
        "muestras": len(dentro),
        "reloj_mhz": reloj,
        "reloj_min_mhz": min(m.reloj for m in dentro),
        "memoria_mhz": statistics.median(m.memoria for m in dentro),
        "potencia_w": statistics.median(m.potencia for m in dentro),
        "temperatura_max": max(m.temperatura for m in dentro),
        "uso_pct": statistics.median(m.uso for m in dentro),
        "motivos": nombres_motivos(bits),
        "parte_con_tope_de_potencia": tope,
        "frenada": bool(bits & FRENO) or lenta,
    }


class Registro:
    """`nvidia-smi -lms` en segundo plano, a un CSV de la corrida."""

    def __init__(self, archivo: Path, intervalo_ms: int = 500, orden: str = "nvidia-smi"):
        self.archivo = archivo
        self.intervalo_ms = intervalo_ms
        self.orden = orden
        self._proceso: subprocess.Popen | None = None
        self._salida = None

    def __enter__(self) -> "Registro":
        self._salida = self.archivo.open("w")
        try:
            self._proceso = subprocess.Popen(
                [self.orden, f"--query-gpu={','.join(CAMPOS)}", "--format=csv,noheader,nounits",
                 f"-lms={self.intervalo_ms}"], stdout=self._salida, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            self._proceso = None
        return self

    def __exit__(self, *_) -> None:
        if self._proceso:
            self._proceso.terminate()
            self._proceso.wait(timeout=10)
        if self._salida:
            self._salida.close()

    @property
    def activo(self) -> bool:
        return self._proceso is not None

    def muestras(self) -> list[Muestra]:
        if self._salida:
            self._salida.flush()
        return leer_csv(self.archivo.read_text()) if self.archivo.exists() else []
