# Leitor de PDF em voz alta (pt-BR, offline)

Leitor de PDF com TTS neural local, focado em uso simples via CLI no Windows.

- **Motor:** Kokoro (`pf_dora`, voz feminina pt-BR)
- **Saída:** reprodução no sistema (com pausa/retomada por `F9`) ou geração de WAVs
- **PDFs:** extração de texto com PyMuPDF/pypdf + OCR automático via Windows (`Windows.Media.Ocr`) quando necessário
- **Offline na síntese:** sem nuvem e sem chave de API (o download do modelo Kokoro só acontece se os arquivos estiverem ausentes)

> Projeto organizado em **MVC simples** (Kokoro-only), com **uma voz por padrão** (`pf_dora`) e estrutura pronta para escalar vozes no futuro.

## Estrutura do projeto

```text
.
├── main.py                     # entrypoint principal (raiz)
├── ler.cmd                     # launcher no Windows
├── vozes.json                  # configuração da voz (padrão: pf_dora)
├── ocr_winrt.ps1               # OCR nativo do Windows
├── kokoro/                     # modelo e vozes do Kokoro (baixado automaticamente se faltar; ignorado no git)
├── .venv/                      # Python 3.10 do projeto (app + worker Kokoro)
└── app/
    ├── controllers/
    │   └── reader_controller.py    # Controller: orquestra o fluxo de leitura
    ├── models/
    │   ├── config.py               # Model: configuração/preset de voz e paths
    │   ├── pdf_document.py         # Model: extração de PDF + OCR
    │   ├── text_processing.py      # Model: limpeza/normalização/segmentação
    │   └── tts/
    │       ├── kokoro_client.py    # Cliente do worker Kokoro (subprocesso)
    │       ├── kokoro_setup.py     # Setup automático (download do modelo/voz pf_dora)
    │       └── kokoro_worker.py    # Worker Kokoro (roda na .venv)
    └── views/
        ├── cli.py                  # View: argumentos de linha de comando
        ├── console.py              # View: mensagens no console
        └── audio_player.py         # View/Saída: reprodução no Windows + pausa F9
```

## Uso rápido (CLI)

### Principal (recomendado)

```powershell
.\.venv\Scripts\python.exe main.py "arquivo.pdf"
.\.venv\Scripts\python.exe main.py --vozes
.\.venv\Scripts\python.exe main.py "arquivo.pdf" --paginas 5-20 --inicio 10
.\.venv\Scripts\python.exe main.py "arquivo.pdf" --listar
.\.venv\Scripts\python.exe main.py "arquivo.pdf" --salvar saida\wav --no-play
```

### Windows (atalho)

```cmd
ler "arquivo.pdf"
ler --vozes
```

## Controles durante a leitura

- `F9`: pausa/continua (hotkey global no Windows; se não registrar, usa o console)
- `Ctrl+C`: interrompe e mostra como retomar com `--inicio N`

## Opções principais

- `--voz pf_dora`: voz a usar (padrão vem de `vozes.json`)
- `--paginas 5-40,42,50-`: intervalo de páginas
- `--inicio N` / `--fim N`: recorte por bloco/frase numerada
- `--listar`: mostra os blocos numerados sem sintetizar áudio
- `--salvar DIR`: salva WAVs numerados (`00001.wav`, ...)
- `--no-play`: não toca (útil com `--salvar`)
- `--velocidade 1.0`: velocidade
- `--volume 100`: volume (aceita `100`, `100%` ou `0.8`)
- `--pausa 0.15`: silêncio entre blocos/frases
- `--ocr auto|always|never`: controle do OCR
- `--dpi 300`: DPI do raster para OCR
- `--idioma-ocr pt-BR`: idioma do OCR do Windows

## Voz padrão e escalabilidade

O projeto vem configurado com **uma única voz ativa**:

- `pf_dora` (Kokoro, `pt-br`)

Arquivo `vozes.json` (exemplo):

```json
{
  "padrao": "pf_dora",
  "vozes": {
    "pf_dora": {
      "motor": "kokoro",
      "rotulo": "Kokoro pf_dora (feminina, pt-BR)",
      "idioma": "pt-br",
      "velocidade": 1.0,
      "volume": 1.0
    }
  }
}
```

Se o `vozes.json` estiver ausente/inválido, o app recria uma configuração mínima com `pf_dora`.

## Kokoro (setup automático)

O Kokoro roda em um processo separado (`app/models/tts/kokoro_worker.py`) usando a **mesma `.venv`** do projeto (Python 3.10), para isolar o worker do restante do fluxo.

### O que o app faz automaticamente
- Se faltar `kokoro/kokoro-v1.0.onnx` ou `kokoro/voices-v1.0.bin`, o app tenta baixar automaticamente os arquivos do release oficial do Kokoro ONNX.
- Se faltar `vozes.json` (ou estiver inválido), o app recria a configuração mínima com `pf_dora`.

### O que ainda precisa estar preparado localmente
- `.venv` com Python 3.10
- Dependências instaladas na `.venv` (app + worker), incluindo `pymupdf`, `pypdf`, `kokoro-onnx`, `misaki`, `numpy` e `onnxruntime`

> A pasta `kokoro/` é ignorada no Git (arquivos grandes).

## OCR (PDF digitalizado)

Quando o PDF não tem texto extraível (ou com `--ocr always`), o projeto:
1. renderiza as páginas com PyMuPDF;
2. executa OCR com `ocr_winrt.ps1` (Windows 10/11);
3. limpa/normaliza o texto para leitura.

## Observações

- O projeto foi pensado para Windows (reprodução via `winsound`/MCI e OCR via WinRT/PowerShell).
- A pausa global por `F9` depende de registro de hotkey no Windows; se não estiver disponível, o app tenta fallback no console.
