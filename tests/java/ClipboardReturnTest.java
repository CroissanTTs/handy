package com.limelight.control;

public final class ClipboardReturnTest {
    private static void check(boolean ok) {if(!ok)throw new AssertionError();}
    private static ClipboardReturn fresh(){return new ClipboardReturn("one",51,100000,12000);}
    public static void main(String[] args) {
        ClipboardReturn once=fresh();
        check(once.take("one",51,104000,108000,20000));
        check(!once.take("one",51,104000,108000,20000));
        once=fresh();
        check(!once.take("two",51,104000,108000,20000));
        check(!once.take("one",51,104000,108000,20000));
        check(!fresh().take("one",52,104000,108000,20000));
        check(!fresh().take("one",51,104000,161000,73000));
        check(!fresh().take("one",51,104000,108000,73000));
        check(!fresh().take("one",51,104000,108000,14000));
        check(!fresh().take("one",51,100000,108000,20000));
        check(!fresh().take("one",51,109000,108000,20000));
        check(!fresh().take("one",51,104000,108000,11000));
        check(fresh().take("one",51,158000,160000,72000));
        check(!new ClipboardReturn("",0,1,0).take("",0,2,3,2));
        System.out.println("OK");
    }
}
