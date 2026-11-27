# Builds "AP Mod Launcher.exe" in the AP-Modding folder with the C# compiler that comes with
# Windows (.NET Framework 4). Usage: powershell -ExecutionPolicy Bypass -File launcher\build.ps1
param([string]$Output = '')
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$root = Split-Path -Parent $here
if (-not $Output) { $Output = Join-Path $root 'AP Mod Launcher.exe' }
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler = Join-Path $framework 'csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) { throw 'The Windows .NET Framework C# compiler was not found.' }

# Icon: a gold four-pointed star on a dark disc (drawn here, so no image file is needed).
Add-Type -AssemblyName System.Drawing
$iconPath = Join-Path $here 'App.ico'
if (-not (Test-Path -LiteralPath $iconPath)) {
$bitmap = New-Object Drawing.Bitmap(64,64)
$graphics = [Drawing.Graphics]::FromImage($bitmap)
$graphics.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
$background = New-Object Drawing.SolidBrush([Drawing.Color]::FromArgb(15,31,45))
$gold = New-Object Drawing.SolidBrush([Drawing.Color]::FromArgb(241,225,188))
$outline = New-Object Drawing.Pen([Drawing.Color]::FromArgb(177,201,211),2)
try {
    $graphics.FillEllipse($background,2,2,60,60)
    $graphics.DrawEllipse($outline,3,3,58,58)
    $points = @([Drawing.PointF]::new(32,10),[Drawing.PointF]::new(37,26),[Drawing.PointF]::new(53,32),[Drawing.PointF]::new(37,38),[Drawing.PointF]::new(32,54),[Drawing.PointF]::new(27,38),[Drawing.PointF]::new(11,32),[Drawing.PointF]::new(27,26))
    $graphics.FillPolygon($gold,[Drawing.PointF[]]$points)
    $icon = [Drawing.Icon]::FromHandle($bitmap.GetHicon())
    try { $stream = [IO.File]::Create($iconPath); try { $icon.Save($stream) } finally { $stream.Dispose() } } finally { $icon.Dispose() }
} finally { $graphics.Dispose(); $bitmap.Dispose(); $background.Dispose(); $gold.Dispose(); $outline.Dispose() }
}

$manifest = Join-Path $here 'app.manifest'
$arguments = @('/nologo','/target:winexe','/platform:x64','/optimize+','/utf8output',"/out:$Output","/win32icon:$iconPath","/win32manifest:$manifest")
foreach ($assembly in @('System.dll','System.Core.dll','System.Web.Extensions.dll','System.Xaml.dll')) {
    $arguments += '/reference:' + (Join-Path $framework $assembly)
}
foreach ($assembly in @('WindowsBase.dll','PresentationCore.dll','PresentationFramework.dll')) {
    $arguments += '/reference:' + (Join-Path $framework "WPF\$assembly")
}
foreach ($source in Get-ChildItem -LiteralPath $here -Filter *.cs) { $arguments += $source.FullName }   # App.cs, Overlay.cs
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw 'Launcher compilation failed.' }
Write-Host "Built $Output"
