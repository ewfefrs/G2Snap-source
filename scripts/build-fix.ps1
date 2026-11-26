param([string]$OutputName = 'G2Snap-2.8-universal.apk')
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$buildRoot = [IO.Path]::GetFullPath((Join-Path $repoRoot 'build\universal'))
if (-not $buildRoot.StartsWith($repoRoot + [IO.Path]::DirectorySeparatorChar)) { throw 'Build path escapes workspace' }
$sdkRoot = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
$jdkRoot = 'C:\Program Files\Android\Android Studio\jbr\bin'
$toolRoot = Join-Path $sdkRoot 'build-tools\36.0.0'
$androidJar = Join-Path $sdkRoot 'platforms\android-36.1\android.jar'
$apktoolJar = Join-Path $env:USERPROFILE 'Downloads\apktool_3.0.2.jar'
$gradleCache = Join-Path $env:USERPROFILE '.gradle\caches\modules-2\files-2.1'
# Compile-time only (the APK ships its own Kotlin): Gradle may prune old versions, so take the newest present.
function Find-CacheJar([string]$Group, [string]$Artifact) {
    $jar = Get-ChildItem -LiteralPath (Join-Path $gradleCache "$Group\$Artifact") -Directory |
        Sort-Object { [version](($_.Name -split '[^0-9.]')[0]) } -Descending |
        ForEach-Object { Get-ChildItem -LiteralPath $_.FullName -Filter "$Artifact-$($_.Name).jar" -Recurse } |
        Select-Object -First 1
    if (-not $jar) { throw "$Artifact not found in $gradleCache" }
    $jar.FullName
}
$kotlinJar = Find-CacheJar 'org.jetbrains.kotlin' 'kotlin-stdlib'
$coroutinesJar = Find-CacheJar 'org.jetbrains.kotlinx' 'kotlinx-coroutines-core-jvm'
function Run-Native([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$File failed with exit code $LASTEXITCODE" }
}
Push-Location -LiteralPath $repoRoot
try {
    Run-Native 'python' @('scripts/patch_engine.py')
    Run-Native 'python' @('scripts/patch_glasses.py')
    if (Test-Path -LiteralPath $buildRoot) { Remove-Item -LiteralPath $buildRoot -Recurse -Force }
    $stubBin = Join-Path $buildRoot 'stubs'
    $classBin = Join-Path $buildRoot 'classes'
    $dexBin = Join-Path $buildRoot 'dex'
    New-Item -ItemType Directory -Path $stubBin,$classBin,$dexBin -Force | Out-Null
    $classpath = "$androidJar;$kotlinJar;$coroutinesJar"
    $stubFiles = @(Get-ChildItem -LiteralPath 'stubs' -Filter '*.java' -Recurse | ForEach-Object FullName)
    $sourceFiles = @(Get-ChildItem -LiteralPath 'src' -Filter '*.java' -Recurse | ForEach-Object FullName)
    Run-Native (Join-Path $jdkRoot 'javac.exe') (@('-encoding','UTF-8','-nowarn','--release','11','-cp',$classpath,'-d',$stubBin) + $stubFiles)
    Run-Native (Join-Path $jdkRoot 'javac.exe') (@('-encoding','UTF-8','-nowarn','--release','11','-cp',"$classpath;$stubBin",'-d',$classBin) + $sourceFiles)
    $fixJar = Join-Path $buildRoot 'fix.jar'
    Run-Native (Join-Path $jdkRoot 'jar.exe') @('cf',$fixJar,'-C',$classBin,'.')
    $env:JAVA_HOME = Split-Path $jdkRoot -Parent
    Run-Native (Join-Path $toolRoot 'd8.bat') @('--min-api','29','--lib',$androidJar,'--classpath',$stubBin,'--classpath',$kotlinJar,'--classpath',$coroutinesJar,'--output',$dexBin,$fixJar)
    $unsignedApk = Join-Path $buildRoot 'unsigned.apk'
    Run-Native (Join-Path $jdkRoot 'java.exe') @('-jar',$apktoolJar,'b','-f','app-smali','-o',$unsignedApk)
    Run-Native 'python' @('scripts/add-dex.py',$unsignedApk,(Join-Path $dexBin 'classes.dex'),'classes8.dex')
    $alignedApk = Join-Path $buildRoot 'aligned.apk'
    Run-Native (Join-Path $toolRoot 'zipalign.exe') @('-f','-p','4',$unsignedApk,$alignedApk)
    $outputApk = Join-Path $repoRoot $OutputName
    Run-Native (Join-Path $toolRoot 'apksigner.bat') @('sign','--ks',(Join-Path $env:USERPROFILE '.android\debug.keystore'),'--ks-pass','pass:android','--key-pass','pass:android','--out',$outputApk,$alignedApk)
    Run-Native (Join-Path $toolRoot 'apksigner.bat') @('verify','--verbose',$outputApk)
    Get-Item -LiteralPath $outputApk | Select-Object FullName,Length
} finally { Pop-Location }
