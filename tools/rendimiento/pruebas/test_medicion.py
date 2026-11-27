"""Pruebas de lo que la medida de rendimiento hace sin el juego.

Por qué: si la estadística da un veredicto falso, se aceptan o se tiran optimizaciones por ruido; si el plan no
alterna, la deriva térmica se lee como diferencia; si una variante se monta mal (una OPC que no cambia, un archivo
que no se copia), se miden dos veces lo mismo y la diferencia sale «dentro del ruido» sin avisar; si los ajustes no
quedan fijados (VSync, resolución), la corrida mide otra cosa. Nada de eso se ve en el informe: hay que probarlo aquí.
Ejecutar: python3 -m unittest discover -s tools/rendimiento/pruebas
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medicion import ajustes, corrida, escenas, estadistica, gpu, informe, variantes  # noqa: E402


class Estadistica(unittest.TestCase):
    def test_cuartiles_como_numpy(self):
        v = [1, 2, 3, 4, 5, 6, 7, 8]
        self.assertAlmostEqual(estadistica.cuartil(v, 0.25), 2.75)
        self.assertAlmostEqual(estadistica.cuartil(v, 0.75), 6.25)
        self.assertEqual(estadistica.resumir(v).iqr, 3.5)

    def test_lo_mismo_queda_dentro_del_ruido(self):
        a = [19.4, 19.5, 19.6, 19.45, 19.55, 19.5]
        b = [19.5, 19.4, 19.6, 19.55, 19.45, 19.5]
        self.assertEqual(estadistica.diferencia(a, b).veredicto, "dentro del ruido")

    def test_una_diferencia_clara_se_ve(self):
        a = [19.4, 19.5, 19.6, 19.45, 19.55, 19.5]
        b = [x - 1.4 for x in a]
        d = estadistica.diferencia(a, b)
        self.assertEqual(d.veredicto, "más rápido")
        self.assertAlmostEqual(d.delta, -1.4)
        self.assertLess(d.alto, 0)

    def test_el_minimo_tapa_lo_despreciable(self):
        a = [10.0, 10.01, 10.02, 10.0, 10.01, 10.02]
        b = [x + 0.05 for x in a]
        self.assertEqual(estadistica.diferencia(a, b).veredicto, "más lento")
        self.assertEqual(estadistica.diferencia(a, b, minimo_ms=0.1).veredicto, "dentro del ruido")

    def test_es_reproducible(self):
        a, b = [1.0, 2.0, 3.0, 4.0], [2.0, 3.0, 4.0, 5.0]
        self.assertEqual(estadistica.diferencia(a, b), estadistica.diferencia(a, b))

    def test_media_por_pares_quita_el_impar(self):
        self.assertEqual(estadistica.media_por_pares([12.0, 26.0, 12.0, 26.0, 12.0]), 19.0)


class Plan(unittest.TestCase):
    def test_alterna_y_reparte(self):
        pasos = corrida.planificar(["bosque"], ["A", "B"], 6)
        self.assertEqual("".join(p.variante for p in pasos), "ABBAABBAABBA")
        self.assertEqual(sum(p.variante == "A" for p in pasos), 6)

    def test_la_escena_siguiente_empieza_donde_acabo(self):
        pasos = corrida.planificar(["bosque", "cueva"], ["A", "B"], 3)
        cortes = [i for i in range(1, len(pasos)) if pasos[i].escena != pasos[i - 1].escena]
        i = cortes[0]
        self.assertEqual(pasos[i].variante, pasos[i - 1].variante)

    def test_tres_variantes(self):
        pasos = corrida.planificar(["bosque"], ["A", "B", "C"], 2)
        self.assertEqual("".join(p.variante for p in pasos), "ABCCBA")
        self.assertEqual(corrida.cambios_de_variante(pasos), 4)


class Ajustes(unittest.TestCase):
    def test_fija_lo_de_la_medida_y_deja_lo_del_dueño(self):
        with tempfile.TemporaryDirectory() as t:
            o, d = Path(t, "o"), Path(t, "d")
            o.mkdir(), d.mkdir()
            (o / "options.txt").write_text('enableVsync:true\nmaxFps:150\ninactivityFpsLimit:"afk"\n')
            (o / "horizon-graphics.txt").write_text("resolutionScale:75\ndynamicResolution:true\nlodDistance:32\n")
            quedan = ajustes.preparar(o, d, {"maxFps": "260"})
            texto = (d / "options.txt").read_text()
            self.assertIn("enableVsync:false", texto)
            self.assertIn("maxFps:260", texto)
            self.assertIn('inactivityFpsLimit:"minimized"', texto)
            self.assertEqual(quedan["horizon-graphics.txt"]["resolutionScale"], "100")
            self.assertEqual(quedan["horizon-graphics.txt"]["lodDistance"], "32")

    def test_una_clave_desconocida_es_un_error(self):
        with self.assertRaises(KeyError):
            ajustes.repartir({"noExiste": "1"}, {"options.txt": {"maxFps"}})
        self.assertEqual(ajustes.repartir({"graficos:nuevo": "1"}, {})["horizon-graphics.txt"]["nuevo"], "1")


class Variantes(unittest.TestCase):
    def _pack(self, raiz: Path) -> Path:
        p = raiz / "base"
        (p / "opciones").mkdir(parents=True)
        (p / "horizon-shaders.toml").write_text('id = "x"\n')
        (p / "opciones" / "a.wgsl").write_text("const OPC_X: u32 = 0u;\nconst OPC_XY: f32 = 1.0;\n")
        return p

    def test_opc_y_archivos(self):
        with tempfile.TemporaryDirectory() as t:
            base = self._pack(Path(t))
            nuevo = Path(t, "otro.toml")
            nuevo.write_text('id = "y"\n')
            v = variantes.Variante("v", archivos={"horizon-shaders.toml": nuevo}, opc={"OPC_X": "4u"})
            c = variantes.materializar(v, base, Path(t, "montadas"))
            self.assertIn("const OPC_X: u32 = 4u;", (c / "opciones/a.wgsl").read_text())
            self.assertIn("const OPC_XY: f32 = 1.0;", (c / "opciones/a.wgsl").read_text())
            self.assertTrue(variantes.manifiesto_distinto(base, c))
            self.assertIn("0u", (base / "opciones/a.wgsl").read_text())

    def test_opc_que_no_existe(self):
        with tempfile.TemporaryDirectory() as t:
            base = self._pack(Path(t))
            with self.assertRaises(ValueError):
                variantes.materializar(variantes.Variante("v", opc={"OPC_NO": "1u"}), base, Path(t, "m"))

    def test_los_enlaces_se_copian_como_archivos(self):
        with tempfile.TemporaryDirectory() as t:
            real = self._pack(Path(t))
            enlazado = Path(t, "enlazado")
            (enlazado / "opciones").mkdir(parents=True)
            for f in ("horizon-shaders.toml", "opciones/a.wgsl"):
                (enlazado / f).symlink_to(real / f)
            c = variantes.materializar(variantes.Variante("v"), enlazado, Path(t, "m"))
            self.assertFalse((c / "opciones/a.wgsl").is_symlink())

    def test_activar_intercambia_la_carpeta(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t, "a"), Path(t, "b")
            a.mkdir(), b.mkdir()
            Path(a, "x").write_text("a")
            Path(b, "x").write_text("b")
            activo = Path(t, "pack")
            variantes.activar(activo, a)
            variantes.activar(activo, b)
            self.assertFalse(activo.is_symlink())
            self.assertEqual(Path(activo, "x").read_text(), "b")
            self.assertEqual(Path(a, "x").read_text(), "a")
            self.assertFalse(Path(t, "pack.nuevo").exists())

    def test_formas_cortas_y_archivo(self):
        v = variantes.leer_corta("sin-vol:OPC_DEPURACION_QUITAR=1u,OPC_Y=2.0", Path("/"))
        self.assertEqual(v.opc, {"OPC_DEPURACION_QUITAR": "1u", "OPC_Y": "2.0"})
        self.assertEqual(variantes.leer_corta("p1b=packs/p1b", Path("/x")).pack, Path("/x/packs/p1b"))
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "v.toml")
            f.write_text('base = "base"\n[[variante]]\nnombre = "A"\n[[variante]]\nnombre = "B"\n'
                         'opc = { OPC_X = "1u" }\nrelanzar = true\n')
            base, lista = variantes.leer_archivo(f)
            self.assertEqual(base, Path(t, "base").resolve())
            self.assertEqual([v.nombre for v in lista], ["A", "B"])
            self.assertTrue(lista[1].relanzar)


class Gpu(unittest.TestCase):
    CSV = ("2026/11/27 11:40:00.000, 1800, 5500, 50.1, 60, 0x0000000000000004, 98, P0\n"
           "2026/11/27 11:40:00.500, 1810, 5500, 51.0, 61, 0x0000000000000000, 97, P0\n"
           "basura\n"
           "2026/11/27 11:40:01.000, 1200, 5500, 40.0, 87, 0x0000000000000020, 99, P0\n")

    def test_lee_y_resume(self):
        m = gpu.leer_csv(self.CSV)
        self.assertEqual(len(m), 3)
        bien = gpu.resumir_ventana(m, m[0].t, m[1].t, reloj_referencia=1800)
        self.assertFalse(bien["frenada"])
        self.assertIn("tope de potencia (sw)", bien["motivos"])
        mal = gpu.resumir_ventana(m, m[0].t, m[2].t)
        self.assertTrue(mal["frenada"])

    def test_reloj_bajo_es_frenada(self):
        m = gpu.leer_csv(self.CSV)[:2]
        self.assertTrue(gpu.resumir_ventana(m, m[0].t, m[1].t, reloj_referencia=2100)["frenada"])


class Informe(unittest.TestCase):
    def _corrida(self, desplazamiento=0.0):
        ventanas = []
        for i, (va, vb) in enumerate(zip([19.4, 19.5, 19.6, 19.5], [18.0, 18.1, 17.9, 18.0])):
            ventanas += [{"escena": "bosque", "variante": "A", "ronda": i, "gpu_media": va, "valida": True},
                         {"escena": "bosque", "variante": "B", "ronda": i, "gpu_media": vb + desplazamiento,
                          "valida": True}]
        ventanas.append({"escena": "bosque", "variante": "A", "ronda": 9, "gpu_media": 40.0, "valida": False,
                         "descartada_por": ["GPU frenada"]})
        return {"etiqueta": "x", "fecha": "hoy", "duracion_s": 60, "instalacion": {"origen": "prueba"},
                "variantes": [{"nombre": "A"}, {"nombre": "B"}], "opciones": {"rondas": 4, "segundos": 5,
                                                                              "calentamiento": 3},
                "ventanas": ventanas, "detalle": [{"escena": "bosque", "variante": "A",
                                                   "gpu": {"avg_ms": 19.5}, "gpu_passes": {"World": 1.0},
                                                   "shader_passes": {"TAA": 0.5}}]}

    def test_resultados_descartan_y_comparan(self):
        filas = informe.resultados(self._corrida())
        self.assertEqual(filas[0]["resumen"]["n"], 4)
        self.assertEqual(filas[1]["diferencia"]["veredicto"], "más rápido")
        texto = informe.markdown(self._corrida())
        self.assertIn("sin atribuir", texto)
        self.assertIn("18,00", texto)
        self.assertIn("GPU frenada", texto)

    def test_diferencia_entre_corridas(self):
        texto = informe.diferencia(self._corrida(), self._corrida(1.4), "B", "B")
        self.assertIn("más lento", texto)

    def test_escenas_conocidas(self):
        self.assertEqual([e.nombre for e in escenas.elegir(["bosque", "cueva"])], ["bosque", "cueva"])
        with self.assertRaises(KeyError):
            escenas.elegir(["marte"])
        self.assertIn("weather rain", escenas.ESCENAS["lluvia"].fijar())


if __name__ == "__main__":
    unittest.main()
