package com.limelight.control;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** Flat status is untrusted wire data; rejects unknown fields/types and unbounded values. */
public final class OfficeStatusTest {
    private static final String VALID="{\"type\":\"status\",\"status_codec\":\"png\",\"strategy\":\"office\",\"rate_kbps\":1024,\"width\":1080,\"height\":1920,\"fps\":30,\"media_bytes\":65536,\"encode_ms\":3,\"send_ms\":45,\"reason\":\"office\",\"display_reason\":\"nearest_mode\",\"role\":\"display\",\"peers\":2,\"remote_cursor\":true}";
    public static void main(String[] args) throws Exception {
        OfficeStatus status=OfficeStatus.parse(OfficeAuth.parseMessage(VALID.getBytes(StandardCharsets.UTF_8)));
        if(!status.codec.equals("png")||status.rateKbps!=1024||status.mediaBytes!=65536||status.peers!=2||!status.remoteCursor||!status.displayReason.equals("nearest_mode"))throw new AssertionError("Actual status fields lost");
        for(String invalid:new String[]{VALID.replace("\"png\"","\"arbitrary\""),VALID.replace("1024","1000"),VALID.replace("1080","4097"),VALID.replace("1920","0"),VALID.replace("65536","-1"),VALID.replace("\"peers\":2","\"peers\":5"),VALID.replace("\"fps\":30","\"fps\":61"),VALID.replace("nearest_mode","private error"),VALID.replace("\"remote_cursor\":true","\"remote_cursor\":1"),VALID.replace("}",",\"unknown\":0}"),VALID.replace("\"office\"","\"unknown\"")}) {
            try {OfficeStatus.parse(OfficeAuth.parseMessage(invalid.getBytes(StandardCharsets.UTF_8)));throw new AssertionError("Invalid status accepted");}
            catch(IOException expected) { }
        }
        System.out.println("OfficeStatusTest passed: bounded actual status and strict wire validation");
    }
}
