"""Worker de síntese Kokoro (executado via subprocesso na .venv / Python 3.10).

Protocolo:
- stdout inicial: "READY\n"
- stdin: 1 linha JSON por bloco {"texto","voz","idioma","velocidade","pausa","volume"}
- stdout por bloco: uint32 little-endian (tamanho) + bytes WAV (1 canal, 16-bit)
  tamanho 0 = falha (detalhe no stderr)
- fim: {"fim": true} ou EOF
"""

from __future__ import annotations

import io
import json
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
KOKORO_DIR = ROOT / "kokoro"
MODELO = KOKORO_DIR / "kokoro-v1.0.onnx"
VOZES = KOKORO_DIR / "voices-v1.0.bin"


@dataclass(frozen=True)
class WorkerConfig:
    fade_entrada_ms: float = 5.0
    fade_saida_ms: float = 40.0
    teto_pico: float = 0.98
    janela_dc_ms: float = 40.0
    rampa_ataque_ms: float = 25.0
    rampa_ataque_fracao: float = 0.03
    pausa_frase_max_s: float = 0.22
    pausa_frase_min_s: float = 0.30
    pausa_lote_frase: float = 0.30
    pausa_lote_oracao: float = 0.18
    pausa_lote_seco: float = 0.06
    rampa_emenda_ms: float = 15.0
    marcas_frase: set[str] = field(default_factory=lambda: set(".!?…"))
    marcas_oracao: set[str] = field(default_factory=lambda: set(",;:"))


class AudioPostProcessor:
    """Pós-processamento de áudio para reduzir artefatos do Kokoro."""

    def __init__(self, config: WorkerConfig | None = None) -> None:
        self.cfg = config or WorkerConfig()

    def rampa(self, amostras: np.ndarray, taxa: int) -> np.ndarray:
        y = np.array(amostras, dtype=np.float32, copy=True)
        n = min(len(y), max(1, int(taxa * self.cfg.fade_entrada_ms / 1000)))
        y[:n] *= np.linspace(0.0, 1.0, n, dtype=np.float32)
        n = min(len(y), max(1, int(taxa * self.cfg.fade_saida_ms / 1000)))
        y[-n:] *= np.linspace(1.0, 0.0, n, dtype=np.float32)
        return y

    def rampa_saida(self, amostras: np.ndarray, taxa: int, ms: float) -> np.ndarray:
        y = np.array(amostras, dtype=np.float32, copy=True)
        n = min(len(y), max(1, int(taxa * ms / 1000)))
        y[-n:] *= np.linspace(1.0, 0.0, n, dtype=np.float32)
        return y

    def remover_dc(self, amostras: np.ndarray, taxa: int, janela_ms: float | None = None) -> np.ndarray:
        janela = self.cfg.janela_dc_ms if janela_ms is None else janela_ms
        y = np.array(amostras, dtype=np.float64, copy=True)
        n = max(2, int(taxa * janela / 1000))
        if y.size <= n:
            return (y - float(y.mean())).astype(np.float32) if y.size else y.astype(np.float32)
        acumulado = np.concatenate([[0.0], np.cumsum(y)])
        media = (acumulado[n:] - acumulado[:-n]) / n
        inicio = n // 2
        fim = min(len(y), inicio + len(media))
        y[inicio:fim] -= media[: fim - inicio]
        return y.astype(np.float32)

    def rampas_de_ataque(self, amostras: np.ndarray, taxa: int, marcas: list[float], ms: float | None = None) -> np.ndarray:
        ms = self.cfg.rampa_ataque_ms if ms is None else ms
        y = np.array(amostras, dtype=np.float32, copy=True)
        if not marcas or not y.size:
            return y

        passo = max(1, int(taxa * 0.005))  # envelope de 5 ms
        util = len(y) // passo * passo
        envelope = np.sqrt((y[:util].astype(np.float64).reshape(-1, passo) ** 2).mean(1))
        if not envelope.size:
            return y
        limiar = float(envelope.max()) * self.cfg.rampa_ataque_fracao
        comprimento = max(1, int(taxa * ms / 1000))

        for marca in marcas:
            if marca < 0.1:  # a primeira frase já tem o fade-in global
                continue
            quadro = int(marca * taxa) // passo
            while quadro < envelope.size and envelope[quadro] < limiar:
                quadro += 1
            pos = quadro * passo
            if pos >= len(y) - 1:
                continue
            n = min(comprimento, len(y) - pos)
            y[pos : pos + n] *= np.linspace(0.0, 1.0, n, dtype=np.float32)
        return y

    def encurtar_pausas_frase(
        self,
        amostras: np.ndarray,
        taxa: int,
        marcas: list[float],
        max_s: float | None = None,
        min_s: float | None = None,
    ) -> tuple[np.ndarray, list[float]]:
        max_s = self.cfg.pausa_frase_max_s if max_s is None else max_s
        min_s = self.cfg.pausa_frase_min_s if min_s is None else min_s
        if not marcas or amostras.size == 0:
            return amostras, marcas

        y = np.asarray(amostras, dtype=np.float32)
        pico = float(np.abs(y).max())
        if pico == 0.0:
            return y, marcas
        limiar = pico * 0.015

        silencios: list[tuple[int, int]] = []
        i = 0
        n = len(y)
        while i < n:
            if abs(float(y[i])) < limiar:
                j = i
                while j < n and abs(float(y[j])) < limiar:
                    j += 1
                if (j - i) / taxa >= 0.05:
                    silencios.append((i, j))
                i = j
            else:
                i += 1

        cortes: list[tuple[int, int]] = []
        for marca in marcas:
            pos = int(marca * taxa)
            alvo = None
            for ini, fim in silencios:
                if ini <= pos <= fim or (0 <= ini - pos <= int(0.12 * taxa)):
                    alvo = (ini, fim)
                    break
            if alvo is None:
                continue
            ini, fim = alvo
            dur = (fim - ini) / taxa
            if dur <= min_s:
                continue
            manter = int(max_s * taxa)
            remover = (fim - ini) - manter
            if remover <= 0:
                continue
            borda = min(int(0.04 * taxa), (fim - ini - remover) // 2)
            corte_ini = ini + borda
            corte_fim = corte_ini + remover
            if corte_fim > fim - borda:
                corte_fim = fim - borda
                corte_ini = corte_fim - remover
            if corte_ini < ini or corte_fim > fim or corte_ini >= corte_fim:
                continue
            cortes.append((corte_ini, corte_fim))

        if not cortes:
            return y, marcas

        cortes.sort()
        mesclados: list[tuple[int, int]] = []
        for a, b in cortes:
            if mesclados and a <= mesclados[-1][1]:
                mesclados[-1] = (mesclados[-1][0], max(mesclados[-1][1], b))
            else:
                mesclados.append((a, b))

        novas_marcas: list[float] = []
        for marca in marcas:
            pos = int(marca * taxa)
            delta = 0
            for a, b in mesclados:
                if b <= pos:
                    delta += b - a
                elif a < pos < b:
                    delta += pos - a
                    break
                else:
                    break
            novas_marcas.append((pos - delta) / taxa)

        partes: list[np.ndarray] = []
        cursor = 0
        for a, b in mesclados:
            partes.append(y[cursor:a])
            cursor = b
        partes.append(y[cursor:])
        return np.concatenate(partes), novas_marcas

    def aplicar_ganho(self, amostras: np.ndarray, volume: float, teto: float | None = None) -> np.ndarray:
        teto = self.cfg.teto_pico if teto is None else teto
        y = amostras * float(volume)
        pico = float(np.abs(y).max()) if y.size else 0.0
        if pico > teto:
            y = y * (teto / pico)
        return y

    def dividir_em_lotes(self, fones: str) -> list[str]:
        try:
            from kokoro_onnx.chunker import split_phonemes
        except Exception:  # noqa: BLE001
            return [fones]
        lotes = split_phonemes(fones)
        return lotes or [fones]

    def pausa_do_lote(self, lote: str) -> float:
        marca = lote.rstrip()[-1:]
        if marca in self.cfg.marcas_frase:
            return self.cfg.pausa_lote_frase
        if marca in self.cfg.marcas_oracao:
            return self.cfg.pausa_lote_oracao
        return self.cfg.pausa_lote_seco


class KokoroSynthesizer:
    """Encapsula o modelo Kokoro + G2P + pós-processamento."""

    def __init__(self, model_path: Path = MODELO, voices_path: Path = VOZES, config: WorkerConfig | None = None) -> None:
        self.model_path = model_path
        self.voices_path = voices_path
        self.cfg = config or WorkerConfig()
        self.processor = AudioPostProcessor(self.cfg)
        self._kokoro = None
        self._g2ps: dict[str, Any] = {}

    def carregar(self) -> None:
        if self._kokoro is not None:
            return
        if not self.model_path.exists() or not self.voices_path.exists():
            raise FileNotFoundError(f"faltam arquivos em {KOKORO_DIR} (modelo/vozes)")
        from kokoro_onnx import Kokoro

        self._kokoro = Kokoro(str(self.model_path), str(self.voices_path))

    def _g2p(self, idioma: str):
        g2p = self._g2ps.get(idioma)
        if g2p is None:
            from misaki import espeak

            g2p = espeak.EspeakG2P(language=idioma)
            self._g2ps[idioma] = g2p
        return g2p

    def sintetizar(self, pedido: dict[str, Any]) -> bytes:
        if self._kokoro is None:
            self.carregar()
        assert self._kokoro is not None

        texto = (pedido.get("texto") or "").strip()
        if not texto:
            return b""

        idioma = str(pedido.get("idioma") or "pt-br")
        voz = str(pedido.get("voz") or "pf_dora")
        velocidade = float(pedido.get("velocidade") or 1.0)
        pausa = max(0.0, float(pedido.get("pausa") or 0.0))
        volume = float(pedido.get("volume") or 1.0)

        fones, _ = self._g2p(idioma)(texto)
        fones = " ".join(fones.split())
        if not fones.strip():
            print(f"[kokoro] sem fones para: {texto[:60]!r}", file=sys.stderr)
            return b""

        velocidade_modelo = 1.0 / max(velocidade, 0.1)
        velocidade_modelo = min(max(velocidade_modelo, 0.5), 2.0)

        partes: list[np.ndarray] = []
        marcas: list[float] = []
        taxa = 0
        desloc = 0.0
        lotes = self.processor.dividir_em_lotes(fones)

        for indice, lote in enumerate(lotes):
            amostras, taxa, falados = self._kokoro.create_timed(
                lote,
                voz,
                speed=velocidade_modelo,
                is_phonemes=True,
                trim=True,
                sentence_pause=0.0,
                clause_pause=0.0,
            )
            pedaco = self.processor.remover_dc(np.asarray(amostras, dtype=np.float32), taxa)
            pedaco = self.processor.rampa_saida(pedaco, taxa, self.cfg.rampa_emenda_ms)

            marcas += [desloc + t.end for t in falados if t.phoneme in self.cfg.marcas_frase]
            partes.append(pedaco)
            desloc += len(pedaco) / taxa

            if indice < len(lotes) - 1:
                pausa_lote = self.processor.pausa_do_lote(lote)
                partes.append(np.zeros(int(taxa * pausa_lote), dtype=np.float32))
                desloc += pausa_lote
                marcas.append(desloc)

        if not partes or taxa <= 0:
            return b""

        audio = np.concatenate(partes)
        audio, marcas = self.processor.encurtar_pausas_frase(audio, taxa, marcas)
        audio = self.processor.rampas_de_ataque(audio, taxa, marcas)
        audio = self.processor.aplicar_ganho(self.processor.rampa(audio, taxa), volume)
        if pausa > 0:
            audio = np.concatenate([audio, np.zeros(int(taxa * pausa), dtype=np.float32)])

        pcm = np.clip(audio, -1.0, 1.0)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(int(taxa))
            wav_file.writeframes((pcm * 32767.0).astype(np.int16).tobytes())
        return buf.getvalue()


class KokoroWorkerServer:
    """Servidor de protocolo stdin/stdout para o worker Kokoro."""

    def __init__(self, synthesizer: KokoroSynthesizer | None = None) -> None:
        self.synth = synthesizer or KokoroSynthesizer()

    def serve(self, stdin=None, stdout=None) -> int:
        stdin = sys.stdin.buffer if stdin is None else stdin
        stdout = sys.stdout.buffer if stdout is None else stdout

        try:
            self.synth.carregar()
        except Exception as erro:  # noqa: BLE001
            print(f"[kokoro] falha ao carregar o modelo: {erro}", file=sys.stderr)
            return 2

        stdout.write(b"READY\n")
        stdout.flush()

        for linha in stdin:
            linha = linha.strip()
            if not linha:
                continue
            try:
                pedido = json.loads(linha.decode("utf-8"))
            except Exception as erro:  # noqa: BLE001
                print(f"[kokoro] pedido invalido: {erro}", file=sys.stderr)
                stdout.write((0).to_bytes(4, "little"))
                stdout.flush()
                continue

            if pedido.get("fim"):
                break

            try:
                dados = self.synth.sintetizar(pedido)
            except Exception as erro:  # noqa: BLE001
                print(f"[kokoro] erro na sintese: {erro}", file=sys.stderr)
                dados = b""

            stdout.write(len(dados).to_bytes(4, "little"))
            if dados:
                stdout.write(dados)
            stdout.flush()

        return 0


def main() -> int:
    return KokoroWorkerServer().serve()


if __name__ == "__main__":
    raise SystemExit(main())
