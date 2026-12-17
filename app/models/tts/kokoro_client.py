from __future__ import annotations

import contextlib
import json
import struct
import subprocess
import time

from ..config import KOKORO_MODEL_PATH, KOKORO_VOICES_PATH, KOKORO_WORKER, PYTHON_WORKER, ROOT
from .kokoro_setup import garantir_kokoro_pronto


class KokoroEngine:
    """Cliente do worker Kokoro (subprocesso na .venv / Python 3.10).

    Protocolo:
    - stdin:  1 linha JSON por pedido
    - stdout: 4 bytes (uint32 LE) com tamanho + payload WAV; 0 = erro
    - início: worker imprime "READY"
    """

    def __init__(self, voz: str, idioma: str, velocidade: float, pausa: float, volume: float) -> None:
        self.voz = voz
        self.idioma = idioma
        self.velocidade = velocidade
        self.pausa = pausa
        self.volume = volume
        self._proc: subprocess.Popen | None = None

    def _conferir_instalacao(self) -> None:
        # Baixa modelo/vozes e garante vozes.json + pf_dora quando necessário.
        garantir_kokoro_pronto()

        faltando = [
            str(caminho)
            for caminho in (
                PYTHON_WORKER,
                KOKORO_WORKER,
                KOKORO_MODEL_PATH,
                KOKORO_VOICES_PATH,
            )
            if not caminho.exists()
        ]
        if faltando:
            raise RuntimeError(
                "Kokoro nao esta instalado/configurado corretamente. Faltando:\n  "
                + "\n  ".join(faltando)
                + "\nVerifique o ambiente .venv e o worker do Kokoro."
            )

        teste = subprocess.run(
            [str(PYTHON_WORKER), "-c", "import sys; print(sys.version)"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=str(ROOT),
        )
        if teste.returncode != 0:
            detalhe = (teste.stderr or teste.stdout or "").strip()
            raise RuntimeError(
                "Python da .venv esta quebrado/inacessivel para o worker do Kokoro: "
                f"{PYTHON_WORKER}\n{detalhe}\n"
                "Recrie a .venv e reinstale as dependencias."
            )

    def _linha(self) -> str:
        assert self._proc is not None and self._proc.stdout is not None
        return self._proc.stdout.readline().decode("utf-8", errors="replace").strip()

    def _ler_exato(self, tamanho: int) -> bytes:
        assert self._proc is not None and self._proc.stdout is not None
        pedacos: list[bytes] = []
        while tamanho > 0:
            parte = self._proc.stdout.read(tamanho)
            if not parte:
                raise RuntimeError("kokoro worker encerrou a conexao")
            pedacos.append(parte)
            tamanho -= len(parte)
        return b"".join(pedacos)

    def _iniciar(self) -> None:
        if self._proc is not None:
            return
        self._conferir_instalacao()
        t0 = time.perf_counter()
        self._proc = subprocess.Popen(
            [str(PYTHON_WORKER), str(KOKORO_WORKER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            cwd=str(ROOT),
        )
        pronto = self._linha()
        if not pronto.startswith("READY"):
            proc = self._proc
            detalhe = ""
            with contextlib.suppress(Exception):
                if proc and proc.stderr is not None:
                    resto = proc.stderr.read().decode("utf-8", errors="replace").strip()
                    if resto:
                        detalhe = "\n" + resto
            self.fechar()
            raise RuntimeError(
                f"kokoro worker nao iniciou: {pronto or 'sem resposta'}{detalhe}\n"
                "Dica: recrie a .venv e valide as dependencias do worker."
            )
        print(f"Kokoro carregado em {time.perf_counter() - t0:.1f}s. {pronto}", flush=True)

    def wav(self, texto: str) -> bytes:
        self._iniciar()
        assert self._proc is not None and self._proc.stdin is not None
        pedido = {
            "texto": texto,
            "voz": self.voz,
            "idioma": self.idioma,
            "velocidade": self.velocidade,
            "pausa": self.pausa,
            "volume": self.volume,
        }
        self._proc.stdin.write(json.dumps(pedido, ensure_ascii=False).encode("utf-8") + b"\n")
        self._proc.stdin.flush()
        tamanho = struct.unpack("<I", self._ler_exato(4))[0]
        if tamanho == 0:
            raise RuntimeError("kokoro worker retornou erro (veja as mensagens acima)")
        return self._ler_exato(tamanho)

    def fechar(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        with contextlib.suppress(Exception):
            if proc.stdin:
                proc.stdin.close()
        with contextlib.suppress(Exception):
            proc.terminate()
        with contextlib.suppress(Exception):
            proc.wait(timeout=5)
