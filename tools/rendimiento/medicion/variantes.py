"""Variantes del pack: qué son, cómo se leen y cómo se montan en carpetas completas.

Cada variante se materializa en su propia carpeta (copia real, sin enlaces); el juego ve siempre la misma ruta, una
carpeta que se intercambia de golpe con una copia de la variante. Porqué: docs/rendimiento-como-medir.md §Variantes.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Variante:
    nombre: str
    pack: Path | None = None              # carpeta entera en vez de la base
    archivos: dict[str, Path] = field(default_factory=dict)  # ruta en el pack -> archivo que la sustituye
    opc: dict[str, str] = field(default_factory=dict)        # OPC_X -> valor WGSL ("1u", "0.5", "true")
    relanzar: bool = False                # pedir siempre un juego nuevo al cambiar a ella

    def a_dict(self) -> dict:
        return {"nombre": self.nombre, "pack": str(self.pack) if self.pack else None,
                "archivos": {k: str(v) for k, v in self.archivos.items()}, "opc": self.opc,
                "relanzar": self.relanzar}


def leer_archivo(ruta: Path) -> tuple[Path | None, list[Variante]]:
    """Lee un archivo TOML de variantes (ver docs/rendimiento-como-medir.md §Variantes). Las rutas son
    relativas al archivo."""
    datos = tomllib.loads(ruta.read_text())
    raiz = ruta.parent
    rel = lambda p: (raiz / p).resolve()  # noqa: E731
    base = rel(datos["base"]) if "base" in datos else None
    variantes = []
    for v in datos.get("variante", []):
        variantes.append(Variante(
            nombre=v["nombre"],
            pack=rel(v["pack"]) if "pack" in v else None,
            archivos={k: rel(p) for k, p in v.get("archivos", {}).items()},
            opc={k: str(x) for k, x in v.get("opc", {}).items()},
            relanzar=bool(v.get("relanzar", False)),
        ))
    return base, variantes


def leer_corta(texto: str, cwd: Path) -> Variante:
    """`NOMBRE`, `NOMBRE=CARPETA` o `NOMBRE:OPC_X=1u,OPC_Y=2.0` (la forma de la línea de órdenes)."""
    if ":" in texto:
        nombre, resto = texto.split(":", 1)
        opc = {}
        for par in resto.split(","):
            clave, valor = par.split("=", 1)
            opc[clave.strip()] = valor.strip()
        return Variante(nombre, opc=opc)
    if "=" in texto:
        nombre, carpeta = texto.split("=", 1)
        return Variante(nombre, pack=(cwd / carpeta).resolve())
    return Variante(texto)


_CONST = r"^(\s*const\s+{}\s*(?::\s*[^=]+)?=\s*)([^;]+)(;)"


def sustituir_opc(carpeta: Path, opc: dict[str, str]) -> dict[str, str]:
    """Cambia el valor de cada `const OPC_X` en los .wgsl de `carpeta`. Cada nombre tiene que estar definido
    exactamente una vez. Devuelve nombre -> archivo tocado."""
    tocados = {}
    wgsl = sorted(carpeta.rglob("*.wgsl"))
    for nombre, valor in opc.items():
        patron = re.compile(_CONST.format(re.escape(nombre)), re.MULTILINE)
        hallados = [f for f in wgsl if patron.search(f.read_text())]
        if len(hallados) != 1:
            raise ValueError(f"{nombre}: definido en {len(hallados)} archivos del pack (hace falta 1)")
        f = hallados[0]
        f.write_text(patron.sub(lambda m: m.group(1) + valor + m.group(3), f.read_text(), count=1))
        tocados[nombre] = str(f.relative_to(carpeta))
    return tocados


def materializar(v: Variante, base: Path, destino: Path) -> Path:
    """Monta la variante en `destino/<nombre>` como copia real (los enlaces de la base se resuelven)."""
    origen = v.pack or base
    if not (origen / "horizon-shaders.toml").is_file():
        raise FileNotFoundError(f"{origen} no es un pack (falta horizon-shaders.toml)")
    carpeta = destino / v.nombre
    if carpeta.exists():
        shutil.rmtree(carpeta)
    shutil.copytree(origen, carpeta, symlinks=False)
    for rel, archivo in v.archivos.items():
        (carpeta / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(archivo, carpeta / rel)
    sustituir_opc(carpeta, v.opc)
    return carpeta


def _intercambiar(a: Path, b: Path) -> None:
    """renameat2(RENAME_EXCHANGE): cambia dos carpetas de nombre a la vez, sin un instante en que falte una."""
    libc = ctypes.CDLL(None, use_errno=True)
    AT_FDCWD, RENAME_EXCHANGE = -100, 2
    if libc.renameat2(AT_FDCWD, os.fsencode(a), AT_FDCWD, os.fsencode(b), RENAME_EXCHANGE) != 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e), str(a))


def activar(activo: Path, carpeta: Path) -> None:
    """Pone en `activo` (una carpeta real) una copia nueva de `carpeta`, intercambiándolas de golpe: el juego
    nunca ve un pack a medio copiar ni una carpeta que falta, y las fechas nuevas cambian su huella aunque el
    contenido sea el mismo (docs/rendimiento-como-medir.md §Variantes)."""
    nuevo = activo.with_name(activo.name + ".nuevo")
    if nuevo.exists():
        shutil.rmtree(nuevo)
    shutil.copytree(carpeta, nuevo, copy_function=shutil.copy)  # fechas nuevas: la huella siempre cambia
    if activo.is_symlink():
        activo.unlink()
    if activo.exists():
        _intercambiar(nuevo, activo)
        shutil.rmtree(nuevo)
    else:
        os.rename(nuevo, activo)


def manifiesto_distinto(a: Path, b: Path) -> bool:
    """Si cambia `horizon-shaders.toml` entre dos variantes (se anota: es lo que puede no recargar)."""
    return (a / "horizon-shaders.toml").read_bytes() != (b / "horizon-shaders.toml").read_bytes()
