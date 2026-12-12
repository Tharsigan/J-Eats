import glob, sys
import numpy as np, cv2
from PIL import Image
sys.path.insert(0,'/tmp/scripts')
SRC='/tmp/claude-tool-results/74a0dd54-b794-5dd0-92fa-c5958f2d084b/'
exec(open('/tmp/scripts/process.py').read().split("PHOTOS={")[0].split("OUT=")[0])  # STICKERS dict + find
from PIL import ImageDraw
def clean(im):
    im=im.convert('RGBA')
    if im.getpixel((2,2))[3]>200:   # JPG sticker on a light background: make the background transparent
        w0,h0=im.size
        for s in [(x,0) for x in range(0,w0,8)]+[(x,h0-1) for x in range(0,w0,8)]+[(0,y) for y in range(0,h0,8)]+[(w0-1,y) for y in range(0,h0,8)]:
            if im.getpixel(s)[3]!=0: ImageDraw.floodfill(im,s,(0,0,0,0),thresh=18)
    a=np.array(im).astype(np.int16)
    rgb=a[...,:3]; al=a[...,3]
    mx=rgb.max(-1); mn=rgb.min(-1)
    h,w=al.shape
    # light background (JPG stickers) is treated like transparency
    solid=((al>128)&~((mn>225)&(mx-mn<12)&(al>250)&False)).astype(np.uint8)
    # outer silhouette, then distance inward from it
    sil=np.pad(solid,1)
    dist=cv2.distanceTransform(sil,cv2.DIST_L2,5)[1:-1,1:-1]
    band=0.045*max(h,w)
    whiteish=(mn>150)&(mx-mn<36)
    shadowish=(mx<130)&(mx-mn<45)
    rim=(dist<band)&(whiteish|shadowish|(al<200))
    # remove the rim only where it connects to the outside
    ff=np.where(rim|(solid==0),255,0).astype(np.uint8)
    mask=np.zeros((h+2,w+2),np.uint8)
    for (x,y) in [(x,0) for x in range(0,w,10)]+[(x,h-1) for x in range(0,w,10)]+[(0,y) for y in range(0,h,10)]+[(w-1,y) for y in range(0,h,10)]:
        if ff[y,x]==255: cv2.floodFill(ff,mask,(x,y),128)
    keep=(ff!=128).astype(np.uint8)
    keep=cv2.morphologyEx(keep,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    alpha=cv2.GaussianBlur((keep*255).astype(np.uint8),(3,3),0)
    a[...,3]=np.minimum(al,alpha)
    res=Image.fromarray(a.astype(np.uint8),'RGBA')
    bb=res.getchannel('A').point(lambda v:255 if v>20 else 0).getbbox()
    return res.crop(bb)
for k,tok in STICKERS.items():
    im=Image.open(find(tok))
    c=clean(im); c.thumbnail((640,640),Image.LANCZOS)
    c.save(f'/tmp/out/stickers_hi/{k}.png')
print('ok')
