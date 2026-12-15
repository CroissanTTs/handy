package org.handy.fixture;

import android.app.Instrumentation;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.SystemClock;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.RelativeSizeSpan;
import android.text.style.StyleSpan;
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
import android.widget.ImageView;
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
        for (int pass=0;pass<3;pass++) {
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
        check(target.isEnabled() && size>=44,name+"-target");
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

    // Real row resources, static in-memory labels only. In particular, never construct the
    // production artwork loader or a ComputerManagerService, even when rendering app cards.
    private final class Cards extends BaseAdapter {
        private final boolean apps;
        private final int row;
        private int count;

        Cards(boolean apps,boolean small) {
            this.apps=apps;
            this.row=resource("layout",apps?(small?"app_grid_item_small":"app_grid_item"):"pc_grid_item");
            this.count=apps?2:0;
        }

        @Override public int getCount() {return count;}
        @Override public Integer getItem(int position) {return position;}
        @Override public long getItemId(int position) {return position;}
        @Override public View getView(int position,View recycled,ViewGroup parent) {
            View card=recycled!=null?recycled:LayoutInflater.from(context).inflate(row,parent,false);
            ImageView image=child(card,"grid_image"),badge=child(card,"grid_overlay");
            TextView label=child(card,"grid_text");
            image.setImageResource(resource("drawable",apps?"remote_entry_card":"ic_computer"));
            if (apps) {
                try {call(layout,"entryCard",new Class<?>[]{View.class},card);}
                catch (Exception failure) {throw new IllegalStateException("entry-card",failure);}
                SpannableString title=new SpannableString(position==0?"桌面\n画面与控制":"鼠标\n独立控制");
                int flags=Spanned.SPAN_EXCLUSIVE_EXCLUSIVE;
                title.setSpan(new StyleSpan(Typeface.BOLD),0,2,flags);
                title.setSpan(new RelativeSizeSpan(.77f),3,title.length(),flags);
                title.setSpan(new ForegroundColorSpan(0xffb3c5d4),3,title.length(),flags);
                label.setText(title);
                badge.setImageResource(resource("drawable",position==0?"ic_computer":"mouse_controller"));
                badge.setColorFilter(0xff81e2cc);
            } else {
                label.setText(switch (position) {
                    case 0 -> "书房电脑";
                    case 1 -> "设计工作室 · 演示工作站 02";
                    case 2 -> "Mac mini";
                    default -> "测试电脑 "+(position+1);
                });
                image.setAlpha(position==2?.4f:1f);
                label.setAlpha(image.getAlpha());
                badge.setVisibility(position==2?View.VISIBLE:View.GONE);
                badge.setImageResource(resource("drawable","ic_pc_offline"));
                child(card,"grid_spinner").setVisibility(View.INVISIBLE);
            }
            return card;
        }
    }

    private GridView grid(ViewGroup root,Cards cards,boolean small) throws Exception {
        String xml=cards.apps?(small?"app_grid_view_small":"app_grid_view"):"pc_grid_view";
        ViewGroup holder=child(root,cards.apps?"appFragmentContainer":"pcFragmentContainer");
        GridView view=(GridView)LayoutInflater.from(context).inflate(resource("layout",xml),holder,false);
        holder.addView(view);
        view.setAdapter(cards);
        call(layout,"grid",new Class<?>[]{GridView.class,boolean.class,boolean.class},view,cards.apps,small);
        return view;
    }

    private void actions(ViewGroup root) {
        button(root,"offlineVoicePack");
        Rect previous=null;
        for (String id:new String[]{"searchPcButton","manuallyAddPc","settingsButton","helpButton"}) {
            Rect next=button(root,id);
            if (previous!=null) check(previous.right<next.left,id+"-gap");
            previous=next;
        }
        TextView heading=child(root,"pcHeading");
        check(heading.getLineCount()==1 && heading.getLayout().getEllipsisCount(0)==0,"heading");
    }

    private void computers() throws Exception {
        ViewGroup root=page("activity_pc_view","computers");
        Cards cards=new Cards(false,false);
        GridView grid=grid(root,cards,false);
        TextView status=child(root,"discoveryStatus");
        status.setText("未发现可连接的电脑。可重新搜索，或点「添加」扫码和输入地址。");
        child(root,"pcs_loading").setVisibility(View.GONE);
        resize(root,width,height);
        visible(root,status,"empty");
        render("empty",root);
        child(root,"no_pc_found_layout").setVisibility(View.INVISIBLE);
        cards.count=30;
        cards.notifyDataSetChanged();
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
        child(root,"openFiles").setEnabled(true);
        GridView grid=grid(root,new Cards(true,small),small);
        resize(root,width,height);
        Rect files=button(root,"openFiles");
        check(visible(root,title,"host").right<files.left,"host-files-gap");
        check(grid.getChildCount()==2 && grid.getNumColumns()==2,"two-entries");
        Rect first=null;
        for (int i=0;i<2;i++) {
            View card=grid.getChildAt(i);
            TextView label=child(card,"grid_text");
            Rect face=visible(root,child(card,"grid_image"),"entry-image-"+i+
                    "-grid"+grid.getHeight()+"-card"+card.getHeight()+"-want"+card.getLayoutParams().height);
            check(label.getLineCount()==2 && label.getLayout().getHeight()<=label.getHeight(),"entry-label");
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
