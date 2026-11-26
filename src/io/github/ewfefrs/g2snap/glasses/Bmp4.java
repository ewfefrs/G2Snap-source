package io.github.ewfefrs.g2snap.glasses;

/**
 * 4-bit BMP exactly like the tiles of «Сечения»: BITMAPINFOHEADER, 16-grey palette (i*17),
 * 2835 px/m, bottom-up rows padded to 4 bytes, high nibble = left pixel.
 */
final class Bmp4 {
    static final int HEADER = 14 + 40 + 16 * 4;   // 118

    private Bmp4() {}

    /** Encodes the w x h window at (x0, y0) of a row-major image px (row length stride, values 0..15). */
    static byte[] encode(int[] px, int stride, int x0, int y0, int w, int h) {
        int row = ((w + 1) / 2 + 3) & ~3, size = row * h;
        byte[] b = new byte[HEADER + size];
        b[0] = 'B';
        b[1] = 'M';
        le32(b, 2, HEADER + size);
        le32(b, 10, HEADER);
        le32(b, 14, 40);
        le32(b, 18, w);
        le32(b, 22, h);
        b[26] = 1;            // planes
        b[28] = 4;            // bits per pixel
        le32(b, 34, size);
        le32(b, 38, 2835);
        le32(b, 42, 2835);
        le32(b, 46, 16);
        le32(b, 50, 16);
        for (int i = 0; i < 16; i++) {
            byte g = (byte) (i * 17);
            b[54 + 4 * i] = g;
            b[55 + 4 * i] = g;
            b[56 + 4 * i] = g;
        }
        for (int r = 0; r < h; r++) {
            int src = (y0 + h - 1 - r) * stride + x0, dst = HEADER + r * row;
            for (int x = 0; x < w; x++) {
                int v = Math.max(0, Math.min(15, px[src + x]));
                b[dst + x / 2] |= (byte) (x % 2 == 0 ? v << 4 : v);
            }
        }
        return b;
    }

    private static void le32(byte[] b, int at, int v) {
        b[at] = (byte) v;
        b[at + 1] = (byte) (v >> 8);
        b[at + 2] = (byte) (v >> 16);
        b[at + 3] = (byte) (v >> 24);
    }
}
