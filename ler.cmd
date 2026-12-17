@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PY=%ROOT%\.venv\Scripts\python.exe"

if "%~1"=="" (
  echo Uso: ler "arquivo.pdf" [opcoes]
  echo.
  echo   --vozes                     lista vozes configuradas
  echo   --voz pf_dora               voz ^(padrao: pf_dora / Kokoro^)
  echo   --paginas 5-40              --inicio 42                --listar
  echo   --velocidade 1.0            --volume 100               --pausa 0.15
  echo   --salvar saida\wav         --no-play
  echo   --ocr auto^|always^|never      --dpi 300                  --idioma-ocr pt-BR
  echo.
  echo Durante a leitura: F9 pausa/continua ^(Ctrl+C interrompe^).
  echo Dica: digite "ler " e arraste o PDF para esta janela.
  echo.
  "%PY%" "%ROOT%\main.py" --help
  exit /b 1
)

"%PY%" "%ROOT%\main.py" %*
set "CODIGO=%ERRORLEVEL%"
if not "%CODIGO%"=="0" (
  echo.
  echo [erro] codigo %CODIGO%
  pause
)
exit /b %CODIGO%
