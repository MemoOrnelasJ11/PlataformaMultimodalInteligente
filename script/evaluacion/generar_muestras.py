"""Genera archivos de prueba para los experimentos (uno por modalidad).

    ventas_q3.txt           texto plano
    minuta.docx             documento de Word con tabla e imagen embebida
    grafica_ventas.png      imagen (gráfica de barras con cifras)
    reporte_escaneado.pdf   PDF escaneado (sin texto digital: lo lee el modelo como imagen)
    nota_voz.wav            audio con voz en español (usa el comando `say` de macOS)

Uso (desde script/):  .venv/bin/python evaluacion/generar_muestras.py
"""
from __future__ import annotations

import io
import random
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

DESTINO = Path(__file__).parent / "muestras"
FUENTES = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
           "/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def fuente(tam: int):
    for f in FUENTES:
        if Path(f).exists():
            return ImageFont.truetype(f, tam)
    return ImageFont.load_default(size=tam)


def texto() -> None:
    (DESTINO / "ventas_q3.txt").write_text(
        "Informe de ventas del tercer trimestre de 2026.\n\n"
        "Las ventas totales del trimestre fueron de 1.2 millones de pesos. La región Norte fue la de mayor "
        "venta y creció 15 por ciento respecto al trimestre anterior. El producto estrella fue el sensor Aurora.\n"
        "La meta para el cuarto trimestre es llegar a 1.5 millones.\n", encoding="utf-8")


def grafica() -> bytes:
    im = Image.new("RGB", (900, 600), "white")
    d = ImageDraw.Draw(im)
    d.text((40, 25), "Ventas Q3 2026 por región (miles de pesos)", fill="black", font=fuente(30))
    datos = [("Norte", 520, "#1f77b4"), ("Centro", 410, "#ff7f0e"), ("Sur", 270, "#2ca02c")]
    for i, (reg, val, color) in enumerate(datos):
        x = 120 + i * 250
        alto = int(val * 0.8)
        d.rectangle([x, 520 - alto, x + 150, 520], fill=color)
        d.text((x + 40, 520 - alto - 40), str(val), fill="black", font=fuente(28))
        d.text((x + 35, 530), reg, fill="black", font=fuente(28))
    d.line([90, 520, 860, 520], fill="black", width=3)
    d.text((560, 80), "Total: 1,200", fill="black", font=fuente(28))
    b = io.BytesIO()
    im.save(b, "PNG")
    (DESTINO / "grafica_ventas.png").write_bytes(b.getvalue())
    return b.getvalue()


def minuta(png: bytes) -> None:
    import docx
    from docx.shared import Inches

    d = docx.Document()
    d.add_heading("Minuta de la reunión de presupuesto", 1)
    d.add_paragraph("Fecha: 10 de noviembre de 2026. Asistentes: Karla, Edgar, Bethzy, Dereck y Guillermo.")
    d.add_paragraph("El presupuesto aprobado para el proyecto Halcón es de 3.4 millones de pesos. "
                    "La entrega final se programó para el 15 de diciembre.")
    t = d.add_table(rows=3, cols=2)
    for fila, (a, b) in zip(t.rows, [("Concepto", "Monto"), ("Servidores", "1.1 M"), ("Licencias", "0.6 M")]):
        fila.cells[0].text, fila.cells[1].text = a, b
    d.add_paragraph("Se anexa la gráfica de ventas del trimestre:")
    d.add_picture(io.BytesIO(png), width=Inches(4))
    d.save(DESTINO / "minuta.docx")


def pdf_escaneado() -> None:
    w, h = 1275, 1650  # carta a 150 dpi
    im = Image.new("L", (w, h), 250)
    d = ImageDraw.Draw(im)
    y = 120
    d.text((110, y), "REPORTE ANUAL 2026 — FINCA ESPERANZA", fill=20, font=fuente(40))
    y += 110
    for linea in ["La cosecha de café de la finca Esperanza fue de 820 toneladas.",
                  "El precio promedio de venta fue de 4,350 pesos por quintal.",
                  "Se contrataron 46 trabajadores de temporada.",
                  "", "Producción por variedad:", "  Typica .......... 310 t", "  Bourbon ......... 290 t",
                  "  Geisha .......... 220 t"]:
        d.text((110, y), linea, fill=30, font=fuente(30))
        y += 55
    random.seed(4)
    for _ in range(4000):  # ruido de escáner
        im.putpixel((random.randrange(w), random.randrange(h)), random.randrange(120, 230))
    im = im.rotate(0.7, fillcolor=250).filter(ImageFilter.GaussianBlur(0.6))
    im.convert("RGB").save(DESTINO / "reporte_escaneado.pdf", "PDF", resolution=150)


def audio() -> bool:
    if not shutil.which("say") or not shutil.which("afconvert"):
        print("· Sin `say`/`afconvert` (solo macOS): se omite nota_voz.wav")
        return False
    aiff = DESTINO / "nota_voz.aiff"
    frase = ("Hola equipo, les recuerdo que la reunión de revisión del proyecto será el jueves a las diez de la "
             "mañana en la sala tres. Por favor traigan el reporte de ventas.")
    for voz in ("Paulina", "Mónica", "Monica", "Juan", ""):
        args = ["say", "-o", str(aiff)] + (["-v", voz] if voz else []) + [frase]
        if subprocess.run(args, capture_output=True).returncode == 0:
            break
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", str(aiff), str(DESTINO / "nota_voz.wav")],
                   check=True)
    aiff.unlink(missing_ok=True)
    return True


def main() -> None:
    DESTINO.mkdir(exist_ok=True)
    texto()
    png = grafica()
    minuta(png)
    pdf_escaneado()
    audio()
    print("Muestras en", DESTINO)
    for p in sorted(DESTINO.iterdir()):
        print(f"  {p.name:24s} {p.stat().st_size / 1024:8.1f} KB")


if __name__ == "__main__":
    main()
