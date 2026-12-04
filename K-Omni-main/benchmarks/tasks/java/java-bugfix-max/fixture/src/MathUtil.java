public final class MathUtil {
    private MathUtil() {}

    /** Largest value in a non-empty array. */
    public static int max(int[] values) {
        int best = 0;
        for (int v : values) {
            if (v > best) best = v;
        }
        return best;
    }
}
