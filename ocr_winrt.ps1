param(
    [Parameter(Mandatory = $true)][string]$InputDir,
    [Parameter(Mandatory = $true)][string]$OutputTxt,
    [string]$Language = 'pt-BR'
)

# OCR usando o motor nativo do Windows (Windows.Media.Ocr) - sem instalar nada.
# Le todos os *.png de $InputDir (nome = numero da pagina) e grava o texto em $OutputTxt (UTF-8).

$ErrorActionPreference = 'Stop'
$null = Add-Type -AssemblyName System.Runtime.WindowsRuntime

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]

function Await($op, $tipo) {
    $tarefa = $asTaskGeneric.MakeGenericMethod($tipo).Invoke($null, @($op))
    $tarefa.Wait(-1) | Out-Null
    $tarefa.Result
}

$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language $Language))
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    throw "Nenhum motor de OCR disponivel para o idioma '$Language'."
}

$sb = New-Object System.Text.StringBuilder
$arquivos = @(Get-ChildItem -Path $InputDir -Filter '*.png' | Sort-Object Name)
foreach ($f in $arquivos) {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($f.FullName)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $resultado = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

    [void]$sb.AppendLine('=== PAGINA ' + [int]$f.BaseName + ' ===')
    foreach ($linha in $resultado.Lines) {
        [void]$sb.AppendLine($linha.Text)
    }
    $stream.Dispose()
}

[System.IO.File]::WriteAllText($OutputTxt, $sb.ToString(), (New-Object System.Text.UTF8Encoding $false))
Write-Output ("OK: " + $arquivos.Count + " pagina(s) -> " + $OutputTxt)
