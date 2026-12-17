from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
KOKORO_DIR = ROOT / "kokoro"
VOZES_JSON = ROOT / "vozes.json"
# Worker executado via subprocesso no Python da .venv (3.10, com deps do Kokoro)
KOKORO_WORKER = ROOT / "app" / "models" / "tts" / "kokoro_worker.py"
OCR_SCRIPT = ROOT / "ocr_winrt.ps1"
PYTHON_WORKER = ROOT / ".venv" / "Scripts" / "python.exe"

KOKORO_MODEL_PATH = KOKORO_DIR / "kokoro-v1.0.onnx"
KOKORO_VOICES_PATH = KOKORO_DIR / "voices-v1.0.bin"
KOKORO_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
KOKORO_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"

VOZ_PADRAO = "pf_dora"
LIMITE_BLOCO = 300


@dataclass(frozen=True)
class VoicePreset:
    nome: str
    motor: str = "kokoro"
    rotulo: str = ""
    idioma: str = "pt-br"
    velocidade: float = 1.0
    volume: float = 1.0

    @classmethod
    def from_dict(cls, nome: str, dados: dict[str, Any]) -> "VoicePreset":
        motor = str(dados.get("motor") or "kokoro").strip().lower()
        if motor != "kokoro":
            # Projeto Kokoro-only: qualquer valor diferente é normalizado para kokoro.
            motor = "kokoro"
        return cls(
            nome=nome,
            motor=motor,
            rotulo=str(dados.get("rotulo") or ""),
            idioma=str(dados.get("idioma") or "pt-br"),
            velocidade=float(dados.get("velocidade") or 1.0),
            volume=float(dados.get("volume") or 1.0),
        )


@dataclass
class AppConfig:
    padrao: str = VOZ_PADRAO
    vozes: dict[str, VoicePreset] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.vozes is None:
            self.vozes = {}

    @classmethod
    def load(cls, caminho: Path = VOZES_JSON) -> "AppConfig":
        if not caminho.exists():
            return cls(padrao=VOZ_PADRAO, vozes={VOZ_PADRAO: VoicePreset(nome=VOZ_PADRAO)})
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return cls(padrao=VOZ_PADRAO, vozes={VOZ_PADRAO: VoicePreset(nome=VOZ_PADRAO)})
        if not isinstance(dados, dict):
            return cls(padrao=VOZ_PADRAO, vozes={VOZ_PADRAO: VoicePreset(nome=VOZ_PADRAO)})

        padrao = str(dados.get("padrao") or VOZ_PADRAO)
        vozes_brutas = dados.get("vozes")
        vozes: dict[str, VoicePreset] = {}
        if isinstance(vozes_brutas, dict):
            for nome, bruto in vozes_brutas.items():
                if isinstance(bruto, dict):
                    nome_str = str(nome)
                    vozes[nome_str] = VoicePreset.from_dict(nome_str, bruto)

        if not vozes:
            vozes[VOZ_PADRAO] = VoicePreset(nome=VOZ_PADRAO)
        if padrao not in vozes:
            # Mantém robustez: se padrao inválido, usa a primeira voz disponível.
            padrao = next(iter(vozes.keys()))
        return cls(padrao=padrao, vozes=vozes)

    def resolver_voz(self, nome: str | None) -> VoicePreset:
        escolhido = (nome or self.padrao or VOZ_PADRAO).strip()
        preset = self.vozes.get(escolhido)
        if preset is not None:
            return preset
        # Voz não declarada: assume Kokoro com defaults (escalável por config futuramente).
        return VoicePreset(nome=escolhido, motor="kokoro")

    def vozes_instaladas(self) -> list[VoicePreset]:
        return [self.vozes[n] for n in sorted(self.vozes.keys())]


def garantir_vozes_json(caminho: Path = VOZES_JSON) -> Path:
    """Garante um vozes.json mínimo com a voz padrão pf_dora."""
    if caminho.exists():
        return caminho
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = {
        "padrao": VOZ_PADRAO,
        "vozes": {
            VOZ_PADRAO: {
                "motor": "kokoro",
                "rotulo": "Kokoro pf_dora (feminina, pt-BR)",
                "idioma": "pt-br",
                "velocidade": 1.0,
                "volume": 1.0,
            }
        },
    }
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return caminho
