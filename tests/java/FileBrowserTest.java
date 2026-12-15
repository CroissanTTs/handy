package com.limelight.control;

import com.limelight.control.FileTransfer.Access;
import com.limelight.control.FileTransfer.Entry;
import com.limelight.control.FileTransfer.Location;
import com.limelight.control.FileTransfer.Page;
import com.limelight.control.FileTransfer.Problem;
import com.limelight.control.FileTransfer.Protocol;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;

import static com.limelight.control.FileTransferTest.check;
import static com.limelight.control.FileTransferTest.rejected;

/** Pure JVM, recorded frames only. No discovery, authentication, TLS, provider or filesystem. */
public final class FileBrowserTest {
    static final String END="{\"type\":\"end\",\"more\":false}";
    static final String TRANSFER="{\"type\":\"root\",\"id\":\"transfer\",\"name\":\"传输目录\",\"writable\":true}";
    static final String WIN="{\"type\":\"root\",\"id\":\"V\",\"name\":\"V:\\\\\",\"writable\":true}";
    static final String MAC="{\"type\":\"root\",\"id\":\"mac_1\",\"name\":\"本地卷\",\"writable\":false}";
    static final String WAIT="{\"type\":\"waiting\"}";

    static byte[] frames(String... messages) throws IOException {
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DataOutputStream out=new DataOutputStream(bytes);
        for (String message:messages) {
            byte[] payload=message.getBytes(StandardCharsets.UTF_8);
            out.writeInt(payload.length+1);
            out.write('J');
            out.write(payload);
        }
        return bytes.toByteArray();
    }

    static void set(FileTransfer session,String name,Object value) throws Exception {
        Field field=FileTransfer.class.getDeclaredField(name);
        field.setAccessible(true);
        field.set(session,value);
    }

    static FileTransfer channel(ByteArrayOutputStream wire,byte[] responses) throws Exception {
        FileTransfer session=new FileTransfer();
        session.protocol=Protocol.V2;
        session.writable=true;
        session.device=true;
        set(session,"in",new DataInputStream(new ByteArrayInputStream(responses)));
        set(session,"out",new DataOutputStream(wire));
        return session;
    }

    static FileTransfer channel(String... responses) throws Exception {
        return channel(new ByteArrayOutputStream(),frames(responses));
    }

    static void access() throws Exception {
        for (String result:List.of("granted","denied","expired","busy")) {
            for (boolean write:List.of(false,true)) {
                boolean allowed=result.equals("granted") && write;
                String receipt="{\"type\":\"access\",\"result\":\""+result+"\",\"writable\":"+allowed+"}";
                ByteArrayOutputStream wire=new ByteArrayOutputStream();
                try (FileTransfer transfer=channel(wire,frames(WAIT,WAIT,receipt))) {
                    transfer.device=false;
                    transfer.writable=false;
                    int[] waiting={0};
                    Access answer=transfer.requestAccess(write,()->waiting[0]++);
                    check(waiting[0]==2 && !transfer.device && !transfer.writable);
                    check(answer==(result.equals("granted")?(write?Access.WRITABLE:Access.READ_ONLY):
                            Access.valueOf(result.toUpperCase(java.util.Locale.ROOT))));
                    check(Arrays.equals(wire.toByteArray(),frames("{\"type\":\"request_access\",\"writable\":"+write+"}")));
                }
            }
        }
        try (FileTransfer transfer=channel("{\"type\":\"access\",\"result\":\"granted\",\"writable\":false}")) {
            check(transfer.requestAccess(true,()->{})==Access.READ_ONLY);
        }
        for (String invalid:List.of("{\"type\":\"access\",\"result\":\"denied\",\"writable\":true}",
                "{\"type\":\"access\",\"result\":\"granted\",\"writable\":true}",
                "{\"type\":\"waiting\",\"name\":\"ignored\"}",
                "{\"type\":\"access\",\"result\":\"granted\"}",
                "{\"type\":\"access\",\"result\":\"granted\",\"writable\":\"false\"}",
                "{\"type\":\"access\",\"result\":\"ok\",\"writable\":false}")) {
            try (FileTransfer transfer=channel(invalid)) {
                rejected("protocol",()->transfer.requestAccess(false,()->{}));
            }
        }
        try (FileTransfer transfer=channel(WAIT,WAIT)) {
            rejected("cancelled",()->transfer.requestAccess(true,transfer::abort));
        }
        String[] flood=new String[121];
        Arrays.fill(flood,WAIT);
        try (FileTransfer transfer=channel(flood)) {
            rejected("protocol",()->transfer.requestAccess(false,()->{}));
        }
        ByteArrayOutputStream wire=new ByteArrayOutputStream();
        try (FileTransfer transfer=channel(wire,frames("{\"type\":\"error\",\"code\":-7,\"message\":\"invalid_request\"}"))) {
            rejected("invalid_request",()->transfer.requestAccess(true,()->{}));
            check(Arrays.equals(wire.toByteArray(),frames("{\"type\":\"request_access\",\"writable\":true}")));
        }
        wire.reset();
        try (FileTransfer transfer=channel(wire,new byte[0])) {
            transfer.protocol=Protocol.V1;
            rejected("upgrade",()->transfer.requestAccess(true,()->{}));
            check(wire.size()==0 && FileBrowser.roots(transfer).files.get(0).root==Location.TRANSFER);
        }
    }

    static void selection() throws Exception {
        Page locations,limited;
        try (FileTransfer session=channel(TRANSFER,WIN,MAC,END)) { locations=FileBrowser.roots(session); }
        try (FileTransfer session=channel(TRANSFER,END)) {
            session.device=false;
            limited=FileBrowser.roots(session);
            check(limited.files.size()==1 && "transfer".equals(limited.files.get(0).root.id));
        }
        Location root=locations.files.get(0).root, mac=locations.files.get(1).root;
        check(root.id.equals("V") && mac.id.equals("mac_1") && !mac.writable);
        check("transfer".equals(locations.files.get(2).root.id));
        Location a=root.child("目录 A"), b=root.child("目录 B");
        rejected("root_unavailable",()->FileBrowser.resolve(limited,a));
        rejected("root_unavailable",()->FileBrowser.resolve(locations,new Location("V","另一个卷",true,List.of())));
        try (FileTransfer session=channel(WIN,END)) {
            session.writable=false;
            check(!FileBrowser.resolve(FileBrowser.roots(session),a).writable);
        }
        Page first=new Page(), second=new Page();
        first.files.add(new Entry("子文件夹",0,true,null));
        for (int i=1;i<64;i++) first.files.add(new Entry("照片 "+i+".png",i));
        second.files.add(new Entry("照片 64.png",64));
        second.files.add(new Entry("📃.txt",0));
        FileBrowser.Selection files=new FileBrowser.Selection();
        files.togglePage(a,first);
        check(files.size()==63 && files.allChecked(a,first));
        files.toggle(a,second.files.get(0));
        files.togglePage(a,second);
        check(files.size()==65 && files.allChecked(a,second));
        files.togglePage(a,first);
        check(files.size()==2 && !files.checked(a,first.files.get(0)));
        files.toggle(b,second.files.get(0));
        files.toggle(mac,second.files.get(0));
        files.toggle(Location.TRANSFER,second.files.get(0));
        check(files.size()==5);
        byte[] state=files.save();
        files=FileBrowser.Selection.restore(state);
        check(files.size()==5 && files.allChecked(a,second) && files.checked(b,second.files.get(0)));
        check(files.snapshot().get(0).folder.path.equals(a.path) && !files.snapshot().get(0).folder.writable);
        List<FileBrowser.Download> snapshot=files.snapshot();
        files.remove(snapshot.get(1));
        check(snapshot.size()==5 && files.size()==4);
        Page changed=new Page();
        changed.files.add(new Entry("照片 64.png",65));
        files.reconcile(locations,b,changed);
        check(files.size()==3 && files.checked(a,second.files.get(0)) && !files.checked(b,second.files.get(0)));
        files.reconcile(limited,null,limited);
        check(files.size()==1 && files.checked(Location.TRANSFER,second.files.get(0)));
        try {
            FileBrowser.Selection.restore(Arrays.copyOf(state,state.length-1));
            throw new AssertionError("Truncated state restored");
        } catch (IOException expected) {}
        rejected("invalid_path",()->FileBrowser.Selection.restore(Arrays.copyOf(state,state.length+1)));
        for (int i=0;i<800;i++) files.toggle(a,new Entry("中".repeat(100)+i,0));
        check(files.save()==null && files.size()==801);
    }

    static void names() throws Exception {
        FileBrowser.LocalNames names=new FileBrowser.LocalNames();
        names.remember("a","File.txt");
        check(names.available("file.txt").equals("file (1).txt"));
        rejected("destination_exists",()->names.claim("a","file (1).txt",0));
        rejected("destination_exists",()->names.claim("b","FILE.TXT",0));
        rejected("destination_exists",()->names.claim("b","file (1).txt",5));
        names.claim("b","file (1).txt",0);
        check(names.available("file.txt").equals("file (2).txt"));
        String longName=names.available("🌲".repeat(123)+".png");
        check(longName.endsWith(".png") && longName.getBytes(StandardCharsets.UTF_8).length<=255);
        names.claim("c",longName,-1);
        check(names.available("🌲".repeat(123)+".png").endsWith(" (1).png"));
    }

    static void batches() {
        FileBrowser.Batch mixed=new FileBrowser.Batch(4);
        mixed.run(i->{
            if (i==1) throw new Problem("file_changed");
            if (i==2) throw new Problem("upload_unconfirmed");
            return "收到 "+i;
        },()->false);
        check(mixed.succeeded==1 && mixed.failed()==2 && mixed.skipped()==1);
        check("收到 0".equals(mixed.results.get(0).saved));
        for (String fatal:List.of("authorization","root_unavailable","read_only","grant_changed","checksum","disk_full")) {
            FileBrowser.Batch batch=new FileBrowser.Batch(5);
            batch.run(i->{throw new Problem(fatal);},()->false);
            check(batch.failed()==1 && batch.skipped()==4);
        }
        for (String reason:List.of("cancelled","upload_unconfirmed","cleanup_failed")) {
            FileBrowser.Batch batch=new FileBrowser.Batch(3);
            boolean[] cancelled={false};
            batch.run(i->{
                if (i==0) return "已收";
                cancelled[0]=true;
                throw new Problem(reason);
            },()->cancelled[0]);
            check(batch.cancelled && batch.succeeded==1 && batch.skipped()+batch.failed()==2);
            check(batch.failed()==("cancelled".equals(reason)?0:1));
        }
        FileBrowser.Batch stopped=new FileBrowser.Batch(3);
        stopped.run(i->{throw new AssertionError("No retry after cancellation");},()->true);
        check(stopped.cancelled && stopped.skipped()==3);
    }

    public static void main(String[] args) throws Exception {
        access();
        selection();
        names();
        batches();
    }
}
