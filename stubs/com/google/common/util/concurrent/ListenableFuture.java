package com.google.common.util.concurrent;
public interface ListenableFuture extends java.util.concurrent.Future<Object> {
    void addListener(Runnable listener, java.util.concurrent.Executor executor);
}
