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
    public static void main(String[] args) {
        Set<Integer> contract=new TreeSet<>();
        for(String arg:args)contract.add(Integer.parseInt(arg));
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
            if(!contract.isEmpty())eq(positions,contract);
            eq(DesktopKeys.position("NUMENTER"),0x19c);
            eq(DesktopKeys.position("ENTER"),0x11c);
            eq(DesktopKeys.position("RIGHT"),0x1cd);
            eq(DesktopKeys.position("NUM6"),0x14d);
            eq(DesktopKeys.position("RCTRL"),0x19d);
            eq(DesktopKeys.position("CTRL"),0x11d);
        }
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
        eq(ShortcutKeys.label("WIN+D",false),"Win + D");
        eq(ShortcutKeys.label("CTRL+SLASH",false),"Ctrl + /");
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
