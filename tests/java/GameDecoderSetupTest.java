import java.net.URLClassLoader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Map;
import javax.tools.ToolProvider;

/** Exercise Moonlight's startup choices without a Surface, native bridge or real decoder. */
public final class GameDecoderSetupTest {
    public static void main(String[] args) throws Exception {
        Path scratch=Files.createTempDirectory("game-codec-");
        String pkg="com/limelight/binding/video/";
        Map<String,String> sources=Map.of(
            "android/media/MediaFormat.java","""
                package android.media;
                public class MediaFormat {
                    public String mime;public int width,height,options;
                    public static MediaFormat createVideoFormat(String mime,int width,int height){
                        MediaFormat f=new MediaFormat();f.mime=mime;f.width=width;f.height=height;return f;
                    }
                }
                """,
            "android/media/MediaCodecInfo.java","package android.media;public class MediaCodecInfo {}",
            pkg+"MediaCodecHelper.java","""
                package com.limelight.binding.video;
                public class MediaCodecHelper {
                    static boolean broken;
                    static boolean setDecoderLowLatencyOptions(android.media.MediaFormat f,android.media.MediaCodecInfo ignored,int n){
                        if(broken)throw new IllegalArgumentException("driver metadata unavailable");
                        if(n>=2)return false;
                        f.options+=2-n;return true;
                    }
                }
                """,
            pkg+"Check.java","""
                package com.limelight.binding.video;
                import android.media.MediaCodecInfo;
                import android.media.MediaFormat;
                import java.util.ArrayList;
                import java.util.List;
                public class Check {
                    static void runCase(int accepted,boolean broken,List<Integer> expected,MediaCodecSetup.Result result) {
                        List<Integer> attempts=new ArrayList<>();MediaCodecHelper.broken=broken;
                        MediaCodecSetup.Result actual=MediaCodecSetup.start("video/hevc",3840,2160,new MediaCodecInfo(),()->{
                            MediaFormat f=MediaFormat.createVideoFormat("video/hevc",3840,2160);f.options=10;return f;
                        },(format,last)->{
                            if(!"video/hevc".equals(format.mime)||format.width!=3840||format.height!=2160)
                                throw new AssertionError("must keep the negotiated format and dimensions");
                            if(last!=(format.options==0))throw new AssertionError("only the minimal attempt may rethrow codec failures");
                            attempts.add(format.options);return format.options==accepted;
                        });
                        if(actual!=result || !attempts.equals(expected))throw new AssertionError("Unexpected attempts "+attempts+" / "+actual);
                    }
                    public static void run(){
                        runCase(12,false,List.of(12),MediaCodecSetup.Result.NORMAL);
                        runCase(10,false,List.of(12,11,10),MediaCodecSetup.Result.NORMAL);
                        runCase(0,false,List.of(12,11,10,0),MediaCodecSetup.Result.COMPATIBLE);
                        runCase(0,true,List.of(0),MediaCodecSetup.Result.COMPATIBLE);
                        runCase(-1,false,List.of(12,11,10,0),MediaCodecSetup.Result.UNSUPPORTED);
                    }
                }
                """);
        try {
            ArrayList<String> flags=new ArrayList<>(java.util.List.of("-encoding","UTF-8","-d",scratch.toString()));
            for(var src:sources.entrySet()){
                Path file=scratch.resolve(src.getKey());Files.createDirectories(file.getParent());
                Files.writeString(file,src.getValue());flags.add(file.toString());
            }
            flags.add("android/app/src/main/java/"+pkg+"MediaCodecSetup.java");
            if(ToolProvider.getSystemJavaCompiler().run(null,System.out,System.err,flags.toArray(String[]::new))!=0)
                throw new AssertionError("Decoder setup did not compile");
            try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{scratch.toUri().toURL()},ClassLoader.getPlatformClassLoader())){
                loader.loadClass("com.limelight.binding.video.Check").getMethod("run").invoke(null);
            }
        } finally {
            try(var paths=Files.walk(scratch)){
                for(Path p:paths.sorted(Comparator.reverseOrder()).toList()){
                    if(!p.normalize().startsWith(scratch))throw new AssertionError("invalid test path");
                    Files.deleteIfExists(p);
                }
            }
        }
        System.out.println("GameDecoderSetupTest passed: existing options, same-format fallback, broken driver query and bounded failure");
    }
}
