package io.github.ewfefrs.g2snap.core;
public final class Finder {
    public final boolean isGenerating(UiSnapshot s, String p){return false;}
    public final UiNode chatInput(UiSnapshot s, String p){return null;}
    public final int promptsInChat(UiSnapshot s, String p, String t){return 0;}
    public static Finder INSTANCE;
    public final UiNode first(UiSnapshot s, String p, java.util.Collection l, int m){return null;}
    public final java.util.List editables(UiSnapshot s, String p){return null;}
    public final UiNode dialogConfirm(UiSnapshot s, String p){return null;}
    public final UiNode button(UiSnapshot s, String p, java.util.Collection l, int m){return null;}
    public final UiNode sendButtonLegacy(UiSnapshot s, String p, UiNode i){return null;}
    public final UiNode attachButtonLegacy(UiSnapshot s, String p, UiNode i){return null;}
    public final UiNode newChatButtonLegacy(UiSnapshot s, String p){return null;}
    public final Attachments attachmentsLegacy(UiSnapshot s, String p, UiNode i, java.util.Collection n){return null;}
    public final Attachments attachments(UiSnapshot s, String p, UiNode i, java.util.Collection n){return null;}
    public static final class Attachments {
        public Attachments(int thumbs, boolean uploading, boolean failed, int named) {}
        public final int getNamed(){return 0;}
        public final int getThumbs(){return 0;}
        public final boolean getUploading(){return false;}
        public final boolean getFailed(){return false;}
    }
}
