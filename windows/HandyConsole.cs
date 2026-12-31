// Local, owner-initiated installation of the unaltered GPL console provider.
// The UI describes the access grant before runas. This helper cannot grant a peer access.
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.ServiceProcess;
using System.Text;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Handy {
internal static partial class Setup {
    const string ProviderProduct="{68004C83-DA18-42FB-A860-F168E67A72AE}";
    const string ProviderFamily="{B1F272B0-5B47-46F0-9AF2-705E64EB1A69}";
    const string ProviderPackage="{231FD306-8196-443E-843E-2E90AE75BFDF}";
    const string ProviderHash="1e62d0c6a61ea0cbe8427c1ed4a926e84c53b0da85bf97056bd2261a88ac8bf8";
    const string ProviderFile="tightvnc-2.8.91-gpl-setup-64bit.msi";
    const string Hidden="VALUE_OF_PASSWORD;VALUE_OF_CONTROLPASSWORD;SetPasswordsActionSilently;SetControlPasswordsActionSilently;CustomActionData";
    const string Existing="检测到已安装的 TightVNC 或保留的设置。不会覆盖，请在高级设置中核对。";
    const string Incomplete="登录访问未启用。请在 Windows 已安装的应用中检查 TightVNC，确认其服务仅允许本机连接。";
    const uint UserExit=1602;
    const int BasicProgress=3;
    const int RemoveProduct=2;

    // Windows Installer runs in the elevated owner's process with normal progress and cancellation UI.
    [DllImport("msi.dll", ExactSpelling=true)] static extern int MsiSetInternalUI(int level,IntPtr owner);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint MsiOpenPackageExW(string path,uint flags,out uint handle);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint MsiSetPropertyW(uint handle,string name,string value);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true, EntryPoint="MsiSetPropertyW")]
    static extern uint SetSecretProperty(uint handle,string name,IntPtr value);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint MsiGetPropertyW(uint handle,string name,StringBuilder value,ref uint size);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint MsiDoActionW(uint handle,string action);
    [DllImport("msi.dll", ExactSpelling=true)] static extern uint MsiCloseHandle(uint handle);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint MsiEnumRelatedProductsW(string family,uint reserved,uint index,StringBuilder code);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint MsiGetProductInfoW(string product,string property,StringBuilder value,ref uint size);
    [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern uint MsiConfigureProductExW(string product,int level,int state,string properties);

    static void Require(uint result) {
        if(result==UserExit) throw new OperationCanceledException();
        if(result==3010 || result==1641)
            throw new InvalidOperationException("Windows 提示需要重新启动。请先在设备旁核对安装状态。");
        if(result!=0)
            throw new InvalidOperationException("本机组件安装未完成。Windows Installer 返回 "+result.ToString()+"。");
    }

    static void ReadBundle(Stream output) {
        using(var source=Assembly.GetExecutingAssembly().GetManifestResourceStream("Console.msi")) {
            if(source==null || source.Length!=2465792)
                throw new InvalidDataException("未包含受支持的控制台组件。");
            using(var sha=SHA256.Create()) {
                var hash=BitConverter.ToString(sha.ComputeHash(source)).Replace("-","").ToLowerInvariant();
                if(hash!=ProviderHash) throw new InvalidDataException("控制台组件核验失败。");
            }
            if(output!=null) {
                source.Position=0;
                source.CopyTo(output);
            }
        }
    }

    static void EnsureNewProvider() {
        // Also reject per-machine 32-bit products and stale service settings. Never upgrade or
        // remove a stand-alone installation, even if Windows Installer would allow a major upgrade.
        if(MsiEnumRelatedProductsW(ProviderFamily,0,0,new StringBuilder(39))!=259)
            throw new InvalidOperationException(Existing);
        foreach(var view in new[]{RegistryView.Registry64,RegistryView.Registry32}) {
            using(var machine=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,view))
            foreach(var name in new[]{@"SOFTWARE\TightVNC", @"SYSTEM\CurrentControlSet\Services\tvnserver",
                @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\"+ProviderProduct})
                using(var k=machine.OpenSubKey(name)) {
                    if(k!=null) throw new InvalidOperationException(Existing);
                }
        }
        foreach(var location in new[]{Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86}) {
            var path=Path.Combine(Environment.GetFolderPath(location),"TightVNC");
            if(Directory.Exists(path) || File.Exists(path)) throw new InvalidOperationException(Existing);
        }
        // Don't change enterprise logging policy or rely on a redaction policy we cannot verify.
        using(var policy=Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Policies\Microsoft\Windows\Installer")) {
            if(policy!=null && (!String.IsNullOrEmpty(Convert.ToString(policy.GetValue("Logging",""))) ||
                !Object.Equals(policy.GetValue("Debug",0),0)))
                throw new InvalidOperationException("本机启用了安装程序详细日志。为避免记录控制台密钥，请改用高级设置中的手动配置。");
        }
    }

    static string Property(uint package,string name) {
        uint size=2048;
        var value=new StringBuilder((int)size);
        Require(MsiGetPropertyW(package,name,value,ref size));
        return value.ToString();
    }

    static string ProductInfo(string name) {
        uint size=2048;
        var value=new StringBuilder((int)size);
        return MsiGetProductInfoW(ProviderProduct,name,value,ref size)==0 ? value.ToString() : "";
    }

    static string MediaFolder(string tag) {
        Guid parsed;
        if(!Guid.TryParseExact(tag,"N",out parsed)) throw new InvalidDataException();
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
                            "Handy Console Setup "+parsed.ToString("N"));
    }

    static bool OwnProvider(string tag) {
        // Reinstallation, an upgrade or a change of source disowns the external package.
        Guid parsed;
        return Guid.TryParseExact(tag,"N",out parsed) &&
            String.Equals(ProductInfo("PackageCode"),ProviderPackage,StringComparison.OrdinalIgnoreCase) &&
            String.Equals(ProductInfo("InstallSource").TrimEnd('\\'),MediaFolder(tag),StringComparison.OrdinalIgnoreCase);
    }

    static Dictionary<string,string> ConsoleOptions() {
        var options=new Dictionary<string,string>{
            {"ADDLOCAL","Server"}, {"REBOOT","ReallySuppress"},
            {"SERVER_REGISTER_AS_SERVICE","1"}, {"REGISTER_AS_SERVICE","1"},
            {"SERVER_ALLOW_SAS","0"}, {"ALLOW_SAS","0"}, {"ADD_FIREWALL_EXCEPTION","0"},
            {"SERVER_ADD_FIREWALL_EXCEPTION","0"}, {"VIEWER_ADD_FIREWALL_EXCEPTION","0"},
            {"SET_PASSWORD","1"}, {"SET_CONTROLPASSWORD","1"}
        };
        foreach(var name in new[]{"ALLOWLOOPBACK","LOOPBACKONLY","USEVNCAUTHENTICATION",
            "USECONTROLAUTHENTICATION","ACCEPTRFBCONNECTIONS","ACCEPTHTTPCONNECTIONS","ENABLEFILETRANSFERS",
            "BLOCKREMOTEINPUT","BLOCKLOCALINPUT","REMOVEWALLPAPER","RFBPORT"}) {
            options["SET_"+name]="1";
            switch(name) {
                case "ACCEPTHTTPCONNECTIONS": case "ENABLEFILETRANSFERS": case "REMOVEWALLPAPER":
                case "BLOCKLOCALINPUT": case "BLOCKREMOTEINPUT": options["VALUE_OF_"+name]="0";break;
                case "RFBPORT": options["VALUE_OF_"+name]="5900";break;
                default: options["VALUE_OF_"+name]="1";break;
            }
        }
        return options;
    }

    // The provider's connection key and administration key are different local random values.
    // Never put either one in a command line, environment variable, log message or disk script.
    static byte[] NewKey() {
        const string alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        byte[] bytes=new byte[8];
        using(var random=RandomNumberGenerator.Create()) random.GetBytes(bytes);
        for(int i=0;i<bytes.Length;i++) bytes[i]=(byte)alphabet[bytes[i]&63];
        return bytes;
    }

    static void WriteSecret(uint handle,string name,byte[] secret) {
        if(secret.Length!=8 || (name!="VALUE_OF_PASSWORD" && name!="VALUE_OF_CONTROLPASSWORD"))
            throw new InvalidDataException();
        IntPtr value=Marshal.AllocHGlobal(18);
        try {
            for(int i=0;i<8;i++) Marshal.WriteInt16(value,i*2,(short)secret[i]);
            Marshal.WriteInt16(value,16,0);
            Require(SetSecretProperty(handle,name,value));
        } finally {
            for(int i=0;i<18;i++) Marshal.WriteByte(value,i,0);
            Marshal.FreeHGlobal(value);
        }
    }

    static void InstallPackage(string file,byte[] connection,byte[] control) {
        Application.OleRequired();
        int previous=MsiSetInternalUI(BasicProgress,IntPtr.Zero);
        if(previous==0) throw new InvalidOperationException("Windows Installer 不可用。");
        uint handle=0;
        try {
            Require(MsiOpenPackageExW(file,0,out handle));
            if(Property(handle,"ProductCode")!=ProviderProduct || Property(handle,"UILevel")!="3" ||
                Property(handle,"ProductVersion")!="2.8.91.0" || Property(handle,"Installed")!="")
                throw new InvalidDataException();
            var hidden=Property(handle,"MsiHiddenProperties");
            Require(MsiSetPropertyW(handle,"MsiHiddenProperties",hidden.Length==0?Hidden:hidden+";"+Hidden));
            foreach(var option in ConsoleOptions()) {
                Require(MsiSetPropertyW(handle,option.Key,option.Value));
                if(Property(handle,option.Key)!=option.Value) throw new InvalidDataException();
            }
            EnsureNewProvider();
            WriteSecret(handle,"VALUE_OF_PASSWORD",connection);
            WriteSecret(handle,"VALUE_OF_CONTROLPASSWORD",control);
            Require(MsiDoActionW(handle,"INSTALL"));
        } finally {
            if(handle!=0) MsiCloseHandle(handle);
            MsiSetInternalUI(previous,IntPtr.Zero);
        }
    }

    static void RemoveProvider(string tag) {
        if(!OwnProvider(tag)) throw new InvalidOperationException(Incomplete);
        int previous=MsiSetInternalUI(BasicProgress,IntPtr.Zero);
        if(previous==0) throw new InvalidOperationException(Incomplete);
        try {
            Require(MsiConfigureProductExW(ProviderProduct,0,RemoveProduct,"REBOOT=ReallySuppress"));
        } finally {MsiSetInternalUI(previous,IntPtr.Zero);}
    }

    static bool SameKey(byte[] first,byte[] second) {
        int diff=0;
        for(int i=0;i<8;i++) diff|=first[i]^second[i];
        return diff==0;
    }

    static void InstallNewProvider(string tag,byte[] key) {
        ReadBundle(null);
        EnsureNewProvider();
        string dir=MediaFolder(tag), file=Path.Combine(dir,ProviderFile);
        NoLinks(Path.GetDirectoryName(dir));
        if(Directory.Exists(dir) || File.Exists(dir)) throw new IOException();
        Directory.CreateDirectory(dir,Permissions(null));
        byte[] management=null;
        try {
            NoLinks(dir);
            using(var output=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                ReadBundle(output);
            NoLinks(file);
            using(var locked=File.Open(file,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                if(Hash(file)!=ProviderHash) throw new InvalidDataException();
                do {
                    if(management!=null) Array.Clear(management,0,management.Length);
                    management=NewKey();
                } while(SameKey(key,management));
                InstallPackage(file,key,management);
            }
        } finally {
            if(management!=null) Array.Clear(management,0,management.Length);
            NoLinks(dir);
            if(File.Exists(file)) File.Delete(file);
            Directory.Delete(dir,false);
        }
        if(!OwnProvider(tag)) throw new InvalidOperationException(Incomplete);
        using(var server=new ServiceController("tvnserver")) {
            server.WaitForStatus(ServiceControllerStatus.Running,TimeSpan.FromSeconds(18));
        }
        if(Provider()!=5900) throw new InvalidOperationException(Incomplete);
        using(var options=Registry.LocalMachine.OpenSubKey(@"SOFTWARE\TightVNC\Server")) {
            if(options==null || options.GetValueKind("Password")!=RegistryValueKind.Binary ||
                options.GetValueKind("ControlPassword")!=RegistryValueKind.Binary)
                throw new InvalidOperationException(Incomplete);
        }
    }

    // Keep the install transaction separate from the granting of remote access. Cancellation,
    // failed local verification or an owner change must never cause implicit enrollment.
    static void WithProvider(Action<string,byte[]> install,Action<string,byte[]> register,
                             Func<string,bool> owned,Action<string> remove) {
        byte[] key=NewKey();
        string tag=Guid.NewGuid().ToString("N");
        try {
            install(tag,key);
            register(tag,key);
        } catch {
            try { if(owned(tag)) remove(tag); }
            catch { throw new InvalidOperationException(Incomplete); }
            throw;
        } finally {Array.Clear(key,0,key.Length);}
    }

    internal static bool CheckPlan() {
        var options=ConsoleOptions();
        if(options["VALUE_OF_LOOPBACKONLY"]!="1" || options["VALUE_OF_ALLOWLOOPBACK"]!="1" ||
           options["VALUE_OF_USEVNCAUTHENTICATION"]!="1" || options["VALUE_OF_USECONTROLAUTHENTICATION"]!="1" ||
           options["VALUE_OF_ENABLEFILETRANSFERS"]!="0" || options["VALUE_OF_ACCEPTHTTPCONNECTIONS"]!="0" ||
           options["SERVER_ADD_FIREWALL_EXCEPTION"]!="0" || options["ADDLOCAL"]!="Server" ||
           options.ContainsKey("VALUE_OF_PASSWORD") || options.ContainsKey("VALUE_OF_CONTROLPASSWORD")) return false;
        for(int test=0;test<4;test++) {
            int installs=0, registrations=0, removals=0;
            byte[] transient=null;
            try {
                WithProvider(delegate(string tag,byte[] key) {
                    installs++;transient=key;
                    if(test==1 || test==2) throw new OperationCanceledException();
                },delegate(string tag,byte[] key) {
                    registrations++;
                    if(test==3) throw new OperationCanceledException();
                },delegate(string tag) {return test!=1;},delegate(string tag) {removals++;});
                if(test!=0) return false;
            } catch(OperationCanceledException) { if(test==0) return false; }
            if(installs!=1 || registrations!=((test==0 || test==3)?1:0) ||
                removals!=((test==2 || test==3)?1:0) || transient==null || transient.Length!=8) return false;
            foreach(var b in transient) if(b!=0) return false;
        }
        return true;
    }
}
}
