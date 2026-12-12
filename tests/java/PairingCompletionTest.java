package com.limelight.nvstream.http;

public class PairingCompletionTest {
    public static void main(String[] args) throws Exception {
        int[] attempts={0};
        String result=PairingCompletion.confirm(() -> {
            if (++attempts[0]<2) throw new HostHttpResponseException(401,"identity updating");
            return "verified";
        });
        if (!result.equals("verified") || attempts[0]!=2) throw new AssertionError("Retry must require actual verification");
        attempts[0]=0;
        try {
            PairingCompletion.confirm(() -> { attempts[0]++; throw new HostHttpResponseException(401,"revoked"); });
            throw new AssertionError("Persistent 401 accepted");
        } catch (HostHttpResponseException expected) { if(attempts[0]!=3) throw new AssertionError("Retries must be bounded"); }
        attempts[0]=0;
        try {
            PairingCompletion.confirm(() -> { attempts[0]++; throw new HostHttpResponseException(403,"denied"); });
            throw new AssertionError("403 accepted");
        } catch (HostHttpResponseException expected) { if(attempts[0]!=1) throw new AssertionError("Non-401 error must not retry"); }
        System.out.println("PairingCompletionTest passed");
    }
}
