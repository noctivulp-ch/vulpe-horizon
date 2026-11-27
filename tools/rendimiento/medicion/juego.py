"""Lo único que habla con Horizon: lanzar, cerrar, órdenes de horizon-ctl, el log y la ventana.

Porqué: docs/rendimiento-como-medir.md §Cómo se abre el juego.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

LANZADOR = Path.home() / ".local/share/horizon-launcher"
# El ejecutable del lanzador (el de la entrada del menú); un cliente de una versión instalada solo arranca a
# través de él (`play`): directo sale con «cannot acquire launcher cache leases».
def lanzador_bin() -> Path:
    """`HORIZON_LAUNCHER`, si no el `Exec` de la entrada del menú del lanzador, si no `horizon-launcher`."""
    if os.environ.get("HORIZON_LAUNCHER"):
        return Path(os.environ["HORIZON_LAUNCHER"])
    entrada = Path.home() / ".local/share/applications/horizon-launcher.desktop"
    if entrada.exists():
        for linea in entrada.read_text().splitlines():
            if linea.startswith("Exec="):
                return Path(linea[5:].split('" ')[0].strip('"').split(" %")[0])
    return Path(shutil.which("horizon-launcher") or "horizon-launcher")


ZOCALO = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "vulpe-medir.sock"
INSTANCIAS = Path.home() / ".local/share/horizon/instances"

RE_CARGADO = re.compile(r"shader pack (\S+) (\S+): (.*) in (\d+) ms")
RE_RECHAZO = re.compile(r"shader pack (\S+) refused: (.*)")


class ErrorJuego(RuntimeError):
    pass


@dataclass(frozen=True)
class Instalacion:
    cliente: Path
    ctl: Path
    recursos: Path
    origen: str
    instancia: str | None = None   # con nombre: se abre con `horizon-launcher play --instance`

    def a_dict(self) -> dict:
        return {"cliente": str(self.cliente), "ctl": str(self.ctl), "recursos": str(self.recursos),
                "origen": self.origen}


def _recursos_junto_a(carpeta: Path) -> Path | None:
    hallados = sorted((carpeta / ".local/horizon-client").glob("*/horizon-resources.json"))
    return hallados[-1].parent if hallados else None


def de_instancia(nombre: str = "vulpe-pruebas") -> Instalacion:
    """El cliente de la versión que usa la instancia, según instances.json del lanzador."""
    datos = json.loads((LANZADOR / "instances.json").read_text())
    version = datos["instances"][nombre]["version"]
    carpeta = LANZADOR / "versions" / version
    recursos = _recursos_junto_a(carpeta)
    if recursos is None:
        raise ErrorJuego(f"{version} no tiene recursos preparados")
    return Instalacion(carpeta / "horizon-client", carpeta / "horizon-ctl", recursos,
                       f"instancia {nombre} ({version}), por horizon-launcher play", nombre)


def de_binario(cliente: Path, recursos: Path | None, ctl: Path | None = None) -> Instalacion:
    """Un horizon-client compilado a mano; su horizon-ctl al lado salvo que se diga otro."""
    cliente = cliente.resolve()
    ctl = (ctl or cliente.with_name("horizon-ctl")).resolve()
    recursos = recursos or _recursos_junto_a(cliente.parent)
    if recursos is None:
        raise ErrorJuego("hacen falta --recursos: no hay recursos preparados junto al binario")
    for p in (cliente, ctl):
        if not p.is_file():
            raise ErrorJuego(f"no existe {p}")
    return Instalacion(cliente, ctl, recursos.resolve(), f"--game {cliente}")


def hay_cliente_abierto() -> bool:
    return subprocess.run(["pgrep", "-x", "horizon-client"], capture_output=True).returncode == 0


class Juego:
    def __init__(self, inst: Instalacion, carpeta: Path, pack: Path, mundo: str = "VulpePrueba",
                 registro=print):
        self.inst = inst
        self.carpeta = carpeta
        self.pack = pack
        self.mundo = mundo
        self.registro = registro
        self.entorno = dict(os.environ, HORIZON_HOME=str(carpeta), HORIZON_SHADER_PACK=str(pack))
        self.log = carpeta / "logs" / "latest.log"
        self.abierto = False

    # --- horizon-ctl -------------------------------------------------------------------------
    def ctl(self, *args: str, timeout: float = 120) -> dict:
        r = subprocess.run([str(self.inst.ctl), "--socket", str(ZOCALO), *args], capture_output=True, text=True,
                           env=self.entorno, cwd=self.carpeta, timeout=timeout)
        try:
            return json.loads(r.stdout)
        except json.JSONDecodeError:
            return {"texto": r.stdout.strip(), "error": r.stderr.strip() or None}

    def orden(self, texto: str) -> dict:
        return self.ctl("command", texto)

    def estado(self) -> dict:
        return self.ctl("status")

    # --- abrir y cerrar ------------------------------------------------------------------------
    def abrir(self) -> dict:
        if hay_cliente_abierto():
            raise ErrorJuego("ya hay un horizon-client abierto: no es de esta corrida, no se toca")
        t0 = time.time()
        if self.inst.instancia:
            r = self._abrir_con_lanzador()
        else:
            r = self.ctl("launch", "--game", str(self.inst.cliente), "--resources", str(self.inst.recursos),
                         "--game-dir", str(self.carpeta), "--home", str(self.carpeta),
                         "--world", self.mundo, "--seed", "1", "--creative", "--wait", timeout=600)
        self.abierto = True
        self.ctl("wait-ready", "300", timeout=320)
        estado = self.estado()
        if estado.get("screen") != "playing":
            # «Missing mods» u otra pantalla: no se pulsa nada, se cierra.
            self.cerrar()
            raise ErrorJuego(f"pantalla inesperada al abrir: {estado.get('screen')} ({r})")
        self.ctl("key", "f1", "tap")
        return {"segundos": round(time.time() - t0, 1), "estado": estado}

    def _abrir_con_lanzador(self) -> dict:
        """La instancia como carpeta del juego (mundos, mods, cachés) y la nuestra como carpeta del jugador
        (`--player-dir`: options.txt, horizon-graphics.txt, logs), para no tocar los ajustes de la instancia."""
        extra = ["--player-dir", str(self.carpeta), "--home", str(self.carpeta), "--control-socket", str(ZOCALO)]
        orden = [str(lanzador_bin()), "play", "--instance", self.inst.instancia, "--world", self.mundo, "--creative"]
        for a in extra:
            orden += ["--arg", a]
        ZOCALO.unlink(missing_ok=True)
        salida = (self.carpeta / "lanzador.log").open("w")
        self._lanzador = subprocess.Popen(orden, stdout=salida, stderr=subprocess.STDOUT,
                                          env={k: v for k, v in self.entorno.items() if k != "HORIZON_HOME"},
                                          start_new_session=True)
        for _ in range(600):
            if self._lanzador.poll() is not None and not hay_cliente_abierto():
                raise ErrorJuego(f"el lanzador salió ({self._lanzador.returncode}); ver {salida.name}")
            if ZOCALO.exists() and "error" not in (r := self.ctl("hello", timeout=10)):
                return r
            time.sleep(0.5)
        raise ErrorJuego("el juego no abrió su zócalo de control en 300 s")

    def cerrar(self) -> None:
        if not self.abierto:
            return
        self.ctl("quit", timeout=30)
        for _ in range(60):
            if not hay_cliente_abierto():
                break
            time.sleep(1)
        lanzador = getattr(self, "_lanzador", None)
        if lanzador:
            try:
                lanzador.wait(timeout=30)
            except subprocess.TimeoutExpired:
                lanzador.terminate()
        self.abierto = False

    # --- esperar ---------------------------------------------------------------------------------
    def esperar_chunks(self, limite: float = 180) -> float:
        """Segundos hasta dos lecturas seguidas sin chunks pendientes."""
        t0, seguidas = time.time(), 0
        while time.time() - t0 < limite:
            seguidas = seguidas + 1 if self.estado().get("pending_chunks", 1) == 0 else 0
            if seguidas >= 2:
                break
            time.sleep(0.25)
        return round(time.time() - t0, 2)

    def foco(self) -> None:
        """Da el foco a la ventana de Horizon en niri (sin niri no hace nada)."""
        try:
            ventanas = json.loads(subprocess.run(["niri", "msg", "-j", "windows"], capture_output=True,
                                                 text=True, timeout=5).stdout)
            ids = [w["id"] for w in ventanas if w.get("app_id") == "horizon"]
            if ids:
                subprocess.run(["niri", "msg", "action", "focus-window", "--id", str(ids[0])],
                               capture_output=True, timeout=5)
        except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
            pass

    # --- log y recarga ----------------------------------------------------------------------------
    def posicion_log(self) -> int:
        return self.log.stat().st_size if self.log.exists() else 0

    def lineas_desde(self, pos: int) -> list[str]:
        if not self.log.exists():
            return []
        with self.log.open("rb") as f:
            f.seek(pos)
            return f.read().decode("utf-8", "replace").splitlines()

    def esperar_recarga(self, desde: int, limite: float = 90) -> tuple[str, str | None, float]:
        """('recargado', ms del juego, s) | ('rechazado', motivo, s) | ('sin respuesta', None, s)."""
        t0 = time.time()
        while time.time() - t0 < limite:
            for linea in self.lineas_desde(desde):
                if m := RE_RECHAZO.search(linea):
                    return "rechazado", m.group(2), time.time() - t0
                if m := RE_CARGADO.search(linea):
                    return "recargado", m.group(4), time.time() - t0
            time.sleep(0.25)
        return "sin respuesta", None, time.time() - t0

    # --- medir -----------------------------------------------------------------------------------
    def bench(self, segundos: float, raw: bool = True) -> dict:
        args = ["bench", str(segundos)] + (["raw"] if raw else [])
        return self.ctl(*args, timeout=segundos + 60)

    def perfil(self, segundos: int, destino: Path) -> Path | None:
        """Una captura `profile --gpu=detail` de `segundos`, movida a `destino`."""
        informes = self.carpeta / "reports"
        antes = set(informes.glob("*.hzperf")) if informes.exists() else set()
        self.ctl("profile", "client", "start", "--gpu=detail", "--seconds", str(segundos))
        time.sleep(segundos + 2)
        self.ctl("profile", "client", "stop")
        for _ in range(40):
            nuevos = set(informes.glob("*.hzperf")) - antes if informes.exists() else set()
            if nuevos:
                origen = max(nuevos, key=lambda p: p.stat().st_mtime)
                time.sleep(1)
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(origen, destino)
                return destino
            time.sleep(0.5)
        return None
