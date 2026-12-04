public class MathUtilTest {
    static void check(boolean ok, String name) {
        if (!ok) { System.err.println("FAIL " + name); System.exit(1); }
    }

    public static void main(String[] args) {
        check(MathUtil.max(new int[]{1, 7, 3}) == 7, "positive");
        check(MathUtil.max(new int[]{-5, -2, -9}) == -2, "all negative");
        System.out.println("OK");
    }
}
