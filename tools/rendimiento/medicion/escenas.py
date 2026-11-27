"""Las escenas fijas de medida: dónde, hacia dónde, a qué hora y con qué tiempo.

Solo datos. Las coordenadas son del mundo `VulpePrueba` (semilla 1) de las medidas de Horizon; las órdenes de
`preparar` construyen lo que haga falta (la pared de cristal, la sala de menas) y se pueden repetir sin daño.
Porqué: docs/rendimiento-como-medir.md §Escenas.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Escena:
    nombre: str
    tp: tuple[float, float, float]
    mirada: tuple[float, float]           # yaw, pitch
    hora: int = 6000
    clima: str = "clear"
    preparar: tuple[str, ...] = ()        # órdenes del juego, una vez al llegar
    espera_inicial: float = 6.0           # segundos tras llegar (la lluvia tarda en arrancar)

    def orden_tp(self) -> str:
        x, y, z = self.tp
        yaw, pitch = self.mirada
        return f"tp @s {x} {y} {z} {yaw} {pitch}"

    def fijar(self) -> list[str]:
        """Lo que se reafirma antes de cada ventana: posición, mirada, hora y tiempo."""
        return [f"time set {self.hora}", f"weather {self.clima}", self.orden_tp()]


# Congelar el mundo (nombres de 26.3: `doDaylightCycle` y compañía ya no existen y fallan en silencio).
CONGELAR = (
    "gamerule advance_time false",
    "gamerule advance_weather false",
    "gamerule spawn_mobs false",
    "kill @e[type=!player]",
)

ESCENAS = {
    "bosque": Escena("bosque", (170.5, 90, 166.5), (0, 10)),
    "lluvia": Escena("lluvia", (170.5, 90, 166.5), (0, 10), clima="rain", espera_inicial=20.0),
    # Pared flotante de 41×41 de glass con otra de glass_pane detrás, a 10 bloques, con el terreno detrás.
    "cristal": Escena("cristal", (400.5, 125, 400.5), (0, 25), preparar=(
        "setblock 400 124 400 barrier",
        "fill 380 100 410 420 140 410 glass",
        "fill 380 100 411 420 140 411 glass_pane",
    )),
    # Sala excavada a y −40 bajo el bosque, con suelo, paredes y techo de menas.
    "cueva": Escena("cueva", (170.5, -40, 160.5), (180, 10), preparar=(
        "fill 160 -40 140 180 -32 162 air",
        "fill 159 -41 139 181 -41 163 deepslate_iron_ore",
        "fill 159 -40 139 181 -31 139 deepslate_diamond_ore",
        "fill 159 -40 140 159 -31 163 deepslate_coal_ore",
        "fill 181 -40 140 181 -31 163 copper_ore",
        "fill 159 -31 140 181 -31 163 deepslate_gold_ore",
        "fill 165 -40 139 175 -35 139 emerald_ore",
        "fill 160 -40 163 180 -31 163 lapis_ore",
    )),
}


def elegir(nombres: list[str]) -> list[Escena]:
    desconocidas = [n for n in nombres if n not in ESCENAS]
    if desconocidas:
        raise KeyError(f"escenas desconocidas: {desconocidas}; hay {sorted(ESCENAS)}")
    return [ESCENAS[n] for n in nombres]
