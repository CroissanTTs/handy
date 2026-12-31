package com.limelight.control;

import java.util.List;

public final class OfficeTitlesTest {
    public static void main(String[] args) {
        String host="192.0.2.117", key="host:ab12cd34";
        String fallback=OfficeTitles.name(null,null,host,host);
        assert fallback.startsWith("电脑 · ") && !fallback.contains(host);
        for (String address:List.of(host,host+":48010","工作室 ("+host+")","[2001:db8::1]:443",
                "fe80::1%wlan0","::1","2001:0DB8:0000:0000:0000:0000:0000:0001",
                "测试机 · 10.0.0.4","未命名电脑","  ","https://pc.example/")) {
            assert fallback.equals(OfficeTitles.choose(host,address,address,address,"",key)) : address;
            assert "工作主机".equals(OfficeTitles.choose(host,address,"工作主机","其他","",key));
        }
        assert "MacBook".equals(OfficeTitles.choose(host,"","","","MacBook",key));
        assert "Mac Pro".equals(OfficeTitles.choose(host,"","Mac Pro","Station B","MacBook",key));
        assert "DS.01".equals(OfficeTitles.choose(host,"DS.01","Mac Pro","Station B","MacBook",key));
        assert "Station B".equals(OfficeTitles.name(null,null,host,"Station B"));
        assert fallback.equals(OfficeTitles.name(null,null,"studio.local","Studio.local"));
        assert fallback.equals(OfficeTitles.name(null,null,"studio.local","Studio.local:47993"));
        assert fallback.equals(OfficeTitles.name(null,null,host,"Studio\u202e01"));
        assert !fallback.equals(OfficeTitles.choose(host,"","","","","host:dc34ab12"));

        var names=List.of("Studio","studio","独立工作台");
        var labels=OfficeTitles.distinct(names,List.of("stream/A","pc/B","pc/C"));
        assert labels.get(0).startsWith("Studio · ") && labels.get(1).startsWith("studio · ");
        assert !labels.get(0).equalsIgnoreCase(labels.get(1)) && labels.get(2).equals(names.get(2));
        assert labels.get(0).equals(OfficeTitles.choose(host,"Studio","",labels.get(0),"",key));
        assert labels.get(0).equals("Studio · 2")&&labels.get(1).equals("studio · 1");
        for(String mark:List.of("1","37","B2FA","902E-2"))
            assert ("Studio · "+mark).equals(OfficeTitles.choose(host,"Studio","","Studio · "+mark,"",key));
        for(String mark:List.of("0","-4","1:9999","1 extra","12345678"))
            assert "Studio".equals(OfficeTitles.choose(host,"Studio","","Studio · "+mark,"",key));
        var reversed=OfficeTitles.distinct(List.of("studio","Studio"),List.of("pc/B","stream/A"));
        assert reversed.get(0).equals(labels.get(1)) && reversed.get(1).equals(labels.get(0));
        var collision=OfficeTitles.distinct(List.of("同名","同名"),List.of("Aa","BB"));
        assert !collision.get(0).equals(collision.get(1));
        assert collision.get(0).equals(OfficeTitles.distinct(List.of("同名","同名"),List.of("BB","Aa")).get(1));
    }
}
