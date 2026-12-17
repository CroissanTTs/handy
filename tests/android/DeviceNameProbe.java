package com.limelight.control;

import android.content.Context;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import android.content.SharedPreferences;
import java.nio.file.Files;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.PrivateKey;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.List;

import static com.limelight.control.DeviceNameSync.*;

/** Runs on the JVM with synthetic identities and a temporary loopback TLS peer. */
public final class DeviceNameProbe {
    interface Check { void run() throws Exception; }

    static void reject(Check action) throws Exception {
        try {
            action.run();
            throw new AssertionError("Accepted malformed device name data");
        } catch (IOException | GeneralSecurityException | IllegalArgumentException expected) { }
    }

    static X509Certificate cert(File root, String id) throws Exception {
        try (FileInputStream input = new FileInputStream(new File(root,id+".der"))) {
            return (X509Certificate)CertificateFactory.getInstance("X509").generateCertificate(input);
        }
    }

    static void values() throws Exception {
        assert "Café".equals(DeviceNameLink.normalize("\u2002 Cafe\u0301 \u00a0"));
        assert "工作室 🎨".equals(DeviceNameLink.normalize(" 工作室 🎨 "));
        for (String good:new String[]{"〆","Ⅲ","４","〽","’","©","🖥"}) assert good.equals(DeviceNameLink.normalize(good));
        assert "🚀".repeat(32).equals(DeviceNameLink.normalize("🚀".repeat(32)));
        for (String bad : new String[]{"", "  ", "\u0301", "\uFE0F\u0301 ", "\uE001", "a".repeat(33), "🚀".repeat(33),
                "ab\u202ecd", "a\u200bb", "a\nb", "x\u2028y", "x\u2029y", "\ud800"}) {
            reject(() -> DeviceNameLink.normalize(bad));
        }
        OfficeChannel negotiation=new OfficeChannel();
        negotiation.offerNames=true;
        assert java.util.Arrays.equals(negotiation.protocols(),new String[]{"handy-name-v1"});
        reject(()->negotiation.selectProtocol("handy-pc-v4"));
        negotiation.selectProtocol(null);
        assert !negotiation.names;
    }

    static void signedValues(Context app) throws Exception {
        DeviceNameIdentity me=DeviceNameIdentity.open(app);
        assert me.node.equals(DeviceNameIdentity.open(app).node);
        String peer="a".repeat(64),third="b".repeat(64);
        long now=System.currentTimeMillis();
        Edit mine=Edit.create(me,me.node,"我的手机",now-2000);
        Edit theirs=Edit.create(me,peer,"电脑",now-1000);
        Edit forwarded=Edit.create(me,third,"桌上 🖥",now-1200);
        Card item=new Card(third,"100.64.23.7","mac",true,now-2500,2,forwarded);
        String payload=new Data(mine,theirs,List.of(item)).json(now);
        Data decoded=parse(payload,me.node,peer,true,now);
        assert decoded.self.sig.equals(mine.sig) && decoded.peer.sig.equals(theirs.sig);
        Card relayed=decoded.peers.get(0);
        assert relayed.seen==now-3000 && relayed.hops==3 && !relayed.forward(now);
        assert relayed.edit.sig.equals(forwarded.sig) && relayed.edit.at==forwarded.at;
        assert !relayed.fresh(now+LIFETIME_MS);
        assert !mine.newer(mine);
        assert Edit.create(me,me.node,"后",now).newer(mine);
        reject(()->parse(payload,me.node,peer,false,now));
        reject(()->parse(payload,peer,me.node,true,now));
        reject(()->parse(payload,me.node,peer,true,now-400000));
        reject(()->parse(payload.replace("电脑","伪造"),me.node,peer,true,now));
        reject(()->parse(payload.replace("100.64.23.7","8.8.8.8"),me.node,peer,true,now));
        reject(()->parse(payload.replace("\"age\":3","\"age\":604800"),me.node,peer,true,now));
        reject(()->parse(payload.replace("\"hops\":2","\"hops\":3"),me.node,peer,true,now));
        reject(()->parse(payload.replace("\"host\":true","\"host\":true,\"host\":false"),me.node,peer,true,now));
        reject(()->parse(payload+"{}",me.node,peer,true,now));
        reject(()->parse(new Data(mine,null,List.of(item,item)).json(now),me.node,peer,true,now));
        reject(()->parse("{\"self\":null,\"peer\":null,\"peers\":["+"{},".repeat(16)+"{}]}",me.node,peer,true,now));
        for (String ip:new String[]{"10.0.0.1","172.16.0.1","172.31.0.1","100.127.2.3","192.168.0.1"})
            assert localAddress(ip);
        for (String ip:new String[]{"127.0.0.1","169.254.0.1","172.32.0.1","100.128.2.3","10.01.2.3","::1"})
            assert !localAddress(ip);
    }

    static DeviceNameIdentity device(Context app,String directory) throws Exception {
        File dir=new File(app.getNoBackupFilesDir(),directory);
        if (!dir.mkdir()) throw new IOException("Cannot create synthetic identity");
        return DeviceNameIdentity.open(new Context(dir));
    }

    static void book(Context app) throws Exception {
        SharedPreferences p=new SharedPreferences();
        long now=System.currentTimeMillis();
        DeviceNameIdentity a=DeviceNameIdentity.open(app),b=device(app,"b"),c=device(app,"c"),d=device(app,"d");
        String local=DeviceNameBook.LOCAL,slotB="host:"+"b".repeat(64),slotC="host:"+"c".repeat(64);
        String ipB="192.168.1.2",ipC="192.168.1.3";
        String unpaired="shared/"+c.node;
        DeviceNameBook.change(p,local,"个人手机",now-10000);
        DeviceNameBook.change(p,slotB,"电脑",now-9500);
        DeviceNameBook.alias(p,slotB,"私人备注");
        assert DeviceNameBook.title(p,slotB,ipB).equals("电脑");
        assert DeviceNameBook.pending(p,slotB);
        reject(()->DeviceNameBook.change(p,unpaired,"第三方设备",now));

        Hello noShare=new Hello(b.node,"pc",false),helloB=new Hello(b.node,"pc",true);
        Hello helloC=new Hello(c.node,"mac",true);
        reject(()->new DeviceNameBook.Round(p,a,slotB,helloB,now));
        var first=new DeviceNameBook.Round(p,a,slotB,noShare,now);
        assert first.sent.peers.isEmpty() && first.sent.self.at==now-10000 && first.sent.peer.at==now-9500;
        assert !first.sent.json(now).contains("私人备注");
        Edit unauthorized=Edit.create(d,a.node,"未授权",now-1000);
        Edit accepted=first.accept(p,ipB,new Data(first.sent.peer,unauthorized,List.of()),now);
        assert accepted.name.equals("个人手机");
        assert !DeviceNameBook.pending(p,slotB);
        reject(()->new DeviceNameBook.Round(p,a,slotB,new Hello(d.node,"pc",false),now));

        DeviceNameBook.share(p,slotB,true);
        var second=new DeviceNameBook.Round(p,a,slotB,helloB,now);
        assert second.sent.self.sig.equals(accepted.sig);
        Edit direct=Edit.create(b,a.node,"手机",now-9000);
        Edit forwarded=Edit.create(b,c.node,"笔记本",now-8700);
        Card cardC=new Card(c.node,ipC,"mac",true,now-4500,1,forwarded);
        Card cardD=new Card(d.node,"10.2.3.4","iphone",false,now-3000,2,null);
        assert second.accept(p,ipB,new Data(first.sent.peer,direct,List.of(cardC,cardD)),now).sig.equals(direct.sig);
        assert DeviceNameBook.discovered(p,now).size()==2;
        assert DeviceNameBook.suggestions(p,now).get(c.node).equals("笔记本");
        assert DeviceNameBook.name(p,unpaired).isEmpty();
        assert DeviceNameBook.suggestions(p,now+LIFETIME_MS).isEmpty();
        assert DeviceNameBook.discovered(p,now+LIFETIME_MS).isEmpty();
        DeviceNameBook.alias(p,unpaired,"仅我可见");
        assert DeviceNameBook.title(p,unpaired,ipC).equals("仅我可见");
        assert DeviceNameBook.title(p,unpaired,DeviceNameBook.suggestions(p,now).get(c.node)).equals("仅我可见");
        DeviceNameBook.share(p,slotC,true);
        var third=new DeviceNameBook.Round(p,a,slotC,helloC,now);
        assert third.sent.peer.sig.equals(forwarded.sig) && third.sent.peer.at==now-8700;
        assert !third.sent.json(now).contains("仅我可见") && !third.sent.json(now).contains("私人备注");
        assert third.sent.peers.size()==2 && third.sent.peers.stream().noneMatch(x->x.node.equals(c.node));
        Edit viaC=Edit.create(b,a.node,"第三方转交",now-8000);
        assert third.accept(p,ipC,new Data(forwarded,viaC,List.of()),now).sig.equals(viaC.sig);
        assert DeviceNameBook.name(p,local).equals("第三方转交");
        assert DeviceNameBook.discovered(p,now).size()==1;

        // A newer signed proposal for an already-known C must go back to C for
        // approval without changing A's displayed record ahead of that approval.
        Edit later=Edit.create(b,c.node,"新提案",now-6000);
        Card revised=new Card(c.node,ipC,"mac",true,now-4500,1,later);
        var fourth=new DeviceNameBook.Round(p,a,slotB,helloB,now);
        fourth.accept(p,ipB,new Data(first.sent.peer,direct,List.of(revised)),now);
        assert DeviceNameBook.name(p,slotC).equals("笔记本");
        var fifth=new DeviceNameBook.Round(p,a,slotC,helloC,now);
        assert fifth.sent.peer.sig.equals(later.sig);
        fifth.accept(p,ipC,new Data(later,null,List.of()),now);
        assert DeviceNameBook.name(p,slotC).equals("新提案");

        // A relayed proposal must disappear together with its source, even if
        // the target also has a direct route under another certificate.
        Edit gone=Edit.create(b,c.node,"随来源撤销",now-5800);
        var withRoute=new DeviceNameBook.Round(p,a,slotB,helloB,now);
        withRoute.accept(p,ipB,new Data(first.sent.peer,direct,List.of(
                new Card(c.node,ipC,"mac",true,now-4500,1,gone))),now);
        var prepared=new DeviceNameBook.Round(p,a,slotC,helloC,now);
        assert prepared.sent.peer.sig.equals(gone.sig) && prepared.currentPermissions(p);
        DeviceNameBook.forget(p,slotB);
        assert !prepared.currentPermissions(p);
        assert !DeviceNameBook.sharing(p,slotB) && DeviceNameBook.discovered(p,now).isEmpty();
        Edit revoked=Edit.create(b,a.node,"已撤销",now-3000);
        var sixth=new DeviceNameBook.Round(p,a,slotC,helloC,now);
        assert sixth.sent.peers.isEmpty() && sixth.sent.peer.sig.equals(later.sig);
        DeviceNameBook.change(p,slotC,"编辑途中",now-2000);
        assert sixth.accept(p,ipC,new Data(later,revoked,List.of()),now).sig.equals(viaC.sig);
        assert DeviceNameBook.name(p,slotC).equals("编辑途中");
        DeviceNameBook.share(p,slotC,false);
        var last=new DeviceNameBook.Round(p,a,slotC,new Hello(c.node,"mac",false),now);
        assert last.sent.peers.isEmpty() && last.sent.peer.at==now-2000;
        assert DeviceNameBook.alias(p,slotB).equals("私人备注");
        String other="host:"+"d".repeat(64);
        var secondPin=new DeviceNameBook.Round(p,a,other,new Hello(c.node,"mac",false),now);
        assert secondPin.sent.peer.at==now-2000;
        secondPin.accept(p,ipC,new Data(secondPin.sent.peer,null,List.of()),now);
        DeviceNameBook.change(p,other,"同设备",now);
        assert DeviceNameBook.name(p,slotC).equals("同设备");
        assert !DeviceNameBook.sharing(p,other);
        var denied=new DeviceNameBook.Round(p,a,other,new Hello(c.node,"mac",false),now);
        denied.accept(p,ipC,new Data(later,null,List.of()),now);
        assert denied.denied && DeviceNameBook.name(p,other).equals(later.name);
        assert !DeviceNameBook.pending(p,slotC);
        DeviceNameBook.change(p,other,"待定",now+1);
        var deniedBlank=new DeviceNameBook.Round(p,a,other,new Hello(c.node,"mac",false),now+2);
        deniedBlank.accept(p,ipC,new Data(null,null,List.of()),now+3);
        assert deniedBlank.denied && DeviceNameBook.name(p,other).isEmpty();
    }

    // The public Windows fixture is also consumed by the Apple handoff.
    static void publicFixture() throws Exception {
        var input=new java.io.BufferedReader(new java.io.InputStreamReader(
                System.in, java.nio.charset.StandardCharsets.UTF_8));
        long now=Long.parseLong(input.readLine());
        String host=input.readLine(),nonce=input.readLine(),server=input.readLine();
        DeviceNameIdentity.verifyServer(server,host,nonce,input.readLine());
        String client=input.readLine(),author=input.readLine();
        String packet=input.readLine();
        Data request=parse(packet,client,server,true,now);
        Data reply=parse(input.readLine(),server,client,true,now);
        assert request.peer.by.equals(author) && !author.equals(client);
        assert request.peer.name.equals("书房 · Café 🖥") && request.peer.sig.equals(reply.self.sig);
        assert request.self.sig.equals(reply.peer.sig);
        assert request.peers.size()==1 && request.peers.get(0).hops==2;
        assert request.peers.get(0).seen==now-45000 && request.peers.get(0).host;
        reject(()->parse(packet.replace("书房","伪造"),client,server,true,now));
        reject(()->parse(packet,client,server,false,now));
        System.out.write(request.json(now).getBytes(java.nio.charset.StandardCharsets.UTF_8));
        System.out.flush();
    }

    public static void main(String[] args) throws Exception {
        values();
        if (args.length == 0) return;
        if ("fixture".equals(args[0])) { publicFixture();return; }
        String mode=args[0], host="127.0.0.1";
        File root=new File(args[1]);
        int port=Integer.parseInt(args[2]);
        X509Certificate pin=cert(root,"server");
        if ("legacy".equals(mode)||"wrong".equals(mode)) {
            try (OfficeChannel channel=new OfficeChannel()) {
                reject(()->DeviceNameLink.authenticate(channel,host,port,pin,
                        (fp,nonce)->{throw new AssertionError("Unverified peer acquired proof");}));
            }
            return;
        }
        DeviceNameLink.Signer proof;
        if ("mobile".equals(mode)) {
            X509Certificate client=cert(root,"client");
            PrivateKey key=KeyFactory.getInstance("RSA").generatePrivate(
                    new PKCS8EncodedKeySpec(Files.readAllBytes(new File(root,"client.pk8").toPath())));
            proof=(fp,n)->OfficeAuth.nameAuthJson(pin,fp,n,client,key);
        } else {
            Context app=new Context(root);
            PcIdentity.beginPair(app,host).remember(app,pin);
            PcIdentity.Entry entry=PcIdentity.saved(app).get(0);
            proof=(fp,n)->PcIdentity.open(app,entry.host,pin,entry.client).auth(fp,n,"device-name-v1");
        }
        Context app=new Context(root);
        signedValues(app);
        book(app);
        DeviceNameIdentity me=DeviceNameIdentity.open(app);
        if (!"mobile".equals(mode)) assert !PcIdentity.saved(app).get(0).client.equals(me.node);
        try (OfficeChannel channel=new OfficeChannel()) {
            String nonce=DeviceNameLink.authenticate(channel,host,port,pin,proof);
            String fingerprint=OfficeAuth.fingerprint(pin);
            if ("serverProof".equals(mode)) {
                reject(()->hello(channel,me,fingerprint,nonce,true,"android"));
                return;
            }
            Hello server=hello(channel,me,fingerprint,nonce,true,"android");
            assert server.share && server.kind.equals("pc");
            long now=System.currentTimeMillis();
            Edit mine=Edit.create(me,me.node,"本机 🖥",now-20000);
            Edit peer=Edit.create(me,server.node,"桌面",now-15000);
            Data outgoing=new Data(mine,peer,List.of());
            Data reply=exchange(channel,outgoing,me.node,server);
            assert reply.self.sig.equals(peer.sig) && reply.peer.newer(mine);
            assert reply.peer.name.equals("新名称") && reply.peers.size()==1;
            confirm(channel,reply.peer);
        }
    }
}
