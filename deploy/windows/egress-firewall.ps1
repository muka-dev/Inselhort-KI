<#
.SYNOPSIS
  InselHort: harte Netzsperre auf Betriebssystem-Ebene (Windows-Firewall).

.DESCRIPTION
  Blockiert ausgehenden Verkehr (TCP, UDP, ICMP) zu allen Zielen außer
  Loopback. Das lokale Ollama läuft auf Loopback (127.0.0.1:11434) und ist
  daher ohne eigene Regel erreichbar; einen Ollama-Port-Parameter gibt es
  bewusst nicht. Ohne -Apply ist es ein Trockenlauf und zeigt nur die
  geplanten Regeln. Regelgruppe: InselHort-Egress.

  Windows wertet Block-Regeln vor Allow-Regeln aus. Ausnahmen (DHCP, NTP, DNS)
  sind deshalb Ausnahmen in den Block-Regeln selbst (Ports/Adressbereiche).

.PARAMETER Apply
  Regeln wirklich anlegen (Administrator nötig).
.PARAMETER Remove
  Alle Regeln der Gruppe entfernen (Administrator nötig).
.PARAMETER WhatIf
  Zeigt nur an, was passieren würde.
.PARAMETER AllowDhcp
  DHCP erlauben (UDP 67/68, 546/547). Sonst verliert die Box ggf. ihre Adresse.
.PARAMETER AllowNtp
  NTP erlauben (UDP 123). Ohne Zeitabgleich driftet die Uhr, 2FA-Codes schlagen fehl.
.PARAMETER AllowDns
  DNS (Port 53) nur zu diesen IPv4-Servern erlauben, z. B. -AllowDns 192.168.1.1
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$Apply,
    [switch]$Remove,
    [switch]$AllowDhcp,
    [switch]$AllowNtp,
    [string[]]$AllowDns = @()
)

$ErrorActionPreference = 'Stop'
$Gruppe = 'InselHort-Egress'

function Test-Administrator {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

function ConvertTo-Uint32([string]$ip) {
    $b = [System.Net.IPAddress]::Parse($ip).GetAddressBytes()
    [Array]::Reverse($b)
    return [uint32][BitConverter]::ToUInt32($b, 0)
}
function ConvertFrom-Uint32([uint32]$n) {
    $b = [BitConverter]::GetBytes($n)
    [Array]::Reverse($b)
    return ([System.Net.IPAddress]::new($b)).ToString()
}

# Alle IPv4-Adressen außer 127.0.0.0/8 und außer den gegebenen Einzeladressen.
function Get-FremdV4([string[]]$ohne) {
    $punkte = @($ohne | ForEach-Object { ConvertTo-Uint32 $_ } | Sort-Object -Unique)
    $bereiche = @(@(0, 2130706431), @(2147483648, 4294967295))   # 0.0.0.0-126.255.255.255, 128.0.0.0-255.255.255.255
    foreach ($p in $punkte) {
        $neu = @()
        foreach ($r in $bereiche) {
            if ($p -lt $r[0] -or $p -gt $r[1]) { $neu += , $r; continue }
            if ($p -gt $r[0]) { $neu += , @($r[0], ($p - 1)) }
            if ($p -lt $r[1]) { $neu += , @(($p + 1), $r[1]) }
        }
        $bereiche = $neu
    }
    return @($bereiche | ForEach-Object { "{0}-{1}" -f (ConvertFrom-Uint32 ([uint32]$_[0])), (ConvertFrom-Uint32 ([uint32]$_[1])) })
}

# Alle Ports außer den ausgenommenen, als Bereichsliste.
function Get-PortsOhne([int[]]$ohne) {
    $out = @(); $start = 1  # Port 0 ist kein gültiger Firewall-Port
    foreach ($p in ($ohne | Sort-Object -Unique)) {
        if ($p -gt $start) { $out += ("{0}-{1}" -f $start, ($p - 1)) }
        $start = $p + 1
    }
    if ($start -le 65535) { $out += ("{0}-{1}" -f $start, 65535) }
    return $out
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

foreach ($d in $AllowDns) {
    if ($d -match ':') { throw "AllowDns unterstützt nur IPv4 (nicht $d)." }
    [void][System.Net.IPAddress]::Parse($d)
}

$FremdV4 = Get-FremdV4 @()
$FremdV6 = @('::', '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
# ICMPv6 ohne Link-Local und Multicast (Nachbarerkennung bleibt, sonst kein LAN)
$IcmpV6 = @('::', '::2-fe7f:ffff:ffff:ffff:ffff:ffff:ffff:ffff',
            'fec0::-ff01:ffff:ffff:ffff:ffff:ffff:ffff:ffff',
            'ff03::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
$Fremd = $FremdV4 + $FremdV6

$udpFrei = @()
if ($AllowDhcp) { $udpFrei += 67, 68, 546, 547 }
if ($AllowNtp)  { $udpFrei += 123 }
$dnsFrei = $AllowDns.Count -gt 0
if ($dnsFrei) { $udpFrei += 53 }
$tcpFrei = @(); if ($dnsFrei) { $tcpFrei += 53 }

$Geplant = @()
$Geplant += @{ Name = "$Gruppe-Block-TCP"; Protocol = 'TCP'; RemoteAddress = $Fremd
               RemotePort = $(if ($tcpFrei) { Get-PortsOhne $tcpFrei } else { 'Any' }) }
$Geplant += @{ Name = "$Gruppe-Block-UDP"; Protocol = 'UDP'; RemoteAddress = $Fremd
               RemotePort = $(if ($udpFrei) { Get-PortsOhne $udpFrei } else { 'Any' }) }
if ($dnsFrei) {
    $ohneDns = (Get-FremdV4 $AllowDns) + $FremdV6
    $Geplant += @{ Name = "$Gruppe-Block-DNS-TCP"; Protocol = 'TCP'; RemoteAddress = $ohneDns; RemotePort = '53' }
    $Geplant += @{ Name = "$Gruppe-Block-DNS-UDP"; Protocol = 'UDP'; RemoteAddress = $ohneDns; RemotePort = '53' }
}
$Geplant += @{ Name = "$Gruppe-Block-ICMPv4"; Protocol = 'ICMPv4'; RemoteAddress = $FremdV4; RemotePort = $null }
$Geplant += @{ Name = "$Gruppe-Block-ICMPv6"; Protocol = 'ICMPv6'; RemoteAddress = $IcmpV6; RemotePort = $null }
# Alle übrigen IP-Protokolle (GRE, ESP, SCTP, IGMP, ...) ohne Ausnahme sperren.
# Eine Regel „Any“ würde auch die freigegebenen TCP/UDP-Ports treffen, daher je Nummer.
# 1 = ICMPv4, 6 = TCP, 17 = UDP, 58 = ICMPv6 sind oben schon geregelt.
foreach ($p in (2..255 | Where-Object { $_ -notin 1, 6, 17, 58 })) {
    $Geplant += @{ Name = "$Gruppe-Block-IP-$p"; Protocol = $p; RemoteAddress = $Fremd; RemotePort = $null }
}

if (-not $Apply) {
    Write-Host '# Trockenlauf, es wird nichts verändert. Geplante Regeln:'
    foreach ($r in $Geplant) {
        Write-Host ("  {0}: Block Outbound {1} Port {2} -> {3}" -f $r.Name, $r.Protocol, ($r.RemotePort -join ','), ($r.RemoteAddress -join ', '))
    }
    if (-not $AllowNtp) {
        Write-Host 'WARNUNG: NTP ist gesperrt. Ohne Zeitabgleich driftet die Uhr der Box, und 2FA-Codes (zeitbasiert) schlagen irgendwann fehl. Bei Bedarf -AllowNtp.'
    }
    if (-not $AllowDhcp) {
        Write-Host 'Hinweis: DHCP ist gesperrt (-AllowDhcp erlaubt es). Mit fester IP ist das in Ordnung.'
    }
    if (-not $dnsFrei) {
        Write-Host 'Hinweis: DNS ist komplett gesperrt (-AllowDns <ip> erlaubt nur den genannten Server).'
    }
    Write-Host 'Zum Anwenden: -Apply (als Administrator). Zurücknehmen: -Remove.'
    return
}

if (-not (Test-Administrator)) { throw 'Administrator-Rechte nötig (PowerShell als Administrator starten).' }
foreach ($r in $Geplant) {
    if ($PSCmdlet.ShouldProcess($r.Name, 'Firewallregel anlegen')) {
        Get-NetFirewallRule -DisplayName $r.Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        $args2 = @{ DisplayName = $r.Name; Group = $Gruppe; Direction = 'Outbound'; Action = 'Block'
                    Protocol = $r.Protocol; RemoteAddress = $r.RemoteAddress; Profile = 'Any' }
        if ($r.RemotePort) { $args2.RemotePort = $r.RemotePort }
        New-NetFirewallRule @args2 | Out-Null
    }
}
Write-Host "Netzsperre aktiv (Gruppe $Gruppe). Entfernen: -Remove"
