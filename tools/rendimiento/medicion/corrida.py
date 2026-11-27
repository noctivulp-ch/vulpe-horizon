"""Una corrida: el plan (qué variante en qué escena y en qué orden) y su ejecución con el juego abierto una vez.

`planificar` es puro; `Corrida.ejecutar` aplica el plan. Porqué: docs/rendimiento-como-medir.md §Orden de las ventanas.
"""
from __future__ import annotations

import json
import shutil
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

from . import ajustes, estadistica, gpu, variantes
from .escenas import CONGELAR, Escena
from .juego import ErrorJuego, Juego


@dataclass(frozen=True)
class Paso:
    escena: str
    variante: str
    ronda: int


def planificar(escenas: list[str], nombres: list[str], rondas: int) -> list[Paso]:
    """Por escena, `rondas` bloques con todas las variantes, uno al derecho y otro al revés
    (A B, B A, A B…): cada variante queda a ambos lados de las demás y la deriva se reparte. Cada escena
    empieza por la variante con la que acabó la anterior, para ahorrar un cambio."""
    pasos: list[Paso] = []
    orden = list(nombres)
    for e in escenas:
        if pasos and pasos[-1].variante != orden[0]:
            orden.reverse()
        for r in range(rondas):
            bloque = orden if r % 2 == 0 else orden[::-1]
            pasos += [Paso(e, v, r) for v in bloque]
    return pasos


def cambios_de_variante(pasos: list[Paso]) -> int:
    return sum(1 for a, b in zip(pasos, pasos[1:]) if a.variante != b.variante)


@dataclass
class Opciones:
    rondas: int = 6
    segundos: float = 5.0
    calentamiento: float = 3.0
    detalle: bool = True
    detalle_segundos: float = 4.0
    perfil: int = 0               # segundos de captura profile --gpu=detail por escena y variante (0: no)
    capturas: bool = True
    fps_minimo: float = 15.0


class Corrida:
    def __init__(self, juego: Juego, salida: Path, lista: list[variantes.Variante], carpetas: dict[str, Path],
                 escenas: list[Escena], op: Opciones, registro=print):
        self.juego = juego
        self.salida = salida
        self.variantes = {v.nombre: v for v in lista}
        self.carpetas = carpetas
        self.escenas = {e.nombre: e for e in escenas}
        self.op = op
        self.registro = registro
        self.activa: str | None = None
        self.ventanas: list[dict] = []
        self.detalle: list[dict] = []
        self.eventos: list[dict] = []
        self.vistos: list[dict] = []

    # --- variantes ---------------------------------------------------------------------------------
    def _evento(self, tipo: str, **datos) -> None:
        datos.update(tipo=tipo, t=time.time())
        self.eventos.append(datos)
        self.registro(f"  · {tipo} {json.dumps({k: v for k, v in datos.items() if k not in ('tipo', 't')}, ensure_ascii=False)}")

    def _abrir(self, escena: Escena | None) -> None:
        desde = 0
        info = self.juego.abrir()
        estado, motivo, _ = self.juego.esperar_recarga(desde, limite=180)
        if estado != "recargado":
            raise ErrorJuego(f"el pack no cargó al abrir ({estado}: {motivo})")
        self._evento("abierto", segundos=info["segundos"], variante=self.activa, pack_ms=motivo)
        self.vistos.append(self._ajustes_vistos(info["estado"]))
        for o in CONGELAR:
            self.juego.orden(o)
        self.juego.ctl("gpu-passes", "on")
        if escena:
            self._llegar(escena)

    def _ajustes_vistos(self, estado: dict) -> dict:
        """Lo que el juego dice que usa (no lo que se escribió): se compara con lo pedido en el informe."""
        claves = ("enableVsync", "maxFps", "renderDistance", "inactivityFpsLimit", "pauseOnLostFocus", "fov")
        opciones = self.juego.ctl("options-get", *claves).get("options", {})
        r = estado.get("renderer") or {}
        return {"options": {k: (opciones.get(k) or {}).get("value") for k in claves},
                "renderer": {k: r.get(k) for k in ("present_mode", "resolution_scale", "dynamic_resolution",
                                                   "size", "backend", "gpu", "driver", "gpu_culling")},
                "display": estado.get("display")}

    def _relanzar(self, escena: Escena, motivo: str) -> None:
        self._evento("relanzar", motivo=motivo, variante=self.activa)
        self.juego.cerrar()
        self._abrir(escena)

    def cambiar(self, nombre: str, escena: Escena) -> None:
        if nombre == self.activa:
            return
        anterior = self.activa
        necesita = self.variantes[nombre].relanzar or (anterior and self.variantes[anterior].relanzar)
        pos = self.juego.posicion_log()
        variantes.activar(self.juego.pack, self.carpetas[nombre])
        self.activa = nombre
        if necesita:
            self._relanzar(escena, "la variante pide relanzar")
            return
        estado, dato, s = self.juego.esperar_recarga(pos)
        if estado == "rechazado":
            raise ErrorJuego(f"el juego rechaza la variante {nombre}: {dato}")
        if estado != "recargado":
            self._relanzar(escena, "no recargó en caliente")
            return
        self._evento("recarga", variante=nombre, pack_ms=int(dato), segundos=round(s, 1))

    # --- escenas -------------------------------------------------------------------------------------
    def _llegar(self, e: Escena) -> None:
        for o in e.fijar():
            self.juego.orden(o)
        espera = self.juego.esperar_chunks()
        for o in e.preparar:
            self.juego.orden(o)
        for o in e.fijar():
            self.juego.orden(o)
        espera += self.juego.esperar_chunks()
        time.sleep(e.espera_inicial)
        # Una ventana que se tira: la primera tras llegar sale más lenta (el juego se asienta) y siempre sería
        # de la misma variante (docs/rendimiento-como-medir.md §Orden de las ventanas).
        self.juego.foco()
        self.juego.bench(self.op.segundos, raw=False)
        self._evento("escena", escena=e.nombre, chunks_s=espera)

    def _fijar(self, e: Escena) -> float:
        for o in e.fijar():
            self.juego.orden(o)
        self.juego.ctl("look", str(e.mirada[0]), str(e.mirada[1]))
        return self.juego.esperar_chunks()

    def _ventana(self, e: Escena, paso: Paso) -> dict:
        for intento in range(3):
            chunks = self._fijar(e)
            time.sleep(self.op.calentamiento)
            self.juego.foco()
            t0 = time.time()
            b = self.juego.bench(self.op.segundos, raw=True)
            t1 = time.time()
            fps = b.get("avg_fps", 0.0)
            if fps >= self.op.fps_minimo:
                break
            self._evento("repetir", motivo=f"{fps:.1f} fps (¿sin foco?)", intento=intento + 1)
        crudo = b.get("gpu_ms") or []
        return {
            "escena": paso.escena, "variante": paso.variante, "ronda": paso.ronda, "t0": t0, "t1": t1,
            "chunks_s": chunks, "fps": fps, "fotogramas": b.get("frames"),
            "gpu_media": b.get("gpu", {}).get("avg_ms"),
            "gpu_pares": estadistica.media_por_pares(crudo) if len(crudo) >= 2 else None,
            "gpu_p50": b.get("gpu", {}).get("p50_ms"),
            "cpu_media": b.get("cpu", {}).get("avg_ms"), "fotograma_p50": b.get("p50_ms"),
            "gpu_passes": b.get("gpu_passes", {}), "shader_passes": b.get("shader_passes", {}),
            "crudo": {k: b.get(k) for k in ("gpu_ms", "cpu_ms", "frame_ms")},
        }

    def _detallar(self, e: Escena, orden: list[str]) -> None:
        for nombre in orden:
            self.cambiar(nombre, e)
            if self.op.detalle:
                self._fijar(e)
                self.juego.ctl("gpu-passes", "detail")
                time.sleep(self.op.calentamiento)
                self.juego.foco()
                b = self.juego.bench(self.op.detalle_segundos, raw=False)
                self.juego.ctl("gpu-passes", "on")
                self.detalle.append({"escena": e.nombre, "variante": nombre, **{
                    k: b.get(k) for k in ("gpu", "gpu_passes", "shader_passes", "gpu_pass_parts",
                                          "gpu_counters", "gpu_pass_detail", "avg_fps")}})
            if self.op.capturas:
                self.juego.ctl("screenshot", str(self.salida / "capturas" / f"{e.nombre}-{nombre}.png"))
            if self.op.perfil:
                ruta = self.juego.perfil(self.op.perfil, self.salida / "perfiles" / f"{e.nombre}-{nombre}.hzperf")
                self._evento("perfil", escena=e.nombre, variante=nombre, archivo=str(ruta) if ruta else None)

    def ejecutar(self, pasos: list[Paso]) -> None:
        (self.salida / "capturas").mkdir(parents=True, exist_ok=True)
        primera = pasos[0].variante
        variantes.activar(self.juego.pack, self.carpetas[primera])
        self.activa = primera
        self._abrir(None)
        escena_actual = None
        try:
            for i, paso in enumerate(pasos):
                e = self.escenas[paso.escena]
                if paso.escena != escena_actual:
                    self._llegar(e)
                    escena_actual = paso.escena
                self.cambiar(paso.variante, e)
                v = self._ventana(e, paso)
                self.ventanas.append(v)
                self.registro(f"[{i + 1}/{len(pasos)}] {paso.escena} {paso.variante} r{paso.ronda}: "
                              f"GPU {v['gpu_media']:.2f} ms, {v['fps']:.1f} fps")
                ultimo = i + 1 == len(pasos) or pasos[i + 1].escena != paso.escena
                if ultimo:
                    orden = [paso.variante] + [n for n in self.variantes if n != paso.variante]
                    self._detallar(e, orden)
        finally:
            self.juego.cerrar()


def marcar_frenadas(ventanas: list[dict], muestras: list[gpu.Muestra]) -> float | None:
    """Resume la GPU de cada ventana y marca las frenadas o sin foco (`valida`). Devuelve el reloj de
    referencia (mediana de los relojes de las ventanas)."""
    relojes = [gpu.resumir_ventana(muestras, v["t0"], v["t1"]).get("reloj_mhz") for v in ventanas]
    relojes = [r for r in relojes if r is not None]
    referencia = statistics.median(relojes) if relojes else None
    for v in ventanas:
        v["gpu_estado"] = gpu.resumir_ventana(muestras, v["t0"], v["t1"], referencia)
        motivos = []
        if v["gpu_estado"].get("frenada"):
            motivos.append("GPU frenada")
        if (v.get("fps") or 0) < 15:
            motivos.append("pocos fps")
        v["valida"] = not motivos
        v["descartada_por"] = motivos
    return referencia


def copiar_mundo(origen: Path, carpeta: Path, mundo: str) -> None:
    destino = carpeta / "saves" / mundo
    if not destino.exists() and (origen / "saves" / mundo).exists():
        shutil.copytree(origen / "saves" / mundo, destino, ignore=shutil.ignore_patterns("session.lock"))


def preparar_ajustes(origen: Path, carpeta: Path, extra: dict[str, str], mods: bool) -> dict:
    carpeta.mkdir(parents=True, exist_ok=True)
    quedan = ajustes.preparar(origen, carpeta, extra)
    for nombre in ("horizon-mods.txt", "horizon-native-mods", "config"):
        src, dst = origen / nombre, carpeta / nombre
        if dst.is_dir():
            shutil.rmtree(dst)
        elif dst.exists():
            dst.unlink()
        if mods and src.is_dir():
            shutil.copytree(src, dst)
        elif mods and src.exists():
            shutil.copyfile(src, dst)
    return quedan
