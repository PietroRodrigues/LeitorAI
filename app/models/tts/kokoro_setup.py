from __future__ import annotations

import json
import shutil
import urllib.request
from pathlib import Path

from ..config import (
    KOKORO_DIR,
    KOKORO_MODEL_PATH,
    KOKORO_MODEL_URL,
    KOKORO_VOICES_PATH,
    KOKORO_VOICES_URL,
    VOZ_PADRAO,
    VOZES_JSON,
    garantir_vozes_json,
)


def _arquivo_valido(caminho: Path, tamanho_minimo: int) -> bool:
    return caminho.exists() and caminho.is_file() and caminho.stat().st_size >= tamanho_minimo


def _baixar_arquivo(url: str, destino: Path, tamanho_minimo: int) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    print(f"Baixando {destino.name}...", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "LeitorAI/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, tmp.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            lido = 0
            ultimo_pct = -1
            while True:
                bloco = resp.read(1024 * 1024)
                if not bloco:
                    break
                out.write(bloco)
                lido += len(bloco)
                if total > 0:
                    pct = int(lido * 100 / total)
                    if pct != ultimo_pct and pct % 10 == 0:
                        ultimo_pct = pct
                        mb = lido / (1024 * 1024)
                        total_mb = total / (1024 * 1024)
                        print(f"  {destino.name}: {pct}% ({mb:.1f}/{total_mb:.1f} MB)", flush=True)
        if not _arquivo_valido(tmp, tamanho_minimo):
            raise RuntimeError(f"download incompleto ou invalido: {destino.name}")
        tmp.replace(destino)
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass
        raise
    tamanho_mb = destino.stat().st_size / (1024 * 1024)
    print(f"OK: {destino.name} ({tamanho_mb:.1f} MB)", flush=True)


def garantir_kokoro_instalado() -> None:
    """Garante os arquivos do modelo Kokoro; baixa automaticamente se faltarem."""
    pendentes: list[tuple[Path, str, int]] = []
    # tamanhos mínimos conservadores para evitar arquivo HTML/erro salvo como binário
    if not _arquivo_valido(KOKORO_MODEL_PATH, 10_000_000):
        pendentes.append((KOKORO_MODEL_PATH, KOKORO_MODEL_URL, 10_000_000))
    if not _arquivo_valido(KOKORO_VOICES_PATH, 1_000_000):
        pendentes.append((KOKORO_VOICES_PATH, KOKORO_VOICES_URL, 1_000_000))

    if not pendentes:
        return

    # Confirma que há espaço/permite criar pasta
    KOKORO_DIR.mkdir(parents=True, exist_ok=True)
    print("Kokoro nao encontrado/configurado. Iniciando download automatico...", flush=True)
    for destino, url, minimo in pendentes:
        try:
            _baixar_arquivo(url, destino, minimo)
        except Exception as exc:
            raise RuntimeError(
                "Falha ao baixar arquivos do Kokoro automaticamente.\n"
                f"Arquivo: {destino}\n"
                f"URL: {url}\n"
                f"Erro: {exc}\n"
                "Verifique sua conexao com a internet e tente novamente, ou baixe manualmente "
                "os arquivos para a pasta 'kokoro/'."
            ) from exc


def garantir_voz_pf_dora(caminho: Path = VOZES_JSON) -> Path:
    """Garante que vozes.json exista e contenha a voz padrão pf_dora."""
    if not caminho.exists():
        print("Criando vozes.json com a voz padrao pf_dora...", flush=True)
        return garantir_vozes_json(caminho)

    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        # Arquivo corrompido: recria backup simples e reescreve mínimo.
        backup = caminho.with_suffix(".json.bak")
        try:
            shutil.copy2(caminho, backup)
        except Exception:
            pass
        print("vozes.json invalido. Recriando configuracao padrao (pf_dora)...", flush=True)
        try:
            caminho.unlink()
        except Exception:
            pass
        return garantir_vozes_json(caminho)

    if not isinstance(dados, dict):
        print("vozes.json invalido. Recriando configuracao padrao (pf_dora)...", flush=True)
        return garantir_vozes_json(caminho)

    alterado = False
    vozes = dados.get("vozes")
    if not isinstance(vozes, dict):
        vozes = {}
        dados["vozes"] = vozes
        alterado = True

    if VOZ_PADRAO not in vozes or not isinstance(vozes.get(VOZ_PADRAO), dict):
        vozes[VOZ_PADRAO] = {
            "motor": "kokoro",
            "rotulo": "Kokoro pf_dora (feminina, pt-BR)",
            "idioma": "pt-br",
            "velocidade": 1.0,
            "volume": 1.0,
        }
        alterado = True

    if not dados.get("padrao"):
        dados["padrao"] = VOZ_PADRAO
        alterado = True

    if alterado:
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Configuracao de voz pf_dora garantida em vozes.json.", flush=True)
    return caminho


def garantir_kokoro_pronto() -> None:
    """Garante modelo Kokoro + configuração da voz pf_dora."""
    garantir_voz_pf_dora(VOZES_JSON)
    garantir_kokoro_instalado()
