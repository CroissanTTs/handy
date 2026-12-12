import com.limelight.control.StreamProfile;

public class StreamProfileTest {
    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        StreamProfile[] profiles = StreamProfile.values();
        check(profiles.length == 3, "three explicit quality choices");
        int[] rates = {4000, 8000, 16000};
        long[] budgets = {1800000000L, 3600000000L, 7200000000L};
        String[] ids = {"save", "balanced", "clear"};
        for (int i = 0; i < profiles.length; i++) {
            StreamProfile profile = profiles[i];
            check(profile.width == 1920 && profile.height == 1080, "all profiles retain 1080p");
            check(profile.fps == 60, "all profiles retain 60 FPS");
            check(profile.bitrateKbps == rates[i], "explicit profile bitrate");
            check(profile.id.equals(ids[i]), "stable profile identity");
            check(profile.label != null && !profile.label.isEmpty(), "user-facing label");
            check(profile.estimatedBytesPerHour() == budgets[i], "decimal video-only hourly budget");
        }
        check(StreamProfile.BALANCED.estimatedBytesPerHour() > Integer.MAX_VALUE,
                "hourly budgets use long arithmetic without integer overflow");
        long original20MbpsBudget = 20000L * 1000L * 3600L / 8L;
        check(StreamProfile.BALANCED.estimatedBytesPerHour() * 5 == original20MbpsBudget * 2,
                "8 Mbps video budget is 40 percent of 20 Mbps at the same frame rate");
        System.out.println("StreamProfileTest passed");
    }
}
