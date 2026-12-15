package com.limelight.control;

import android.util.AtomicFile;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.SecureRandom;
import java.util.Arrays;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;

/** Simulated key slots, disposable random test strings and an isolated temporary directory only. */
public final class SpeechVaultTest {
    interface Task { void call() throws Exception; }
    static void rejected(Task action) throws Exception {
        try { action.call(); throw new AssertionError("unexpected successful operation"); }
        catch (IOException expected) { assert expected.getCause() == null; }
    }
    static final class Keys implements SpeechVault.Keys {
        SecretKey key;
        boolean locked;
        int created, cleared;
        public SecretKey get(boolean create) throws Exception {
            if (locked) throw new IOException("simulated unrelated failure");
            if (create && key == null) {
                key = KeyGenerator.getInstance("AES").generateKey();
                created++;
            }
            if (key == null) throw new IOException();
            return key;
        }
        public void remove() throws Exception {
            cleared++;
            if (locked) throw new IOException();
            key = null;
        }
    }
    static String fake() {
        byte[] value = new byte[32];
        new SecureRandom().nextBytes(value);
        return java.util.Base64.getUrlEncoder().encodeToString(value);
    }
    public static void main(String[] args) throws Exception {
        File area = new File(args[0]);
        File file = new File(area, "test.bin");
        Keys worker = new Keys();
        SpeechVault vault = new SpeechVault(file, worker);
        String[] urls = {"https://a.invalid/model", "wss://b.invalid/live", "https://c.invalid/writer"};
        String[] values = {fake(), fake(), fake(), "模拟短句 🎙 " + fake()};
        rejected(() -> vault.read(urls));
        assert !file.exists() && worker.created == 0;
        vault.write(urls, values);
        assert worker.created == 1 && Arrays.equals(values, vault.read(urls));
        byte[] first = Files.readAllBytes(file.toPath());
        String view = new String(first, StandardCharsets.UTF_8);
        for (String value : values) assert !view.contains(value);
        for (String address : urls) assert !view.contains(address);
        vault.write(urls, values);
        byte[] second = Files.readAllBytes(file.toPath());
        assert worker.created == 1 && !Arrays.equals(first, second);
        for (int i=0; i<urls.length; i++) {
            String[] replaced = urls.clone();
            replaced[i] += "/other";
            rejected(() -> vault.read(replaced));
        }
        rejected(() -> vault.read(new String[]{urls[2], urls[1], urls[0]}));
        rejected(() -> vault.write(new String[]{"", urls[1], urls[2]}, values));
        String[] huge = values.clone();
        huge[3] = "a".repeat(2049);
        rejected(() -> vault.write(urls, huge));
        AtomicFile.fail = true;
        rejected(() -> vault.write(urls, new String[]{fake(), fake(), fake(), "另一个测试"}));
        AtomicFile.fail = false;
        assert Arrays.equals(values, vault.read(urls));
        for (int index : new int[] {0, 7, 18, second.length - 1}) {
            byte[] tampered = second.clone();
            tampered[index] ^= 1;
            Files.write(file.toPath(), tampered);
            rejected(() -> vault.read(urls));
        }
        Files.write(file.toPath(), Arrays.copyOf(second, second.length - 1));
        rejected(() -> vault.read(urls));
        Files.write(file.toPath(), Arrays.copyOf(second, second.length + 1));
        rejected(() -> vault.read(urls));
        Files.write(file.toPath(), new byte[65536]);
        rejected(() -> vault.read(urls));
        Files.write(file.toPath(), second);
        worker.key = null;
        rejected(() -> vault.read(urls));
        assert worker.created == 1;
        worker.get(true);
        rejected(() -> vault.read(urls));
        worker.locked = true;
        rejected(() -> vault.write(urls, values));
        assert Arrays.equals(second, Files.readAllBytes(file.toPath()));
        rejected(vault::erase);
        assert !file.exists();
        worker.locked = false;
        vault.erase();
        assert worker.key == null;
        vault.write(new String[]{"", "", urls[2]}, new String[]{"", "", "", values[3]});
        assert vault.read(new String[]{"", "", urls[2]})[3].equals(values[3]);
        vault.erase();
        assert !file.exists() && worker.key == null;
        vault.erase();
        assert !file.exists() && worker.cleared == 4;
    }
}
