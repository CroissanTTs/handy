// No live firewall collection, rule changes, listener, admin request or enumeration.
using System;
using System.IO;
using System.Net;
using System.Collections.Generic;
using Policy=HandyNetwork;

internal sealed class PlanTest : Policy.Store {
    readonly Dictionary<string,object> db=new Dictionary<string,object>();
    int stopAt=99;
    int edited;
    public object Find(string name) { return db.ContainsKey(name) ? db[name] : null; }
    public void Add(Policy.Spec spec) {
        if(db.Count==stopAt) throw new InvalidOperationException();
        db.Add(spec.Name, Policy.Definition(spec)); // unbound INetFwRule only
        edited++;
    }
    public void Remove(string name) { db.Remove(name); edited++; }
    static void Check(bool result, string code) { if(!result) throw new Exception(code); }

    [STAThread]
    public static int Main() {
        try {
            var db=new PlanTest();
            string folder=AppDomain.CurrentDomain.BaseDirectory;
            var local=Policy.Specs(folder,null);
            var plan=Policy.Specs(folder,"100.64.0.1");
            var other=Policy.Specs(Path.Combine(folder,"other"),null);
            Check(!Policy.IsTail(IPAddress.Parse("100.63.255.255")) &&
                  !Policy.IsTail(IPAddress.Parse("100.128.0.0")) &&
                   Policy.IsTail(IPAddress.Parse("100.127.255.255")), "tail bounds");
            Check(plan.Count==7 && local.Count==4 && plan[0].Name!=other[0].Name, "path isolation");
            Check(Policy.Main(new[]{"--apply","ignored"})==14 && Policy.Main(new[]{"--bogus"})==14, "closed CLI");
            Check(Policy.Execute(db, "--check", plan)==10 && Policy.Execute(db,"--present",plan)==0, "absent");
            Check(Policy.Execute(db, "--apply", local)==0 && db.edited==4, "local install");
            Check(Policy.Execute(db, "--check", local)==0 && Policy.Execute(db, "--apply",local)==0 && db.edited==4,
                  "reuse");
            foreach(var spec in plan) {
                bool client=spec.Ports=="47992,47993" || spec.Ports=="47994";
                Check(spec.App==Path.Combine(folder,client ? "Handy.exe" : @"Sunshine\sunshine.exe"),
                      "receiver filename");
                if(client) Check(spec.Name.Contains("-Handy-"),"avoid collisions with in-place legacy rules");
                Check(!spec.Ports.Contains("47990") && (spec.Protocol==6 || spec.Protocol==17), "ports");
                Check(spec.Local=="*" ? spec.Remote=="LocalSubnet" :
                   spec.Local=="100.64.0.1" && spec.Remote=="100.64.0.0/255.192.0.0", "peer scope");
                dynamic value=Policy.Definition(spec);
                Check(value.Profiles==2 && value.Enabled && !value.EdgeTraversal && value.Direction==1 &&
                      value.Action==1 && Policy.Matches(value,spec), "detached rule "+spec.Ports);
                value.Profiles=4;
                Check(!Policy.Matches(value,spec), "public");
                value.Profiles=2;
                value.LocalPorts="47990";
                Check(!Policy.Matches(value,spec), "foreign port");
            }
            // An upgrade in the same folder must not modify the old receiver's rules.
            var upgrade=new PlanTest();
            foreach(var spec in local) {
                upgrade.Add(spec.App.EndsWith("Handy.exe") ?
                    new Policy.Spec(spec.Name.Replace("-Handy-","-"),Path.Combine(folder,"LANRemote.exe"),
                                    spec.Protocol,spec.Ports,null) : spec);
            }
            Check(Policy.Execute(upgrade,"--check",local)==10 && Policy.Execute(upgrade,"--apply",local)==0 &&
                  upgrade.db.Count==6 && Policy.Execute(upgrade,"--remove",local)==0 &&
                  upgrade.db.Count==2,"retain previous executable rules");
            db.stopAt=6;
            Check(Policy.Execute(db,"--apply",plan)==12 && db.db.Count==4 && Policy.Execute(db,"--check",local)==0,
                  "rollback preserves previous rules");
            db.stopAt=99;
            Check(Policy.Execute(db,"--apply",plan)==0 && db.db.Count==7,"private VPN");
            dynamic first=db.Find(plan[0].Name);
            first.Action=0;
            Check(Policy.Execute(db,"--apply",plan)==11 && first.Action==0,"do not rewrite");
            Check(Policy.Execute(db,"--remove",plan)==11 && db.db.Count==7 && first.Action==0,
                  "never remove a changed block");
            first.Action=1;
            first.LocalPorts="47990";
            Check(Policy.Execute(db,"--remove",plan)==11 && db.db.Count==7, "never remove changed ports");
            first.LocalPorts=plan[0].Ports;
            first.Grouping="Other";
            Check(Policy.Execute(db,"--remove",plan)==11 && db.db.Count==7,"foreign group");
            first.Grouping=Policy.Group;
            Check(Policy.Execute(db,"--remove",other)==0 && db.db.Count==7,"other directory");
            dynamic vpn=db.Find(plan[4].Name);
            vpn.LocalAddresses="192.0.2.3";
            Check(Policy.Execute(db,"--remove",plan)==11 && db.db.Count==7, "changed scope");
            vpn.LocalAddresses="100.64.0.2";
            Check(Policy.Execute(db,"--check",plan)==11, "VPN changed while online");
            Check(Policy.Execute(db,"--present",plan)==10 && Policy.Execute(db,"--remove",plan)==0 &&
                  db.db.Count==0 && Policy.Execute(db,"--present",plan)==0,"withdrawal");
            Console.WriteLine("Detached local and VPN rules, rollback and ownership OK");
            return 0;
        } catch(Exception e) {
            Console.WriteLine(e.GetType().Name+" "+e.Message+" "+e.StackTrace);
            return 1;
        }
    }
}
