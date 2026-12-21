package org.handy.fixture;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.os.Bundle;
import android.text.Layout;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.SeekBar;
import android.widget.TextView;

import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.concurrent.atomic.AtomicReference;

import static org.handy.fixture.HandyAppProbe.call;
import static org.handy.fixture.HandyAppProbe.get;

/** Layout only. The guarded debug-emulator entry point supplies neither a host
 * nor a certificate. Draw the detached app views, never the screen or a window. */
final class HandyMouseLayoutProbe {
    private final Instrumentation lab;
    private final Bundle output;
    private Activity activity;
    private ViewGroup root;
    private View pad;
    private float density;
    private int safeW,safeH,count,minPadW=Integer.MAX_VALUE,minPadH=Integer.MAX_VALUE;

    HandyMouseLayoutProbe(Instrumentation lab,Bundle options,Bundle output) {
        this.lab=lab;
        this.output=output;
        if(!"mouseLayout".equals(options.getString("fixture")))throw new IllegalArgumentException();
    }

    private interface Operation { void run() throws Exception; }
    private void ui(Operation task) throws Exception {
        AtomicReference<Exception> failure=new AtomicReference<>();
        lab.runOnMainSync(()->{
            try { task.run(); }
            catch(Exception e){failure.set(e);}
        });
        if(failure.get()!=null)throw failure.get();
    }
    private int dp(int value){return Math.round(value*density);}
    private void offline() throws Exception {
        if(get(activity,"host")!=null || get(activity,"certificateError")==null || get(activity,"connection")!=null ||
                Boolean.TRUE.equals(get(get(activity,"state"),"ready")))
            throw new IllegalStateException("Layout fixture must stay offline");
    }

    void run() throws Exception {
        output.putString("stage","mouse-create");
        Context target=lab.getTargetContext();
        Intent intent=new Intent().setClassName(target,"com.limelight.control.MouseActivity")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra("PcName","测试电脑 · Handy 工作站 0123456789");
        activity=lab.startActivitySync(intent);
        try {
            lab.waitForIdleSync();
            ui(()->{
                offline();
                density=activity.getResources().getDisplayMetrics().density;
                root=(ViewGroup)get(activity,"controls");
                pad=(View)get(activity,"pad");
                ViewGroup insetFrame=(ViewGroup)root.getParent();
                safeW=insetFrame.getWidth()-insetFrame.getPaddingLeft()-insetFrame.getPaddingRight();
                safeH=insetFrame.getHeight()-insetFrame.getPaddingTop()-insetFrame.getPaddingBottom();
                if(safeW<=0||safeH<=0)throw new IllegalStateException("Missing safe frame");
                output.putString("mouseSafePx",safeW+"x"+safeH);
                insetFrame.removeView(root);
                root.setVisibility(View.VISIBLE);
            });
            for(int[] size:new int[][]{{530,290},{600,320},{850,450},{482,218},{508,827}}) {
                drawSize(size[0]+"x"+size[1],dp(size[0]),dp(size[1]));
            }
            drawSize("1280x720",1280,720);
            drawSize("window",safeW,safeH);
            output.putInt("mouseLayouts",count);
            output.putString("mouseMinPadDp",Math.round(minPadW/density)+"x"+Math.round(minPadH/density));
            output.putString("stage","mouse-complete");
        } finally {
            lab.runOnMainSync(activity::finish);
        }
    }

    private void drawSize(String label,int width,int height) throws Exception {
        for(int sample=0;sample<5;sample++){
            int scenario=sample;
            String name="mouse-layout-"+label+"-"+sample;
            output.putString("stage",name);
            AtomicReference<Bitmap> result=new AtomicReference<>();
            ui(()->{
                offline();
                prepare(width,height,scenario);
                root.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
                root.layout(0,0,width,height);
                checkLayout(width,height,scenario);
                Bitmap image=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
                Canvas canvas=new Canvas(image);
                canvas.drawColor(0xff0c1721);
                root.draw(canvas);
                result.set(image);
            });
            Bitmap image=result.get();
            try(FileOutputStream file=lab.getTargetContext().openFileOutput(name+".png",Context.MODE_PRIVATE)){
                if(!image.compress(Bitmap.CompressFormat.PNG,100,file))throw new IllegalStateException("PNG");
            } finally { image.recycle(); }
            count++;
        }
    }

    // Exercise the actual layout and visibility code without invoking a mode
    // click, starting sensors, faking authentication or changing orientation.
    // Supply just the text and button states that would accompany each sample.
    private void prepare(int width,int height,int sample) throws Exception {
        int mode=Math.min(sample,3);
        Object state=get(activity,"state");
        state.getClass().getField("mode").setInt(state,mode);
        state.getClass().getField("sensorEnabled").setBoolean(state,mode>0);
        java.lang.reflect.Field target=activity.getClass().getDeclaredField("aimAtDisplay");
        target.setAccessible(true);
        target.setBoolean(activity,mode==3);
        call(pad,"setMode",new Class<?>[]{int.class},mode);
        Configuration config=new Configuration(activity.getResources().getConfiguration());
        config.orientation=width>height?Configuration.ORIENTATION_LANDSCAPE:Configuration.ORIENTATION_PORTRAIT;
        config.screenWidthDp=Math.round(width/density);
        config.screenHeightDp=Math.round(height/density);
        call(activity,"arrangeControls",new Class<?>[]{Configuration.class},config);
        call(activity,"updateStatus");
        String[] status={"已连接 · 可操作","倾斜辅助已启用","正在校准 · 平放并静置片刻",
                "3 / 3 · 对准右下角\n等显示画面中的光标到位，用手机顶端对准后确认。\n姿态未通过，请对准当前目标再试。",
                "三点已校准 · 可以指向屏幕"};
        TextView feedback=(TextView)get(activity,"status");
        feedback.setText(status[sample]);
        feedback.setTextColor(0xff81e2cc);
        ((Button)get(activity,"recalibrate")).setEnabled(true);
        boolean wizard=sample==3;
        Button confirm=(Button)get(activity,"calibrationConfirm");
        confirm.setText("确认右下姿态");
        confirm.setVisibility(wizard?View.VISIBLE:View.GONE);
        confirm.setEnabled(wizard);
        call(activity,"tint",new Class<?>[]{Button.class,boolean.class},confirm,wizard);
        for(String row:new String[]{"clicks","scrolling"})
            ((View)get(activity,row)).setVisibility(wizard?View.GONE:View.VISIBLE);
        for(Button b:(Button[])get(activity,"mouseButtons"))b.setEnabled(!wizard);
        call(pad,"showNotice",new Class<?>[]{String.class,String.class},null,null);
        call(pad,"setReady",new Class<?>[]{boolean.class},!wizard);
    }

    private void checkLayout(int width,int height,int sample) throws Exception {
        ArrayList<Rect> targets=new ArrayList<>();
        inspect(root,targets);
        // Four modes, three navigation buttons, then the mode-specific rows.
        int[] expected={14,16,17,12,15};
        if(targets.size()!=expected[sample])throw new IllegalStateException("Lost a target");
        if(width>height){
            minPadW=Math.min(minPadW,pad.getWidth());
            minPadH=Math.min(minPadH,pad.getHeight());
            if(pad.getWidth()<width/2 || pad.getHeight()<dp(sample<2?140:88))
                throw new IllegalStateException("Pad too small");
        }
        View hints=(View)get(activity,"hints");
        if(hints.getHeight()<dp(16))throw new IllegalStateException("Instructions obscured");
    }

    private void inspect(View item,ArrayList<Rect> targets) {
        if(item.getVisibility()!=View.VISIBLE)return;
        if(item==pad || item instanceof Button || item instanceof SeekBar) {
            Rect box=new Rect(0,0,item.getWidth(),item.getHeight());
            root.offsetDescendantRectToMyCoords(item,box);
            if(box.width()<dp(48)||box.height()<dp(48)||box.left<0||box.top<0||
                    box.right>root.getWidth()||box.bottom>root.getHeight())
                throw new IllegalStateException("Control clipped");
            for(Rect other:targets)if(Rect.intersects(other,box)){
                // Report only generated layout coordinates and child indices.
                output.putString("geometry",root.getWidth()+"x"+root.getHeight()+" "+
                        targets.indexOf(other)+"="+other.toShortString()+" "+targets.size()+"="+box.toShortString());
                throw new IllegalStateException("Controls overlap");
            }
            targets.add(box);
            if(item instanceof Button) {
                Button button=(Button)item;
                Layout text=button.getLayout();
                if(text==null || text.getHeight()>box.height()-button.getCompoundPaddingTop()-button.getCompoundPaddingBottom()
                        || text.getLineEnd(text.getLineCount()-1)<button.length())
                    throw new IllegalStateException("Button label clipped");
                for(int i=0;i<text.getLineCount();i++)if(text.getEllipsisCount(i)!=0)
                    throw new IllegalStateException("Button label shortened");
            }
        }
        if(item instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)item;
            for(int i=0;i<group.getChildCount();i++)inspect(group.getChildAt(i),targets);
        }
    }
}
