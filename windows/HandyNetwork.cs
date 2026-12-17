// SPDX-License-Identifier: GPL-3.0-or-later
// A fixed network policy for the packaged receiver. No arbitrary paths,
// addresses, ports, commands, networking or per-user data cross this boundary.
using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.NetworkInformation;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;

[assembly: AssemblyTitle("Handy 接收网络授权")]
[assembly: AssemblyProduct("Handy")]
[assembly: AssemblyVersion("0.13.0.2")]

internal static class HandyNetwork {
    internal const int Ok=0, Needed=10, Conflict=11, Failed=12, Layout=13, Denied=14, Incomplete=15;
    internal const string Group="Handy Receiver (Private)";
    const string Client="Handy.exe";
    const string TailRange="100.64.0.0/255.192.0.0";
    internal sealed class Spec {
        public readonly string Name, App, Ports, Local, Remote;
        public readonly int Protocol;
        public Spec(string name, string app, int protocol, string ports, string tail) {
            Name=name;
            App=app;
            Protocol=protocol;
            Ports=ports;
            Local=tail ?? "*";
            Remote=tail==null ? "LocalSubnet" : TailRange;
        }
    }

    internal static bool IsTail(IPAddress addr) {
        byte[] ip=addr.GetAddressBytes();
        return ip.Length==4 && ip[0]==100 && ip[1]>=64 && ip[1]<=127;
    }

    static string TailAddress() {
        foreach(NetworkInterface adapter in NetworkInterface.GetAllNetworkInterfaces()) {
            if(!String.Equals(adapter.Name,"Tailscale",StringComparison.OrdinalIgnoreCase)
               || adapter.OperationalStatus!=OperationalStatus.Up) continue;
            foreach(var entry in adapter.GetIPProperties().UnicastAddresses)
                if(IsTail(entry.Address)) return entry.Address.ToString();
        }
        return null;
    }

    internal static List<Spec> Specs(string folder, string tail) {
        if(tail!=null && (!IsTail(IPAddress.Parse(tail)) || IPAddress.Parse(tail).ToString()!=tail))
            throw new ArgumentException();
        string id;
        using(var hash=SHA256.Create())
            id=BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(folder.ToUpperInvariant())))
                           .Replace("-","").Substring(0,24);
        string app=Path.Combine(folder,Client);
        string video=Path.Combine(folder,@"Sunshine\sunshine.exe");
        var specs=new List<Spec>();
        foreach(string local in tail==null ? new string[]{null} : new string[]{null,tail}) {
            string prefix="Handy-"+id+(local==null ? "-LAN-" : "-Tail-");
            // The previous executable may still have path-bound rules in this folder.
            // Leave those alone and reuse the unchanged Sunshine rules.
            specs.Add(new Spec(prefix+"Handy-Desktop", app, 6, "47992,47993", local));
            specs.Add(new Spec(prefix+"Stream", video, 6, "47984,47989,48010", local));
            specs.Add(new Spec(prefix+"Media", video, 17, "47998,47999,48000,48002,48010", local));
            if(local==null) specs.Add(new Spec(prefix+"Handy-Discovery", app, 17, "47994", null));
        }
        return specs;
    }

    static bool Equal(string a, string b) {
        return String.Equals(a, b, StringComparison.OrdinalIgnoreCase);
    }
    static bool SamePorts(string value, string required) {
        var ports=new HashSet<int>();
        if(String.IsNullOrEmpty(value)) return false;
        foreach(string part in value.Split(',')) {
            var ends=part.Split('-');
            int a,b;
            if(ends.Length>2 || !Int32.TryParse(ends[0],out a) || !Int32.TryParse(ends[ends.Length-1],out b)
               || a<1 || b<a || b>65535 || b-a>8) return false;
            for(int i=a;i<=b;i++) ports.Add(i);
        }
        foreach(string part in required.Split(',')) if(!ports.Remove(Int32.Parse(part))) return false;
        return ports.Count==0;
    }

    static bool Owned(dynamic rule, Spec spec) {
        return Equal(rule.Name,spec.Name) && Equal(rule.Grouping,Group) && Equal(rule.ApplicationName,spec.App);
    }

    internal static bool Matches(dynamic rule, Spec spec) {
        string remote=rule.RemoteAddresses;
        string local=rule.LocalAddresses;
        return Owned(rule,spec) && rule.Enabled && rule.Direction==1 && rule.Action==1 &&
               rule.Profiles==2 && !rule.EdgeTraversal && rule.Protocol==spec.Protocol &&
               SamePorts(rule.LocalPorts,spec.Ports) && rule.RemotePorts=="*" &&
               String.IsNullOrEmpty((string)rule.ServiceName) &&
               (Equal(remote,spec.Remote) || (spec.Remote==TailRange && remote=="100.64.0.0/10")) &&
               (Equal(local,spec.Local) || (spec.Remote==TailRange &&
                (local==spec.Local+"/32" || local==spec.Local+"/255.255.255.255")));
    }

    static bool Removable(dynamic rule, Spec spec) {
        if(spec.Remote!=TailRange) return Matches(rule,spec);
        // The adapter can be down or renumbered during withdrawal. Allow only
        // one of our exact single VPN addresses; all other fields must match.
        string address=rule.LocalAddresses;
        if(String.IsNullOrEmpty(address)) return false;
        string raw=address.Split('/')[0];
        IPAddress actual;
        if(!IPAddress.TryParse(raw,out actual) || !IsTail(actual) || actual.ToString()!=raw) return false;
        return Matches(rule,new Spec(spec.Name,spec.App,spec.Protocol,spec.Ports,raw));
    }

    internal interface Store {
        object Find(string name);
        void Add(Spec spec);
        void Remove(string name);
    }

    sealed class Firewall : Store {
        readonly dynamic rules;
        public Firewall() {
            dynamic policy=Activator.CreateInstance(Type.GetTypeFromProgID("HNetCfg.FwPolicy2",true));
            rules=policy.Rules;
        }

        public object Find(string name) {
            try { return rules.Item(name); }
            catch(Exception e) {
                if(e is FileNotFoundException || e.HResult==unchecked((int)0x80070002)) return null;
                throw;
            }
        }
        public void Add(Spec spec) { rules.Add(Definition(spec)); }
        public void Remove(string name) { rules.Remove(name); }
    }

    // A detached COM value. The only persistence call lives in Firewall.Add.
    internal static object Definition(Spec spec) {
            dynamic rule=Activator.CreateInstance(Type.GetTypeFromProgID("HNetCfg.FWRule",true));
            rule.Name=spec.Name;
            rule.Grouping=Group;
            rule.ApplicationName=spec.App;
            rule.Profiles=2; // NET_FW_PROFILE2_PRIVATE
            rule.Direction=1; // NET_FW_RULE_DIR_IN
            rule.Protocol=spec.Protocol;
            rule.LocalPorts=spec.Ports;
            rule.RemotePorts="*";
            rule.LocalAddresses=spec.Local;
            rule.RemoteAddresses=spec.Remote;
            rule.EdgeTraversal=false;
            rule.Action=1;
            rule.Enabled=true;
            return rule;
    }

    internal static int Execute(Store db, string mode, List<Spec> plan) {
        bool removing=mode=="--remove" || mode=="--present";
        if(!removing && mode!="--check" && mode!="--apply") return Denied;
        var todo=new List<Spec>();
        // Check everything before changing anything. Never overwrite a block,
        // an edited rule, or another extraction's policy.
        foreach(var spec in plan) {
            object item=db.Find(spec.Name);
            if(item!=null && !(removing ? Removable(item,spec) : Matches(item,spec))) return Conflict;
            if((item!=null)==removing) todo.Add(spec);
        }
        if(todo.Count==0) return Ok;
        if(mode=="--check" || mode=="--present") return Needed;
        if(removing) {
            foreach(var spec in todo) {
                var item=db.Find(spec.Name);
                if(item==null) continue;
                if(!Removable(item,spec)) return Conflict;
                db.Remove(spec.Name);
            }
            return Execute(db,"--present",plan)==Ok ? Ok : Incomplete;
        }
        var added=new List<Spec>();
        try {
            foreach(var spec in todo) {
                object current=db.Find(spec.Name);
                if(current!=null) {
                    if(!Matches(current,spec)) throw new InvalidOperationException();
                    continue;
                }
                db.Add(spec);
                added.Add(spec);
            }
            if(Execute(db,"--check",plan)!=Ok) throw new InvalidOperationException();
            return Ok;
        } catch {
            int code=Failed;
            foreach(var spec in added) {
                try {
                    object item=db.Find(spec.Name);
                    if(item==null) continue;
                    if(!Matches(item,spec)) { code=Incomplete; continue; }
                    db.Remove(spec.Name);
                    if(db.Find(spec.Name)!=null) code=Incomplete;
                } catch { code=Incomplete; }
            }
            return code;
        }
    }

    static bool LocalFile(string path) {
        return File.Exists(path) && (File.GetAttributes(path) & FileAttributes.ReparsePoint)==0;
    }
    static string Root() {
        var dir=new DirectoryInfo(AppDomain.CurrentDomain.BaseDirectory);
        if(!Equal(dir.Name,"HandyNetwork") || dir.Parent==null || !Equal(dir.Parent.Name,"_internal")
           || dir.Parent.Parent==null || dir.FullName.StartsWith(@"\\") ||
           new DriveInfo(dir.Root.FullName).DriveType!=DriveType.Fixed) return null;
        for(var d=dir;d!=null;d=d.Parent)
            if((d.Attributes & FileAttributes.ReparsePoint)!=0) return null;
        string folder=dir.Parent.Parent.FullName;
        if(!LocalFile(Path.Combine(folder,Client)) ||
           !LocalFile(Path.Combine(folder,@"Sunshine\sunshine.exe")) ||
           (File.GetAttributes(Path.Combine(folder,"Sunshine")) & FileAttributes.ReparsePoint)!=0) return null;
        return folder;
    }

    [STAThread]
    public static int Main(string[] args) {
        if(args.Length!=1) return Denied;
        string mode=args[0];
        if(mode!="--check" && mode!="--apply" && mode!="--remove" && mode!="--present") return Denied;
        try {
            string folder=Root();
            if(folder==null) return Layout;
            bool writing=mode=="--apply" || mode=="--remove";
            if(writing && !new WindowsPrincipal(WindowsIdentity.GetCurrent())
                    .IsInRole(WindowsBuiltInRole.Administrator)) return Denied;
            // Removal must include *our* optional rules even if the VPN is offline.
            bool deleting=mode=="--remove" || mode=="--present";
            var plan=Specs(folder, deleting ? "100.64.0.1" : TailAddress());
            using(var mutex=new System.Threading.Mutex(false, @"Local\"+plan[0].Name)) {
                try {
                    if(!mutex.WaitOne(5000)) return Failed;
                } catch(System.Threading.AbandonedMutexException) {}
                try { return Execute(new Firewall(), mode, plan); }
                finally { mutex.ReleaseMutex(); }
            }
        } catch { return Failed; }
    }
}
