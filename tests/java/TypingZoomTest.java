package com.limelight.control;

public final class TypingZoomTest {
    static void check(boolean ok) { if(!ok)throw new AssertionError(); }
    static void near(float a,float b) { check(Math.abs(a-b)<.01f); }

    public static void main(String[] args) {
        TypingZoom z=new TypingZoom();
        check(!z.update(0,230,1920,1080,0,0,2));
        check(z.update(1280,208,1920,1080,960,540,1.5f));
        near(z.left+960*z.scale,640);
        near(z.top+540*z.scale,104);
        // Repeated clicks and small pointer motion leave the text stationary.
        check(!z.update(1280,208,1920,1080,970,550,1.5f));
        for(int[] pair:new int[][]{{1280,208},{1220,106},{412,168},{720,468},{2560,260},{540,960},{2200,1450}}) {
            int w=pair[0],h=pair[1];
            for(int[] desk:new int[][]{{1920,1080},{1080,1920},{3840,2160},{1024,768},{300,240}}) {
                int width=desk[0],height=desk[1];
                float fit=Math.min((float)w/width,(float)h/height);
                for(int x:new int[]{0,width/2,width-1})for(int y:new int[]{0,height/2,height-1}) {
                    z.update(w,h,width,height,x,y,2.6f);
                    float cx=z.left+z.scale*x,cy=z.top+z.scale*y;
                    check(cx>=-.01f && cx<w+.01f && cy>=-.01f && cy<h+.01f);
                    near(cx,((w-width*fit)*.5f+fit*x)*z.factor+z.translateX);
                    near(cy,((h-height*fit)*.5f+fit*y)*z.factor+z.translateY);
                    check(z.factor>=1.59f && z.factor<=(w>h&&h<2.6f*158?12.01f:5.01f));
                    if(w>h&&h<2.6f*158)near(z.scale,Math.max(1.6f*fit,Math.min(12f*fit,2.6f*.78f)));
                    if(width*z.scale>=w)check(z.left<=0 && z.left+width*z.scale>=w-.01f);
                    else near(z.left,(w-width*z.scale)*.5f);
                    if(height*z.scale>=h)check(z.top<=0 && z.top+height*z.scale>=h-.01f);
                    else near(z.top,(h-height*z.scale)*.5f);
                }
            }
        }
    }
}
