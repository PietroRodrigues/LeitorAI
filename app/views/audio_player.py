from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes
import io
import msvcrt
import os
import tempfile
import threading
import time
import wave
from pathlib import Path

TECLA_PAUSA = "F9"
_TECLA_PAUSA_EXT = "C"  # F9 no msvcrt.getwch() apos prefixo \x00/\xe0
_VK_F9 = 0x78
_user32 = None
_hotkey_f9_registrada = False


def registrar_hotkey_pausa() -> bool:
    global _user32, _hotkey_f9_registrada
    if _hotkey_f9_registrada:
        return True
    try:
        _user32 = ctypes.windll.user32
        _hotkey_f9_registrada = bool(_user32.RegisterHotKey(None, 1, 0, _VK_F9))
    except Exception:
        _user32 = None
        _hotkey_f9_registrada = False
    return _hotkey_f9_registrada


def desregistrar_hotkey_pausa() -> None:
    global _hotkey_f9_registrada
    if not _hotkey_f9_registrada or _user32 is None:
        _hotkey_f9_registrada = False
        return
    with contextlib.suppress(Exception):
        _user32.UnregisterHotKey(None, 1)
    _hotkey_f9_registrada = False


def hotkey_pausa_registrada() -> bool:
    return _hotkey_f9_registrada


def _hotkey_pausa_pressionada() -> bool:
    if not _hotkey_f9_registrada or _user32 is None:
        return False
    apertou = False
    try:
        msg = ctypes.wintypes.MSG()
        while _user32.PeekMessageW(ctypes.byref(msg), None, 0x0312, 0x0312, 0x0001):  # WM_HOTKEY
            if msg.wParam == 1:
                apertou = True
    except Exception:
        return False
    return apertou


def tecla_pausa_pressionada() -> bool:
    apertou = _hotkey_pausa_pressionada()
    while msvcrt.kbhit():
        ch = msvcrt.getwch()
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch in ("\x00", "\xe0"):
            ext = ""
            for _ in range(20):
                if msvcrt.kbhit():
                    ext = msvcrt.getwch()
                    break
                time.sleep(0.005)
            if ext == _TECLA_PAUSA_EXT:
                apertou = True
    return apertou


def duracao_wav_bytes(dados: bytes) -> float:
    try:
        with contextlib.closing(wave.open(io.BytesIO(dados), "rb")) as w:
            frames = w.getnframes()
            rate = w.getframerate() or 22050
            return frames / float(rate)
    except Exception:
        return 0.0


class AudioPlayer:
    """Reprodução de WAV no Windows (MCI) com pausa/retomada por F9."""

    def tocar(self, dados: bytes, winsound_module=None) -> None:
        winsound = winsound_module
        if winsound is None:
            import winsound as winsound  # type: ignore

        dur = duracao_wav_bytes(dados)
        if dur <= 0:
            winsound.PlaySound(dados, winsound.SND_MEMORY)
            return

        fd, caminho = tempfile.mkstemp(prefix="kokoro_tocar_", suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(dados)
        except Exception:
            with contextlib.suppress(Exception):
                os.close(fd)
            with contextlib.suppress(Exception):
                Path(caminho).unlink()
            raise

        alias = f"kokoro{threading.get_ident() % 100000}_{int(time.time() * 1000) % 100000}"
        winmm = ctypes.windll.winmm

        def _mci(cmd: str) -> tuple[int, str]:
            buf = ctypes.create_unicode_buffer(255)
            err = winmm.mciSendStringW(cmd, buf, 254, None)
            return int(err), buf.value

        def _mci_ok(cmd: str) -> bool:
            err, _ = _mci(cmd)
            return err == 0

        def _modo() -> str:
            err, val = _mci(f"status {alias} mode")
            return val.lower().strip() if err == 0 else ""

        aberto = False
        pausado = False
        iniciou = False
        try:
            if _mci_ok(f'open "{caminho}" type waveaudio alias {alias}'):
                aberto = True
                if not _mci_ok(f"play {alias}"):
                    _mci(f"close {alias}")
                    aberto = False
            if not aberto:
                winsound.PlaySound(caminho, winsound.SND_FILENAME)
                return

            inicio = time.perf_counter()
            while True:
                if tecla_pausa_pressionada():
                    if not pausado:
                        _mci(f"stop {alias}")
                        _mci(f"seek {alias} to start")
                        pausado = True
                        print(f"\n[pausado] {TECLA_PAUSA} continua | Ctrl+C sai", flush=True)
                    else:
                        pausado = False
                        _mci(f"play {alias} from start")
                        inicio = time.perf_counter()
                        print("[retomando do inicio do bloco]", flush=True)
                    continue

                if pausado:
                    time.sleep(0.05)
                    continue

                modo = _modo()
                if modo == "playing":
                    iniciou = True
                if iniciou and modo in ("stopped", ""):
                    break
                if not iniciou and (time.perf_counter() - inicio) > max(1.0, dur + 0.5):
                    break
                if iniciou and (time.perf_counter() - inicio) > (dur + 2.0) and modo != "playing":
                    break
                time.sleep(0.03)
        except KeyboardInterrupt:
            with contextlib.suppress(Exception):
                _mci(f"stop {alias}")
            raise
        finally:
            with contextlib.suppress(Exception):
                _mci(f"stop {alias}")
            with contextlib.suppress(Exception):
                _mci(f"close {alias}")
            with contextlib.suppress(Exception):
                Path(caminho).unlink()
