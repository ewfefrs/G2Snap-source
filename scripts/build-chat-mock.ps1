# A test app with ChatGPT-like labels, hidden filenames and a voice button decoy.
# It uses its own package and does not impersonate or contact official ChatGPT.
param([switch]$RussianLabels, [switch]$DeepSeek, [switch]$ClippedCarousel)
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$testRoot = Join-Path $repoRoot 'build\chat-mock'
if ($DeepSeek) { $testRoot = Join-Path $repoRoot 'build\deepseek-mock' }
if ($ClippedCarousel) {
    if ($DeepSeek) { throw 'Clipped carousel fixture uses only the generic test package' }
    $testRoot = Join-Path $repoRoot 'build\clipped-carousel-mock'
}
$sdkRoot = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
$toolRoot = Join-Path $sdkRoot 'build-tools\36.0.0'
$jdkRoot = 'C:\Program Files\Android\Android Studio\jbr\bin'
$androidJar = Join-Path $sdkRoot 'platforms\android-36.1\android.jar'
$env:JAVA_HOME = Split-Path $jdkRoot -Parent
New-Item -ItemType Directory -Path $testRoot,(Join-Path $testRoot 'classes'),(Join-Path $testRoot 'dex') -Force | Out-Null
$source = Get-Content -LiteralPath (Join-Path $repoRoot 'mocks\deepseek\src\com\deepseek\chat\MainActivity.java') -Raw -Encoding utf8
$source = $source.Replace('static int failNext = 0;', 'static boolean ignorePhotos = false, oldPhoto = false, uploadForever = false; static int failNext = 0;')
$source = $source.Replace('String a = i.getAction();', 'if (i.hasExtra("ignorePhotos")) ignorePhotos = i.getBooleanExtra("ignorePhotos", false); if (i.hasExtra("oldPhoto")) oldPhoto = i.getBooleanExtra("oldPhoto", false); if (i.hasExtra("uploadForever")) uploadForever = i.getBooleanExtra("uploadForever", false); Log.i(TAG, "CONFIG ignorePhotos=" + ignorePhotos + " oldPhoto=" + oldPhoto + " uploadForever=" + uploadForever); String a = i.getAction();')
$source = $source.Replace('String text = i.getStringExtra(Intent.EXTRA_TEXT);', 'if (ignorePhotos) uris.clear(); String text = i.getStringExtra(Intent.EXTRA_TEXT);')
$source = $source.Replace('if (t.state == UPLOADING) {', 'if (t.state == UPLOADING || uploadForever) {')
$source = $source.Replace('// composer: thumbnails row above the input', 'if (oldPhoto) { ImageView old = new ImageView(this); old.setBackgroundColor(Color.GRAY); root.addView(old, at(350, 1620, 260, 260)); } // composer: thumbnails row above the input')
if (-not $DeepSeek) {
$source = $source.Replace('package com.deepseek.chat;', 'package io.github.ewfefrs.chatmock;').Replace('"DSMOCK"', '"CHATMOCK"')
$source = $source.Replace('iv.setContentDescription(t.name);', 'iv.setContentDescription("Photo attachment");')
$source = $source.Replace('button("Send",', 'button("Send prompt",').Replace('button("Copy",', 'button("Copy response",').Replace('button("Attach",', 'button("Add photos & files",')
$source = $source.Replace('button("New chat", 900,', 'button("New chat", 30,')
$source = $source.Replace('text("DeepSeek",', 'button("Start voice mode", 900, 110, 150, 130, v -> Log.e(TAG, "WRONG VOICE BUTTON")); text("Chat Mock",')
if ($ClippedCarousel) {
    $source = $source.Replace('int x = 40;', 'int x = -160;')
    $source = $source.Replace('iv.setContentDescription("Photo attachment");', 'iv.setContentDescription("Attachment");')
    $cardNeedle = 'root.addView(cell, at(x, 1880, 212, 212));'
    if (-not $source.Contains($cardNeedle)) { throw 'Unexpected mock composer layout' }
    $cardReplacement = @'
ImageView remove = new ImageView(this);
            remove.setContentDescription("Remove image");
            remove.setBackgroundColor(0xFF4D6BFE);
            remove.setOnClickListener(v -> { thumbs.remove(t); render(); });
            cell.addView(remove, at(170, 8, 36, 72));
            root.addView(cell, at(x, 1880, 212, 212));
            iv.post(() -> {
                android.graphics.Rect visible = new android.graphics.Rect();
                iv.getGlobalVisibleRect(visible);
                Log.i(TAG, "CLIPPED_CAROUSEL count=" + thumbs.size() + " image=" + visible.toShortString());
            });
'@
    $source = $source.Replace($cardNeedle, $cardReplacement)
} else {
    $source = $source.Replace('x += 240;', 'button("Remove image", x + 150, 1870, 48, 48, v -> { thumbs.remove(t); render(); }); x += 240;')
}
if ($RussianLabels) {
    $source = $source.Replace('"Photo attachment"', '"\u0412\u043b\u043e\u0436\u0435\u043d\u0438\u0435"').Replace('"Remove image"', '"\u0423\u0434\u0430\u043b\u0438\u0442\u044c"')
    $source = $source.Replace('"Send prompt"', '"\u041e\u0442\u043f\u0440\u0430\u0432\u0438\u0442\u044c \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u0435"').Replace('"Copy response"', '"\u041a\u043e\u043f\u0438\u0440\u043e\u0432\u0430\u0442\u044c"')
}
}
$sourcePath = Join-Path $testRoot 'MainActivity.java'
[IO.File]::WriteAllText($sourcePath, $source, (New-Object Text.UTF8Encoding($false)))
$manifest = (Get-Content -LiteralPath (Join-Path $repoRoot 'mocks\deepseek\AndroidManifest.xml') -Raw -Encoding utf8).Replace('com.deepseek.chat', 'io.github.ewfefrs.chatmock').Replace('DeepSeek Mock', 'Generic Chat Test')
if ($DeepSeek) { $manifest = Get-Content -LiteralPath (Join-Path $repoRoot 'mocks\deepseek\AndroidManifest.xml') -Raw -Encoding utf8 }
$manifestPath = Join-Path $testRoot 'AndroidManifest.xml'
[IO.File]::WriteAllText($manifestPath, $manifest, (New-Object Text.UTF8Encoding($false)))
function Run-Native([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$File failed: $LASTEXITCODE" }
}
Run-Native (Join-Path $jdkRoot 'javac.exe') @('-encoding','UTF-8','--release','11','-cp',$androidJar,'-d',(Join-Path $testRoot 'classes'),$sourcePath)
$jarPath = Join-Path $testRoot 'classes.jar'
Run-Native (Join-Path $jdkRoot 'jar.exe') @('cf',$jarPath,'-C',(Join-Path $testRoot 'classes'),'.')
Run-Native (Join-Path $toolRoot 'd8.bat') @('--lib',$androidJar,'--output',(Join-Path $testRoot 'dex'),$jarPath)
$unsigned = Join-Path $testRoot 'unsigned.apk'
Run-Native (Join-Path $toolRoot 'aapt2.exe') @('link','-o',$unsigned,'-I',$androidJar,'--manifest',$manifestPath)
Run-Native 'python' @((Join-Path $PSScriptRoot 'add-dex.py'),$unsigned,(Join-Path $testRoot 'dex\classes.dex'),'classes.dex')
$aligned = Join-Path $testRoot 'aligned.apk'
Run-Native (Join-Path $toolRoot 'zipalign.exe') @('-f','4',$unsigned,$aligned)
Run-Native (Join-Path $toolRoot 'apksigner.bat') @('sign','--ks',(Join-Path $env:USERPROFILE '.android\debug.keystore'),'--ks-pass','pass:android','--out',(Join-Path $testRoot 'mock.apk'),$aligned)
Write-Output (Join-Path $testRoot 'mock.apk')
