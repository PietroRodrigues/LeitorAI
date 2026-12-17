from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .config import OCR_SCRIPT

_RE_OCR_PAGINA = re.compile(r"^=== PAGINA (\d+) ===\s*$", flags=re.MULTILINE)


def _abrir_pymupdf(caminho: Path):
    try:
        import pymupdf  # type: ignore
    except ImportError:
        return None
    return pymupdf.open(str(caminho))


def contar_paginas(caminho: Path) -> int:
    doc = _abrir_pymupdf(caminho)
    if doc is not None:
        try:
            return len(doc)
        finally:
            doc.close()

    from pypdf import PdfReader

    return len(PdfReader(str(caminho)).pages)


def parse_paginas(spec: str | None, total: int) -> list[int]:
    """'5-40,42,50-' -> lista de índices 0-based."""
    if not spec:
        return list(range(total))
    paginas: set[int] = set()
    for parte in spec.split(","):
        parte = parte.strip()
        if not parte:
            continue
        if "-" in parte:
            ini_s, _, fim_s = parte.partition("-")
            ini = int(ini_s) if ini_s.strip() else 1
            fim = int(fim_s) if fim_s.strip() else total
        else:
            ini = fim = int(parte)
        for n in range(max(1, ini), min(total, fim) + 1):
            paginas.add(n - 1)
    return sorted(paginas)


class PdfDocumentExtractor:
    """Extrai texto de PDF com PyMuPDF e fallback para pypdf."""

    def extrair_paginas(self, caminho: Path, paginas: list[int]) -> list[str]:
        doc = _abrir_pymupdf(caminho)
        if doc is not None:
            textos: list[str] = []
            try:
                for i in paginas:
                    if i >= len(doc):
                        break
                    try:
                        textos.append(doc[i].get_text("text") or "")
                    except Exception:
                        textos.append("")
            finally:
                doc.close()
            return textos

        from pypdf import PdfReader

        reader = PdfReader(str(caminho))
        textos = []
        for i in paginas:
            if i >= len(reader.pages):
                break
            try:
                textos.append(reader.pages[i].extract_text() or "")
            except Exception:
                textos.append("")
        return textos


class OcrService:
    """OCR via Windows.Media.Ocr (PowerShell) para PDFs digitalizados."""

    def __init__(self, script: Path = OCR_SCRIPT) -> None:
        self.script = script

    def _rasterizar(self, caminho: Path, paginas: list[int], dpi: int, destino: Path) -> int:
        import pymupdf  # type: ignore

        doc = pymupdf.open(str(caminho))
        feitas = 0
        try:
            for i in paginas:
                if i >= len(doc):
                    break
                for tentativa_dpi in (dpi, 200, 150):
                    pix = doc[i].get_pixmap(dpi=tentativa_dpi)
                    if max(pix.width, pix.height) <= 9000 or tentativa_dpi == 150:
                        break
                pix.save(str(destino / f"{i + 1:04d}.png"))
                feitas += 1
        finally:
            doc.close()
        return feitas

    def ocr_paginas(self, caminho: Path, paginas: list[int], dpi: int, idioma: str) -> list[str]:
        if not self.script.exists():
            raise RuntimeError(f"script de OCR ausente: {self.script}")

        tmp = Path(tempfile.mkdtemp(prefix="leitor_ocr_"))
        try:
            feitas = self._rasterizar(caminho, paginas, dpi, tmp)
            if not feitas:
                return []
            saida = tmp / "ocr.txt"
            comando = [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.script),
                "-InputDir", str(tmp), "-OutputTxt", str(saida), "-Language", idioma,
            ]
            proc = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if not saida.exists():
                detalhe = (proc.stderr or proc.stdout or "").strip()[:400]
                raise RuntimeError(f"OCR falhou: {detalhe or 'sem saida do PowerShell'}")

            bruto = saida.read_text(encoding="utf-8")
            partes = _RE_OCR_PAGINA.split(bruto)
            por_pagina: dict[int, str] = {}
            for j in range(1, len(partes) - 1, 2):
                por_pagina[int(partes[j])] = partes[j + 1]
            return [por_pagina.get(i + 1, "") for i in paginas if (i + 1) in por_pagina]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
