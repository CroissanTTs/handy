package org.handy.fixture;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Bundle;
import android.os.Process;
import android.os.SystemClock;
import android.util.Base64;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.inspector.WindowInspector;
import android.widget.Button;
import android.widget.ListView;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;

import static org.handy.fixture.HandyAppProbe.call;
import static org.handy.fixture.HandyAppProbe.get;
import static org.handy.fixture.HandyFileProvider.*;

/** Drive the real file activity, its dialogs, and its SAF callbacks. The monitor intercepts every
 * activity launch during the test so that a system picker can never expose unrelated documents. */
final class HandyFileProbe {
    private final Instrumentation lab;
    private final Bundle options, output;
    private Activity page;
    private final Picker picker=new Picker();
    private final Set<String> clipped=new LinkedHashSet<>();
    private int taps,swipes,scrollDistance,renders,refreshes;
    private int minTouch=Integer.MAX_VALUE,minList=Integer.MAX_VALUE;

    HandyFileProbe(Instrumentation lab,Bundle options,Bundle output) {
        this.lab=lab;
        this.options=options;
        this.output=output;
    }

    private static final class Picker extends Instrumentation.ActivityMonitor {
        int downloads,uploads,expectedUploads=1,expectedDownloads=1;
        boolean unexpected,cancelledSingle;
        @Override public Instrumentation.ActivityResult onStartActivity(Intent request) {
            if (Intent.ACTION_OPEN_DOCUMENT_TREE.equals(request.getAction()) &&
                    (request.getFlags()&Intent.FLAG_GRANT_WRITE_URI_PERMISSION)!=0 && downloads<expectedDownloads) {
                if (!cancelledSingle) {
                    cancelledSingle=true;
                    return new Instrumentation.ActivityResult(Activity.RESULT_CANCELED,null);
                }
                downloads++;
                return new Instrumentation.ActivityResult(Activity.RESULT_OK,new Intent().setData(TREE));
            }
            if (Intent.ACTION_OPEN_DOCUMENT.equals(request.getAction()) && request.hasCategory(Intent.CATEGORY_OPENABLE)
                    && request.getBooleanExtra(Intent.EXTRA_ALLOW_MULTIPLE,false) && ++uploads<=expectedUploads) {
                Uri first=document(IDS[0]);
                ClipData clip=new ClipData("fixture",new String[]{"application/octet-stream"},new ClipData.Item(first));
                clip.addItem(new ClipData.Item(document(IDS[1])));
                Intent result=new Intent().setData(first);
                result.setClipData(clip);
                return new Instrumentation.ActivityResult(Activity.RESULT_OK,result);
            }
            unexpected=true;
            return new Instrumentation.ActivityResult(Activity.RESULT_CANCELED,null);
        }
    }

    private interface Condition { boolean test() throws Exception; }
    private void onUi(String stage,Condition condition) throws Exception {
        output.putString("stage",stage);
        output.remove("check");
        long deadline=SystemClock.uptimeMillis()+12000;
        while (SystemClock.uptimeMillis()<deadline) {
            AtomicReference<Throwable> problem=new AtomicReference<>();
            boolean[] ready={false};
            lab.runOnMainSync(()->{
                try {
                    if (page.isFinishing() || page.isDestroyed() || picker.unexpected)
                        throw new IllegalStateException(stage);
                    ready[0]=condition.test();
                } catch (Throwable error) { problem.set(error); }
            });
            if (problem.get()!=null) throw new IllegalStateException(stage,problem.get());
            if (ready[0]) return;
            SystemClock.sleep(75);
        }
        throw new IllegalStateException(stage);
    }

    private boolean idle() throws Exception {
        return page.hasWindowFocus() && get(page,"active")==null && (int)get(page,"picking")==0;
    }

    private List<?> entries() throws Exception { return (List<?>)get(get(page,"page"),"files"); }
    private int count() throws Exception { return (int)call(get(page,"selected"),"size"); }

    private int dp(int px) { return Math.round(px/page.getResources().getDisplayMetrics().density); }

    /** Coordinates are relative to the app's own view root. No OS input injection. */
    private Rect visible(View target) {
        Rect bounds=new Rect();
        if (!target.isAttachedToWindow() || !target.isShown() || !target.hasWindowFocus() ||
                !target.isEnabled() || target.getAlpha()<=0 || target.isLayoutRequested() ||
                !target.getGlobalVisibleRect(bounds) || dp(bounds.width())<32 || dp(bounds.height())<32)
            return null;
        return bounds;
    }

    private void touch(View root,long start,long at,int action,float x,float y) {
        MotionEvent event=MotionEvent.obtain(start,at,action,x,y,0);
        event.setSource(InputDevice.SOURCE_TOUCHSCREEN);
        try {
            if (!root.dispatchTouchEvent(event)) throw new IllegalStateException("Touch outside app target");
        } finally { event.recycle(); }
    }

    private boolean tap(View target,String key) {
        Rect bounds=visible(target);
        if (bounds==null) return false;
        if (target instanceof Button button) {
            if (!button.isClickable() || button.getLayout()==null ||
                    bounds.width()+1<button.getWidth() || bounds.height()+1<button.getHeight()) return false;
            for (int i=0;i<button.getLayout().getLineCount();i++)
                if (button.getLayout().getEllipsisCount(i)>0) clipped.add(key);
        }
        minTouch=Math.min(minTouch,dp(Math.min(bounds.width(),bounds.height())));
        View root=target.getRootView();
        float x=bounds.exactCenterX(),y=bounds.exactCenterY();
        long now=SystemClock.uptimeMillis();
        touch(root,now-40,now-40,MotionEvent.ACTION_DOWN,x,y);
        touch(root,now-40,now,MotionEvent.ACTION_UP,x,y);
        taps++;
        return true;
    }

    private void swipe(View list,Rect bounds,int direction) {
        float x=bounds.exactCenterX(), half=bounds.height()*.34f*direction;
        float start=bounds.exactCenterY()+half, end=bounds.exactCenterY()-half;
        // A ListView separator is not a row. Keep the down event inside a real child.
        if (list instanceof ListView rows) {
            int[] xy=new int[2];
            rows.getLocationInWindow(xy);
            int localX=(int)x-xy[0];
            while (rows.pointToPosition(localX,(int)start-xy[1])==ListView.INVALID_POSITION) {
                start-=direction;
                if ((start-end)*direction<bounds.height()*.35f) throw new IllegalStateException("No row to drag");
            }
        }
        long time=SystemClock.uptimeMillis()-380;
        View root=list.getRootView();
        touch(root,time,time,MotionEvent.ACTION_DOWN,x,start);
        for (int i=1;i<=8;i++) touch(root,time,time+25L*i,MotionEvent.ACTION_MOVE,x,start+(end-start)*i/8);
        // A stationary tail ends the gesture without flinging the list.
        touch(root,time,time+320,MotionEvent.ACTION_MOVE,x,end);
        touch(root,time,time+380,MotionEvent.ACTION_UP,x,end);
        swipes++;
    }

    private void scrollDirectory() throws Exception {
        int[] start={0},header={0},height={0};
        onUi("scroll-down",()->{
            if (!idle() || entries().size()!=64) return false;
            ListView list=(ListView)get(page,"list");
            Rect bounds=visible(list);
            if (bounds==null || list.getChildCount()==0 || !list.canScrollVertically(1)) return false;
            int position=list.getFirstVisiblePosition();
            if (position>list.getHeaderViewsCount()) return false;
            View first=list.getChildAt(0);
            start[0]=first.getTop();
            header[0]=position==0?first.getHeight():0;
            View file=list.getChildAt(list.getHeaderViewsCount()-position);
            if (file!=null) height[0]=file.getHeight()+list.getDividerHeight();
            swipe(list,bounds,1);
            return true;
        });
        onUi("scroll-back",()->{
            ListView list=(ListView)get(page,"list");
            Rect bounds=visible(list);
            if (bounds==null || list.getChildCount()==0 || !list.canScrollVertically(-1)) return false;
            int index=list.getFirstVisiblePosition();
            if (index>=list.getHeaderViewsCount() && height[0]==0)
                height[0]=list.getChildAt(0).getHeight()+list.getDividerHeight();
            scrollDistance=dp((index>0?header[0]:0)+Math.max(0,index-list.getHeaderViewsCount())*height[0]
                    +start[0]-list.getChildAt(0).getTop());
            if (scrollDistance<=0) return false;
            swipe(list,bounds,-1);
            return true;
        });
        long[] settled={0};
        onUi("scroll-returned",()->{
            ListView list=(ListView)get(page,"list");
            Rect bounds=visible(list);
            if (bounds==null) return false;
            if (!list.canScrollVertically(-1)) {
                if (list.getScrollY()!=0 || list.getFirstVisiblePosition()>list.getHeaderViewsCount()
                        || count()!=0) return false;
                if (settled[0]==0) settled[0]=SystemClock.uptimeMillis();
                return SystemClock.uptimeMillis()-settled[0]>=200;
            }
            settled[0]=0;
            if (swipes<5) swipe(list,bounds,-1);
            return false;
        });
    }

    private boolean tapControl(View control,String key) throws Exception {
        if (tap(control,key)) return true;
        if (!(boolean)get(get(page,"layout"),"shortWindow")) return false;
        ListView list=(ListView)get(page,"list");
        Rect bounds=visible(list);
        if (bounds==null || list.isLayoutRequested()) return false;
        // On short windows all controls except the pager live in the scrolling header.
        if (list.getFirstVisiblePosition()>=list.getHeaderViewsCount()) {
            if (list.canScrollVertically(-1)) swipe(list,bounds,-1);
        } else if (control.isShown() && control.isEnabled() && !control.isLayoutRequested()) {
            int[] xy=new int[2];
            control.getLocationInWindow(xy);
            int direction=xy[1]<bounds.top?-1:1;
            if (list.canScrollVertically(direction)) swipe(list,bounds,direction);
        }
        return false;
    }

    private void click(String key) throws Exception {
        // The scrolling header can still have the last folder's bounds in the same
        // frame that the listing changes. Wait for stable coordinates, never re-tap.
        Rect last=new Rect();
        onUi("click-"+key,()->{
            if (!idle()) { last.setEmpty();return false; }
            View control=(View)get(page,key);
            for (View v=control;v!=null;v=v.getParent() instanceof View parent?parent:null) {
                if (v.isLayoutRequested()) { last.setEmpty();return false; }
            }
            Rect bounds=visible(control);
            if (bounds!=null && !bounds.equals(last)) { last.set(bounds);return false; }
            if (bounds==null) last.setEmpty();
            View root=control.getRootView();
            output.putString("geometry",key+" "+dp(root.getWidth())+"x"+dp(root.getHeight())
                    +" at "+dp(last.centerX())+","+dp(last.centerY()));
            return tapControl(control,key);
        });
    }

    private boolean reveal(TextView message,String expected) {
        int index=message.getText().toString().indexOf(expected);
        if (index<0) throw new IllegalStateException("Unexpected confirmation");
        Rect local=new Rect();
        if (message.getLayout()==null || message.isLayoutRequested()) return false;
        boolean intersects=message.getLocalVisibleRect(local);
        int line=message.getLayout().getLineForOffset(index);
        int top=message.getTotalPaddingTop()+message.getLayout().getLineTop(line);
        int bottom=message.getTotalPaddingTop()+message.getLayout().getLineBottom(line);
        if (intersects && top>=local.top-1 && bottom<=local.bottom+1) return true;
        output.putString("check","line="+dp(top)+".."+dp(bottom)+" visible="+dp(local.top)+".."+dp(local.bottom));
        View parent=message;
        while (!(parent instanceof ScrollView) && parent.getParent() instanceof View ancestor) parent=ancestor;
        Rect bounds=visible(parent);
        if (parent instanceof ScrollView && bounds!=null) {
            // Each receipt is a separate TextView. An entirely offscreen row
            // has no local visible rectangle, so scroll its viewport first.
            int[] xy=new int[2];
            message.getLocationInWindow(xy);
            int direction=xy[1]+top<bounds.top?-1:1;
            if (parent.canScrollVertically(direction)) swipe(parent,bounds,direction);
        }
        return false;
    }

    private TextView findMessage(View view,String expected) {
        if (view.getVisibility()!=View.VISIBLE) return null;
        if (view instanceof TextView text && text.getText().toString().contains(expected)) return text;
        if (view instanceof ViewGroup group) for (int i=0;i<group.getChildCount();i++) {
            TextView match=findMessage(group.getChildAt(i),expected);
            if (match!=null) return match;
        }
        return null;
    }

    private void dialog(String stage,int id,String label,String message) throws Exception {
        onUi(stage,()->{
            output.putString("check","dialog="+(get(page,"uploadReview")!=null)+" pageFocus="+page.hasWindowFocus());
            for (View window:WindowInspector.getGlobalWindowViews()) {
                if (!window.hasWindowFocus()) continue;
                Button button=window.findViewById(id);
                if (button==null || !button.isShown() || !button.isEnabled() || !label.contentEquals(button.getText()))
                    continue;
                if (message!=null) {
                    TextView text=findMessage(window,message);
                    output.putString("check","dialog label matched, hasMessage="+(text!=null));
                    if (text==null || !reveal(text,message)) return false;
                    output.putString("check","message visible, button="+(visible(button)!=null));
                }
                return tap(button,stage);
            }
            return false;
        });
    }

    private void entry(int position,String name) throws Exception {
        onUi("entry-"+name,()->{
            if (!idle() || entries().size()<=position || !name.equals(get(entries().get(position),"name"))) {
                output.putString("check","idle="+idle()+" records="+entries().size());
                return false;
            }
            ListView list=(ListView)get(page,"list");
            output.putString("check","listHeight="+dp(list.getHeight())+" rows="+list.getChildCount()
                    +" first="+list.getFirstVisiblePosition()+" shown="+list.isShown()
                    +" enabled="+list.isEnabled()+" layout="+list.isLayoutRequested());
            Rect bounds=visible(list);
            if (bounds==null) return false;
            minList=Math.min(minList,dp(bounds.height()));
            int index=list.getHeaderViewsCount()+position;
            View row=list.getChildAt(index-list.getFirstVisiblePosition());
            if (row==null || visible(row)==null) {
                int direction=index<=list.getFirstVisiblePosition()?-1:1;
                if (list.canScrollVertically(direction)) swipe(list,bounds,direction);
                return false;
            }
            return get(row,"bound")==entries().get(position) && tap(row,"file-row");
        });
    }

    private void syntheticOnly(String stage) throws Exception {
        if (!page.getClass().getName().equals("com.limelight.control.FileTransferActivity") ||
                !TARGET.equals(page.getPackageName()) || !"127.0.0.1".equals(get(page,"host")) ||
                !"Handy Synthetic".equals(get(page,"computer"))) throw new IllegalStateException("Untrusted page");
        List<?> files=entries();
        int expected=switch (stage) {
            case "limited", "revoked", "destination" -> 1;
            case "roots" -> 2;
            case "selected" -> 64;
            case "receipt" -> 3;
            default -> throw new IllegalArgumentException(stage);
        };
        if (files.size()!=expected) throw new IllegalStateException("Unexpected directory size");
        for (int i=0;i<files.size();i++) {
            String name=(String)get(files.get(i),"name");
            boolean known=switch (stage) {
                case "limited", "revoked" -> name.equals("授权检查.txt");
                case "roots" -> name.equals(i==0?"V:\\":"传输目录");
                case "selected" -> name.equals(i==0?"收件箱":i==1?NAMES[2]:
                        String.format(java.util.Locale.ROOT,"10-%02d.txt",i-2));
                case "destination" -> name.equals(NAMES[0]);
                case "receipt" -> name.equals(NAMES[0]) || name.equals(NAMES[1]) || name.equals("本机 1 (1).txt");
                default -> false;
            };
            if (!known) throw new IllegalStateException("Non-fixture entry");
        }
    }

    private void render(String stage) throws Exception {
        if (!"true".equals(options.getString("render","false"))) return;
        // Only the file activity's content subtree, after the dialog has gone and the synthetic
        // listing has been checked. No window capture, system UI, provider view or remote image.
        lab.waitForIdleSync();
        onUi("render-"+stage,()->{
            if (!idle()) return false;
            View content=page.findViewById(android.R.id.content);
            if (content==null || !content.isShown() || content.isLayoutRequested() ||
                    content.getRootView()!=page.getWindow().getDecorView() ||
                    content.getWidth()<1 || content.getHeight()<1) return false;
            if (content.getWidth()>2200 || content.getHeight()>2200) throw new IllegalStateException("Oversize fixture");
            syntheticOnly(stage);
            Bitmap image=Bitmap.createBitmap(content.getWidth(),content.getHeight(),Bitmap.Config.ARGB_8888);
            try (FileOutputStream file=page.openFileOutput("synthetic-files-"+stage+".png",Context.MODE_PRIVATE)) {
                content.draw(new Canvas(image));
                if (!image.compress(Bitmap.CompressFormat.PNG,100,file)) throw new IllegalStateException(stage);
            } finally { image.recycle(); }
            renders++;
            return true;
        });
    }

    private void noRequestButton(View view) {
        if (view.getVisibility()!=View.VISIBLE) return;
        if (view instanceof Button button && (button.getText().toString().contains("申请") ||
                String.valueOf(button.getContentDescription()).contains("申请")))
            throw new IllegalStateException("File access must be managed on the host");
        if (view instanceof ViewGroup group)
            for (int i=0;i<group.getChildCount();i++) noRequestButton(group.getChildAt(i));
    }

    private boolean location(int index,String id,boolean writable) throws Exception {
        Object root=get(entries().get(index),"root");
        return id.equals(get(root,"id")) && (boolean)get(root,"writable")==writable;
    }

    private boolean limited() throws Exception {
        Object folder=get(page,"folder");
        return idle() && !(boolean)get(page,"device") && folder!=null && "transfer".equals(get(folder,"id"))
                && List.of().equals(get(folder,"path")) && entries().size()==1
                && "授权检查.txt".equals(get(entries().get(0),"name"))
                && !((View)get(page,"up")).isEnabled() && !((View)get(page,"target")).isEnabled()
                && ((View)get(page,"rail")).isShown()==((int)get(get(page,"layout"),"railWidth")>0);
    }

    private void checkLimitedRow() throws Exception {
        boolean[] compact={false};
        onUi("limited-hint",()->{
            if (!limited() || count()!=0) return false;
            TextView status=(TextView)get(page,"status");
            if (!status.isShown() || !status.getText().toString().contains("传输目录")) return false;
            compact[0]=(boolean)get(get(page,"layout"),"shortWindow");
            return !compact[0] || (status.isClickable() && tapControl(status,"limited-hint"));
        });
        if (compact[0]) dialog("limited-details",android.R.id.button1,"知道了","文件访问");
        click("select");
        entry(0,"授权检查.txt");
        onUi("limited-selected",()->limited() && count()==1 && ((View)get(page,"download")).isEnabled()
                && ((View)get(page,"selectPage")).isSelected());
        click("select");
        onUi("limited-cleared",()->limited() && count()==0 && ((View)get(page,"status")).isShown());
    }

    private boolean readOnly() throws Exception {
        Button upload=(Button)get(page,"upload");
        TextView access=(TextView)get(page,"access");
        return !(boolean)get(page,"grantWritable") && upload.isShown() && !upload.isEnabled()
                && access.isShown() && "只读".contentEquals(access.getText());
    }

    private void refreshPermission(boolean writable) throws Exception {
        // Only refresh the authenticated listing. The synthetic host changed
        // its own local grant after the previous operation finished.
        click("refresh");
        verifyPermission(writable);
        output.putInt("hostRefreshes",++refreshes);
    }

    private void verifyPermission(boolean writable) throws Exception {
        onUi(writable?"verify-write":"verify-read",()->{
            if (!idle() || !(boolean)get(page,"device") || get(page,"folder")!=null || entries().size()!=2)
                return false;
            noRequestButton(page.findViewById(android.R.id.content));
            if (!location(0,"V",writable) || !location(1,"transfer",writable)) return false;
            if (!"Handy Synthetic".contentEquals(((TextView)get(page,"peer")).getText())) return false;
            // Top-level locations have no upload target and no aggregate write badge.
            return (boolean)get(page,"grantWritable")==writable && !((View)get(page,"upload")).isShown()
                    && !((View)get(page,"access")).isShown() && visible((Button)get(page,"refresh"))!=null;
        });
    }

    private void validateDocuments(Context context) throws Exception {
        output.putString("stage","verify-provider");
        for (int i=0;i<IDS.length;i++) {
            try (InputStream input=context.getContentResolver().openInputStream(document(IDS[i]));
                 ByteArrayOutputStream copy=new ByteArrayOutputStream()) {
                byte[] buffer=new byte[4096];
                int length;
                while ((length=input.read(buffer))>0) {
                    if (copy.size()+length>70000) throw new IllegalStateException("unexpected document");
                    copy.write(buffer,0,length);
                }
                if (!Arrays.equals(copy.toByteArray(),bytes(i))) throw new IllegalStateException("wrong bytes");
            }
        }
    }

    private void download(Context context) throws Exception {
        entry(0,"V:\\");
        onUi("readonly-volume",()->idle() && get(page,"folder")!=null && readOnly() &&
                !(boolean)get(page,"writable") && entries().size()==64);
        scrollDirectory();
        // A single tap opens SAF directly. Our mock cancels it. Wait for scope
        // revalidation and ensure that no multiselect, transfer or approval remains.
        entry(1,NAMES[2]);
        onUi("cancel-single",()->idle() && picker.cancelledSingle && picker.downloads==0 &&
                count()==0 && !(boolean)get(page,"selecting") && get(page,"approvedDownloads")==null &&
                get(page,"downloadReview")==null && entries().size()==64 && readOnly());
        output.putBoolean("cancelledSingle",true);
        click("select");
        click("selectPage");
        onUi("files-without-directories",()->idle() && count()==63
                && ((Button)get(page,"selectPage")).isSelected());
        click("select");
        onUi("clear-selected",()->idle() && count()==0);
        click("select");
        entry(1,NAMES[2]);
        onUi("first-page",()->idle() && count()==1 && (int)get(page,"offset")==0);
        click("next");
        entry(0,NAMES[4]);
        onUi("second-page",()->idle() && count()==2 && (int)get(page,"offset")==64);
        click("previous");
        onUi("cross-page",()->idle() && count()==2 && (int)get(page,"offset")==0);
        render("selected");
        click("download");
        dialog("local-folder",android.R.id.button1,"选保存位置",NAMES[4]);
        onUi("downloaded",()->idle() && count()==0 && picker.downloads==1 && readOnly() &&
                get(page,"receipts") instanceof String receipt && receipt.contains("已下载 2 个") &&
                receipt.contains(NAMES[3]) && receipt.contains(NAMES[4]));
        validateDocuments(context);
        output.putInt("downloads",2);
    }

    private void chooseDestination(int attempt) throws Exception {
        entry(0,"V:\\");
        onUi("writable-volume",()->idle() && (boolean)get(page,"writable") &&
                !((View)get(page,"access")).isShown() && visible((Button)get(page,"upload"))!=null);
        click("upload");
        dialog("choose-remote-folder",android.R.id.button3,"更换目录","V:\\");
        onUi("local-selection",()->idle() && picker.uploads==attempt && get(page,"folder")==null &&
                get(page,"uploads") instanceof List<?> selected && selected.size()==2 &&
                !((Button)get(page,"upload")).isShown());
        entry(0,"V:\\");
        entry(0,"收件箱");
        onUi("destination",()->{
            if (!idle() || get(page,"folder")==null ||
                    !List.of("收件箱").equals(get(get(page,"folder"),"path"))) return false;
            ListView list=(ListView)get(page,"list");
            View path=(View)get(page,"path");
            boolean top=!list.canScrollVertically(-1);
            boolean pathShown=visible(path)!=null;
            output.putString("check","atTop="+top+" pathVisible="+pathShown);
            // A successful folder change must bring the destination back into view,
            // even if the previous folder was scrolled down on a short phone.
            return top && pathShown && ((Button)get(page,"upload")).isEnabled();
        });
    }

    private void upload(boolean revokeTarget) throws Exception {
        chooseDestination(1);
        if (revokeTarget) {
            // The local receiver revoked this folder after the last page.
            // Do not reuse source URIs or redirect files to the transfer root.
            click("refresh");
            output.putInt("hostRefreshes",++refreshes);
            onUi("drop-revoked-target",()->{
                boolean cleared=get(page,"uploads")==null;
                output.putString("check","idle="+idle()+" cleared="+cleared+" limited="+limited());
                return limited() && cleared &&
                        ((TextView)get(page,"status")).getText().toString().contains("已清空本机选择");
            });
            render("revoked");
            refreshPermission(true);
            chooseDestination(2);
        }
        render("destination");
        click("upload");
        dialog("remote-confirmation",android.R.id.button1,"上传到这里","V:\\  ›  收件箱");
        onUi("uploaded",()->idle() && get(page,"uploads")==null && entries().size()==3 &&
                get(page,"receipts") instanceof String receipt && receipt.contains("已上传 2 个") &&
                receipt.contains("本机 1 (1).txt") && receipt.contains(NAMES[1]));
        render("receipt");
        click("details");
        dialog("verify-receipts",android.R.id.button1,"关闭",NAMES[1]);
        onUi("receipt-dismissed",this::idle);
        output.putInt("uploads",2);
    }

    private void revokeBeforeDownload() throws Exception {
        // Select an item that remains readable, then revoke access to the currently visible disk.
        click("up");
        onUi("leave-inbox",()->idle() && entries().size()==64);
        click("up");
        verifyPermission(true);
        entry(1,"传输目录");
        click("select");
        entry(0,"授权检查.txt");
        onUi("selected-transfer",()->idle() && count()==1);
        click("up");
        onUi("return-to-volumes",()->idle() && get(page,"folder")==null && entries().size()==2);
        entry(0,"V:\\");
        onUi("revoked-visible-volume",()->idle() && entries().size()==64 && count()==1);
        click("download");
        dialog("revoked-picker",android.R.id.button1,"选保存位置","授权检查.txt");
        onUi("discard-revoked-list",()->idle() && picker.downloads==2 && get(page,"folder")==null
                && entries().isEmpty() && count()==0 && get(page,"receipts")==null
                && (int)call(get(page,"adapter"),"getCount")==0 && !((View)get(page,"path")).isShown()
                && !((View)get(page,"rail")).isShown() && !((View)get(page,"upload")).isShown()
                && !((View)get(page,"download")).isShown() && visible((View)get(page,"retry"))!=null);
        click("retry");
        onUi("reenter-transfer-only",this::limited);
        checkLimitedRow();
        output.putInt("hostRefreshes",++refreshes);
        output.putBoolean("checkedRevokedDownload",true);
    }

    void run() throws Exception {
        Context context=lab.getTargetContext();
        if (!TARGET.equals(context.getPackageName()) || !PACKAGE.equals(lab.getContext().getPackageName()))
            throw new IllegalStateException("Wrong fixture");
        Intent launch=new Intent().setClassName(TARGET,"com.limelight.control.FileTransferActivity")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).putExtra("Host","127.0.0.1")
                .putExtra("PcName","Handy Synthetic")
                .putExtra("ServerCert",Base64.decode(options.getString("hostTestPublic"),Base64.DEFAULT));
        output.putString("stage","launch-files");
        page=lab.startActivitySync(launch);
        try {
            boolean saved="true".equals(options.getString("preauthorized"));
            if (saved) {
                picker.expectedUploads=2;
                picker.expectedDownloads=2;
                verifyPermission(false);
            }
            else onUi("limited-roots",()->{
                if (!limited()) return false;
                noRequestButton(page.findViewById(android.R.id.content));
                String hint=((TextView)get(page,"status")).getText().toString();
                return hint.contains("文件访问") && hint.contains("刷新") && hint.contains("传输目录");
            });
            lab.runOnMainSync(()->page.startActivityForResult(new Intent().setClassName(PACKAGE,
                    HandyFileProvider.Grant.class.getName()),181));
            onUi("fixture-grant",()->idle() && context.checkUriPermission(document(ROOT),Process.myPid(),
                    Process.myUid(),Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
                    ==PackageManager.PERMISSION_GRANTED);
            try (Cursor documents=context.getContentResolver().query(document(ROOT),null,null,null,null)) {
                if (documents==null || !documents.moveToFirst()) throw new IllegalStateException("No synthetic tree");
            }
            lab.addMonitor(picker);
            try {
                if (!saved) {
                    render("limited");
                    checkLimitedRow();
                    refreshPermission(false);
                }
                render("roots");
                download(context);
                refreshPermission(true);
                upload(saved);
                if (saved) revokeBeforeDownload();
                validateDocuments(context);
                if (picker.unexpected || picker.downloads!=picker.expectedDownloads || picker.uploads!=picker.expectedUploads)
                    throw new IllegalStateException("Unexpected picker");
                output.putInt("fileRenders",renders);
                output.putInt("touches",taps);
                output.putInt("swipes",swipes);
                output.putInt("scrollDp",scrollDistance);
                View decor=page.getWindow().getDecorView();
                output.putInt("widthDp",dp(decor.getWidth()));
                output.putInt("heightDp",dp(decor.getHeight()));
                output.putInt("minTouchDp",minTouch);
                output.putInt("minListDp",minList);
                output.putString("clipped",clipped.isEmpty()?"none":String.join(",",clipped));
                output.putBoolean("complete",true);
                output.putString("stage","done");
            } finally { lab.removeMonitor(picker); }
        } finally {
            lab.runOnMainSync(page::finish);
        }
    }
}
