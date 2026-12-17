from __future__ import annotations

import contextlib
import queue
import re
import threading
import time
from pathlib import Path

from app.models.config import LIMITE_BLOCO, ROOT, VOZES_JSON, AppConfig, VoicePreset
from app.models.pdf_document import OcrService, PdfDocumentExtractor, contar_paginas, parse_paginas
from app.models.text_processing import TextNormalizer, TextSegmenter
from app.models.tts.kokoro_client import KokoroEngine
from app.views import console
from app.views.audio_player import AudioPlayer, TECLA_PAUSA, desregistrar_hotkey_pausa, hotkey_pausa_registrada, registrar_hotkey_pausa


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


class ReaderController:
    """Controller principal: orquestra leitura de PDF -> texto -> TTS Kokoro -> saída."""

    def __init__(self) -> None:
        self.extractor = PdfDocumentExtractor()
        self.ocr = OcrService()
        self.normalizer = TextNormalizer()
        self.segmenter = TextSegmenter()
        self.player = AudioPlayer()

    def _carregar_config(self, args) -> AppConfig:
        caminho = Path(args.config).expanduser() if args.config else VOZES_JSON
        return AppConfig.load(caminho)

    def _resolver_voz(self, cfg: AppConfig, args) -> VoicePreset:
        return cfg.resolver_voz(args.voz)

    def _extrair_texto(self, pdf: Path, paginas: list[int], args) -> str:
        textos: list[str] = []
        if args.ocr != "always":
            textos = self.extractor.extrair_paginas(pdf, paginas)

        caracteres = sum(len(re.sub(r"\W", "", t)) for t in textos)
        if args.ocr == "always" or (args.ocr == "auto" and caracteres < 50):
            console.info(
                f"PDF sem texto extraivel: rodando OCR ({args.idioma_ocr}, nativo do Windows) "
                f"em {len(paginas)} pagina(s) a {args.dpi} dpi..."
            )
            t_ocr = time.perf_counter()
            textos = self.ocr.ocr_paginas(pdf, paginas, args.dpi, args.idioma_ocr)
            console.info(f"OCR concluido em {time.perf_counter() - t_ocr:.1f}s")

        textos = self.normalizer.remover_cabecalhos(textos)
        texto = self.normalizer.limpar("\n".join(textos))
        if len(re.sub(r"\W", "", texto)) < 50:
            raise RuntimeError(
                "Nenhum texto aproveitavel no PDF, mesmo com OCR. "
                "Dicas: use --ocr always --dpi 400, ou um PDF com camada de texto."
            )
        return texto

    def _criar_motor(self, preset: VoicePreset, args) -> KokoroEngine:
        velocidade = args.velocidade if args.velocidade is not None else preset.velocidade
        volume = args.volume if args.volume is not None else preset.volume
        console.info(
            f"Motor: kokoro (voz {preset.nome}, idioma {preset.idioma}) | "
            f"velocidade {velocidade} | volume {volume * 100:.0f}%"
        )
        return KokoroEngine(preset.nome, preset.idioma, velocidade, args.pausa, volume)

    def run(self, args) -> int:
        console.stdout_utf8()
        cfg = self._carregar_config(args)

        if args.vozes:
            console.imprimir_vozes(cfg)
            return 0
        if not args.pdf:
            return 2

        pdf = Path(args.pdf).expanduser()
        if not pdf.exists():
            console.erro(f"PDF nao encontrado: {pdf}")
            return 2

        preset = self._resolver_voz(cfg, args)

        t0 = time.perf_counter()
        total_paginas = contar_paginas(pdf)
        paginas = parse_paginas(args.paginas, total_paginas)
        try:
            texto = self._extrair_texto(pdf, paginas, args)
        except RuntimeError as erro:
            console.erro(str(erro))
            return 3

        frases = self.segmenter.dividir_frases(texto)
        blocos = self.segmenter.agrupar(frases, limite=LIMITE_BLOCO)
        console.info(
            f"{pdf.name}: {total_paginas} pagina(s), lendo {len(paginas)} | "
            f"{len(frases)} frase(s) em {len(blocos)} bloco(s) | extracao {time.perf_counter() - t0:.1f}s"
        )

        inicio = max(1, args.inicio)
        fim = min(len(blocos), args.fim) if args.fim else len(blocos)
        if inicio > len(blocos):
            console.erro(f"--inicio {inicio} maior que o total de blocos ({len(blocos)}).")
            return 2

        if args.listar:
            for i, bloco in enumerate(blocos, 1):
                print(f"[{i:04d}] {bloco}")
            return 0

        try:
            motor = self._criar_motor(preset, args)
        except RuntimeError as erro:
            console.erro(str(erro))
            return 2

        destino: Path | None = None
        if args.salvar:
            destino = Path(args.salvar).expanduser()
            if not destino.is_absolute():
                destino = ROOT / destino
            destino.mkdir(parents=True, exist_ok=True)
            console.info(f"Gravando em {destino}")

        winsound = None
        if not destino and not args.no_play:
            import winsound as _winsound  # type: ignore

            winsound = _winsound
            registrar_hotkey_pausa()
            if hotkey_pausa_registrada():
                console.info(f"Durante a leitura: {TECLA_PAUSA} pausa/continua (global) | Ctrl+C interrompe.")
            else:
                console.info(f"Durante a leitura: {TECLA_PAUSA} pausa/continua (janela do terminal) | Ctrl+C interrompe.")

        tocado = 0.0
        indice_atual = inicio
        fila: queue.Queue[tuple[int, bytes, float] | BaseException | None] = queue.Queue(maxsize=2)
        cancelar = threading.Event()

        def produzir() -> None:
            try:
                for indice in range(inicio, fim + 1):
                    if cancelar.is_set():
                        return
                    bloco = blocos[indice - 1]
                    console.info(f"[{indice}/{fim}] {bloco[:70]}{'...' if len(bloco) > 70 else ''}")
                    t1 = time.perf_counter()
                    dados = motor.wav(bloco)
                    dt = time.perf_counter() - t1
                    while not cancelar.is_set():
                        try:
                            fila.put((indice, dados, dt), timeout=0.1)
                            break
                        except queue.Full:
                            continue
                while not cancelar.is_set():
                    try:
                        fila.put(None, timeout=0.1)
                        return
                    except queue.Full:
                        continue
            except BaseException as e:  # noqa: BLE001
                if not cancelar.is_set():
                    while not cancelar.is_set():
                        try:
                            fila.put(e, timeout=0.1)
                            return
                        except queue.Full:
                            continue
            try:
                fila.put_nowait(None)
            except Exception:
                pass

        produtor = threading.Thread(target=produzir, name="tts-produtor", daemon=True)
        produtor.start()
        codigo_saida = 0
        try:
            primeiro_item = None
            while primeiro_item is None:
                try:
                    primeiro_item = fila.get(timeout=0.1)
                except queue.Empty:
                    if not produtor.is_alive() and fila.empty():
                        primeiro_item = None
                        break
                    continue
            if primeiro_item is not None:
                if isinstance(primeiro_item, BaseException):
                    raise primeiro_item
                while fila.qsize() < 1 and produtor.is_alive():
                    time.sleep(0.05)

                def _consumir_item(item):
                    nonlocal indice_atual, tocado
                    if item is None:
                        return False
                    if isinstance(item, BaseException):
                        raise item
                    indice_atual, dados, dt = item
                    tocado += dt
                    if destino:
                        (destino / f"{indice_atual:05d}.wav").write_bytes(dados)
                    elif not args.no_play and winsound is not None:
                        self.player.tocar(dados, winsound)
                    return True

                if not _consumir_item(primeiro_item):
                    primeiro_item = None
                if primeiro_item is not None:
                    while True:
                        try:
                            item = fila.get(timeout=0.1)
                        except queue.Empty:
                            if not produtor.is_alive() and fila.empty():
                                break
                            continue
                        if not _consumir_item(item):
                            break
        except KeyboardInterrupt:
            cancelar.set()
            if winsound is not None and not destino and not args.no_play:
                with contextlib.suppress(Exception):
                    winsound.PlaySound(None, winsound.SND_PURGE)
            console.info(f"\nInterrompido. Retome com: --inicio {indice_atual}")
            codigo_saida = 130
        except RuntimeError as erro:
            cancelar.set()
            console.erro(str(erro))
            codigo_saida = 2
        finally:
            cancelar.set()
            desregistrar_hotkey_pausa()
            with contextlib.suppress(Exception):
                motor.fechar()
            limite = time.time() + 2.0
            while produtor.is_alive() and time.time() < limite:
                try:
                    fila.get_nowait()
                except queue.Empty:
                    pass
                produtor.join(timeout=0.05)
            while True:
                try:
                    fila.get_nowait()
                except queue.Empty:
                    break
            produtor.join(timeout=0.2)

        if codigo_saida:
            return codigo_saida
        console.info(f"Fim. Sintese: {tocado:.1f}s de CPU para {fim - inicio + 1} bloco(s).")
        return 0
