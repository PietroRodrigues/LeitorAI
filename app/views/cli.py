from __future__ import annotations

import argparse
import sys

from app.controllers.reader_controller import ReaderController


def parse_volume(texto: str) -> float:
    """Aceita 80, '80%', '0,8' ou 0.8 e devolve multiplicador 0..2."""
    bruto = str(texto).strip().replace("%", "").replace(",", ".")
    try:
        valor = float(bruto)
    except ValueError as exc:
        raise ValueError(f"volume invalido: {texto!r} (use 80, 80% ou 0.8)") from exc
    if valor < 0:
        raise ValueError("volume nao pode ser negativo")
    if valor > 1:
        valor /= 100.0
    return min(valor, 2.0)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ler",
        description="Le um PDF em voz alta (offline) usando Kokoro (voz pt-BR).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("pdf", nargs="?", help="caminho do arquivo PDF")
    parser.add_argument("--paginas", help="ex: 5-40,42,50- (padrao: todas)")
    parser.add_argument("--voz", help="voz configurada no vozes.json (padrao: voz padrao)")
    parser.add_argument("--vozes", action="store_true", help="listar as vozes configuradas e sair")
    parser.add_argument("--config", metavar="JSON", help="arquivo de presets (padrao: vozes.json)")
    parser.add_argument("--pausa", type=float, default=0.15, help="silencio entre frases/blocos (s)")
    parser.add_argument("--velocidade", type=float, default=None, help=">1 mais lento, <1 mais rapido (padrao: preset)")
    parser.add_argument(
        "--volume", "--vol", type=parse_volume, default=None, metavar="PCT",
        help="volume em %% (padrao: preset; aceita 80, 80%% ou 0.8)",
    )
    parser.add_argument("--inicio", type=int, default=1, help="comecar na frase/bloco N (1-based)")
    parser.add_argument("--fim", type=int, help="parar na frase/bloco N (inclusive)")
    parser.add_argument("--listar", action="store_true", help="so listar as frases/blocos numerados")
    parser.add_argument("--ocr", choices=["auto", "always", "never"], default="auto", help="OCR para PDF sem texto")
    parser.add_argument("--dpi", type=int, default=300, help="resolucao do OCR")
    parser.add_argument("--idioma-ocr", default="pt-BR", help="idioma do OCR do Windows")
    parser.add_argument("--salvar", metavar="DIR", help="gravar WAVs no diretorio em vez de tocar")
    parser.add_argument("--no-play", action="store_true", help="nao tocar (com --salvar)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.vozes and not args.pdf:
        parser.print_help()
        return 1

    return ReaderController().run(args)


if __name__ == "__main__":
    sys.exit(main())
