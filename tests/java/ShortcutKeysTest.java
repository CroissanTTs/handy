package com.limelight.control;

import java.util.*;

/** Local picker interactions must not send input. Run only on a separate fake sink. */
public final class ShortcutKeysTest {
    private static void eq(Object actual,Object expected) {
        if(!Objects.equals(actual,expected))throw new AssertionError(actual+" != "+expected);
    }
    private static void invalid(Runnable action) {
        try {action.run();throw new AssertionError("expected rejection");}
        catch(IllegalArgumentException ok) {}
    }
    private static Set<Integer> checkPage(DesktopKeys.Layout deck,int min) {
        Set<Integer> positions=new TreeSet<>();
        for(DesktopKeys.Slot slot:deck.keys) {
            eq(slot.left>=0&&slot.right<=deck.width&&slot.top>=0&&slot.bottom<=deck.height,true);
            eq(slot.right-slot.left>=min&&slot.bottom-slot.top>=min,true);
            eq(positions.add(slot.position),true);
            for(DesktopKeys.Slot peer:deck.keys)if(slot!=peer)
                eq(slot.left<peer.right&&peer.left<slot.right&&slot.top<peer.bottom&&peer.top<slot.bottom,false);
        }
        return positions;
    }
    private static void checkFitted(boolean mac,DesktopKeys.Region region,int width,int min,int pad,Set<Integer> expected) {
        Set<Integer> inventory=new TreeSet<>();
        for(DesktopKeys.Page page:DesktopKeys.Page.values()) {
            List<DesktopKeys.Slot> slots=DesktopKeys.fitted(mac,region,page,width,min,pad);
            Set<Integer> codes=new HashSet<>();
            Map<String,DesktopKeys.Slot> names=new HashMap<>();
            StringBuilder letters=new StringBuilder();
            for(DesktopKeys.Slot slot:slots) {
                eq(codes.add(slot.position),true);
                eq(slot.left>=pad&&slot.right<=width-pad&&slot.top>=0&&slot.bottom<=5*min,true);
                eq(slot.right-slot.left>=Math.min(min,(width-2*pad)/10)&&slot.bottom-slot.top>=min,true);
                for(DesktopKeys.Slot peer:slots)if(slot!=peer)
                    eq(slot.bottom<=peer.top||slot.top>=peer.bottom||slot.right<=peer.left||slot.left>=peer.right,true);
                if(slot.top<3*min)letters.append(slot.name);
                names.put(slot.name,slot);
            }
            if(page==DesktopKeys.Page.LETTERS) {
                eq(letters.toString(),"QWERTYUIOPASDFGHJKLZXCVBNM");
                eq(names.get("ENTER").left,names.get("RIGHT").left);
                eq(names.get("ENTER").bottom,names.get("RIGHT").top);
                eq(names.get("UP").left,names.get("DOWN").left);
                eq(names.get("TAB").right,names.get("SPACE").left);
                eq(Math.abs(2*(names.get("SPACE").right-names.get("SPACE").left)-(width-2*pad))<=2,true);
            }
            if(page==DesktopKeys.Page.FUNCTIONS) {
                eq(names.containsKey("F12"),true);
                eq(names.containsKey("NUM0"),false);
            }
            if(page==DesktopKeys.Page.NUMBERS) {
                eq(names.containsKey("F1"),false);
                eq(names.get("NUMENTER").bottom-names.get("NUMENTER").top,2*min);
                for(int i=0;i<10;i++)eq(names.get(String.valueOf(i)).position!=names.get("NUM"+i).position,true);
            }
            inventory.addAll(codes);
        }
        eq(inventory,expected);
    }
    private static void checkLayouts(boolean mac,Set<Integer> standard) {
        for(DesktopKeys.Region region:DesktopKeys.Region.values()) {
            Set<Integer> extras=new TreeSet<>();
            if(mac&&region==DesktopKeys.Region.UK)extras.add(0x156);
            if(mac&&region==DesktopKeys.Region.JAPAN)extras.addAll(List.of(0x17d,0x173,0x17b,0x179));
            Set<Integer> expected=new TreeSet<>(standard);
            expected.addAll(extras);
            for(int size:new int[]{72,86,104})for(float density:new float[]{1,1.25f,2.625f,3.5f}) {
                int min=Math.round(44*density),max=Math.round(72*density),pad=Math.round(3*density);
                for(int dp:new int[]{280,320,360,375,390,430,640,687,688,753,754,768,808,809,810,995,996,1024,1366,2048}) {
                    int width=Math.round(dp*density);
                    DesktopKeys.Layout main=new DesktopKeys.Layout(mac,false,width,min,max,pad,size,region);
                    DesktopKeys.Layout more=new DesktopKeys.Layout(mac,true,width,min,max,pad,size,region);
                    Set<Integer> page=checkPage(main,min),additional=checkPage(more,min);
                    eq(DesktopKeys.needsPages(mac,size,width,min,pad),main.width>width);
                    if(main.width>width)checkFitted(mac,region,width,min,pad,expected);
                    eq(main.height,min*(!mac&&size==72?5:6));
                    if(dp>=320)eq(more.width,width);
                    eq(Collections.disjoint(page,additional),true);
                    if(mac) {
                        eq(page.containsAll(extras),true);
                        eq(additional.contains(0x19d),true);
                        eq(additional.contains(0x129),region==DesktopKeys.Region.JAPAN);
                        eq(additional.contains(0x1b8),region==DesktopKeys.Region.JAPAN);
                        for(DesktopKeys.Slot key:main.keys)if(key.name.equals("ENTER"))
                            eq(key.bottom-key.top,extras.isEmpty()?min:min*2);
                    } else {
                        eq(page.size(),size);
                        eq(additional.size(),104-size);
                        eq(page.contains(0x1dd),size!=86);
                        eq(page.contains(0x13b),size!=72);
                        eq(page.contains(0x19c),size==104);
                        for(String token:List.of("LEFT","RIGHT","UP","DOWN","INSERT","DELETE","HOME","END",
                                "PAGEUP","PAGEDOWN","CTRL","RCTRL","SHIFT","RSHIFT","WIN","RWIN","ALT","RALT"))
                            eq(page.contains(DesktopKeys.position(token)),true);
                    }
                    page.addAll(additional);
                    eq(page,expected);
                }
            }
        }
    }
    public static void main(String[] args) {
        Set<Integer> contract=new TreeSet<>();
        for(String arg:args)contract.add(Integer.parseInt(arg));
        for(int width:new int[]{320,1366}) {
            eq(new DesktopKeys.Layout(false,false,width,44,72,3).keys.size(),86);
            eq(new DesktopKeys.Layout(false,true,width,44,72,3).keys.size(),18);
        }
        for(boolean mac:new boolean[]{false,true}) {
            Set<Integer> positions=new TreeSet<>(),editorKeys=new TreeSet<>();
            for(boolean extra:new boolean[]{false,true}) {
                for(String[] line:DesktopKeys.rows(mac,extra))for(String name:line) {
                    ShortcutKeys.validate(name,mac);
                    positions.add(DesktopKeys.position(name));
                }
                for(String name:ShortcutKeys.modifiers(mac,extra))editorKeys.add(DesktopKeys.position(name));
            }
            for(int i=0;i<ShortcutKeys.PAGES.length;i++)
                for(String[] row:ShortcutKeys.rows(i,mac))for(String token:row)editorKeys.add(DesktopKeys.position(token));
            eq(positions.size(),104);eq(editorKeys,positions);
            checkLayouts(mac,positions);
            if(!contract.isEmpty())eq(positions,contract);
            eq(DesktopKeys.position("NUMENTER"),0x19c);
            eq(DesktopKeys.position("ENTER"),0x11c);
            eq(DesktopKeys.position("RIGHT"),0x1cd);
            eq(DesktopKeys.position("NUM6"),0x14d);
            eq(DesktopKeys.position("RCTRL"),0x19d);
            eq(DesktopKeys.position("CTRL"),0x11d);
        }
        // The V keyboard has two different physical layouts. The standalone
        // shortcut editor above must keep covering the same wire positions.
        eq(Arrays.asList(DesktopKeys.rows(true,false)[5]),
                List.of("CTRL","OPTION","CMD","SPACE","RCMD","ROPTION","LEFT","DOWN","RIGHT"));
        eq(Arrays.asList(DesktopKeys.rows(false,false)[5]).subList(0,7),
                List.of("CTRL","WIN","ALT","SPACE","RALT","RWIN","RCTRL"));
        String key=ShortcutKeys.pick("","SPACE");
        eq(ShortcutKeys.pick(key,"CMD"),"CMD+SPACE");
        eq(ShortcutKeys.pick("cmd+space","K"),"CMD+K");
        eq(ShortcutKeys.pick("cmd+k","OPTION"),"CMD+OPTION+K");
        eq(ShortcutKeys.pick("CONTROL+K","CTRL"),"K");
        eq(ShortcutKeys.pick("RCTRL+CTRL+K","CTRL"),"RCTRL+K");
        eq(ShortcutKeys.pick("RCTRL+K","K"),"RCTRL");
        eq(ShortcutKeys.pick("COMMAND","WIN"),"");
        eq(ShortcutKeys.label("CMD+SPACE",true),"Cmd + 空格");
        eq(ShortcutKeys.label("CTRL+SPACE",true),"Control + 空格");
        eq(ShortcutKeys.label("RCMD+RSHIFT+S",true),"右 Cmd + 右 Shift + S");
        eq(ShortcutKeys.label("CTRL+Z",false),"Ctrl + Z");
        eq(ShortcutKeys.summary("CTRL+ALT+S",false),"左 Ctrl + 左 Alt + S");
        eq(ShortcutKeys.summary("RCTRL+RWIN+NUMENTER",false),"右 Ctrl + 右 Win + 数字键盘 Enter");
        eq(ShortcutKeys.summary("CMD+SPACE",true),"左 Command + 空格");
        eq(ShortcutKeys.summary("ROPTION+RSHIFT+ESC",true),"右 Option + 右 Shift + Esc");
        eq(ShortcutKeys.summary("CTRL+LEFT",true),"左 Ctrl + ←");
        eq(ShortcutKeys.summary("NUMLOCK",false),"Num Lock");
        eq(ShortcutKeys.summary("CLEAR",true),"数字键盘 Clear");
        eq(ShortcutKeys.label("WIN+D",false),"Win + D");
        eq(ShortcutKeys.label("CTRL+SLASH",false),"Ctrl + /");
        eq(ShortcutKeys.name("ctrl+shift+s",false),"Ctrl+Shift+S");
        eq(ShortcutKeys.name("SHIFT+CONTROL+S",false),"Shift+Ctrl+S");
        eq(ShortcutKeys.name("WIN+V",true),"⌘+V");
        eq(ShortcutKeys.name("CMD+V",false),"Win+V");
        eq(ShortcutKeys.name("RSHIFT+CTRL+ROPTION+RCMD+V",true),"右⇧+⌃+右⌥+右⌘+V");
        eq(ShortcutKeys.name("RCTRL+RSHIFT+RALT+RWIN+S",false),"右Ctrl+右Shift+右Alt+右Win+S");
        eq(ShortcutKeys.name("CTRL+RCTRL+K",false),"Ctrl+右Ctrl+K");
        eq(ShortcutKeys.name("F12",true),"F12");
        eq(ShortcutKeys.name("NUMENTER",false),"数字键盘 Enter");
        eq(ShortcutKeys.name("CMD+SPACE",true),"⌘+空格");
        eq(ShortcutKeys.name("OPTION+LEFT",false),"Alt+←");
        eq(ShortcutKeys.name("CTRL+SLASH",false),"Ctrl+/");
        eq(ShortcutKeys.name("",false),"");
        invalid(()->ShortcutKeys.pick("CTRL+SHIFT+ALT+WIN+D","RCTRL"));
        invalid(()->ShortcutKeys.pick("A+B","RSHIFT"));
        invalid(()->ShortcutKeys.validate("CTRL+INSERT",true));
        invalid(()->ShortcutKeys.pick("FOO","CMD"));
        eq(ShortcutKeys.pick("CTRL+SHIFT+ALT+WIN+D","L"),"CTRL+SHIFT+ALT+WIN+L");
        for(boolean mac:new boolean[]{true,false}) {
            for(String[] line:ShortcutKeys.common(mac))for(String chord:line) {
                ShortcutKeys.validate(chord,mac);
                eq(ShortcutKeys.label(chord,mac).isEmpty(),false);
            }
            Set<Integer> shown=new HashSet<>();
            for(int i=0;i<ShortcutKeys.PAGES.length;i++) {
                for(String[] row:ShortcutKeys.rows(i,mac))for(String token:row) {
                    ShortcutKeys.validate(token,mac);
                    eq(ShortcutKeys.cap(token,mac).isEmpty(),false);
                    String title=ShortcutKeys.name(token,mac);
                    eq(title.isEmpty(),false);
                    String longest=ShortcutKeys.name("RSHIFT+SHIFT+RCTRL+CTRL+"+token,mac);
                    eq(longest.length()<=40,true);
                    shown.add(PanelInput.key(token));
                }
            }
            for(boolean right:new boolean[]{true,false}) {
                for(String mod:ShortcutKeys.modifiers(mac,right)) {
                    eq(shown.add(PanelInput.key(mod)),true);
                    ShortcutKeys.validate(mod+"+SPACE",mac);
                }
            }
            for(char c:"QWERTYUIOPASDFGHJKLZXCVBNM1234567890".toCharArray())eq(shown.contains((int)c),true);
            for(int code:new int[]{9,13,27,32,91,92,160,161,162,163,164,165,112,123,186,220,222,38,40,46})
                eq(shown.contains(code),true);
            eq(shown.contains(45),!mac);
        }
        List<String> events=new ArrayList<>();
        PanelInput input=new PanelInput(new PanelInput.Sink() {
            public void key(int code,boolean down,int mask) {events.add(code+(down?"+":"-")+mask);}
            public void text(String s) {throw new AssertionError("unexpected text");}
        });
        input.setMacPeer(true);
        Macro.Draft draft=new Macro.Draft("按键 CMD+C");
        draft.put(0,"key",ShortcutKeys.pick("CMD+C","SPACE"));
        eq(draft.source(),"key CMD+SPACE");
        input.run(Macro.parse(draft.source()));
        eq(events.size(),0);
        input.setReady(true);
        input.run(Macro.parse(draft.source()));
        eq(events,Arrays.asList("91+8","32+8","32-8","91-0"));
        events.clear();
        input.run(Macro.parse("key RCTRL+ROPTION+RSHIFT+RCMD+SLASH"));
        eq(events,Arrays.asList("163+2","165+6","161+7","92+15","191+15",
                "191-15","92-7","161-6","165-2","163-0"));
        invalid(()->input.run(Macro.parse("key CMD+INSERT")));
        events.clear();
        input.keyboardSupport(true,true);
        DesktopKeys.Pending keys=new DesktopKeys.Pending();
        eq(keys.tap(DesktopKeys.position("RCTRL")),null);
        eq(keys.tap(DesktopKeys.position("SHIFT")),null);
        eq(events.size(),0);
        input.tapPositions(keys.tap(DesktopKeys.position("NUMENTER")));
        eq(events,List.of("413+2","298+3","412+3","412-3","298-2","413-0"));
        eq(keys.empty(),true);events.clear();
        input.position(0x11d,true);input.position(0x11d,true);
        input.position(0x1cb,true);input.cancel();
        eq(events,List.of("285+2","459+2","459-2","285-0"));events.clear();
        input.keyboardSupport(true,false);
        input.tapPositions(new int[]{91,0x14d});
        invalid(()->input.run(Macro.parse("key CMD+S\nkey NUM6")));
        eq(events.size(),0);
        input.close();
        input.run(Macro.parse(draft.source()));
        eq(events.size(),0);
    }
}
