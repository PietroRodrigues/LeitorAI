from __future__ import annotations

import re

ABREVIACOES = [
    "Sr", "Sra", "Srs", "Dr", "Dra", "Drs", "Prof", "Profa", "Eng", "Exmo",
    "etc", "art", "arts", "pag", "pág", "p", "pp", "fig", "figs", "cap", "ed",
    "vol", "nº", "no", "av", "r", "cel", "tel", "obs", "ex", "vs", "cf", "inc",
    "ltda", "cia", "jr", "st", "sto", "sta", "mons", "sr", "dra",
]

RE_ABREV = re.compile(r"\b(" + "|".join(re.escape(a) for a in ABREVIACOES) + r")\.", re.IGNORECASE)
RE_NUMERO = re.compile(r"(\d)\.(\d)")
RE_FIM_FRASE = re.compile(r"(?<=[.!?…])\s+")
RE_ESPACO = re.compile(r"[ \t\u00a0]+")
RE_HIFEN = re.compile(r"(\w)-\s*\n\s*(\w)")
RE_SO_NUMERO = re.compile(r"^[\s\d\-–—.()\[\]]+$")
RE_CABECALHO_RUIM = re.compile(r"^(p[�a]g(ina)?\.?\s*\d+|\d+\s*[|/-]\s*\d+|\d+)$", re.IGNORECASE)
RE_PARENTESES = re.compile(r"\([^()]*\)")
RE_COLCHETES = re.compile(r"\[[^\[\]]*\]")
RE_CHAVES = re.compile(r"\{[^{}]*\}")
RE_SUBTITULO_NUM = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s*(?=[A-Za-zÀ-ÿ\"'“”«»])")


def _remover_delimitados(texto: str) -> str:
    anterior = None
    while anterior != texto:
        anterior = texto
        texto = RE_PARENTESES.sub(" ", texto)
        texto = RE_COLCHETES.sub(" ", texto)
        texto = RE_CHAVES.sub(" ", texto)
    texto = re.sub(r"[()\[\]{}]", " ", texto)
    return texto


def _normalizar_aspas(texto: str) -> str:
    abre_chars = {"\u201c", "\u00ab", "\u201e", "\u2018", "\u2039"}
    fecha_chars = {"\u201d", "\u00bb", "\u2019", "\u203a"}
    out: list[str] = []
    aberta = False
    for i, ch in enumerate(texto):
        if ch in abre_chars and ch not in fecha_chars:
            out.append(" . abre aspas. ")
            aberta = True
        elif ch in fecha_chars and ch not in abre_chars:
            out.append(" fecha aspas. ")
            aberta = False
        elif ch == "\u201d":
            prev = texto[i - 1] if i > 0 else " "
            if (not aberta) and (prev.isspace() or prev in "([{\n"):
                out.append(" . abre aspas. ")
                aberta = True
            else:
                out.append(" fecha aspas. ")
                aberta = False
        elif ch == '"':
            if not aberta:
                out.append(" . abre aspas. ")
                aberta = True
            else:
                out.append(" fecha aspas. ")
                aberta = False
        elif ch == "'":
            prev = texto[i - 1] if i > 0 else " "
            nxt = texto[i + 1] if i + 1 < len(texto) else " "
            parece_abre = (not aberta) and (prev.isspace() or prev in "([{\n,:;.!?") and (nxt.isalpha() or nxt in '"\u201c\u00ab')
            parece_fecha = aberta and (prev.isalnum() or prev in ".,;:!?") and (nxt.isspace() or nxt in ")]}\n,.;:!?" or i + 1 == len(texto))
            if parece_abre:
                out.append(" . abre aspas. ")
                aberta = True
            elif parece_fecha:
                out.append(" fecha aspas. ")
                aberta = False
            else:
                out.append(ch)
        else:
            out.append(ch)
    return "".join(out)


def normalizar_para_fala(texto: str) -> str:
    texto = _remover_delimitados(texto)
    texto = _normalizar_aspas(texto)
    texto = RE_ESPACO.sub(" ", texto)
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    texto = re.sub(r"\s*([,;:])\s*\.\s*(abre aspas)\s*\.", r". \2.", texto)
    texto = re.sub(r"\s*([,;:!?])\s*(fecha aspas)\s*\.", r" \2.", texto)
    texto = re.sub(r"\.\s*\.\s*(abre aspas)\s*\.", r". \1.", texto)
    texto = re.sub(r"\.\s*(fecha aspas)\s*\.", r" \1.", texto)
    texto = re.sub(r"\s*\.\s*(abre aspas)\s*\.", r". \1.", texto)
    texto = re.sub(r"(abre aspas)\s*\.\s*([,;:])", r"\1.", texto)
    texto = re.sub(r"(fecha aspas)\s*\.\s*([,;:])", r"\1.", texto)
    texto = re.sub(r"([.!?])\s*([.!?])+", r"\1", texto)
    texto = re.sub(r"(,\s*){2,}", ", ", texto)
    texto = re.sub(r"(^|[.!?]\s+),\s*", r"\1", texto)
    texto = RE_ESPACO.sub(" ", texto).strip(" ,")
    texto = re.sub(r"^[\.\s]+(abre aspas)", r"\1", texto)
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    texto = re.sub(r"([.!?])\s*([.!?])+", r"\1", texto)
    texto = RE_ESPACO.sub(" ", texto).strip()
    return texto


def _remover_num_subtitulo(linha: str) -> str:
    m = RE_SUBTITULO_NUM.match(linha)
    if not m:
        return linha
    resto = linha[m.end():].strip()
    if not resto:
        return ""
    if resto[0].isupper() or resto[0] in "\"'“«\u201c\u00ab":
        return resto
    if re.match(r"^\d+(?:\.\d+)+\.?\s*", linha):
        return resto
    return linha


class TextNormalizer:
    """Normaliza texto extraído de PDF para leitura em voz alta."""

    def limpar(self, texto: str) -> str:
        texto = RE_HIFEN.sub(r"\1\2", texto)  # pala-\nvra -> palavra
        linhas = []
        for ln in texto.splitlines():
            ln = RE_ESPACO.sub(" ", ln).strip()
            if not ln or RE_CABECALHO_RUIM.match(ln):
                continue
            ln = _remover_num_subtitulo(ln)
            ln = RE_ESPACO.sub(" ", ln).strip()
            if not ln or RE_SO_NUMERO.match(ln) or RE_CABECALHO_RUIM.match(ln):
                continue
            linhas.append(ln)
        texto = " ".join(linhas)
        texto = normalizar_para_fala(texto)
        texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
        return texto.strip()

    def remover_cabecalhos(self, textos: list[str]) -> list[str]:
        """Remove linhas curtas que se repetem em muitas páginas (cabeçalho/rodapé)."""
        if len(textos) < 3:
            return textos
        contagem: dict[str, int] = {}
        for texto in textos:
            vistas = {ln.strip() for ln in texto.splitlines() if 0 < len(ln.strip()) <= 80}
            for linha in vistas:
                contagem[linha] = contagem.get(linha, 0) + 1
        minimo = max(3, len(textos) // 2)
        repetidas = {ln for ln, n in contagem.items() if n >= minimo}
        if not repetidas:
            return textos
        limpos = []
        for texto in textos:
            linhas = [ln for ln in texto.splitlines() if ln.strip() not in repetidas]
            limpos.append("\n".join(linhas))
        return limpos


class TextSegmenter:
    """Divide e agrupa texto em blocos adequados para TTS."""

    def dividir_frases(self, texto: str) -> list[str]:
        protegido = RE_ABREV.sub(lambda m: m.group(1) + "\x00", texto)
        protegido = RE_NUMERO.sub(lambda m: m.group(1) + "\x00" + m.group(2), protegido)
        pedacos = RE_FIM_FRASE.split(protegido)
        frases = [p.replace("\x00", ".").strip() for p in pedacos]
        return [f for f in frases if f]

    def agrupar(self, frases: list[str], limite: int = 300) -> list[str]:
        blocos: list[str] = []
        atual = ""
        for frase in frases:
            if not atual:
                atual = frase
            elif len(atual) + 1 + len(frase) <= limite:
                atual = f"{atual} {frase}"
            else:
                blocos.append(atual)
                atual = frase
        if atual:
            blocos.append(atual)
        return blocos
