from __future__ import annotations

import contextlib
import sys

from app.models.config import AppConfig


def stdout_utf8() -> None:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]


def info(msg: str) -> None:
    print(msg, flush=True)


def warn(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def erro(msg: str) -> None:
    print(f"[erro] {msg}", file=sys.stderr, flush=True)


def imprimir_vozes(cfg: AppConfig) -> None:
    itens = cfg.vozes_instaladas()
    if not itens:
        print("Nenhuma voz configurada.")
        return
    print(f"Vozes disponiveis (padrao: {cfg.padrao})")
    print()
    for voz in itens:
        marca = "  <- padrao" if voz.nome == cfg.padrao else ""
        detalhes = f"velocidade {voz.velocidade} volume {voz.volume * 100:.0f}% idioma {voz.idioma}"
        print(f"  {voz.nome:<18} kokoro  {detalhes:<40} {voz.rotulo}{marca}")
    print()
    print("Use: --voz <nome>  |  --listar  |  --salvar <dir> --no-play")
