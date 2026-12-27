<#
.SYNOPSIS
  Steam に入っている HoI4 を，版ごとの写しとして C:\Dev\hoi4-vanilla\<版>\ にコピーする．

.DESCRIPTION
  Steam の「ゲームバージョンとベータ」で版を切り替え，更新が終わってから実行する．
  Steam 側のフォルダは読むだけで，書き換えない．既に写しがある版は，コピーせずに件数だけ比べる．
  コピーは <版>.partial というフォルダに行い，元と件数・バイト数が合ってから <版> に改名する．

  -Watch を付けると，終了せずに Steam の状態を見張り，版の切り替えが終わるたびにコピーする．
  取りたい版がそろうか，Ctrl+C を押すまで続ける．

.EXAMPLE
  pwsh -NoProfile -ExecutionPolicy Bypass -File tools\copy_vanilla.ps1

.EXAMPLE
  pwsh -NoProfile -ExecutionPolicy Bypass -File tools\copy_vanilla.ps1 -Watch
#>
param(
    # 写しの置き場所
    [string]$Dest = 'C:\Dev\hoi4-vanilla',
    # Steam の steamapps フォルダ
    [string]$SteamApps = 'C:\Program Files (x86)\Steam\steamapps',
    # 取りたい版 (Steam での名前)．効き目が大きいと見込む順
    [string[]]$Wanted = @('1.5.4', '1.8.2', '1.10.8', '1.11.13', '1.12.14', '1.6.2', '1.7.1', '1.9.x'),
    # 終了せずに Steam の切り替えを待ち，更新が終わるたびにコピーする
    [switch]$Watch,
    # -Watch のとき，Steam の状態を見に行く間隔 (秒)
    [ValidateRange(1, 600)][int]$Interval = 5
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$Dest = [System.IO.Path]::GetFullPath($Dest)
$SteamApps = [System.IO.Path]::GetFullPath($SteamApps)
# -File で呼ぶと「1.5.4,1.8.2」が 1 つの文字列で届くので，ここで分ける
$Wanted = @($Wanted | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })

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

function Get-Copies {
    # いまある写しの名前 (作りかけの .partial は除く)
    if (-not (Test-Path -LiteralPath $Dest)) { return @() }
    return @(Get-ChildItem -LiteralPath $Dest -Directory | Where-Object { $_.Name -notlike '*.partial' } | ForEach-Object { $_.Name })
}

function Get-Missing {
    # 取りたい版のうち，まだ写しが無いもの
    $haveMm = @(Get-Copies | ForEach-Object { Get-MajorMinor $_ })
    return @($Wanted | Where-Object { $haveMm -notcontains (Get-MajorMinor $_) })
}

function Show-Status {
    $have = @(Get-Copies)
    $missing = @(Get-Missing)
    # 版の番号順に並べる (1.9 が 1.13 より前に来るよう，各部分を桁数をそろえて比べる)
    $sorted = @($have | Sort-Object { (($_ -split '\.') | ForEach-Object { ($_ -replace '\D', '').PadLeft(6, '0') }) -join '.' })
    Write-Host "いまある写し: $($sorted -join ', ')"
    if ($missing.Count -gt 0) {
        Write-Host "まだ無い版  : $($missing -join ', ')"
        if ($Watch) {
            Write-Host "次は Steam で「$($missing[0])」に切り替えてください．更新が終わると，自動でコピーします．"
        }
        else {
            Write-Host "次は Steam で「$($missing[0])」に切り替えて，更新が終わったら，もう一度これを実行してください．"
        }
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

function Get-SteamState {
    # Steam の HoI4 の状態を読む．Busy が空でなければ，更新の途中 (コピーしてはいけない)
    try {
        $acf = Get-Content -LiteralPath $manifest -Raw
    }
    catch {
        return [pscustomobject]@{ Busy = '状態のファイルを読めない'; Branch = ''; Signature = '' }
    }
    if (-not $acf) { $acf = '' }
    $get = {
        param([string]$name)
        @([regex]::Matches($acf, '"' + [regex]::Escape($name) + '"\s+"([^"]*)"') | ForEach-Object { $_.Groups[1].Value })
    }
    $state = @(& $get 'StateFlags')
    $build = @(& $get 'buildid')
    $target = @(& $get 'TargetBuildID')
    $keys = @(& $get 'BetaKey' | Select-Object -Unique)
    $busy = ''
    if ($state.Count -ne 1 -or $state[0] -ne '4') { $busy = "StateFlags=$($state -join ',')" }
    elseif ($build.Count -ne 1) { $busy = "buildid=$($build -join ',')" }
    elseif ($keys.Count -ne 1) { $busy = "切り替えの途中 ($($keys -join ' -> '))" }
    elseif ($target.Count -eq 1 -and $target[0] -ne '0' -and $target[0] -ne $build[0]) { $busy = '更新が残っている' }
    $branch = ''
    if ($keys.Count -ge 1) { $branch = $keys[0] }
    return [pscustomobject]@{
        Busy      = $busy
        Branch    = $branch
        Signature = "$($keys -join ',')|$($build -join ',')|$($state -join ',')"
    }
}

function Invoke-Copy {
    # いまの版をコピーする．戻り値は終了コード
    #   0: 取れた，または既にある  3: 更新の途中  4: 版の名前を決められない  5: コピーの失敗
    #   6: 件数・バイト数が合わない  7: コピーの途中で Steam の版が変わった
    $st = Get-SteamState
    if ($st.Busy) {
        $again = ''
        if (-not $Watch) { $again = '終わってから，もう一度実行してください．' }
        Write-Host "Steam がまだ HoI4 を更新しています ($($st.Busy))．${again}何もコピーしていません．"
        return 3
    }
    $branch = $st.Branch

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
        return 3
    }
    $name = $raw
    if (-not $name) { $name = $branch }
    if ($name -notmatch '^\d+(\.\d+)+$') {
        Write-Host "版の名前を決められません (Steam の版: $branch / フォルダの中の版: $raw)．何もコピーしていません．"
        return 4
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
        return 0
    }

    # ---- コピー．.partial はこのスクリプトだけが作るフォルダなので，前回の残りがあれば元に合わせて消す (/MIR)
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    Write-Host 'コピーしています．終わるまで，Steam の版を切り替えないでください．'
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & robocopy $game $tmp /MIR /COPY:DAT /DCOPY:DAT /MT:16 /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    $rc = $LASTEXITCODE
    $after = Get-SteamState
    if ($after.Busy -or $after.Signature -ne $st.Signature) {
        Write-Host "コピーの途中で Steam の版が変わりました．この写しは使いません (作りかけ: $tmp)．「$branch」の写しが要るなら，もう一度その版に切り替えてください．"
        return 7
    }
    if ($rc -ge 8) {
        Write-Host "コピーに失敗しました (robocopy の終了コード $rc)．途中まで: $tmp"
        return 5
    }
    $a = Get-TreeSize $game
    $b = Get-TreeSize $tmp
    if ($a.Count -ne $b.Count -or $a.Bytes -ne $b.Bytes) {
        Write-Host ("コピーの結果が元と合いません (元 {0:N0} ファイル / {1:N0} バイト，写し {2:N0} ファイル / {3:N0} バイト)．途中まで: {4}" -f $a.Count, $a.Bytes, $b.Count, $b.Bytes, $tmp)
        return 6
    }
    Rename-Item -LiteralPath $tmp -NewName $name
    $sw.Stop()
    Write-Host ("コピーしました: {0} ({1:N0} ファイル / {2:N0} バイト．元と一致．{3:N0} 秒)" -f $dst, $b.Count, $b.Bytes, $sw.Elapsed.TotalSeconds)
    Show-Status
    return 0
}

if (-not $Watch) {
    exit [int](Invoke-Copy | Select-Object -Last 1)
}

# ---- 見張り: Steam の状態が落ち着くたびに，その版をコピーする
Write-Host '見張りを始めます．Steam で版を切り替えると，更新が終わりしだいコピーします．やめるときは Ctrl+C を押してください．'
$handled = ''        # 最後に処理した状態．同じ状態を繰り返し処理しない
$seen = ''           # 直前に見た，落ち着いた状態．2 回続けて同じなら処理する
$announced = $false  # 「更新しています」を出したか
while ($true) {
    $st = Get-SteamState
    if ($st.Busy) {
        if (-not $announced) {
            Write-Host "Steam が HoI4 を更新しています ($($st.Busy))．終わるのを待ちます．"
            $announced = $true
        }
        $seen = ''
    }
    elseif ($st.Signature -eq $handled -or $st.Signature -ne $seen) {
        $seen = $st.Signature
    }
    else {
        $announced = $false
        $rc = [int](Invoke-Copy | Select-Object -Last 1)
        $handled = $st.Signature
        if ($rc -eq 3) { $handled = '' }     # 直前に更新が始まった．落ち着いたら，もう一度試す
        elseif ($rc -ne 0 -and $rc -ne 7) { Write-Host 'この版をもう一度試すには，Ctrl+C で止めてから実行し直してください．' }
        if (@(Get-Missing).Count -eq 0) { exit 0 }
    }
    Start-Sleep -Seconds $Interval
}
