param([Parameter(Mandatory)][string]$Manifest)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName PresentationCore
$files = Get-Content -Raw -Encoding UTF8 -LiteralPath $Manifest | ConvertFrom-Json
$results = foreach ($path in $files) {
    # Windows Imaging Component's WebP decoder depends on installed OS extensions.
    if ([IO.Path]::GetExtension($path) -eq '.webp') {
        [pscustomobject]@{ path = $path; status = 'skipped'; reason = 'WebP uses the separate Pillow check.' }
        continue
    }

    $inputStream = [IO.File]::OpenRead($path)
    try {
        $decoder = [Windows.Media.Imaging.BitmapDecoder]::Create(
            $inputStream, [Windows.Media.Imaging.BitmapCreateOptions]::PreservePixelFormat,
            [Windows.Media.Imaging.BitmapCacheOption]::OnLoad)
        foreach ($frame in $decoder.Frames) {
            # Copy a bottom row to force pixel decoding as well as header parsing.
            $stride = [int][Math]::Ceiling($frame.PixelWidth * $frame.Format.BitsPerPixel / 8.0)
            $rectangle = [Windows.Int32Rect]::new(0, $frame.PixelHeight - 1, $frame.PixelWidth, 1)
            $frame.CopyPixels($rectangle, [byte[]]::new($stride), $stride, 0)
        }
        if ($decoder.Frames.Count -eq 0) { throw 'No frames were decoded.' }
        [pscustomobject]@{ path = $path; status = 'pass'; frames = $decoder.Frames.Count }
    } catch {
        [pscustomobject]@{ path = $path; status = 'fail'; reason = $_.Exception.Message }
    } finally {
        $inputStream.Dispose()
    }
}
ConvertTo-Json -InputObject @($results) -Depth 3 -Compress
