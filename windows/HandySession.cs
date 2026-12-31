// Handy. An explicit, local-only Windows setup dialog and boot-time session guard.
// The guard cannot receive network packets, read credentials or operate the desktop.
// The separate TLS receiver runs as LocalService with a service-specific read ACL.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Handy {
internal static partial class Setup {
    internal const string Version = "0.15.0-rc.40";
    internal const string Worker = "HandySignIn", Guard = "HandySession";
    internal const string Key = @"SOFTWARE\HandySignIn";
    const string Rule = "Handy Sign-in (private peers only)";
    static readonly string Self = Assembly.GetExecutingAssembly().Location;
    static readonly string Source = Path.Combine(Path.GetDirectoryName(Self), Worker);
    static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Handy Sign-In");
    static readonly string Target = Path.Combine(Root,Worker);
    static readonly string Broker = Path.Combine(Target,Worker+".exe");
    static readonly string Host = Path.Combine(Root,Guard+".exe");
    static readonly string Secret = Path.Combine(Root,"local-provider.dat");
    static readonly SecurityIdentifier SystemId = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);
    static readonly SecurityIdentifier Admins = new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null);

    internal static string Id() {
        using (RegistryKey k = Registry.LocalMachine.OpenSubKey(Key)) {
            string v = k == null ? null : k.GetValue("Installation") as string;
            if (v == null || !Regex.IsMatch(v, @"\A[a-f0-9]{32}\z")) throw new InvalidDataException();
            return v;
        }
    }

    static string Hash(string file) {
        using (var algorithm = SHA256.Create())
        using (var f = File.OpenRead(file))
            return BitConverter.ToString(algorithm.ComputeHash(f)).Replace("-", "").ToLowerInvariant();
    }

    static void NoLinks(string path) {
        for(string p=Path.GetFullPath(path); p != null; p=Path.GetDirectoryName(p)) {
            if ((File.GetAttributes(p) & FileAttributes.ReparsePoint)!=0)
                throw new IOException("安装目录不支持链接。");
        }
    }

    static Dictionary<string,string> Payload() {
        var items = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        using(var file=Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload"))
        using(var lines=new StreamReader(file,Encoding.UTF8)) {
            string line;
            while((line=lines.ReadLine()) != null) {
                if (line.Length < 67 || !Regex.IsMatch(line, @"\A[a-f0-9]{64}  [^\\:]+\z"))
                    throw new InvalidDataException();
                string rel=line.Substring(66);
                if (rel != Worker+".exe" && !rel.StartsWith("_internal/",StringComparison.Ordinal))
                    throw new InvalidDataException();
                foreach(string part in rel.Split('/')) {
                    if(part.Length==0 || part.EndsWith(".") || part.Trim()!=part ||
                       part.IndexOfAny(Path.GetInvalidFileNameChars())>=0) throw new InvalidDataException();
                }
                items.Add(rel.Replace('/','\\'),line.Substring(0,64));
            }
        }
        if(!items.ContainsKey(Worker+".exe")) throw new InvalidDataException();
        return items;
    }

    static void VerifyOrCopy(bool copy) {
        foreach(var item in Payload()) {
            string src=Path.Combine(Source,item.Key);
            NoLinks(src);
            string file=src;
            if(copy) {
                file=Path.Combine(Target,item.Key);
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                NoLinks(Path.GetDirectoryName(file));
                File.Copy(src,file,false);
                NoLinks(file);
            }
            if(Hash(file)!=item.Value) throw new CryptographicException("登录组件完整性检查未通过。");
        }
    }

    static void RemoveCopy() {
        if(!Directory.Exists(Root)) return;
        NoLinks(Root);
        var dirs=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach(var item in Payload()) {
            string p=Path.Combine(Target,item.Key);
            if(File.Exists(p)) {
                NoLinks(p);
                if(Hash(p)!=item.Value) throw new IOException("安装目录有不同版本，请使用安装该版本时的卸载入口。");
                File.Delete(p);
            }
            for(p=Path.GetDirectoryName(p); p!=Root && p!=null; p=Path.GetDirectoryName(p))
                dirs.Add(p);
        }
        var order=new List<string>(dirs);
        order.Sort(delegate(string a,string b){return b.Length.CompareTo(a.Length);});
        foreach(string dir in order) if(Directory.Exists(dir)) {
            NoLinks(dir);
            Directory.Delete(dir,false);
        }
        foreach(string p in new[]{Secret,Host}) if(File.Exists(p)) {
            NoLinks(p);
            File.Delete(p);
        }
        Directory.Delete(Root,false);
    }

    static void CheckService(string name,string exe) {
        using(var k=Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\"+name)) {
            if(k!=null) {
                string expected="\""+exe+"\""+(name==Guard ? " --guard":"");
                if(!String.Equals(k.GetValue("ImagePath") as string, expected, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("检测到同名的其他服务，操作已停止。");
            }
        }
    }

    static void Run(string exe,string args) {
        var info=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,exe),args);
        info.UseShellExecute=false;
        info.WorkingDirectory=Environment.SystemDirectory;
        info.CreateNoWindow=true;
        using(var p=Process.Start(info)) {
            if(!p.WaitForExit(20000) || p.ExitCode!=0)
                throw new InvalidOperationException("系统未能完成服务或网络规则的变更。");
        }
    }

    // NT AUTHORITY\LocalService has no interactive user token or privileged desktop path.
    static void CreateServices(ref bool worker, ref bool guard) {
        Run("sc.exe", "create "+Worker+" binPath= \"\\\""+Broker+"\\\"\" start= demand obj= \"NT AUTHORITY\\LocalService\" DisplayName= \"Handy Windows 登录接收\"");
        worker=true;
        Run("sc.exe","sidtype "+Worker+" unrestricted");
        Run("sc.exe","description "+Worker+" \"仅在 Windows 登录前为长期授权的 Handy 控制设备接收加密画面与按键。\"");
        Run("sc.exe","create "+Guard+" binPath= \"\\\""+Host+"\\\" --guard\" start= auto DisplayName= \"Handy 登录状态检查\"");
        guard=true;
        Run("sc.exe","description "+Guard+" \"仅检查本机 Windows 登录状态。登录后关闭登录接收端。\"");
        CheckService(Worker,Broker);
        CheckService(Guard,Host);
    }

    static void Stop(string name, bool delete) {
        using(var k=Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\"+name)) {
            if(k==null) return;
        }
        using(var s=new ServiceController(name)) {
            if(s.Status!=ServiceControllerStatus.Stopped) {
                if(s.Status!=ServiceControllerStatus.StopPending) s.Stop();
                s.WaitForStatus(ServiceControllerStatus.Stopped,TimeSpan.FromSeconds(15));
            }
        }
        if(delete) Run("sc.exe","delete "+name);
    }

    static void Firewall(bool add) {
        string target=" name=\""+Rule+"\" dir=in program=\""+Broker+"\"";
        string args=add ? "add rule"+target+" action=allow protocol=TCP localport=47993 service="+Worker+
            " remoteip=LocalSubnet,100.64.0.0/10,fd7a:115c:a1e0::/48 enable=yes profile=any edge=no" :
            "delete rule"+target;
        Run("netsh.exe","advfirewall firewall "+args);
    }

    static DirectorySecurity Permissions(SecurityIdentifier reader) {
        var acl=new DirectorySecurity();
        acl.SetAccessRuleProtection(true,false);
        var flags=InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit;
        foreach(SecurityIdentifier sid in new[]{Admins,SystemId})
            acl.AddAccessRule(new FileSystemAccessRule(sid,FileSystemRights.FullControl,flags,PropagationFlags.None,AccessControlType.Allow));
        if(reader!=null)
            acl.AddAccessRule(new FileSystemAccessRule(reader,FileSystemRights.ReadAndExecute,flags,PropagationFlags.None,AccessControlType.Allow));
        return acl;
    }

    internal static EventWaitHandle Lease(string id,string role,EventWaitHandleRights access) {
        var acl=new EventWaitHandleSecurity();
        acl.SetAccessRuleProtection(true,false);
        if(role=="gate" || role=="ready") {
            using(var account=WindowsIdentity.GetCurrent()) {
                if(!account.IsSystem) throw new UnauthorizedAccessException();
            }
            acl.SetOwner(SystemId);
            access|=EventWaitHandleRights.ReadPermissions;
        }
        foreach(SecurityIdentifier sid in new[]{Admins,SystemId})
            acl.AddAccessRule(new EventWaitHandleAccessRule(sid,EventWaitHandleRights.FullControl,AccessControlType.Allow));
        if(role=="ready") {
            // Only the installing user needs the status bit, never an ACL on provider settings.
            using(var k=Registry.LocalMachine.OpenSubKey(Key)) {
                var user=new SecurityIdentifier((string)k.GetValue("Owner"));
                acl.AddAccessRule(new EventWaitHandleAccessRule(user,access,AccessControlType.Allow));
            }
        } else {
            acl.AddAccessRule(new EventWaitHandleAccessRule(new NTAccount("NT SERVICE",Worker),access,AccessControlType.Allow));
        }
        bool fresh;
        var h=new EventWaitHandle(false,EventResetMode.ManualReset,@"Global\HandySignIn."+id+"."+role,out fresh,acl);
        if(!fresh) {h.Dispose();throw new InvalidOperationException("已有登录任务，请稍后再试。");}
        return h;
    }

    static void Probe(string id) {
        using(var allow=Lease(id,"check",EventWaitHandleRights.Synchronize))
        using(var ready=Lease(id,"passed",EventWaitHandleRights.Modify))
        using(var s=new ServiceController(Worker)) {
            allow.Set();
            s.Start(new[]{"probe"});
            bool ok=ready.WaitOne(TimeSpan.FromSeconds(20));
            allow.Reset();
            s.WaitForStatus(ServiceControllerStatus.Stopped,TimeSpan.FromSeconds(12));
            if(!ok) throw new InvalidOperationException("本机控制台验证失败。请核对专用连接密钥、仅本机访问和服务运行状态。");
        }
    }

    internal static int Provider() {
        using(var s=Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\tvnserver"))
        using(var k=Registry.LocalMachine.OpenSubKey(@"SOFTWARE\TightVNC\Server")) {
            if(k==null || s==null || !Object.Equals(s.GetValue("Start"),2))
                throw new InvalidOperationException("请先安装 64 位 TightVNC 并设置服务自动启动。");
            foreach(string v in new[]{"AllowLoopback","LoopbackOnly","UseVncAuthentication","UseControlAuthentication","AcceptRfbConnections"})
                if(!Object.Equals(k.GetValue(v),1)) throw new InvalidOperationException("请先打开 "+v+" 并重启本机控制台服务。");
            foreach(string v in new[]{"AcceptHttpConnections","EnableFileTransfers"})
                if(!Object.Equals(k.GetValue(v),0)) throw new InvalidOperationException("请先关闭 "+v+" 并重启本机控制台服务。");
            if(!Object.Equals(k.GetValue("ExtraPorts",""),"") ||
               !Object.Equals(k.GetValue("BlockRemoteInput",0),0) ||
               !Object.Equals(k.GetValue("BlockLocalInput",0),0))
                throw new InvalidOperationException("请关闭扩展端口并保留本机和远程键鼠。");
            int port=(int)k.GetValue("RfbPort",0);
            if(port<1024 || port>65535 || (port>=47984 && port<=48010)) throw new InvalidOperationException("控制台端口无效。");
            return port;
        }
    }

    static string RegistrationTarget() {
        string data=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"LANRemote");
        if(!Regex.IsMatch(data,@"\A[a-zA-Z]:\\") || !Directory.Exists(data))
            throw new InvalidOperationException("请先由当前用户启动 Handy 常规共享。");
        NoLinks(data);
        using(var k=Registry.LocalMachine.OpenSubKey(Key)) {
            if(k!=null || Directory.Exists(Root)) throw new InvalidOperationException("请先移除已安装的登录组件。");
        }
        foreach(string name in new[]{Worker,Guard})
            using(var s=Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\"+name)) {
                if(s!=null) throw new InvalidOperationException("存在同名服务，未更改。");
            }
        NoLinks(Path.GetDirectoryName(Root));
        return data;
    }

    static void Register(string pin,string user,int port,byte[] key,string providerTag) {
        string id=Guid.NewGuid().ToString("N");
        string data=RegistrationTarget();
        bool worker=false, guard=false, rule=false, registry=false;
        Directory.CreateDirectory(Root,Permissions(null));
        try {
            NoLinks(Root);
            CreateServices(ref worker,ref guard);
            var reader=(SecurityIdentifier)new NTAccount("NT SERVICE",Worker).Translate(typeof(SecurityIdentifier));
            Directory.SetAccessControl(Root,Permissions(reader));
            File.Copy(Self,Host,false);
            if(Hash(Self)!=Hash(Host)) throw new IOException("登录状态服务复制失败。");
            VerifyOrCopy(true);
            byte[] encrypted=ProtectedData.Protect(key,Encoding.ASCII.GetBytes(id),DataProtectionScope.LocalMachine);
            using(var stream=new FileStream(Secret,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                stream.Write(encrypted,0,encrypted.Length);
            using(var k=Registry.LocalMachine.CreateSubKey(Key)) {
                registry=true;
                k.SetValue("Source",data);
                k.SetValue("Owner",user);
                k.SetValue("Version",Version);
                k.SetValue("ServiceSid",reader.Value);
                k.SetValue("Port",port);
                k.SetValue("Fingerprint",pin);
                k.SetValue("Installation",id);
                if(providerTag!=null) k.SetValue("ManagedConsole",providerTag);
            }
            if(Provider()!=port) throw new InvalidOperationException("控制台配置有变动，请重新检查。");
            Probe(id);
            if(Provider()!=port) throw new InvalidOperationException("控制台配置有变动，请重新检查。");
            Firewall(true);
            rule=true;
            using(var s=new ServiceController(Guard)) {
                s.Start();
                s.WaitForStatus(ServiceControllerStatus.Running,TimeSpan.FromSeconds(12));
            }
        } catch {
            bool incomplete=false;
            if(guard) try {Stop(Guard,true);} catch {incomplete=true;}
            if(worker) try {Stop(Worker,true);} catch {incomplete=true;}
            if(rule) try {Firewall(false);} catch {incomplete=true;}
            if(registry) try {Registry.LocalMachine.DeleteSubKey(Key,false);} catch {incomplete=true;}
            try {RemoveCopy();} catch {incomplete=true;}
            if(incomplete) throw new InvalidOperationException("安装未完成。请在 Windows 服务和防火墙中检查 Handy 登录组件的残留。");
            throw;
        }
    }

    static string RemovalTag(string user) {
        using(var k=Registry.LocalMachine.OpenSubKey(Key)) {
            if(k==null || !Object.Equals(user,k.GetValue("Owner")) || !Object.Equals(Version,k.GetValue("Version")))
                throw new InvalidOperationException("请由安装者使用同版本的 Handy 移除组件。");
            return k.GetValue("ManagedConsole") as string;
        }
    }

    static void Uninstall(string user,string tag) {
        if(RemovalTag(user)!=tag) throw new InvalidOperationException("组件状态已变更，请重新检查。");
        CheckService(Guard,Host);
        CheckService(Worker,Broker);
        if(!File.Exists(Host) || Hash(Host)!=Hash(Self)) throw new InvalidOperationException("请使用原安装包移除本机服务。");
        Stop(Guard,false);
        Stop(Worker,false);
        Firewall(false);
        Stop(Guard,true);
        Stop(Worker,true);
        // SCM can retain a handle until the process has completely terminated.
        for(int attempt=0;;attempt++) {
            try {RemoveCopy();break;}
            catch (IOException) { if(attempt>=8) throw; Thread.Sleep(250); }
        }
        Registry.LocalMachine.DeleteSubKey(Key,false);
        if(!String.IsNullOrEmpty(tag) && OwnProvider(tag)) {
            try { RemoveProvider(tag); }
            catch { throw new InvalidOperationException("Handy 登录组件已移除。请在 Windows 已安装的应用中检查 TightVNC。"); }
        }
    }

    static byte[] AskKey() {
        using(var box=new Form()) {
            box.Text="Handy · 安装登录组件";
            box.ClientSize=new Size(478,300);
            box.Font=new Font("Microsoft YaHei UI",10);
            box.StartPosition=FormStartPosition.CenterScreen;
            box.AutoScaleMode=AutoScaleMode.Dpi;
            box.FormBorderStyle=FormBorderStyle.FixedDialog;
            box.MaximizeBox=box.MinimizeBox=false;
            var title=new Label {Left=22,Top=18,Width=434,Height=34,Text="允许长期配对且能控制桌面的设备在登录前连接",Font=new Font(box.Font,FontStyle.Bold)};
            var note=new Label {Left=22,Top=59,Width=434,Height=83,Text="已检测到独立安装的 TightVNC，不会更改其设置。验证通过后为当前账户启用登录接收，仅本地子网和 Tailscale 可访问 Handy 的 TCP 47993。"};
            var prompt=new Label {Left=22,Top=150,Width=434,Height=49,Text="填写本机 TightVNC 的 8 位专用连接密钥。\r\n不要输入 Windows 密码或 PIN。"};
            var input=new TextBox {Left=22,Top=200,Width=434,MaxLength=128,UseSystemPasswordChar=true};
            var ok=new Button {Text="验证并安装",Left=322,Top=248,Width=134,Height=34,Enabled=false,DialogResult=DialogResult.OK};
            var cancel=new Button {Text="取消",Left=212,Top=248,Width=94,Height=34,DialogResult=DialogResult.Cancel};
            input.TextChanged+=delegate {ok.Enabled=Regex.IsMatch(input.Text,@"\A[!-~]{8}\z");};
            box.Controls.AddRange(new Control[]{title,note,prompt,input,ok,cancel});
            box.CancelButton=cancel;
            if(box.ShowDialog()!=DialogResult.OK || !ok.Enabled) return null;
            byte[] secret=Encoding.ASCII.GetBytes(input.Text);
            input.Clear();
            return secret;
        }
    }

    [STAThread]
    static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--check-console-plan") {
            try {return CheckPlan()?0:4;} catch {return 3;}
        }
        if(args.Length==1 && args[0]=="--synthetic-check") {
            try {
#if BUNDLED_CONSOLE
                ReadBundle(null);
#endif
                VerifyOrCopy(false);
                return SessionGuard.SelfCheck() && CheckPlan()?0:4;
            } catch {return 3;}
        }
        if(args.Length==1 && args[0]=="--guard") {
            ServiceBase.Run(new SessionGuard());
            return 0;
        }
        if(args.Length!=3 || (args[0]!="--install" && args[0]!="--integrate" && args[0]!="--uninstall") ||
           !Regex.IsMatch(args[2],@"\A[a-f0-9]{64}\z")) return 2;
        Application.EnableVisualStyles();
        using(var mutex=new Mutex(false,@"Global\HandySignInSetup")) {
            try {
                if(!mutex.WaitOne(0)) throw new InvalidOperationException("另一个安装任务仍在运行。");
                using(var current=WindowsIdentity.GetCurrent()) {
                    if(!Environment.UserInteractive || !new WindowsPrincipal(current).IsInRole(WindowsBuiltInRole.Administrator)
                        || current.User.Value!=args[1])
                        throw new InvalidOperationException("请使用运行 Handy 的同一个 Windows 管理员账户。");
                }
                if(args[0]=="--uninstall") {
                    string tag=RemovalTag(args[1]);
                    bool managed=!String.IsNullOrEmpty(tag) && OwnProvider(tag);
                    string extra=managed?"同时移除由 Handy 安装的 TightVNC，保留已有配对。":"保留其他来源的 TightVNC 和已有配对。";
                    if(MessageBox.Show("移除 Handy 的登录组件和对应的入站规则？"+extra,
                      "Handy",MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return 1;
                    Uninstall(args[1],tag);
                } else if(args[0]=="--integrate") {
                    RegistrationTarget();
                    VerifyOrCopy(false);
                    WithProvider(InstallNewProvider,delegate(string tag,byte[] key) {
                        if(!OwnProvider(tag)) throw new InvalidOperationException(Incomplete);
                        Register(args[2],args[1],5900,key,tag);
                    },OwnProvider,RemoveProvider);
                } else {
                    int port=Provider();
                    VerifyOrCopy(false);
                    byte[] key=AskKey();
                    if(key==null) return 1;
                    try {Register(args[2],args[1],port,key,null);}
                    finally {Array.Clear(key,0,key.Length);}
                }
                return 0;
            } catch(OperationCanceledException) {
                return 1;
            } catch(Exception ex) {
                string msg=ex is InvalidOperationException?ex.Message:"未能完成设置，请检查组件版本、Windows 服务与管理员权限。";
                MessageBox.Show(msg,"Handy · 本机服务",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                return 3;
            }
        }
    }
}

internal sealed class SessionGuard: ServiceBase {
    [StructLayout(LayoutKind.Sequential)]
    struct Info { public int Session; public IntPtr Name; public int State; }
    [DllImport("kernel32.dll")]
    static extern uint WTSGetActiveConsoleSessionId();
    [DllImport("wtsapi32.dll",CharSet=CharSet.Unicode)]
    static extern bool WTSEnumerateSessions(IntPtr h, int reserved, int version, out IntPtr rows,out int count);
    [DllImport("wtsapi32.dll",CharSet=CharSet.Unicode)]
    static extern bool WTSQuerySessionInformation(IntPtr h,int session,int field,out IntPtr value,out int bytes);
    [DllImport("wtsapi32.dll")]
    static extern void WTSFreeMemory(IntPtr address);

    readonly object sync=new object();
    bool retired, started;
    System.Threading.Timer poll;
    EventWaitHandle gate,ready;
    int enrolledPort;
    int bound=-1;
    int failures;

    public SessionGuard() {
        ServiceName=Setup.Guard;
        AutoLog=false;
        CanHandleSessionChangeEvent=true;
        CanShutdown=true;
    }

    // Absent or ambiguous state never enables sign-in. A successful Windows
    // logon retires this boot permanently, including later workstation locks.
    enum State { Unknown, SignedIn, Empty }
    static State Observe(out int console) {
        console=unchecked((int)WTSGetActiveConsoleSessionId());
        if(console<=0) return State.Unknown;
        IntPtr rows;
        int count;
        if(!WTSEnumerateSessions(IntPtr.Zero,0,1,out rows,out count)) return State.Unknown;
        try {
            if(count<=0 || count>256) return State.Unknown;
            bool seen=false;
            for(int i=0;i<count;i++) {
                var r=(Info)Marshal.PtrToStructure(IntPtr.Add(rows,i*Marshal.SizeOf(typeof(Info))),typeof(Info));
                if(r.Session<=0 || r.State==6 || r.State==8 || r.State==9) continue;
                if(r.Session==console && (r.State==0 || r.State==1)) seen=true;
                IntPtr value;
                int bytes;
                // WTSUserName. Only emptiness is examined. Nothing is logged.
                if(!WTSQuerySessionInformation(IntPtr.Zero,r.Session,5,out value,out bytes)) return State.Unknown;
                try {
                    if(value==IntPtr.Zero || bytes<2) return State.Unknown;
                    if(Marshal.ReadInt16(value)!=0) return State.SignedIn;
                } finally {WTSFreeMemory(value);}
            }
            return seen?State.Empty:State.Unknown;
        } finally { WTSFreeMemory(rows); }
    }

    static bool Allowed(State state,int current,int previous,bool stopped) {
        return !stopped && state==State.Empty && current>0 && (previous==-1 || previous==current);
    }

    internal static bool SelfCheck() {
        return Allowed(State.Empty,1,-1,false) && Allowed(State.Empty,1,1,false) &&
            !Allowed(State.Unknown,1,-1,false) && !Allowed(State.SignedIn,2,2,false) &&
            !Allowed(State.Empty,2,1,false) && !Allowed(State.Empty,1,1,true) &&
            !Allowed(State.Empty,-1,-1,false);
    }

    protected override void OnStart(string[] args) {
        lock(sync) {
            string id=Setup.Id();
            using(var k=Registry.LocalMachine.OpenSubKey(Setup.Key))
                enrolledPort=(int)k.GetValue("Port");
            gate=Setup.Lease(id,"gate",EventWaitHandleRights.Synchronize);
            ready=Setup.Lease(id,"ready",EventWaitHandleRights.Synchronize);
            CheckProvider();
            poll=new System.Threading.Timer(Tick,null,100,150);
        }
    }

    // Service-mode configuration is often protected from ordinary processes.
    // Read only these flags as SYSTEM. Expose a read-only boolean to the owner.
    bool CheckProvider() {
        try {
            if(Setup.Provider()==enrolledPort) {
                ready.Set();
                return true;
            }
        } catch {}
        ready.Reset();
        return false;
    }

    void Retire() {
        retired=true;
        if(gate!=null) gate.Reset();
        // No WTS queries or boot-gate changes after sign-in. The signed-in UI
        // still needs to verify settings before accepting a fresh restart.
        if(poll!=null) poll.Change(2000,2000);
    }

    void Tick(object unused) {
        lock(sync) {
            if(ready==null) return;
            bool configured=CheckProvider();
            if(retired) return;
            try {
                int next;
                State state=Observe(out next);
                if(!configured || !Allowed(state,next,bound,retired)) {
                    if(started || state==State.SignedIn) Retire();
                    return;
                }
                if(started) return;
                bound=next;
                gate.Set();
                using(var service=new ServiceController(Setup.Worker)) {
                    service.Start();
                    started=true;
                }
            } catch {
                if(gate!=null) gate.Reset();
                if(started || ++failures>=5) Retire();
            }
        }
    }

    protected override void OnSessionChange(SessionChangeDescription change) {
        if(change.Reason==SessionChangeReason.SessionLogon || change.Reason==SessionChangeReason.SessionUnlock ||
           change.Reason==SessionChangeReason.RemoteConnect || change.Reason==SessionChangeReason.SessionLogoff)
            lock(sync) {Retire();}
    }

    protected override void OnStop() {
        lock(sync) {
            if(poll!=null) {poll.Dispose();poll=null;}
            Retire();
            if(ready!=null) {ready.Reset();ready.Dispose();ready=null;}
            if(gate!=null) {gate.Dispose();gate=null;}
        }
    }
    protected override void OnShutdown() {OnStop();}
}
}
