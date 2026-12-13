"""Turns a monster render (256x256, soft glow around it) into a 42x51 sprite in the style of Tetra Master's cards.
Targets measured on Nalfey's 250 cards: mean brightness about 130, colour strength about 99, 45% of the card covered."""
import sys,os
import numpy as np, cv2
from PIL import Image, ImageEnhance
W,H=42,51
TARGET_V,TARGET_S,TARGET_COVER=126.0,100.0,0.43
def pixelize(path):
    a=np.array(Image.open(path).convert('RGBA'))
    solid=a[...,3]>150                                   # the soft glow around the render goes
    ys,xs=np.where(solid)
    if len(xs)==0: return None
    x0,x1,y0,y1=xs.min(),xs.max()+1,ys.min(),ys.max()+1
    crop=a[y0:y1,x0:x1].astype(np.float32); al=np.where(crop[...,3]>150,255.0,0.0)
    h,w=al.shape; fit=min(W/w,H/h)
    cover=(al>0).mean()*(w*fit)*(h*fit)/(W*H)             # share of the card a plain fit would fill
    zoom=min(1.45,max(1.0,(TARGET_COVER/max(cover,1e-3))**0.5))
    s=fit*zoom; nw,nh=max(1,round(w*s)),max(1,round(h*s))
    pre=crop[...,:3]*(al[...,None]/255.0)
    rs=cv2.resize(pre,(nw,nh),interpolation=cv2.INTER_AREA); ra=cv2.resize(al,(nw,nh),interpolation=cv2.INTER_AREA)
    col=np.clip(rs/np.maximum(ra[...,None]/255.0,1e-3),0,255).astype(np.uint8); keep=ra>115
    # place: centred across; when it is taller than the card keep the top (heads matter), else centre
    canvas=np.zeros((H,W,4),np.uint8)
    sx=max(0,(nw-W)//2); dx=max(0,(W-nw)//2); cw=min(W,nw)
    sy=0 if nh>H else 0; dy=max(0,(H-nh)//2); ch=min(H,nh)
    canvas[dy:dy+ch,dx:dx+cw,:3]=col[sy:sy+ch,sx:sx+cw]; canvas[dy:dy+ch,dx:dx+cw,3]=np.where(keep[sy:sy+ch,sx:sx+cw],255,0)
    m=canvas[...,3]>0
    if m.sum()==0: return None
    hsv=cv2.cvtColor(canvas[...,:3],cv2.COLOR_RGB2HSV).astype(np.float32)
    v=hsv[...,2][m].mean(); sat=hsv[...,1][m].mean()
    gv=float(np.clip(TARGET_V/max(v,1),0.9,1.7)); gs=float(np.clip(TARGET_S/max(sat,1),0.9,1.6))
    hsv[...,2]=255.0*np.clip(hsv[...,2]/255.0,0,1)**(1.0/gv**1.15)    # lift the mid tones, keep the darks dark
    hsv[...,1]=np.clip(hsv[...,1]*gs,0,255)
    rgb=cv2.cvtColor(np.clip(hsv,0,255).astype(np.uint8),cv2.COLOR_HSV2RGB)
    pil=ImageEnhance.Sharpness(ImageEnhance.Contrast(Image.fromarray(rgb)).enhance(1.12)).enhance(1.5)
    arr=np.array(pil).astype(np.float32)
    er=cv2.erode(m.astype(np.uint8),np.ones((3,3),np.uint8))>0; rim=m&~er
    arr[rim]*=0.74                                        # a darker rim, like a drawn sprite edge
    out=np.dstack([np.clip(arr,0,255).astype(np.uint8),canvas[...,3]])
    return Image.fromarray(out,'RGBA')
if __name__=='__main__':
    src,dst=sys.argv[1],sys.argv[2]; os.makedirs(dst,exist_ok=True); n=0
    for f in sys.argv[3:]:
        c=pixelize(os.path.join(src,f))
        if c: c.save(os.path.join(dst,f)); n+=1
    print('made',n)
