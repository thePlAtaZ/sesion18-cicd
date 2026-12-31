"""Genera el PDF y el ZIP de entrega a partir del informe y las evidencias."""

import hashlib
import json
import re
import textwrap
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "entrega"
OUT.mkdir(exist_ok=True)
regular = Path("C:/Windows/Fonts/segoeui.ttf")
bold = Path("C:/Windows/Fonts/segoeuib.ttf")
if regular.exists() and bold.exists():
    pdfmetrics.registerFont(TTFont("Informe", str(regular)))
    pdfmetrics.registerFont(TTFont("InformeBold", str(bold)))
    pdfmetrics.registerFontFamily(
        "Informe", normal="Informe", bold="InformeBold", italic="Informe", boldItalic="InformeBold"
    )
    fuente, negrita = "Informe", "InformeBold"
else:
    fuente, negrita = "Helvetica", "Helvetica-Bold"
styles = getSampleStyleSheet()
styles.add(
    ParagraphStyle(
        "InformeBody",
        fontName=fuente,
        fontSize=9.1,
        leading=13,
        spaceAfter=6,
        textColor=colors.HexColor("#223447"),
    )
)
styles.add(
    ParagraphStyle(
        "InformeTitle",
        fontName=negrita,
        fontSize=23,
        leading=28,
        spaceAfter=16,
        textColor=colors.HexColor("#103c55"),
    )
)
styles.add(
    ParagraphStyle(
        "InformeH2",
        fontName=negrita,
        fontSize=13.2,
        leading=17,
        spaceBefore=13,
        spaceAfter=8,
        keepWithNext=True,
        textColor=colors.HexColor("#087f8c"),
    )
)
styles.add(
    ParagraphStyle(
        "Celda", fontName=fuente, fontSize=7.6, leading=10, spaceAfter=0, splitLongWords=True
    )
)
styles.add(
    ParagraphStyle(
        "CodigoInforme",
        fontName="Courier",
        fontSize=7.5,
        leading=10,
        leftIndent=8,
        rightIndent=5,
        spaceBefore=5,
        spaceAfter=8,
        backColor=colors.HexColor("#f1f5f8"),
    )
)


def inline(texto):
    texto = escape(texto)
    texto = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<a href="{m[2]}" color="#087f8c">{m[1]}</a>', texto
    )
    texto = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", texto)
    texto = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', texto)
    return texto


contenido = []
lineas = (ROOT / "INFORME-PRACTICA.md").read_text(encoding="utf-8").splitlines()
i = 0
while i < len(lineas):
    linea = lineas[i]
    if not linea.strip():
        i += 1
        continue
    if linea.startswith("!["):
        imagen_md = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", linea)
        if imagen_md is None:
            raise ValueError("Referencia de imagen del informe no válida.")
        ruta = (ROOT / imagen_md[2]).resolve()
        if not ruta.is_relative_to(ROOT):
            raise ValueError("La figura debe pertenecer a la entrega.")
        figura = Image(str(ruta))
        escala = (A4[0] - 34 * mm) / figura.imageWidth
        figura.drawWidth = figura.imageWidth * escala
        figura.drawHeight = figura.imageHeight * escala
        contenido.append(
            KeepTogether([figura, Paragraph(inline(imagen_md[1]), styles["InformeBody"])])
        )
        i += 1
        continue
    if linea.startswith("```"):
        bloque = []
        i += 1
        while i < len(lineas) and not lineas[i].startswith("```"):
            bloque.extend(
                textwrap.wrap(lineas[i], width=100, replace_whitespace=False, drop_whitespace=False)
                or [""]
            )
            i += 1
        contenido.append(KeepTogether([Preformatted("\n".join(bloque), styles["CodigoInforme"])]))
        i += 1
        continue
    if linea.startswith("| "):
        filas = []
        while i < len(lineas) and lineas[i].startswith("|"):
            partes = [c.strip() for c in lineas[i].strip().strip("|").split("|")]
            if not all(re.fullmatch(r"[:\- ]+", c) for c in partes):
                filas.append([Paragraph(inline(c), styles["Celda"]) for c in partes])
            i += 1
        n = len(filas[0])
        ancho = A4[0] - 34 * mm
        if n == 8:
            pesos = [0.35, 0.85, 0.9, 0.95, 0.95, 1, 0.95, 0.95]
            anchos = [ancho * p / sum(pesos) for p in pesos]
        elif n == 2:
            anchos = [ancho * 0.42, ancho * 0.58]
        else:
            anchos = [ancho / n] * n
        tabla = Table(filas, colWidths=anchos, repeatRows=1, hAlign="LEFT")
        tabla.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dceef1")),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f5f8fa")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.HexColor("#087f8c")),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#d4dfe8")),
                ]
            )
        )
        contenido.append(KeepTogether([tabla, Spacer(1, 8)]))
        continue
    if linea.startswith("# "):
        contenido.append(Paragraph(inline(linea[2:]), styles["InformeTitle"]))
        i += 1
        continue
    if linea.startswith("## "):
        contenido.append(Paragraph(inline(linea[3:]), styles["InformeH2"]))
        i += 1
        continue
    parrafo = [linea]
    i += 1
    while i < len(lineas) and lineas[i].strip() and not lineas[i].startswith(("#", "|", "```")):
        parrafo.append(lineas[i])
        i += 1
    contenido.append(Paragraph(inline(" ".join(parrafo)), styles["InformeBody"]))


def pagina(canvas, documento):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#d5e0e8"))
    canvas.line(17 * mm, 16 * mm, A4[0] - 17 * mm, 16 * mm)
    canvas.setFont(fuente, 8)
    canvas.setFillColor(colors.HexColor("#596c7a"))
    canvas.drawString(17 * mm, 11 * mm, "AI Engineer | Sesión 18 | Ernesto de la Plata")
    canvas.drawRightString(A4[0] - 17 * mm, 11 * mm, str(documento.page))
    canvas.restoreState()


pdf = OUT / "Informe_Sesion18.pdf"
doc = SimpleDocTemplate(
    str(pdf),
    pagesize=A4,
    leftMargin=17 * mm,
    rightMargin=17 * mm,
    topMargin=17 * mm,
    bottomMargin=22 * mm,
    title="Práctica Sesión 18 - CI/CD y monitorizacion",
    author="Ernesto de la Plata",
)
doc.build(contenido, onFirstPage=pagina, onLaterPages=pagina)

# Conservar solo los metadatos de identificación del informe.
writer = PdfWriter()
writer.clone_document_from_reader(PdfReader(pdf))
writer.metadata = {
    "/Title": "Práctica Sesión 18 - CI/CD y monitorizacion",
    "/Author": "Ernesto de la Plata",
}
if "/Metadata" in writer.root_object:
    del writer.root_object["/Metadata"]
with (OUT / "Informe_Sesion18.tmp.pdf").open("wb") as f:
    writer.write(f)
(OUT / "Informe_Sesion18.tmp.pdf").replace(pdf)

archivos = [
    ROOT / nombre
    for nombre in [
        "README.md",
        "INFORME-PRACTICA.md",
        "app.py",
        "config.py",
        "modelos.py",
        "proveedor.py",
        "Dockerfile",
        ".dockerignore",
        ".gitignore",
        ".gitattributes",
        ".python-version",
        ".env.example",
        "pyproject.toml",
        "requirements.txt",
        "requirements.in",
        "requirements-dev.txt",
        "requirements-dev.in",
        "requirements-ops.txt",
        "requirements-ops.in",
    ]
]
for carpeta in (".github", "tests", "scripts", "aws", "cambios", "evidencias"):
    archivos.extend(
        p
        for p in (ROOT / carpeta).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    )
archivos.append(pdf)
manifiesto = {
    str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in archivos
}
(OUT / "SHA256.json").write_text(json.dumps(manifiesto, indent=2), encoding="utf-8")
archivos.append(OUT / "SHA256.json")
archivo_zip = OUT / "Practica_Sesion18.zip"
with zipfile.ZipFile(archivo_zip, "w", zipfile.ZIP_DEFLATED) as z:
    for p in archivos:
        z.write(p, str(p.relative_to(ROOT)).replace("\\", "/"))
print(f"PDF: {pdf.name}; ZIP: {archivo_zip.name}; archivos: {len(archivos)}")
