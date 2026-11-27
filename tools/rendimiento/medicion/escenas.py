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

# Bancal flotante a y 140 con lo que recorta el alfa (F-103): hierba, flores, hierba alta, raíles, barrotes,
# telarañas, paneles, cristal, hojas y un estanque. Para capturas por pares, no para medir.
_BANCAL = (
    "fill 596 140 600 616 140 617 grass_block",
    "fill 597 141 612 605 141 617 stone",
    "fill 598 141 613 604 141 616 water",
    "fill 598 141 602 614 141 602 short_grass",
    "setblock 599 141 602 poppy", "setblock 601 141 602 dandelion", "setblock 603 141 602 cornflower",
    "setblock 605 141 602 fern", "setblock 607 141 602 oxeye_daisy", "setblock 609 141 602 allium",
    "fill 598 141 604 614 141 604 tall_grass[half=lower]",
    "fill 598 142 604 614 142 604 tall_grass[half=upper]",
    "fill 598 141 606 606 141 606 rail",
    "fill 608 141 606 614 143 606 iron_bars",
    "fill 598 141 608 604 142 608 cobweb",
    "fill 606 141 608 614 143 608 glass_pane",
    "fill 598 141 610 604 144 610 glass",
    "fill 606 141 612 614 144 614 oak_leaves[persistent=true]",
)

ESCENAS.update({
    "bancal": Escena("bancal", (606.5, 143.5, 597.5), (0, 25), preparar=_BANCAL),
    "bancal-lejos": Escena("bancal-lejos", (606.5, 150.5, 580.5), (0, 25), preparar=_BANCAL),
    # El bosque desde lo alto: hojas de lejos (y el terreno lejano).
    "bosque-alto": Escena("bosque-alto", (170.5, 130, 120.5), (0, 20)),
})


def elegir(nombres: list[str]) -> list[Escena]:
    desconocidas = [n for n in nombres if n not in ESCENAS]
    if desconocidas:
        raise KeyError(f"escenas desconocidas: {desconocidas}; hay {sorted(ESCENAS)}")
    return [ESCENAS[n] for n in nombres]
