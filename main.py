"""Entrypoint principal (raiz do projeto).

Uso:
    python main.py "arquivo.pdf"
    python main.py --vozes
"""

from __future__ import annotations

from app.views.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
