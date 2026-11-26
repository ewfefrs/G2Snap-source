package androidx.camera.core;
public interface CameraInfo {
    androidx.lifecycle.LiveData getZoomState();
    float getIntrinsicZoomRatio();
    int getLensFacing();
    CameraSelector getCameraSelector();
    boolean hasFlashUnit();
}
