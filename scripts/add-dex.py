"""Add a compiled dex to an APK without shell-dependent inline-code quoting."""
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1], 'a') as apk:
    apk.write(sys.argv[2], sys.argv[3])
