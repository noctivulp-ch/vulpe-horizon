"""El informe de una corrida (markdown) y la diferencia entre dos corridas. Puro: entra el JSON, sale texto.

Porqué: docs/rendimiento-como-medir.md §Qué sale.
"""
from __future__ import annotations

import statistics

from . import estadistica

METRICA = "gpu_media"


def _f(x, d=2) -> str:
    return "—" if x is None else f"{x:.{d}f}".replace(".", ",")


def muestras(corrida: dict, escena: str, variante: str, metrica: str = METRICA) -> list[float]:
    return [v[metrica] for v in corrida["ventanas"]
            if v["escena"] == escena and v["variante"] == variante and v.get("valida", True)
            and v.get(metrica) is not None]


def escenas_de(corrida: dict) -> list[str]:
    vistas: list[str] = []
    for v in corrida["ventanas"]:
        if v["escena"] not in vistas:
            vistas.append(v["escena"])
    return vistas


def resultados(corrida: dict, minimo_ms: float = 0.0) -> list[dict]:
    """Por escena y variante, su resumen y la diferencia con la primera variante (la referencia)."""
    nombres = [v["nombre"] for v in corrida["variantes"]]
    filas = []
    for e in escenas_de(corrida):
        ref = muestras(corrida, e, nombres[0])
        for n in nombres:
            m = muestras(corrida, e, n)
            if not m:
                continue
            fila = {"escena": e, "variante": n, "resumen": estadistica.resumir(m).a_dict()}
            if n != nombres[0] and ref:
                fila["frente_a"] = nombres[0]
                fila["diferencia"] = estadistica.diferencia(ref, m, minimo_ms=minimo_ms).a_dict()
            filas.append(fila)
    return filas


def sin_atribuir(corrida: dict, escena: str, variante: str) -> float | None:
    """Mediana, sobre las ventanas válidas, de la GPU media menos la suma de las pasadas cronometradas
    (`gpu-passes on`): lo que se gasta fuera de toda pasada con tiempo."""
    restos = [v["gpu_media"] - sum((v.get("gpu_passes") or {}).values()) - sum((v.get("shader_passes") or {}).values())
              for v in corrida["ventanas"] if v["escena"] == escena and v["variante"] == variante
              and v.get("valida", True) and v.get("gpu_media") is not None and v.get("gpu_passes")]
    return statistics.median(restos) if restos else None


def ruido(corrida: dict) -> dict[str, float]:
    """El ruido por escena: la mayor IQR entre las variantes (ms)."""
    salida: dict[str, float] = {}
    for f in resultados(corrida):
        salida[f["escena"]] = max(salida.get(f["escena"], 0.0), f["resumen"]["iqr"])
    return salida


def _tabla_resultados(corrida: dict) -> list[str]:
    op = corrida["opciones"]
    filas = ["| escena | variante | mediana | IQR | n | B − A | IC 95 % | veredicto | sin atribuir |",
             "|---|---|---|---|---|---|---|---|---|"]
    for f in resultados(corrida):
        r, d = f["resumen"], f.get("diferencia")
        dif = (f"{_f(d['delta'])}", f"{_f(d['ic95'][0])} … {_f(d['ic95'][1])}", d["veredicto"]) if d \
            else ("referencia", "", "")
        filas.append(f"| {f['escena']} | {f['variante']} | {_f(r['mediana'])} | {_f(r['iqr'])} | {r['n']} | "
                     + " | ".join(dif) + f" | {_f(sin_atribuir(corrida, f['escena'], f['variante']))} |")
    return [f"GPU por fotograma (ms, media de cada ventana de {_f(op['segundos'], 0)} s; mediana de las ventanas "
            f"válidas). La diferencia es frente a la primera variante, con intervalo de bootstrap. «Sin atribuir»: "
            f"GPU media menos la suma de las pasadas cronometradas (motor y pack, `gpu-passes on`).", ""] + filas


def _tabla_detalle(corrida: dict) -> list[str]:
    salida = []
    for e in escenas_de(corrida):
        det = [d for d in corrida.get("detalle", []) if d["escena"] == e and d.get("gpu_passes") is not None]
        if not det:
            continue
        nombres = [d["variante"] for d in det]
        pasadas: list[tuple[str, str]] = []
        for d in det:
            for origen in ("gpu_passes", "shader_passes"):
                for p in (d.get(origen) or {}):
                    if (origen, p) not in pasadas:
                        pasadas.append((origen, p))
        salida += ["", f"### {e}", "", "| pasada | " + " | ".join(nombres) + " |",
                   "|---|" + "---|" * len(nombres)]
        for origen, p in pasadas:
            etiqueta = ("motor: " if origen == "gpu_passes" else "pack: ") + p
            valores = []
            for d in det:
                ms = (d.get(origen) or {}).get(p)
                partes = ((d.get("gpu_pass_parts") or {}).get(p) or {}) if origen == "gpu_passes" else {}
                cont = ((d.get("gpu_counters") or {}).get(p) or {}) if origen == "gpu_passes" else {}
                extra = ", ".join(f"{k} {_f(v)}" for k, v in partes.items())
                if cont.get("fragments_per_pixel") is not None:
                    extra += (", " if extra else "") + f"{_f(cont['fragments_per_pixel'])} frag/px"
                valores.append(_f(ms) + (f" ({extra})" if extra else ""))
            salida.append(f"| {etiqueta} | " + " | ".join(valores) + " |")
        sumas, sin = [], []
        for d in det:
            s = sum((d.get("gpu_passes") or {}).values()) + sum((d.get("shader_passes") or {}).values())
            sumas.append(_f(s))
            media = (d.get("gpu") or {}).get("avg_ms")
            sin.append(_f(media - s) if media is not None else "—")
        salida += [f"| **suma de las pasadas** | " + " | ".join(sumas) + " |",
                   f"| **sin atribuir** (media − suma) | " + " | ".join(sin) + " |"]
        salida += ["", "En `detail` la parte «sky» de «World» se solapa con la pasada del cielo del pack "
                   "(marcas dentro de la pasada): la suma de esta tabla cuenta ese tramo dos veces; la columna "
                   "«sin atribuir» de la tabla de resultados (modo `on`) no."]
    if salida:
        salida = ["Medianas de 15 fotogramas por pasada (`gpu-passes detail`), con sus partes y fragmentos por "
                  "píxel. «Sin atribuir» es lo que la GPU gasta fuera de toda pasada cronometrada."] + salida
    return salida


def _gpu(corrida: dict) -> list[str]:
    vs = [v for v in corrida["ventanas"] if v.get("gpu_estado", {}).get("muestras")]
    if not vs:
        return ["Sin registro de nvidia-smi."]
    relojes = [v["gpu_estado"]["reloj_mhz"] for v in vs]
    temps = [v["gpu_estado"]["temperatura_max"] for v in vs]
    potencia = [v["gpu_estado"]["potencia_w"] for v in vs]
    motivos = sorted({m for v in vs for m in v["gpu_estado"]["motivos"]})
    return [f"- Reloj de la GPU en las ventanas: {min(relojes):.0f}–{max(relojes):.0f} MHz "
            f"(referencia {corrida.get('reloj_referencia') or 0:.0f}); potencia {min(potencia):.0f}–"
            f"{max(potencia):.0f} W; temperatura máxima {max(temps):.0f} °C.",
            f"- Motivos de freno vistos: {', '.join(motivos) or 'ninguno'}."]


def markdown(corrida: dict) -> str:
    op, inst = corrida["opciones"], corrida["instalacion"]
    aj = corrida.get("ajustes_efectivos", {})
    descartadas = [v for v in corrida["ventanas"] if not v.get("valida", True)]
    lineas = [
        f"# Corrida {corrida['etiqueta']}", "",
        f"- Fecha: {corrida['fecha']}; duración {corrida['duracion_s'] / 60:.1f} min "
        f"({len(corrida['ventanas'])} ventanas, {corrida.get('cambios', 0)} cambios de variante, "
        f"{sum(1 for e in corrida.get('eventos', []) if e['tipo'] == 'relanzar')} relanzamientos).",
        f"- Juego: {inst['origen']}; mods {'sí' if corrida.get('mods') else 'no'}.",
        f"- Pack base: `{corrida.get('base')}`. Variantes: " + "; ".join(
            f"**{v['nombre']}**" + (f" (pack `{v['pack']}`)" if v.get("pack") else "")
            + (f" OPC {v['opc']}" if v.get("opc") else "") + (f" archivos {list(v['archivos'])}" if v.get("archivos") else "")
            for v in corrida["variantes"]) + ".",
        f"- Método: {op['rondas']} ventanas de {_f(op['segundos'], 0)} s por variante y escena, alternando "
        f"(A B, B A…), {_f(op['calentamiento'], 0)} s de calentamiento tras fijar la escena y sin chunks pendientes.",
        f"- Ajustes de la medida: {aj.get('resumen', '—')}.",
        "", "## Resultado", "", *_tabla_resultados(corrida), "",
    ]
    if descartadas:
        lineas += ["Ventanas descartadas: " + "; ".join(
            f"{v['escena']} {v['variante']} r{v['ronda']} ({', '.join(v['descartada_por'])})" for v in descartadas), ""]
    lineas += ["## GPU", "", *_gpu(corrida), "", "## Desglose por pasada", "", *_tabla_detalle(corrida), ""]
    return "\n".join(lineas)


def diferencia(a: dict, b: dict, var_a: str | None = None, var_b: str | None = None,
               minimo_ms: float = 0.0) -> str:
    """Compara la variante `var_a` de la corrida `a` con `var_b` de `b`, escena a escena."""
    var_a = var_a or a["variantes"][0]["nombre"]
    var_b = var_b or b["variantes"][0]["nombre"]
    filas = [f"# Diferencia: {a['etiqueta']}/{var_a} → {b['etiqueta']}/{var_b}", "",
             "| escena | A mediana (IQR) | B mediana (IQR) | B − A | IC 95 % | veredicto |",
             "|---|---|---|---|---|---|"]
    for e in escenas_de(a):
        ma, mb = muestras(a, e, var_a), muestras(b, e, var_b)
        if not ma or not mb:
            continue
        ra, rb = estadistica.resumir(ma), estadistica.resumir(mb)
        d = estadistica.diferencia(ma, mb, minimo_ms=minimo_ms)
        filas.append(f"| {e} | {_f(ra.mediana)} ({_f(ra.iqr)}) | {_f(rb.mediana)} ({_f(rb.iqr)}) | "
                     f"{_f(d.delta)} | {_f(d.bajo)} … {_f(d.alto)} | {d.veredicto} |")
    return "\n".join(filas) + "\n"
