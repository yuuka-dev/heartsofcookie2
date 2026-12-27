<#
.SYNOPSIS
  Steam に入っている HoI4 を，版ごとの写しとして C:\Dev\hoi4-vanilla\<版>\ にコピーする．

.DESCRIPTION
  Steam の「ゲームバージョンとベータ」で版を切り替え，更新が終わってから実行する．
  Steam 側のフォルダは読むだけで，書き換えない．既に写しがある版は，コピーせずに件数だけ比べる．
  コピーは <版>.partial というフォルダに行い，元と件数・バイト数が合ってから <版> に改名する．

.EXAMPLE
  pwsh -NoProfile -ExecutionPolicy Bypass -File tools\copy_vanilla.ps1
#>
param(
    # 写しの置き場所
    [string]$Dest = 'C:\Dev\hoi4-vanilla',
    # Steam の steamapps フォルダ
    [string]$SteamApps = 'C:\Program Files (x86)\Steam\steamapps'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

# 取りたい版 (Steam での名前)．効き目が大きいと見込む順
$Wanted = @('1.5.4', '1.8.2', '1.10.8', '1.11.13', '1.12.14', '1.6.2', '1.7.1', '1.9.x')

function Get-MajorMinor([string]$v) {
    if ($v -match '^v?(\d+)\.(\d+)') { return "$($Matches[1]).$($Matches[2])" }
    return $null
}

function Get-TreeSize([string]$path) {
    $m = Get-ChildItem -LiteralPath $path -Recurse -File -Force | Measure-Object -Property Length -Sum
    $sum = 0
    if ($m.Count -gt 0) { $sum = [long]$m.Sum }
    return [pscustomobject]@{ Count = [int]$m.Count; Bytes = $sum }
}

function Show-Status {
    $have = @()
    if (Test-Path -LiteralPath $Dest) {
        $have = @(Get-ChildItem -LiteralPath $Dest -Directory | Where-Object { $_.Name -notlike '*.partial' } | ForEach-Object { $_.Name })
    }
    $haveMm = @($have | ForEach-Object { Get-MajorMinor $_ })
    $missing = @($Wanted | Where-Object { $haveMm -notcontains (Get-MajorMinor $_) })
    # 版の番号順に並べる (1.9 が 1.13 より前に来るよう，各部分を桁数をそろえて比べる)
    $sorted = @($have | Sort-Object { (($_ -split '\.') | ForEach-Object { ($_ -replace '\D', '').PadLeft(6, '0') }) -join '.' })
    Write-Host "いまある写し: $($sorted -join ', ')"
    if ($missing.Count -gt 0) {
        Write-Host "まだ無い版  : $($missing -join ', ')"
        Write-Host "次は Steam で「$($missing[0])」に切り替えて，更新が終わったら，もう一度これを実行してください．"
    }
    else {
        Write-Host '取りたい版はすべてそろいました．Steam を「なし」（最新版）に戻してください．'
    }
}

$manifest = Join-Path $SteamApps 'appmanifest_394360.acf'
$game = Join-Path $SteamApps 'common\Hearts of Iron IV'
if (-not (Test-Path -LiteralPath $manifest) -or -not (Test-Path -LiteralPath $game)) {
    Write-Host "HoI4 が見つかりません: $SteamApps"
    exit 2
}

# ---- Steam の更新が終わっているか
$acf = Get-Content -LiteralPath $manifest -Raw
function Get-AcfValues([string]$name) {
    return @([regex]::Matches($acf, '"' + [regex]::Escape($name) + '"\s+"([^"]*)"') | ForEach-Object { $_.Groups[1].Value })
}
$state = @(Get-AcfValues 'StateFlags')
$build = @(Get-AcfValues 'buildid')
$target = @(Get-AcfValues 'TargetBuildID')
$keys = @(Get-AcfValues 'BetaKey' | Select-Object -Unique)
$busy = $null
if ($state.Count -ne 1 -or $state[0] -ne '4') { $busy = "StateFlags=$($state -join ',')" }
elseif ($keys.Count -ne 1) { $busy = "切り替えの途中 ($($keys -join ' -> '))" }
elseif ($target.Count -eq 1 -and $target[0] -ne '0' -and $build.Count -eq 1 -and $target[0] -ne $build[0]) { $busy = '更新が残っている' }
if ($busy) {
    Write-Host "Steam がまだ HoI4 を更新しています ($busy)．終わってから，もう一度実行してください．何もコピーしていません．"
    exit 3
}
$branch = $keys[0]

# ---- 版の名前を決める
$raw = $null
$display = ''
$ls = Join-Path $game 'launcher-settings.json'
if (Test-Path -LiteralPath $ls) {
    $j = Get-Content -LiteralPath $ls -Raw | ConvertFrom-Json
    if ($j.PSObject.Properties.Name -contains 'rawVersion') { $raw = "$($j.rawVersion)".TrimStart('v') }
    if ($j.PSObject.Properties.Name -contains 'version') { $display = "$($j.version)" }
}
if ($branch -ne 'public' -and $raw -and (Get-MajorMinor $branch) -and (Get-MajorMinor $raw) -ne (Get-MajorMinor $branch)) {
    Write-Host "Steam で選んだ版 ($branch) と，フォルダの中の版 ($raw) が合いません．更新の途中かもしれません．何もコピーしていません．"
    exit 3
}
$name = $raw
if (-not $name) { $name = $branch }
if ($name -notmatch '^\d+(\.\d+)+$') {
    Write-Host "版の名前を決められません (Steam の版: $branch / フォルダの中の版: $raw)．何もコピーしていません．"
    exit 4
}

$dst = Join-Path $Dest $name
$tmp = "$dst.partial"
Write-Host "Steam の版: $branch / 写しの名前: $name $display"

if (Test-Path -LiteralPath $dst) {
    $a = Get-TreeSize $game
    $b = Get-TreeSize $dst
    $same = ($a.Count -eq $b.Count -and $a.Bytes -eq $b.Bytes)
    Write-Host ("この版の写しは既にあります: {0} ({1:N0} ファイル / {2:N0} バイト．Steam 側は {3:N0} ファイル / {4:N0} バイト．{5})" -f `
        $dst, $b.Count, $b.Bytes, $a.Count, $a.Bytes, $(if ($same) { '一致' } else { '不一致．写しは書き換えていません' }))
    Show-Status
    exit 0
}

# ---- コピー
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$sw = [System.Diagnostics.Stopwatch]::StartNew()
& robocopy $game $tmp /E /COPY:DAT /DCOPY:DAT /MT:16 /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
$rc = $LASTEXITCODE
if ($rc -ge 8) {
    Write-Host "コピーに失敗しました (robocopy の終了コード $rc)．途中まで: $tmp"
    exit 5
}
$a = Get-TreeSize $game
$b = Get-TreeSize $tmp
if ($a.Count -ne $b.Count -or $a.Bytes -ne $b.Bytes) {
    Write-Host ("コピーの結果が元と合いません (元 {0:N0} ファイル / {1:N0} バイト，写し {2:N0} ファイル / {3:N0} バイト)．途中まで: {4}" -f $a.Count, $a.Bytes, $b.Count, $b.Bytes, $tmp)
    exit 6
}
Rename-Item -LiteralPath $tmp -NewName $name
$sw.Stop()
Write-Host ("コピーしました: {0} ({1:N0} ファイル / {2:N0} バイト．元と一致．{3:N0} 秒)" -f $dst, $b.Count, $b.Bytes, $sw.Elapsed.TotalSeconds)
Show-Status
exit 0
