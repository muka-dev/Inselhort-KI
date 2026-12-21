<#
.SYNOPSIS
  InselHort: harte Netzsperre auf Betriebssystem-Ebene (Windows-Firewall).

.DESCRIPTION
  Blockiert ausgehenden Verkehr aller Programme, außer Loopback und dem
  lokalen Ollama-Port (11434). Ohne Schalter ist es ein Trockenlauf und zeigt
  nur die geplanten Regeln. Regelgruppe: InselHort-Egress.

.PARAMETER Apply
  Regeln wirklich anlegen (Administrator nötig).
.PARAMETER Remove
  Alle Regeln der Gruppe entfernen (Administrator nötig).
.PARAMETER WhatIf
  Zeigt nur an, was passieren würde.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$Apply,
    [switch]$Remove,
    [int]$OllamaPort = 11434
)

$ErrorActionPreference = 'Stop'
$Gruppe = 'InselHort-Egress'

function Test-Administrator {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

if ($Apply -and $Remove) { throw 'Bitte nur -Apply ODER -Remove angeben.' }

if ($Remove) {
    if (-not (Test-Administrator)) { throw 'Administrator-Rechte nötig (PowerShell als Administrator starten).' }
    if ($PSCmdlet.ShouldProcess($Gruppe, 'Regeln entfernen')) {
        Get-NetFirewallRule -Group $Gruppe -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        Write-Host 'Netzsperre entfernt.'
    }
    return
}

# Regeln: erlaubte Ausnahmen zuerst (Allow gewinnt nicht automatisch gegen Block
# in Windows, daher wird die Sperre nur auf Nicht-Loopback-Ziele gelegt).
$LoopbackV4 = '127.0.0.0/8'
$LoopbackV6 = '::1'
$Geplant = @(
    @{ Name = "$Gruppe-Block-Alles"; Beschreibung = 'Ausgehend alles blockieren, ausser Loopback';
       Args = @{ Action = 'Block'; Direction = 'Outbound'; RemoteAddress = @(
           '0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
           '::', '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff') } },
    @{ Name = "$Gruppe-Erlaube-Loopback"; Beschreibung = "Loopback (dazu zählt das lokale Ollama auf Port $OllamaPort)";
       Args = @{ Action = 'Allow'; Direction = 'Outbound'; RemoteAddress = @($LoopbackV4, $LoopbackV6) } }
)

if (-not $Apply) {
    Write-Host '# Trockenlauf, es wird nichts verändert. Geplante Regeln:'
    foreach ($r in $Geplant) {
        Write-Host ("  {0}: {1} {2} -> {3}" -f $r.Name, $r.Args.Action, $r.Args.Direction, ($r.Args.RemoteAddress -join ', '))
    }
    Write-Host 'Zum Anwenden: -Apply (als Administrator). Zurücknehmen: -Remove.'
    return
}

if (-not (Test-Administrator)) { throw 'Administrator-Rechte nötig (PowerShell als Administrator starten).' }
foreach ($r in $Geplant) {
    if ($PSCmdlet.ShouldProcess($r.Name, 'Firewallregel anlegen')) {
        Get-NetFirewallRule -DisplayName $r.Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        $a = $r.Args
        New-NetFirewallRule -DisplayName $r.Name -Description $r.Beschreibung -Group $Gruppe `
            -Direction $a.Direction -Action $a.Action -RemoteAddress $a.RemoteAddress -Profile Any | Out-Null
    }
}
Write-Host "Netzsperre aktiv (Gruppe $Gruppe). Entfernen: -Remove"
