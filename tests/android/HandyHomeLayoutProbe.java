package org.handy.fixture;

import android.app.Instrumentation;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.ContextThemeWrapper;
import android.view.InputDevice;
import android.view.LayoutInflater;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.GridView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.FileOutputStream;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicReference;

import static org.handy.fixture.HandyAppProbe.call;

/** Detached layout tests only. No activity, service, discovery, account, connection, or live window. */
final class HandyHomeLayoutProbe {
    private final Instrumentation lab;
    private final Bundle options,output;
    private Context context;
    private Class<?> layout;
    private int width,height,taps,renders,minTouch=Integer.MAX_VALUE;
    private float density;

    HandyHomeLayoutProbe(Instrumentation lab,Bundle options,Bundle output) {
        this.lab=lab;
        this.options=options;
        this.output=output;
    }

    private int px(int dp) {return Math.round(dp*density);}
    private int dp(int pixels) {return Math.round(pixels/density);}

    private void check(boolean valid,String name) {
        if (!valid) {
            output.putString("check",name);
            throw new IllegalStateException(name);
        }
    }

    private static int resource(String type,String name) {
        try {
            return Class.forName("com.limelight.R$"+type).getField(name).getInt(null);
        } catch (ReflectiveOperationException failure) {
            throw new IllegalStateException(name,failure);
        }
    }

    private static <T extends View> T child(View root,String name) {
        return root.findViewById(resource("id",name));
    }

    private ViewGroup page(String xml,String method) throws Exception {
        output.putString("stage",method);
        ViewGroup root=(ViewGroup)LayoutInflater.from(context).inflate(resource("layout",xml),null,false);
        call(layout,method,new Class<?>[]{View.class},root);
        return root;
    }

    private void remeasure(View view) {
        view.forceLayout();
        if (view instanceof ViewGroup group) {
            for (int i=0;i<group.getChildCount();i++) remeasure(group.getChildAt(i));
        }
    }

    private void resize(ViewGroup root,int w,int h) {
        check(!root.isAttachedToWindow() && root.getParent()==null,"detached");
        // The first layout can change row direction or column count. Complete the extra layout
        // passes synchronously here since our fixture has deliberately never had a ViewRootImpl.
        for (int pass=0;pass<5;pass++) {
            remeasure(root);
            root.measure(View.MeasureSpec.makeMeasureSpec(px(w),View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(px(h),View.MeasureSpec.EXACTLY));
            root.layout(0,0,px(w),px(h));
        }
    }

    private Rect bounds(ViewGroup root,View target) {
        Rect r=new Rect(0,0,target.getWidth(),target.getHeight());
        root.offsetDescendantRectToMyCoords(target,r);
        return r;
    }

    private Rect visible(ViewGroup root,View target,String name) {
        Rect rect=bounds(root,target);
        check(!rect.isEmpty() && rect.left>=-1 && rect.top>=-1 &&
                rect.right<=root.getWidth()+1 && rect.bottom<=root.getHeight()+1,
                name+"-bounds-"+rect.toShortString()+"-in-"+root.getWidth()+"x"+root.getHeight());
        for (View v=target;v!=root;v=(View)v.getParent()) {
            check(v.getVisibility()==View.VISIBLE && v.getAlpha()>0,name+"-visibility");
        }
        return rect;
    }

    private void touch(ViewGroup root,View target,Rect rect,String name,int position) {
        int size=dp(Math.min(rect.width(),rect.height()));
        minTouch=Math.min(minTouch,size);
        check(target.isEnabled() && size>=48,name+"-target");
        boolean[] hit={false};
        target.setOnTouchListener((v,event)->{
            if (event.getActionMasked()==MotionEvent.ACTION_UP) {
                hit[0]=position<0 || ((GridView)v).pointToPosition((int)event.getX(),(int)event.getY())==position;
            }
            return true;
        });
        long start=SystemClock.uptimeMillis();
        try {
            for (int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_UP}) {
                MotionEvent event=MotionEvent.obtain(start,start+action*25L,action,
                        rect.exactCenterX(),rect.exactCenterY(),0);
                event.setSource(InputDevice.SOURCE_TOUCHSCREEN);
                try {root.dispatchTouchEvent(event);}
                finally {event.recycle();}
            }
        } finally {target.setOnTouchListener(null);}
        check(hit[0],name+"-touch");
        taps++;
    }

    private Rect button(ViewGroup root,String name) {
        TextView item=child(root,name);
        Rect rect=visible(root,item,name);
        check(item.isClickable() && item.getLineCount()>0,name+"-button");
        check(item.getLayout().getHeight()<=item.getHeight(),name+"-height");
        for (int i=0;i<item.getLineCount();i++) {
            check(item.getLayout().getEllipsisCount(i)==0,name+"-text");
        }
        touch(root,item,rect,name,-1);
        return rect;
    }

    private void render(String name,ViewGroup root) throws Exception {
        if (!"true".equals(options.getString("render","false"))) return;
        check(!root.isAttachedToWindow() && root.getParent()==null &&
                root.getWidth()<=2200 && root.getHeight()<=2200,"detached-"+name);
        Bitmap image=Bitmap.createBitmap(root.getWidth(),root.getHeight(),Bitmap.Config.ARGB_8888);
        try (FileOutputStream file=context.openFileOutput("synthetic-home-"+name+".png",Context.MODE_PRIVATE)) {
            root.draw(new Canvas(image));
            check(image.compress(Bitmap.CompressFormat.PNG,100,file),"png-"+name);
        } finally {image.recycle();}
        renders++;
    }

    // The PC adapter only formats the supplied in-memory ComputerDetails. Do not instantiate
    // a computer service or the app adapter (which would construct the artwork loader).
    private BaseAdapter computersAdapter() throws Exception {
        Class<?> prefs=Class.forName("com.limelight.preferences.PreferenceConfiguration");
        return (BaseAdapter)Class.forName("com.limelight.grid.PcGridAdapter")
                .getConstructor(Context.class,prefs).newInstance(context,prefs.getConstructor().newInstance());
    }

    private void populate(BaseAdapter adapter) throws Exception {
        Class<?> details=Class.forName("com.limelight.nvstream.http.ComputerDetails");
        Class<?> item=Class.forName("com.limelight.PcView$ComputerObject");
        var state=details.getField("state");
        var pair=details.getField("pairState");
        for (int i=0;i<30;i++) {
            Object pc=details.getConstructor().newInstance();
            details.getField("name").set(pc,switch (i) {
                case 0 -> "Mac mini";
                case 1 -> "书房电脑";
                case 2 -> "工作室 · 演示工作站 02";
                case 3 -> "客厅电脑";
                default -> "测试电脑 "+(i+1);
            });
            state.set(pc,state.getType().getField(i==2?"OFFLINE":i==3?"UNKNOWN":"ONLINE").get(null));
            pair.set(pc,pair.getType().getField(i==1?"NOT_PAIRED":"PAIRED").get(null));
            call(adapter,"addComputer",new Class<?>[]{item},item.getConstructor(details).newInstance(pc));
        }
        adapter.notifyDataSetChanged();
    }

    private final class Entries extends BaseAdapter {
        private final boolean small;
        private boolean mixed;
        Entries(boolean small) {this.small=small;}
        @Override public int getCount() {return mixed?6:2;}
        @Override public int getViewTypeCount() {return 2;}
        @Override public int getItemViewType(int position) {return position<2?1:0;}
        @Override public Integer getItem(int position) {return position;}
        @Override public long getItemId(int position) {return position;}
        @Override public View getView(int position,View recycled,ViewGroup parent) {
            String row=position<2?"home_entry":small?"app_grid_item_small":"app_grid_item";
            View card=recycled!=null?recycled:LayoutInflater.from(context)
                    .inflate(resource("layout",row),parent,false);
            if (position<2) {
                try {call(layout,"entryCard",new Class<?>[]{View.class,boolean.class,boolean.class},
                        card,position==1,small);}
                catch (Exception failure) {throw new IllegalStateException("entry-card",failure);}
            }
            return card;
        }
    }

    private GridView grid(ViewGroup root,BaseAdapter cards,boolean small) throws Exception {
        boolean apps=cards instanceof Entries;
        String xml=apps?(small?"app_grid_view_small":"app_grid_view"):"pc_grid_view";
        ViewGroup holder=child(root,apps?"appFragmentContainer":"pcFragmentContainer");
        GridView view=(GridView)LayoutInflater.from(context).inflate(resource("layout",xml),holder,false);
        holder.addView(view);
        view.setAdapter(cards);
        call(layout,"grid",new Class<?>[]{GridView.class,boolean.class,boolean.class},view,apps,small);
        return view;
    }

    private void actions(ViewGroup root) {
        Rect voice=button(root,"offlineVoicePack"),settings=button(root,"settingsButton"),
                help=button(root,"helpButton"),search=button(root,"searchPcButton"),add=button(root,"manuallyAddPc");
        check(voice.right<settings.left && settings.right<help.left,"tools-gap");
        check(search.right<add.left && (help.right<search.left || help.bottom<search.top),"actions-gap");
        TextView heading=child(root,"pcHeading");
        check(heading.getLineCount()==1 && heading.getLayout().getEllipsisCount(0)==0,"heading");
    }

    private void computers() throws Exception {
        ViewGroup root=page("activity_pc_view","computers");
        BaseAdapter cards=computersAdapter();
        GridView grid=grid(root,cards,false);
        TextView status=child(root,"discoveryStatus");
        resize(root,width,height);
        visible(root,child(root,"pcs_loading"),"searching");
        status.setText(resource("string","home_no_pc"));
        child(root,"pcs_loading").setVisibility(View.GONE);
        resize(root,width,height);
        visible(root,status,"empty");
        visible(root,child(root,"discoveryHint"),"empty-hint");
        render("empty",root);
        child(root,"no_pc_found_layout").setVisibility(View.INVISIBLE);
        populate(cards);
        resize(root,width,height);
        actions(root);
        int columns=grid.getNumColumns();
        output.putInt("columns",columns);
        output.putInt("toolbarDp",dp(child(root,"pcToolbar").getHeight()));
        output.putInt("listDp",dp(grid.getHeight()));
        check(columns>=2 && grid.getChildCount()>=columns,"pc-columns");
        for (int i=0;i<columns;i++) {
            View card=grid.getChildAt(i);
            Rect row=visible(root,card,"pc-row");
            visible(root,child(card,"grid_text"),"pc-name");
            TextView state=child(card,"pcState");
            visible(root,state,"pc-state");
            check(state.length()>0 && state.getLineCount()==1 &&
                    card.getContentDescription().toString().contains(state.getText()),"pc-state-label");
            touch(root,grid,row,"pc-"+i,i);
        }
        render("computers",root);
        output.putString("stage","rotate-computers");
        grid.scrollListBy(px(155));
        int anchor=grid.getFirstVisiblePosition();
        resize(root,width>height?339:602,width>height?554:291);
        actions(root);
        check(grid.getAdapter()==cards && grid.getCount()==30 && grid.getChildCount()>0,"pc-kept");
        output.putInt("firstBefore",anchor);
        output.putInt("firstAfter",grid.getFirstVisiblePosition());
        output.putInt("otherColumns",grid.getNumColumns());
        check(anchor>=grid.getFirstVisiblePosition() &&
                anchor<grid.getFirstVisiblePosition()+grid.getNumColumns(),"pc-anchor");
        resize(root,width,height);
        check(grid.getNumColumns()==columns && grid.getAdapter()==cards,"pc-reflow");
    }

    private void apps(boolean small) throws Exception {
        ViewGroup root=page("activity_app_view","apps");
        output.putString("stage",small?"apps-small":"apps");
        TextView title=child(root,"appListText");
        title.setText("设计工作室 · 书房演示电脑与远程桌面工作站 02");
        check(!child(root,"openFiles").isEnabled(),"files-await-host");
        child(root,"openFiles").setEnabled(true);
        Entries entries=new Entries(small);
        GridView grid=grid(root,entries,small);
        resize(root,width,height);
        Rect files=button(root,"openFiles");
        View back=child(root,"appBack");
        Rect nav=visible(root,back,"back"),host=visible(root,title,"host");
        check(back.isClickable() && back.getContentDescription()!=null,"back-action");
        touch(root,back,nav,"back",-1);
        check(nav.right<=host.left && host.right<files.left,"host-files-gap");
        check(grid.getChildCount()==2 && grid.getNumColumns()==2,"two-entries");
        Rect first=null;
        for (int i=0;i<2;i++) {
            View card=grid.getChildAt(i);
            TextView label=child(card,"grid_text");
            Rect face=visible(root,child(card,"grid_image"),"entry-image-"+i+
                    "-grid"+grid.getHeight()+"-card"+card.getHeight()+"-want"+card.getLayoutParams().height);
            TextView note=child(card,"entryHint");
            Rect symbol=visible(root,child(card,"grid_overlay"),"entry-symbol"),
                    name=visible(root,label,"entry-name"),hint=visible(root,note,"entry-note");
            check(label.getLineCount()==1 && note.getLineCount()==1 && note.length()>0 &&
                    label.getText().toString().equals(i==0?"桌面":"鼠标"),"entry-label");
            check(face.contains(symbol) && symbol.bottom<name.top && name.bottom<hint.top &&
                    face.contains(hint),"entry-spacing");
            if (first!=null) {
                check(first.right<face.left,"entry-gap");
                int delta=Math.abs(first.left+face.right-root.getWidth());
                check(delta<=px(2),"entries-centered");
            } else first=face;
            touch(root,grid,face,"app-"+i,i);
        }
        render(small?"apps-small":"apps",root);
        resize(root,width>height?339:602,width>height?554:291);
        button(root,"openFiles");
        check(grid.getChildCount()==2 && grid.getNumColumns()==2,"entries-kept");
        entries.mixed=true;
        entries.notifyDataSetChanged();
        resize(root,602,409);
        View cover=grid.getChildAt(2);
        check(cover!=null && dp(cover.getWidth())==(small?100:150) &&
                dp(cover.getHeight())==(small?133:200),"mixed-native-cover");
        check(child(root,"appHint").getVisibility()==View.GONE,"mixed-no-prompt");
        entries.mixed=false;
        entries.notifyDataSetChanged();
        resize(root,width,height);
        check(grid.getChildCount()==2 && grid.getNumColumns()==2,"entries-restored");
    }

    private void manual() throws Exception {
        ViewGroup root=page("activity_add_computer_manually","manual");
        EditText input=child(root,"hostTextView");
        TextView connect=child(root,"addPcButton"),status=child(root,"addPcStatus");
        final String sample="192.0.2.42:47989";
        connect.setText("连接");
        input.setText(sample);
        input.setSelection(5);
        resize(root,width,height);
        Rect field=visible(root,input,"address"),button=button(root,"addPcButton");
        check(!Rect.intersects(field,button),"manual-gap");
        output.putBoolean("inline",((LinearLayout)child(root,"manualFields")).getOrientation()==LinearLayout.HORIZONTAL);
        render("manual",root);
        output.putString("stage","rotate-input");
        resize(root,width>height?339:602,width>height?554:291);
        button(root,"addPcButton");
        output.putString("stage","keyboard");
        status.setText("连接未完成，请核对地址后重试。");
        status.setVisibility(View.VISIBLE);
        connect.setText("重试");
        resize(root,width,112);
        field=visible(root,input,"ime-address");
        button=button(root,"addPcButton");
        check(field.right<button.left && Math.abs(field.centerY()-button.centerY())<=1,"ime-row");
        int flags=EditorInfo.IME_FLAG_NO_FULLSCREEN|EditorInfo.IME_FLAG_NO_EXTRACT_UI;
        check((input.getImeOptions()&flags)==flags && (input.getImeOptions()&EditorInfo.IME_MASK_ACTION)==
                EditorInfo.IME_ACTION_DONE,"ime-flags");
        render("keyboard",root);
        resize(root,width,height);
        check(input==child(root,"hostTextView") && sample.contentEquals(input.getText()) &&
                input.getSelectionStart()==5 && input.getSelectionEnd()==5,"cursor");
        output.putBoolean("inputKept",true);
        output.putInt("imeFieldDp",dp(field.width()));
    }

    void run() throws Exception {
        AtomicReference<Throwable> failure=new AtomicReference<>();
        lab.runOnMainSync(()->{
            try {
                output.putString("stage","home-layout");
                Context target=lab.getTargetContext();
                Configuration config=new Configuration(target.getResources().getConfiguration());
                config.setLocale(Locale.SIMPLIFIED_CHINESE);
                context=new ContextThemeWrapper(target.createConfigurationContext(config),resource("style","AppTheme"));
                layout=Class.forName("com.limelight.ui.HomeLayout");
                density=context.getResources().getDisplayMetrics().density;
                width=Integer.parseInt(options.getString("widthDp","602"));
                height=Integer.parseInt(options.getString("heightDp","291"));
                check(width>=320 && width<=1200 && height>=220 && height<=1200 &&
                        px(width)<=2200 && px(height)<=2200,"fixture-size");
                computers();
                apps(false);
                apps(true);
                manual();
                output.putInt("taps",taps);
                output.putInt("renders",renders);
                output.putInt("minTouchDp",minTouch);
                output.putString("stage","done");
                output.putBoolean("complete",true);
            } catch (Throwable thrown) {failure.set(thrown);}
        });
        if (failure.get()!=null) throw new IllegalStateException("Home fixture failed",failure.get());
    }
}
