package com.limelight.control;

import android.content.Context;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.IOException;
import java.security.GeneralSecurityException;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Base64;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import static com.limelight.control.PcIdentityTest.check;
import static com.limelight.control.PcIdentityTest.reject;

/** Temporary keys, synthetic packets and a fixed loopback address only. */
public final class PcDesktopReleaseTest implements OfficeConnection.Listener {
    static final String HOST="127.0.0.1";
    static final String FIRST=nonce(1),TOKEN=nonce(2),NEXT=nonce(3);
    private static String nonce(int n) {
        byte[] buffer=new byte[32];buffer[0]=(byte)n;
        return Base64.getUrlEncoder().withoutPadding().encodeToString(buffer);
    }
    final CountDownLatch closed=new CountDownLatch(1),presented=new CountDownLatch(1),input=new CountDownLatch(1);
    final OfficeConnection connection;
    volatile int code,errors;
    volatile String stage,detail;

    PcDesktopReleaseTest(Context context,PcIdentity key,OfficeChannel.Connector dial,String mode) {
        connection=new OfficeConnection(context,HOST,key.pin,this,dial);
        OfficeConnection.PcProof proof=key::auth;
        if(mode.equals("guest"))connection.setPcPeer(proof);
        else connection.setSavedPcPeer(proof,!mode.equals("automatic"));
        if(mode.equals("view"))connection.setDisplayOnly(true);
        if(mode.equals("controller"))connection.setControllerOnly(true);
        if(mode.equals("disabled"))connection.configureDesktop(800,600,false,false,false);
    }
    public void onReady(int w,int h) { }
    public void onFrame(OfficeFrame frame) {connection.acknowledgeFrame(frame.sequence);presented.countDown();}
    public void onInputReady() {input.countDown();}
    public void onError(String s,int c,String text) {stage=s;code=c;detail=text;errors++;}
    public void onClosed(){closed.countDown();}
    DesktopRelease denied()throws Exception {
        connection.start();
        check(closed.await(10,TimeUnit.SECONDS));
        check(errors==1&&stage!=null&&detail!=null&&!detail.contains(TOKEN)&&!stage.contains(TOKEN));
        DesktopRelease offer=connection.takeDesktopRelease();
        check(connection.takeDesktopRelease()==null);
        return offer;
    }
    static String hello(String fp,String nonce) {
        return "{\"type\":\"hello\",\"host\":\""+fp+"\",\"nonce\":\""+nonce+"\"}";
    }
    static byte[] packets(String... messages)throws IOException {
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DataOutputStream out=new DataOutputStream(bytes);
        for(String message:messages) {
            byte[] data=OfficeAuth.utf8(message,32768);
            out.writeInt(data.length+1);out.writeByte('J');out.write(data);
        }
        return bytes.toByteArray();
    }
    static void matrix(Context context,PcIdentity key)throws Exception {
        String fp=OfficeAuth.fingerprint(key.pin);
        reject(()->key.auth(fp,FIRST,"desktop-release-v1"));
        reject(()->key.auth(fp,FIRST,"desktop-release-v1",FIRST));
        reject(()->key.auth(fp,FIRST,"desktop-release-v1",TOKEN+"="));
        reject(()->key.auth(fp,FIRST,"clipboard-v1",TOKEN));
        check(key.auth(fp,FIRST,"clipboard-v1").contains("clipboard-v1"));
        String active="{\"type\":\"error\",\"code\":-3,\"reason\":\"desktop_active\",\"release\":\""+TOKEN+"\"}";
        ArrayList<String> rejected=new ArrayList<>();
        for(String why:new String[]{"controller_active","approval_pending","temporary_access","transfer_active",
                "desktop_transition","host_locked","unknown"})
            rejected.add(active.replace("desktop_active",why));
        rejected.add("{\"type\":\"error\",\"code\":-3}");
        rejected.add("{\"type\":\"error\",\"code\":-3,\"reason\":\"desktop_active\"}");
        rejected.add(active.replace("\"reason\":\"desktop_active\",",""));
        rejected.add(active.replace("\""+TOKEN+"\"","false"));
        rejected.add(active.replace(TOKEN,FIRST));
        rejected.add(active.replace(TOKEN,TOKEN+"="));
        rejected.add(active.replace(TOKEN,TOKEN.substring(0,42)+"B"));
        rejected.add(active.replace(TOKEN,"."));
        rejected.add(active.replace("-3","-2"));
        rejected.add(active.replace("-3","-4"));
        rejected.add(active.replace("\"release\":","\"other\":true,\"release\":"));
        for(String denial:rejected) {
            AtomicInteger dials=new AtomicInteger();
            OfficeChannel.Connector local=(channel,host,pin,notify)->{
                dials.incrementAndGet();
                channel.bind(new ByteArrayInputStream(packets(hello(fp,FIRST),denial)),new ByteArrayOutputStream(),t->{});
            };
            PcDesktopReleaseTest media=new PcDesktopReleaseTest(context,key,local,"manual");
            check(media.denied()==null&&dials.get()==1);
        }
        for(String mode:new String[]{"manual","view","controller","guest","automatic","disabled"}) {
            AtomicInteger dials=new AtomicInteger();
            OfficeChannel.Connector local=(channel,host,pin,notify)->{
                dials.incrementAndGet();
                channel.bind(new ByteArrayInputStream(packets(hello(fp,FIRST),active)),new ByteArrayOutputStream(),t->{});
            };
            PcDesktopReleaseTest media=new PcDesktopReleaseTest(context,key,local,mode);
            DesktopRelease offer=media.denied();
            check(media.code==-3&&"desktop_active".equals(media.stage)&&dials.get()==1);
            check((offer!=null)==mode.equals("manual"));
            if(offer!=null) {
                offer.cancel();
                check(offer.request(()->{})==DesktopRelease.Result.STALE&&dials.get()==1);
            }
        }
        for(String action:new String[]{"ok","stale","no_ack","extra","wrong_peer","repeat","token","expired",
                "delayed","removed","cancel_sign","cancel_ack","revoked_after_ack","duplicate_ack"}) {
            AtomicLong now=new AtomicLong();
            AtomicInteger checks=new AtomicInteger(),dials=new AtomicInteger();
            ByteArrayOutputStream proof=new ByteArrayOutputStream();
            DesktopRelease[] held=new DesktopRelease[1];
            OfficeChannel.Connector local=(channel,host,pin,notify)->{
                check(channel.protocols().length==0&&HOST.equals(host)&&key.pin.equals(pin));
                dials.incrementAndGet();
                if(action.equals("delayed"))now.set(TimeUnit.SECONDS.toNanos(55));
                String nonce=action.equals("repeat")?FIRST:action.equals("token")?TOKEN:NEXT;
                String expected=action.equals("wrong_peer")?"a".repeat(64):fp;
                String ack=switch(action) {
                    case "stale" -> "{\"type\":\"error\",\"code\":-4}";
                    case "extra" -> "{\"type\":\"desktop_released\",\"extra\":1}";
                    case "duplicate_ack" -> "{\"type\":\"desktop_released\",\"type\":\"desktop_released\"}";
                    default -> "{\"type\":\"desktop_released\"}";
                };
                byte[] wire=action.equals("no_ack")?packets(hello(expected,nonce)):packets(hello(expected,nonce),ack);
                channel.bind(new ByteArrayInputStream(wire),proof,t->{});
            };
            held[0]=DesktopRelease.offer(HOST,key.pin,local,key::auth,FIRST,"desktop_paused",TOKEN,now::get);
            DesktopRelease release=held[0];
            check(release!=null&&release.available());
            if(action.equals("expired"))now.set(TimeUnit.SECONDS.toNanos(55));
            DesktopRelease.Result result=release.request(()->{
                int n=checks.incrementAndGet();
                if(action.equals("removed")&&n==2||action.equals("revoked_after_ack")&&n==3)
                    throw new GeneralSecurityException();
                if(action.equals("cancel_sign")&&n==2||action.equals("cancel_ack")&&n==3)held[0].cancel();
            });
            check((result==DesktopRelease.Result.RELEASED)==action.equals("ok"));
            if(action.equals("no_ack")||action.equals("extra")||action.equals("duplicate_ack"))
                check(result==DesktopRelease.Result.UNCONFIRMED);
            boolean sent=switch(action) {
                case "ok","stale","no_ack","extra","cancel_ack","revoked_after_ack","duplicate_ack" -> true;
                default -> false;
            };
            check((proof.size()>0)==sent);
            check(!release.available()&&release.request(()->{})==DesktopRelease.Result.STALE);
            check(dials.get()==(action.equals("expired")?0:1));
        }
    }

    private static void presence(PcIdentity key)throws Exception {
        String fingerprint=OfficeAuth.fingerprint(key.pin);
        reject(()->key.auth(fingerprint,FIRST,"desktop-status-v1",TOKEN));
        reject(()->key.auth(fingerprint,FIRST,"desktop-owner-v1"));
        reject(()->key.auth(fingerprint,TOKEN,"desktop-owner-v1",TOKEN));
        for(String label:new String[]{"", "Handy Android v2","Handy Apple","Handy Apple Guest",
                "Handy Windows - ", "127.0.0.1","100:aaaa","1\u202e2","user@domain","a\nb","1234",
                "「消息」","<table>","/tmp/name","abc\\d","a".repeat(33),"\u200B","\uE012","\u0301"}) {
            check(DesktopPresence.name(label).equals("另一台设备"));
        }
        check(DesktopPresence.name("Handy Windows - 书房平板").equals("书房平板"));
        check(DesktopPresence.name(" e\u0301cole ").equals("école"));
        String ready="{\"type\":\"desktop_status\",\"state\":\"idle\"}";
        for (String state:new String[]{"idle","desktop_active","desktop_paused","controller_active",
                "approval_pending","transfer_active","temporary_access","desktop_transition","host_locked",
                "bogus","old","wrong","extra","restricted","unpaired","revoked","timeout","failed",
                "oldEmpty","oldHost","oldNonce","oldRevoked","noProvider"}) {
            ByteArrayOutputStream wrote=new ByteArrayOutputStream();
            OfficeChannel.Connector connector=(channel,h,pin,secure)->{
                check(java.util.Arrays.equals(channel.protocols(),new String[]{"handy-desktop-status-v1"}));
                if(state.equals("timeout"))throw new java.net.SocketTimeoutException();
                if(state.equals("failed"))throw new IOException();
                if(!state.equals("noProvider"))channel.selectProtocol(state.equals("oldEmpty")?"":
                        state.startsWith("old")?null:"handy-desktop-status-v1");
                String status=switch(state) {
                    case "extra" -> ready.replace("}",",\"release\":\""+TOKEN+"\"}");
                    case "restricted" -> "{\"type\":\"error\",\"code\":-4}";
                    case "unpaired" -> "{\"type\":\"error\",\"code\":-2}";
                    default -> ready.replace("idle",state);
                };
                channel.bind(new ByteArrayInputStream(packets(hello(
                        state.equals("wrong")||state.equals("oldHost")?"wrong":fingerprint,
                        state.equals("oldNonce")?"bad":FIRST),status)),
                        wrote,n->{});
            };
            DesktopPresence probe=new DesktopPresence(connector);
            AtomicInteger checks=new AtomicInteger();
            String result=probe.check(HOST,key.pin,key::auth,()->{
                if(checks.incrementAndGet()==2&&(state.equals("revoked")||state.equals("oldRevoked")))
                    throw new GeneralSecurityException();
            }).name();
            check(result.equals(switch(state) {
                case "idle" -> "IDLE";
                case "desktop_active","desktop_paused" -> "CONTROLLED";
                case "controller_active","approval_pending","transfer_active","temporary_access","desktop_transition" -> "BUSY";
                case "host_locked" -> "LOCKED";
                case "restricted" -> "RESTRICTED";
                case "unpaired","revoked","oldRevoked" -> "UNPAIRED";
                case "old","oldEmpty" -> "UNSUPPORTED";
                case "timeout" -> "OFFLINE";
                case "wrong","oldHost" -> "IDENTITY";
                default -> "UNKNOWN";
            }));
            boolean shouldWrite=!state.startsWith("old")&&
                    !java.util.Set.of("timeout","failed","wrong","noProvider","revoked").contains(state);
            check((wrote.size()!=0)==shouldWrite);
            if(shouldWrite) {
                var fields=OfficeAuth.parseMessage(java.util.Arrays.copyOfRange(wrote.toByteArray(),5,wrote.size()));
                check(fields.keySet().equals(java.util.Set.of("type","key","signature","name","codec")));
                check(fields.get("codec").equals("desktop-status-v1"));
            }
        }
        for(String test:new String[]{"current","changed","legacy","nonce","extra","cancel","invalid","expired"}) {
            AtomicLong clock=new AtomicLong();
            AtomicInteger calls=new AtomicInteger();
            ByteArrayOutputStream wrote=new ByteArrayOutputStream();
            OfficeChannel.Connector connector=(channel,h,pin,secure)->{
                check(calls.incrementAndGet()==1&&channel.protocols().length==1);
                channel.selectProtocol(test.equals("legacy")?null:"handy-desktop-status-v1");
                String owner="{\"type\":\"desktop_owner\",\"controller_name\":\"书房平板\"}";
                if(test.equals("changed"))owner="{\"type\":\"error\",\"code\":-4}";
                if(test.equals("invalid"))owner=owner.replace("书房平板","name@example");
                if(test.equals("extra"))owner=owner.replace("}",",\"nonce\":\""+NEXT+"\"}");
                if(test.equals("expired"))clock.set(TimeUnit.SECONDS.toNanos(60));
                channel.bind(new ByteArrayInputStream(packets(hello(fingerprint,test.equals("nonce")?FIRST:NEXT),
                        owner)),wrote,n->{});
            };
            DesktopRelease offer=DesktopRelease.offer(HOST,key.pin,connector,key::auth,FIRST,"desktop_paused",TOKEN,clock::get);
            if(test.equals("cancel"))offer.cancel();
            String result=offer.owner(()->{});
            if(test.equals("current"))check(result.equals("书房平板")&&offer.available());
            else if(test.equals("legacy")||test.equals("invalid"))check("另一台设备".equals(result)&&offer.available());
            else check(result==null&&!offer.available());
            check(calls.get()==(test.equals("cancel")?0:1));
            check((wrote.size()>0)==java.util.Set.of("current","changed","invalid","extra").contains(test));
            if(wrote.size()>0) {
                var fields=OfficeAuth.parseMessage(java.util.Arrays.copyOfRange(wrote.toByteArray(),5,wrote.size()));
                check(fields.get("codec").equals("desktop-owner-v1")&&fields.get("session").equals(TOKEN));
            }
            offer.cancel();
            check(offer.request(()->{})==DesktopRelease.Result.STALE);
        }
        DesktopPresence cancelled=new DesktopPresence((c,h,p,s)->{throw new AssertionError();});
        cancelled.cancel();
        check(cancelled.check(HOST,key.pin,key::auth,()->{})==DesktopPresence.State.UNKNOWN);
    }
    public static void main(String[] args)throws Exception {
        File directory=new File(args[0]);
        int port=Integer.parseInt(args[1]);
        String mode=args[2];
        Context context=new Context(directory);
        if(mode.equals("pair")) {
            PcPairing pair=new PcPairing(context,HOST,port);
            check(pair.run(code->pair.approve())==null);
            return;
        }
        if(PcIdentity.saved(context).isEmpty()) {
            X509Certificate pin=PcIdentityTest.pin(directory,"host");
            PcIdentity.beginPair(context,HOST).remember(context,pin);
        }
        PcIdentity.Entry stored=PcIdentity.saved(context).get(0);
        PcIdentity key=PcIdentity.open(context,HOST,stored.pin,stored.client);
        if(mode.equals("matrix")) {matrix(context,key);return;}
        if(mode.equals("presence")) {presence(key);return;}
        OfficeChannel.Connector dial=(channel,host,pin,notify)->OfficeChannel.connect(channel,host,pin,notify,port);
        DesktopRelease.Binding bound=()->PcIdentity.open(context,HOST,stored.pin,stored.client);
        if(mode.startsWith("status-")) {
            DesktopPresence.State outcome=new DesktopPresence(dial).check(HOST,key.pin,key::auth,bound);
            check(outcome.name().equals(mode.substring("status-".length())));
            return;
        }
        if(mode.startsWith("windows"))
            check(new DesktopPresence(dial).check(HOST,key.pin,key::auth,bound)==DesktopPresence.State.CONTROLLED);
        PcDesktopReleaseTest main=new PcDesktopReleaseTest(context,key,dial,"manual");
        DesktopRelease offer=main.denied();
        if(mode.startsWith("disconnect")) {
            check(offer==null&&main.connection.remoteEnded()&&!main.connection.isInputChannelReady());
            check(mode.contains("replaced")=="desktop_replaced".equals(main.stage));
            check(!main.connection.transportInterrupted());
            return;
        }
        check(main.code==-3&&offer!=null);
        if(mode.startsWith("windows") || mode.startsWith("owner-")) {
            String owner=offer.owner(bound);
            if(mode.equals("owner-stale")) {
                check(owner==null&&!offer.available()&&offer.request(bound)==DesktopRelease.Result.STALE);
                return;
            }
            check(owner!=null&&offer.available()&&offer.owner(bound)==null);
            if(mode.equals("owner-cancel")||mode.equals("owner-old")) {
                check(owner.equals(mode.equals("owner-old")?"另一台设备":"书房平板"));
                offer.cancel();check(offer.request(bound)==DesktopRelease.Result.STALE);
                return;
            }
        }
        if(mode.equals("forgotten"))PcIdentity.forget(context,stored);
        DesktopRelease.Result result=offer.request(()->PcIdentity.open(context,HOST,stored.pin,stored.client));
        check(result==switch(mode) {
            case "forgotten","changed" -> DesktopRelease.Result.IDENTITY;
            case "stale" -> DesktopRelease.Result.STALE;
            case "lost" -> DesktopRelease.Result.UNCONFIRMED;
            default -> DesktopRelease.Result.RELEASED;
        });
        check(offer.request(()->{})==DesktopRelease.Result.STALE);
        if(mode.startsWith("windows")) {
            PcDesktopReleaseTest next=new PcDesktopReleaseTest(context,key,dial,"automatic");
            try {
                next.connection.start();
                check(next.presented.await(6,TimeUnit.SECONDS)&&next.input.await(6,TimeUnit.SECONDS));
                check(next.errors==0&&next.connection.takeDesktopRelease()==null);
                if(mode.equals("windows-paused"))check(next.connection.setDisplayPaused(true));
                check(next.closed.await(7,TimeUnit.SECONDS)&&next.connection.remoteEnded());
                check("desktop_replaced".equals(next.stage));
                check(!next.connection.isInputChannelReady()&&next.connection.takeDesktopRelease()==null);
            } finally {next.connection.close();}
        }
    }
}
