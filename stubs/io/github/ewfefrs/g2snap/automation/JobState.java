package io.github.ewfefrs.g2snap.automation;
public interface JobState {
    final class Running implements JobState {
        public Running(String step,int index,int total) {}
        public final int getIndex(){return 0;}
        public final int getTotal(){return 0;}
    }
}
