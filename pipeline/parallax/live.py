"""2.5D 'painting comes alive' reel: depth-based parallax camera + story text. Usage: live.py shots.json out.mp4 [--stills]"""
import sys, json, math, subprocess, cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
FPS=30; W,H=1080,1920; F='/home/claude/zoom-art/pipeline/fonts/'
GOLD=(214,178,110); WHITE=(245,240,230); RED=(255,99,99)
SAFE_TOP,SAFE_BOT,SAFE_L,SAFE_R=270,480,90,200
BRAND_Y=290; TEXT_BOTTOM=H-SAFE_BOT; MAXW=W-SAFE_L-SAFE_R
cfg=json.load(open(sys.argv[1])); OUT=sys.argv[2]; STILLS='--stills' in sys.argv
img=cv2.imread(cfg['image'])  # BGR
IH,IW=img.shape[:2]
D=cv2.resize(np.load(cfg['depth']),(IW,IH),interpolation=cv2.INTER_LINEAR).astype(np.float32)
def fnt(n,s): return ImageFont.truetype(F+n,s)
SB='LiberationSerif-Bold.ttf'; SANSB='DejaVuSans-Bold.ttf'; SANS='DejaVuSans.ttf'; SI='LiberationSerif-Italic.ttf'
meas=ImageDraw.Draw(Image.new('RGB',(1,1)))
def wrap(text,f,maxw):
    lines=[];cur=''
    for w in text.split():
        t=(cur+' '+w).strip()
        if meas.textlength(t.replace('*',''),font=f)<=maxw: cur=t
        else: lines.append(cur); cur=w
    lines.append(cur); return lines
def fit(text,size,maxw,maxlines,minsize=40):
    while size>minsize:
        f=fnt(SB,size)
        if len(wrap(text,f,maxw))<=maxlines: return f
        size-=2
    return fnt(SB,size)
def words_of(lines):
    out=[];on=False
    for li,l in enumerate(lines):
        for w in l.split(' '):
            if w.startswith('*'): on=True
            g=on
            if w.rstrip('.,!?;:').endswith('*'): on=False
            out.append((li,w.replace('*',''),g))
    return out
# background for letterbox areas: blurred dark painting
bgimg=cv2.resize(img,(W,int(W*IH/IW)));
bgimg=cv2.resize(bgimg[(bgimg.shape[0]-int(bgimg.shape[0]*0.9))//2:,:],(W,H)) if bgimg.shape[0]<H else bgimg[:H]
bgimg=cv2.resize(img,(int(H*IW/IH),H)); x0=(bgimg.shape[1]-W)//2; bgimg=bgimg[:,x0:x0+W] if bgimg.shape[1]>=W else cv2.resize(bgimg,(W,H))
bgimg=(cv2.GaussianBlur(bgimg,(0,0),40)*0.42+12*0.58).astype(np.uint8)

# ---------- shots ----------
def story_hold(text):
    n=len(text.replace('*','').split()); return min(4.5,max(3.5,1.4+n/3.2))
def text_layout(text):
    f=fit(text,70,MAXW,4); lines=wrap(text,f,MAXW); lh=int(f.size*1.15)
    return f,lines,lh,TEXT_BOTTOM-len(lines)*lh
def view_for_focus(focus,text_top):
    bx,by,bw,bh=focus[0]*IW,focus[1]*IH,focus[2]*IW,focus[3]*IH
    top,bot=560,text_top-60
    s=0.9*min(W/bw,(bot-top)/bh); vw=W/s; vh=H/s
    cx=bx; cy=by+(960-(top+bot)/2)/s
    # slide toward the painting's edges to avoid empty borders, within slack
    def settle(c,span,limit,slack):
        lo=c-span/2
        if span>limit: return c
        want=min(max(lo,0),limit-span); d=min(max(want-lo,-slack),slack); return c+d
    cx=settle(cx,vw,IW,(W-bw*s)/2/s); cy=settle(cy,vh,IH,((bot-top)-bh*s)/2/s)
    return [cx/IW,cy/IH,vw/IW]
FULL=[0.5,0.5,1.0/0.92]
shots=[]
for sh in cfg['shots']:
    k=sh['kind']; e=dict(sh)
    if k in('detail','game','reveal'):
        e['f'],e['lines'],e['lh'],e['ttop']=text_layout(sh['text'])
        if sh.get('top'): e['ttop']=350
        if 'view' not in sh:
            e['view']=view_for_focus(sh['focus'],e['ttop']) if sh.get('focus') else [0.5,0.5*1.0,1.0]
        e.setdefault('hold',story_hold(sh['text']) + (3.0 if k=='game' else 0))
    elif k=='cover':
        e['f']=fit(sh['text'],156,900,3,90); e['lines']=wrap(sh['text'],e['f'],900); e['lh']=int(e['f'].size*1.05); e.setdefault('hold',2.5)
    elif k=='cta': e.setdefault('hold',2.5); e.setdefault('view',shots[-1]['view'] if shots else FULL)
    v=e['view']; e['v1']=v; e['v0']=e.get('view0',[v[0],v[1],v[2]/0.93])
    shots.append(e)
MOVE=int(0.8*FPS); FLASH=int(0.3*FPS)
timeline=[]  # (shot index, k within hold or None, move t)
for i,e in enumerate(shots):
    n=int(e['hold']*FPS); e['n']=n
    for k in range(n): timeline.append((i,k,None))
    if i+1<len(shots):
        for k in range(MOVE): timeline.append((i,None,k/(MOVE-1)))
total=FLASH+len(timeline)
print('seconds',total/FPS)

def lerpv(a,b,t):
    return [a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t,math.exp(math.log(a[2])+(math.log(b[2])-math.log(a[2]))*t)]
def ease(t): return t*t*(3-2*t)
def ease_io(t): return 0.5-0.5*math.cos(math.pi*t)
gx,gy=np.meshgrid(np.arange(W,dtype=np.float32),np.arange(H,dtype=np.float32))
AMP=cfg.get('amp',0.045)
def render(view,tsec,live=1.0):
    cx,cy,wf=view; vw=wf*IW; s=vw/W
    mx=cx*IW+(gx-W/2)*s; my=cy*IH+(gy-H/2)*s
    d=cv2.remap(D,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    c=d[H//2-200:H//2+200:8,W//2-200:W//2+200:8]; d0=float(np.median(c))
    T=cfg.get('period',7.0)
    ox=math.sin(2*math.pi*tsec/T); oy=0.4*math.sin(2*math.pi*tsec/(1.63*T)+1.0)
    zz=0.5+0.5*math.sin(2*math.pi*tsec/(2.3*T))   # slow push: near layers grow a little
    a=AMP*vw*live
    dd=d-d0
    sx=mx-a*dd*ox - (mx-cx*IW)*0.035*live*dd*zz
    sy=my-a*dd*oy - (my-cy*IH)*0.035*live*dd*zz
    fr=cv2.remap(img,sx,sy,cv2.INTER_CUBIC,borderMode=cv2.BORDER_CONSTANT,borderValue=(0,0,0))
    inside=((sx>=0)&(sx<IW-1)&(sy>=0)&(sy<IH-1)).astype(np.float32)
    inside=cv2.GaussianBlur(inside,(0,0),1.2)[...,None]
    return (fr*inside+bgimg*(1-inside)).astype(np.uint8)

# ---------- overlays (PIL RGBA) ----------
def shade(top,alpha=235):
    a=np.zeros((H,),np.float32); y0=max(0,top-260)
    t=np.clip((np.arange(H)-y0)/max(1,H-y0),0,1); a=alpha*np.minimum(1,t*1.6)**1.2
    return a
TOPSHADE=np.clip(150*(1-np.arange(H)/220.0),0,150)
def darken(fr,alpha_col):
    a=(alpha_col/255.0)[:,None,None]; return (fr*(1-a)+np.array([10,11,12])*a).astype(np.uint8)
thumb_w=190; tk=thumb_w/IW; TW,TH=int(IW*tk),int(IH*tk)
thumb=cv2.cvtColor(cv2.resize(img,(TW,TH),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)
MAPX,MAPY=W-SAFE_L-TW-6,BRAND_Y
def draw_words(d,e,kk,x,y,f,lh,alpha=1.0,shadow=False):
    sp=d.textlength(' ',font=f); xs={}; n=0
    for li,w,g in words_of(e['lines']):
        p=min(1,max(0,(kk-(4+2.5*n))/10.0)); n+=1
        xx=xs.get(li,x); a=int(255*p*alpha)
        if a>0:
            yy=y+li*lh+(1-p)*18
            if shadow: d.text((xx+3,yy+4),w,font=f,fill=(0,0,0,int(a*0.7)))
            d.text((xx,yy),w,font=f,fill=(GOLD if g else WHITE)+(a,))
        xs[li]=xx+d.textlength(w,font=f)+sp
def overlay(fr,e,kk,view,show_map,frame_i,map_alpha=1.0):
    k=e['kind']; out=1.0
    if kk is not None and k!='cover' and e['n']-kk<8: out=(e['n']-kk)/8
    if k in('detail','game','reveal') and kk is not None:
        if e.get('top'):
            band=np.zeros(H,np.float32); hb=e['ttop']+len(e['lines'])*e['lh']+20
            band[:hb]=230; r=np.arange(hb,hb+120); band[hb:hb+120]=230*(1-(r-hb)/120); fr=darken(fr,band*out)
        else: fr=darken(fr,shade(e['ttop'])*out)
    if k=='cover':
        band=np.zeros(H,np.float32); hb=330+len(e['lines'])*e['lh']
        band[:hb]=235; r=np.arange(hb,hb+260); band[hb:hb+260]=235*(1-(r-hb)/260)
        fr=darken(fr,band)
    if k=='cta' and kk is not None:
        fr=(fr*0.28+12*0.72).astype(np.uint8)
    fr=darken(fr,TOPSHADE)
    im=Image.fromarray(cv2.cvtColor(fr,cv2.COLOR_BGR2RGB)).convert('RGBA')
    ov=Image.new('RGBA',(W,H),(0,0,0,0)); d=ImageDraw.Draw(ov)
    d.text((SAFE_L,BRAND_Y),'ZOOMED ART',font=fnt(SANSB,26),fill=GOLD+(230,))
    # progress bar
    p=frame_i/max(1,total-1); d.rounded_rectangle([SAFE_L,BRAND_Y-22,W-SAFE_L,BRAND_Y-18],2,fill=(245,240,230,70))
    d.rounded_rectangle([SAFE_L,BRAND_Y-22,SAFE_L+(W-2*SAFE_L)*p,BRAND_Y-18],2,fill=GOLD+(255,))
    if show_map:
        a=int(235*map_alpha)
        tm=Image.fromarray(thumb).convert('RGBA'); fm=Image.new('RGBA',(TW+6,TH+6),WHITE+(255,)); fm.paste(tm,(3,3))
        dd=ImageDraw.Draw(fm); cx,cy,wf=view; vw=wf*IW; vh=vw*H/W
        x0=(cx*IW-vw/2)*tk;y0=(cy*IH-vh/2)*tk
        dd.rectangle([3+max(0,x0),3+max(0,y0),3+min(TW-1,x0+vw*tk),3+min(TH-1,y0+vh*tk)],outline=RED+(255,),width=3)
        fm.putalpha(a); ov.alpha_composite(fm,(MAPX,MAPY))
    if kk is not None:
        if k=='cover':
            y=330
            for li,line in enumerate(e['lines']):
                pass
            draw_words(d,e,999,SAFE_L,330,e['f'],e['lh'],shadow=True)
            if e.get('sub'):
                d.text((SAFE_L,330+len(e['lines'])*e['lh']+14),e['sub'],font=fnt(SI,40),fill=GOLD+(235,))
        elif k in('detail','game','reveal'):
            bar=min(1,max(0,(kk-2)/16))
            d.rectangle([SAFE_L,e['ttop']-26,SAFE_L+70*bar,e['ttop']-22],fill=GOLD+(int(255*out),))
            draw_words(d,e,kk,SAFE_L,e['ttop'],e['f'],e['lh'],out)
            if k=='game':
                g0=e.get('count_from',int(0.4*FPS)); dur=3*FPS; t=(kk-g0)/dur
                if 0<=t<1:
                    num=3-int(t*3); cxr,cyr,R=e.get('count_at',(W//2,1000,110))
                    d.ellipse([cxr-R,cyr-R,cxr+R,cyr+R],fill=(10,11,12,150))
                    d.arc([cxr-R,cyr-R,cxr+R,cyr+R],-90,-90+360*(1-(t*3%1)),fill=GOLD+(255,),width=10)
                    fn=fnt(SB,int(R*1.15)); tw=d.textlength(str(num),font=fn)
                    d.text((cxr-tw/2,cyr-R*0.72),str(num),font=fn,fill=WHITE+(255,))
            if k=='reveal' and e.get('ring'):
                rx,ry,rr=e['ring']; cx,cy,wf=view; s=W/(wf*IW)
                X=(rx*IW-cx*IW)*s+W/2; Y=(ry*IH-cy*IH)*s+H/2; R=rr*IW*s
                dr=min(1,max(0,(kk-6)/18)); 
                if dr>0:
                    d.arc([X-R,Y-R,X+R,Y+R],-90,-90+360*dr,fill=GOLD+(int(255*out),),width=7)
        elif k=='cta':
            pa=min(1,kk/20); cy=H//2-110
            for txt,f,col,yy in ((cfg['cta'][0],fnt(SB,72),WHITE,cy-300),(cfg['cta'][1],fnt(SI,42),(245,240,230),cy-80),(cfg['cta'][2],fnt(SB,62),GOLD,cy+10)):
                ls=wrap(txt,f,860); 
                for j,l in enumerate(ls):
                    tw=d.textlength(l,font=f); d.text(((W-tw)/2,yy+j*int(f.size*1.18)),l,font=f,fill=col+(int(255*pa),))
    im.alpha_composite(ov)
    return cv2.cvtColor(np.array(im.convert('RGB')),cv2.COLOR_RGB2BGR)

first_map=next(i for i,e in enumerate(shots) if e['kind'] in('detail','reveal'))
last_map=max(i for i,e in enumerate(shots) if e['kind'] in('detail','reveal'))
def frame_at(fi):
    if fi<FLASH:
        i,kk,mt=0,0,None; tsec=0
    else:
        i,kk,mt=timeline[fi-FLASH]; tsec=(fi-FLASH)/FPS
    e=shots[i]
    if mt is None:
        u=kk/max(1,e['n']-1); view=lerpv(e['v0'],e['v1'],ease_io(u)*0.999+0.001*u)
        live=0.0 if fi<FLASH else 1.0
    else:
        view=lerpv(e['v1'],shots[i+1]['v0'],ease(mt)); live=1.0
    # parallax amplitude eases in after the flash so frame 0..FLASH is exactly the cover
    if fi>=FLASH: live=min(1.0,(fi-FLASH)/12.0)
    fr=render(view,tsec,live)
    show=first_map<=i<=last_map and not (mt is not None and i==last_map) and shots[i]['kind']!='game' 
    if mt is not None and i==first_map-1: show=False
    ma=1.0
    if kk is not None and i==first_map: ma=min(1,kk/10)
    return overlay(fr,e,kk,view,show,fi,ma)
if STILLS:
    idx=[0]; acc=FLASH
    for i,e in enumerate(shots):
        idx.append(acc+int(e['n']*0.85)); acc+=e['n']+(MOVE if i+1<len(shots) else 0)
    ims=[cv2.resize(frame_at(f),(270,480)) for f in idx]
    rows=[np.hstack(ims[j:j+7]+[np.zeros((480,270,3),np.uint8)]*(7-len(ims[j:j+7]))) for j in range(0,len(ims),7)]
    cv2.imwrite(OUT,np.vstack(rows)); sys.exit()
p=subprocess.Popen(['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{W}x{H}','-r',str(FPS),'-i','-',
   '-c:v','libx264','-preset','medium','-crf','20','-maxrate','8M','-bufsize','16M','-pix_fmt','yuv420p','-movflags','+faststart',OUT],stdin=subprocess.PIPE)
for fi in range(total):
    p.stdin.write(frame_at(fi).tobytes())
    if fi%150==0: print(fi,'/',total,flush=True)
p.stdin.close(); p.wait(); print('done',OUT)
