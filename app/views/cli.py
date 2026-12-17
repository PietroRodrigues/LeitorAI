from __future__ import annotations

import argparse
import sys

from app.controllers.reader_controller import ReaderController, parse_volume


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="ler",
        description="Le um PDF em voz alta (offline) usando Kokoro (voz pt-BR).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ap.add_argument("pdf", nargs="?", help="caminho do arquivo PDF")
    ap.add_argument("--paginas", help="ex: 5-40,42,50- (padrao: todas)")
    ap.add_argument("--voz", help="voz configurada no vozes.json (padrao: voz padrao)")
    ap.add_argument("--vozes", action="store_true", help="listar as vozes configuradas e sair")
    ap.add_argument("--config", metavar="JSON", help="arquivo de presets (padrao: vozes.json)")
    ap.add_argument("--pausa", type=float, default=0.15, help="silencio entre frases/blocos (s)")
    ap.add_argument("--velocidade", type=float, default=None, help=">1 mais lento, <1 mais rapido (padrao: preset)")
    ap.add_argument(
        "--volume", "--vol", type=parse_volume, default=None, metavar="PCT",
        help="volume em %% (padrao: preset; aceita 80, 80%% ou 0.8)",
    )
    ap.add_argument("--inicio", type=int, default=1, help="comecar na frase/bloco N (1-based)")
    ap.add_argument("--fim", type=int, help="parar na frase/bloco N (inclusive)")
    ap.add_argument("--listar", action="store_true", help="so listar as frases/blocos numerados")
    ap.add_argument("--ocr", choices=["auto", "always", "never"], default="auto", help="OCR para PDF sem texto")
    ap.add_argument("--dpi", type=int, default=300, help="resolucao do OCR")
    ap.add_argument("--idioma-ocr", default="pt-BR", help="idioma do OCR do Windows")
    ap.add_argument("--salvar", metavar="DIR", help="gravar WAVs no diretorio em vez de tocar")
    ap.add_argument("--no-play", action="store_true", help="nao tocar (com --salvar)")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = _build_parser()
    args = ap.parse_args(argv)

    if not args.vozes and not args.pdf:
        ap.print_help()
        return 1

    return ReaderController().run(args)


if __name__ == "__main__":
    sys.exit(main())
