# Verify actual payload after msiexec, including upgrades where MSI may skip files.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$install = "$env:LOCALAPPDATA\Programs\NEXUS"
$exe = "$install\NEXUS.exe"
$version = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
if ($version -ne (Get-Item "$root\dist\NEXUS\NEXUS.exe").VersionInfo.ProductVersion) {
    throw "Wrong installed version $version"
}
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in [Environment]::GetFolderPath('DesktopDirectory'), [Environment]::GetFolderPath('Programs')) {
    $link = Join-Path $dir 'NEXUS.lnk'
    if (!(Test-Path -LiteralPath $link) -or $shell.CreateShortcut($link).TargetPath -ne $exe) {
        throw "Missing or incorrect shortcut $link"
    }
}
$manifest = @{}
$data = Get-Content "$root\dist\NEXUS-manifest.json" -Raw | ConvertFrom-Json
foreach ($property in $data.PSObject.Properties) { $manifest[$property.Name] = $property.Value }
if (!$manifest.Contains('NEXUS.exe')) { throw 'Invalid manifest' }
foreach ($item in $manifest.GetEnumerator()) {
    $path = Join-Path $install $item.Key
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $item.Value) {
        throw "Installed file mismatch $path"
    }
}
Write-Output "NEXUS $version verified $($manifest.Count) installed files and both shortcuts."
& "$PSScriptRoot\Test-Package.ps1" -Exe $exe
