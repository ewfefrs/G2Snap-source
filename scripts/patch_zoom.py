"""Bounded, idempotent camera binding/flash hooks. Importing performs no writes."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MAIN = 'Lio/github/ewfefrs/g2snap/MainActivity;'
HELPER = 'Lio/github/ewfefrs/g2snap/ZoomCamera;'
PROVIDER = 'Landroidx/camera/lifecycle/ProcessCameraProvider;'
ARGS = 'Landroidx/lifecycle/LifecycleOwner;Landroidx/camera/core/CameraSelector;[Landroidx/camera/core/UseCase;'
BIND = f'invoke-virtual {{v2, v5, v8, v9}}, {PROVIDER}->bindToLifecycle({ARGS})Landroidx/camera/core/Camera;'
HOOK = f'invoke-static {{v2, v5, v8, v9}}, {HELPER}->bind({PROVIDER}{ARGS})Landroidx/camera/core/Camera;'


def _method(text, signature, change):
    pattern = r'(?m)^\.method ' + re.escape(signature) + r'\n.*?^\.end method'
    result, count = re.subn(pattern, lambda m: change(m[0]), text, flags=re.S | re.M)
    if count != 1:
        raise ValueError(f'Expected one zoom method {signature}, found {count}')
    return result


def transform_main(text):
    text = text.replace('\r\n', '\n')

    def binding(body):
        if body.count(BIND) == 1 and HOOK not in body:
            body = body.replace(BIND, HOOK)
        elif body.count(HOOK) != 1 or BIND in body:
            raise ValueError('Unexpected CameraX binding layout; refusing partial zoom patch')
        unbind = f'invoke-virtual {{v2}}, {PROVIDER}->unbindAll()V'
        marker = 'nop # zoom-startup-unbind-is-owner-guarded'
        if body.count(unbind) == 1 and marker not in body:
            body = body.replace(unbind, marker)
        elif unbind in body or body.count(marker) != 1:
            raise ValueError('Unexpected startup unbind; refusing unguarded camera patch')
        return body

    text = _method(text, 'static final startCamera$lambda$0(Lcom/google/common/util/concurrent/ListenableFuture;' + MAIN + ')V', binding)

    def flash(body):
        hook = f'invoke-static {{p0}}, {HELPER}->canCycleFlash({MAIN})Z'
        if hook in body:
            return body
        needle = f'    iget v0, p0, {MAIN}->flashMode:I'
        if body.count(needle) != 1 or '.locals 2' not in body:
            raise ValueError('Unexpected flash layout; refusing partial zoom patch')
        return body.replace(needle, f'''    # zoom-flash-compatibility
    {hook}
    move-result v0
    if-nez v0, :zoom_flash_available
    return-void
    :zoom_flash_available
{needle}''', 1)

    text = _method(text, 'private final cycleFlash()V', flash)

    def capture(body):
        hook = f'invoke-static {{p0}}, {HELPER}->beforeCapture({MAIN})Z'
        if hook in body:
            return body
        needle = f'    iget-object v0, p0, {MAIN}->imageCapture:Landroidx/camera/core/ImageCapture;'
        if body.count(needle) != 1 or '.locals 6' not in body:
            raise ValueError('Unexpected capture layout; refusing partial startup guard')
        return body.replace(needle, f'''    # zoom-pending-startup-shutter
    {hook}
    move-result v0
    if-nez v0, :zoom_capture_ready
    return-void
    :zoom_capture_ready
{needle}''', 1)

    return _method(text, 'private final capture()V', capture)


def apply(root=ROOT):
    path = Path(root) / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/MainActivity.smali'
    raw = path.read_bytes()
    old = raw.decode('utf-8').replace('\r\n', '\n')
    new = transform_main(old)
    if new != old:
        path.write_text(new, encoding='utf-8', newline='\r\n' if b'\r\n' in raw else '\n')


if __name__ == '__main__':
    apply()
