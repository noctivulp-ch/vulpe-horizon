#!/usr/bin/env python3
"""Medida de rendimiento del pack en Horizon: varias variantes en una sola sesión del juego.

Uso y método: docs/rendimiento-como-medir.md.
  medir.py corrida --etiqueta X [--variantes V.toml | --variante A --variante B:OPC_X=1u ...] [opciones]
  medir.py diferencia CORRIDA_A CORRIDA_B [--var-a N] [--var-b N]
  medir.py informe CORRIDA
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from medicion import corrida as cr  # noqa: E402
from medicion import escenas, gpu, informe, juego, variantes  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
MEDIDAS = REPO.parent / "trabajo" / "horizon-medidas"


def _ajustes_extra(lista: list[str]) -> dict[str, str]:
    salida = {}
    for a in lista:
        clave, valor = a.split("=", 1)
        salida[clave] = valor
    return salida


def _instalacion(a) -> juego.Instalacion:
    if a.juego == "instancia":
        return juego.de_instancia(a.instancia)
    recursos = Path(a.recursos) if a.recursos else None
    if recursos is None and not juego._recursos_junto_a(Path(a.juego).resolve().parent):
        recursos = juego.de_instancia(a.instancia).recursos
    return juego.de_binario(Path(a.juego), recursos, Path(a.ctl) if a.ctl else None)


def _variantes(a) -> tuple[Path, list[variantes.Variante]]:
    base = Path(a.base).resolve() if a.base else None
    lista: list[variantes.Variante] = []
    if a.variantes:
        base_archivo, lista = variantes.leer_archivo(Path(a.variantes).resolve())
        base = base or base_archivo
    lista += [variantes.leer_corta(t, Path.cwd()) for t in a.variante]
    if base is None:
        subprocess.run([str(REPO / "tools/montar.sh")], check=True, stdout=subprocess.DEVNULL)
        base = REPO / "build" / "vulpe"
    if len(lista) < 1:
        raise SystemExit("hace falta al menos una variante (--variante o --variantes)")
    nombres = [v.nombre for v in lista]
    if len(set(nombres)) != len(nombres):
        raise SystemExit(f"nombres de variante repetidos: {nombres}")
    return base, lista


def orden_corrida(a) -> int:
    base, lista = _variantes(a)
    elegidas = escenas.elegir(a.escenas.split(","))
    pasos = cr.planificar([e.nombre for e in elegidas], [v.nombre for v in lista], a.rondas)
    estimado = len(pasos) * (a.segundos + a.calentamiento + 4) + cr.cambios_de_variante(pasos) * 4 + 120
    print(f"{len(pasos)} ventanas, {cr.cambios_de_variante(pasos)} cambios de variante, ~{estimado / 60:.0f} min")
    if a.plan:
        for p in pasos:
            print(f"  {p.escena} {p.variante} r{p.ronda}")
        return 0
    inst = _instalacion(a)
    fecha = datetime.now()
    salida = Path(a.salida) / f"{fecha:%Y-%m-%d-%H%M}-{a.etiqueta}"
    salida.mkdir(parents=True, exist_ok=True)
    carpetas = {v.nombre: variantes.materializar(v, base, salida / "variantes") for v in lista}
    carpeta_juego = Path(a.carpeta_juego).resolve()
    origen = juego.INSTANCIAS / a.instancia
    if inst.instancia:
        # La instancia es la carpeta del juego (sus mods y su mundo); la nuestra solo la del jugador.
        mods = True
        quedan = cr.preparar_ajustes(origen, carpeta_juego, _ajustes_extra(a.ajuste), False)
    else:
        mods = bool(a.mods)
        quedan = cr.preparar_ajustes(origen, carpeta_juego, _ajustes_extra(a.ajuste), mods)
        cr.copiar_mundo(MEDIDAS, carpeta_juego, a.mundo)
    enlace = salida / "pack"
    partida = juego.Juego(inst, carpeta_juego, enlace, a.mundo)
    op = cr.Opciones(rondas=a.rondas, segundos=a.segundos, calentamiento=a.calentamiento,
                     detalle=not a.sin_detalle, perfil=a.perfil, capturas=not a.sin_capturas)
    c = cr.Corrida(partida, salida, lista, carpetas, elegidas, op)
    t0 = time.time()
    error = None
    with gpu.Registro(salida / "gpu.csv") as reg:
        try:
            c.ejecutar(pasos)
        except (juego.ErrorJuego, KeyboardInterrupt) as e:
            error = str(e) or type(e).__name__
            print(f"corrida cortada: {error}", file=sys.stderr)
        muestras = reg.muestras()
    referencia = cr.marcar_frenadas(c.ventanas, muestras)
    g, o = quedan["horizon-graphics.txt"], quedan["options.txt"]
    resumen = (f"VSync {o.get('enableVsync')}, maxFps {o.get('maxFps')}, distancia {o.get('renderDistance')}, "
               f"resolución {g.get('resolutionScale')} %, dinámica {g.get('dynamicResolution')}, "
               f"presentMode {g.get('presentMode')}, framePacing {g.get('framePacing')}, "
               f"gpuCulling {g.get('gpuCulling')}, lodDistance {g.get('lodDistance')}; el resto, los de "
               f"{a.instancia}")
    if c.vistos:
        r = c.vistos[0]["renderer"]
        resumen += f"; el juego dice: present {r.get('present_mode')}, escala {r.get('resolution_scale')}, " \
                   f"dinámica {r.get('dynamic_resolution')}, tamaño {r.get('size')}"
    datos = {
        "etiqueta": a.etiqueta, "fecha": fecha.isoformat(timespec="seconds"), "duracion_s": time.time() - t0,
        "error": error, "instalacion": inst.a_dict(), "mods": mods, "base": str(base),
        "variantes": [v.a_dict() for v in lista], "escenas": [e.nombre for e in elegidas],
        "opciones": vars(op), "ajustes_escritos": quedan, "ajustes_vistos": c.vistos,
        "ajustes_efectivos": {"resumen": resumen}, "reloj_referencia": referencia,
        "cambios": cr.cambios_de_variante(pasos), "eventos": c.eventos, "ventanas": c.ventanas,
        "detalle": c.detalle,
    }
    (salida / "corrida.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1))
    (salida / "informe.md").write_text(informe.markdown(datos))
    if partida.log.exists():
        (salida / "juego.log").write_bytes(partida.log.read_bytes())
    print(f"\n{salida / 'informe.md'}")
    print(informe.markdown(datos).split("## GPU")[0])
    return 1 if error else 0


def _leer(ruta: str) -> dict:
    p = Path(ruta)
    return json.loads((p / "corrida.json" if p.is_dir() else p).read_text())


def orden_diferencia(a) -> int:
    print(informe.diferencia(_leer(a.a), _leer(a.b), a.var_a, a.var_b, a.minimo))
    return 0


def orden_informe(a) -> int:
    datos = _leer(a.corrida)
    texto = informe.markdown(datos)
    p = Path(a.corrida)
    if p.is_dir():
        (p / "informe.md").write_text(texto)
    print(texto)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="orden", required=True)
    c = sub.add_parser("corrida", help="mide variantes en escenas con el juego abierto una vez")
    c.add_argument("--etiqueta", required=True)
    c.add_argument("--escenas", default="bosque,cristal,cueva,lluvia")
    c.add_argument("--variantes", help="archivo TOML de variantes")
    c.add_argument("--variante", action="append", default=[],
                   help="NOMBRE | NOMBRE=CARPETA_DEL_PACK | NOMBRE:OPC_X=1u,OPC_Y=2.0 (se repite)")
    c.add_argument("--base", help="pack base (por defecto build/vulpe, montado con tools/montar.sh)")
    c.add_argument("--juego", default="instancia", help="'instancia' o la ruta de un horizon-client")
    c.add_argument("--instancia", default="vulpe-pruebas")
    c.add_argument("--recursos", help="recursos preparados para --juego (por defecto los de la instancia)")
    c.add_argument("--ctl", help="horizon-ctl para --juego (por defecto el de al lado)")
    c.add_argument("--rondas", type=int, default=6)
    c.add_argument("--segundos", type=float, default=5.0)
    c.add_argument("--calentamiento", type=float, default=3.0)
    c.add_argument("--sin-detalle", action="store_true", help="sin el desglose de gpu-passes detail")
    c.add_argument("--sin-capturas", action="store_true")
    c.add_argument("--perfil", type=int, default=0, metavar="S",
                   help="captura profile --gpu=detail de S segundos por escena y variante")
    c.add_argument("--ajuste", action="append", default=[], help="CLAVE=VALOR encima de los del dueño")
    c.add_argument("--mods", dest="mods", action="store_true", default=None)
    c.add_argument("--sin-mods", dest="mods", action="store_false")
    c.add_argument("--mundo", default="VulpePrueba")
    c.add_argument("--carpeta-juego", default=str(MEDIDAS / "juego"))
    c.add_argument("--salida", default=str(MEDIDAS / "corridas"))
    c.add_argument("--plan", action="store_true", help="solo enseña el orden de las ventanas")
    c.set_defaults(f=orden_corrida)
    d = sub.add_parser("diferencia", help="compara dos corridas")
    d.add_argument("a")
    d.add_argument("b")
    d.add_argument("--var-a")
    d.add_argument("--var-b")
    d.add_argument("--minimo", type=float, default=0.0, help="ms por debajo de los que no cuenta")
    d.set_defaults(f=orden_diferencia)
    i = sub.add_parser("informe", help="rehace el informe.md de una corrida")
    i.add_argument("corrida")
    i.set_defaults(f=orden_informe)
    a = ap.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
