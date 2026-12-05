# Creates one "MoiPet" shortcut (opens the pet; click again to close it) on the Desktop and in the Start menu, using the pet icon.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$icon = Join-Path $root 'assets\moipet.ico'
$sh = New-Object -ComObject WScript.Shell
$targets = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))
foreach ($dir in $targets) {
  foreach ($s in @(,@('MoiPet', 'run.bat', 'Open MoiPet; click again to close it'))) {
    $l = $sh.CreateShortcut((Join-Path $dir ($s[0] + '.lnk')))
    $l.TargetPath = Join-Path $root $s[1]; $l.WorkingDirectory = $root; $l.IconLocation = $icon; $l.WindowStyle = 7; $l.Description = $s[2]; $l.Save()
  }
  Remove-Item (Join-Path $dir 'Stop MoiPet.lnk') -ErrorAction SilentlyContinue
}
Write-Host 'Shortcuts created on the Desktop and in the Start menu.'
