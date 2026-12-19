import numpy as np, cv2, sys
from PIL import Image

def runs_of(m,minlen=4):
    out=[];s=None
    for i,v in enumerate(m):
        if v and s is None: s=i
        elif not v and s is not None:
            if i-s>=minlen: out.append((s,i-1))
            s=None
    if s is not None and len(m)-s>=minlen: out.append((s,len(m)-1))
    return out

def decode(path, dump=True):
    img=Image.open(path).convert('RGB')
    im=np.asarray(img).astype(int)
    r,g,b=im[...,0],im[...,1],im[...,2]
    green=(g>110)&(g-r>60)&(g-b>60)
    H,W=green.shape
    ys_,xs_=np.nonzero(green)
    xL0,xR0=int(np.percentile(xs_,1)),int(np.percentile(xs_,99))
    yT0,yB0=int(np.percentile(ys_,1)),int(np.percentile(ys_,99))
    print('green bbox approx x %d..%d y %d..%d'%(xL0,xR0,yT0,yB0))
    # ---------- 1. separator center lines & top/bottom edges ----------
    sep_lines=[]
    for k in range(5):
        pts=[]
        for x in range(xL0+30,xR0-30,10):
            rr=runs_of(green[:,x],5)
            if len(rr)!=7: continue
            a,bb=rr[k+1]; pts.append((x,(a+bb)/2))
        pts=np.array(pts,float)
        m,c=np.polyfit(pts[:,0],pts[:,1],1)
        res=pts[:,1]-(m*pts[:,0]+c); keep=np.abs(res)<2.5*res.std()+1e-6
        m,c=np.polyfit(pts[keep,0],pts[keep,1],1); sep_lines.append((m,c))
    T=[];B=[]
    for x in range(xL0+30,xR0-30,10):
        ys=np.nonzero(green[:yT0+500,x])[0]
        if len(ys)>=8: T.append((x,ys.min()))
        ys2=np.nonzero(green[yB0-500:,x])[0]
        if len(ys2)>=8: B.append((x,yB0-500+ys2.max()))
    T=np.array(T,float);B=np.array(B,float)
    aT,cT=np.polyfit(T[:,0],T[:,1],1); res=T[:,1]-(aT*T[:,0]+cT)
    keep=np.abs(res)<2.5*res.std()+0.5; aT,cT=np.polyfit(T[keep,0],T[keep,1],1)
    aB,cB=np.polyfit(B[:,0],B[:,1],1); res=B[:,1]-(aB*B[:,0]+cB)
    keep=np.abs(res)<2.5*res.std()+0.5; aB,cB=np.polyfit(B[keep,0],B[keep,1],1)
    # ---------- 2. content left/right boundary (per band, straight fit) ----------
    # band vertical ranges in photo: between top edge/sep lines
    # use rows from runs at center column
    cx=W//2
    col_runs=runs_of(green[:,cx],5)
    assert len(col_runs)==7, col_runs
    Lpts=[];Rpts=[]
    for bi in range(6):
        y0=col_runs[bi][1]+20 if bi==0 else col_runs[bi][0]+20
        y1=col_runs[bi+1][0]-20 if bi<6 else col_runs[bi][1]
        for y in range(y0,y1,5):
            rr=runs_of(green[y],4)
            if not rr: continue
            if rr[0][0]<xL0+90 and 4<(rr[0][1]-rr[0][0])<60: Lpts.append((y,rr[0][1]))
            if rr[-1][1]>=xR0-70 and 6<(rr[-1][1]-rr[-1][0])<110: Rpts.append((y,rr[-1][0]))
    Lpts=np.array(Lpts,float);Rpts=np.array(Rpts,float)
    aL,cL=np.polyfit(Lpts[:,0],Lpts[:,1],1)
    res=Lpts[:,1]-(aL*Lpts[:,0]+cL); keep=np.abs(res)<2.5*res.std()+0.5; aL,cL=np.polyfit(Lpts[keep,0],Lpts[keep,1],1)
    aR,cR=np.polyfit(Rpts[:,0],Rpts[:,1],1)
    res=Rpts[:,1]-(aR*Rpts[:,0]+cR); keep=np.abs(res)<2.5*res.std()+0.5; aR,cR=np.polyfit(Rpts[keep,0],Rpts[keep,1],1)
    # ---------- 3. homography from 14 intersections ----------
    def isect(l1,l2):
        a1,b1,c1=l1;a2,b2,c2=l2; d=a1*b2-a2*b1
        return ((b1*c2-b2*c1)/d,(c1*a2-c2*a1)/d)
    L_left=(1,-aL,-cL); L_right=(1,-aR,-cR); L_top=(aT,-1,cT); L_bot=(aB,-1,cB)
    L_sep=[(m,-1,c) for (m,c) in sep_lines]
    src=[];dst=[]; ys=[380,720,1060,1400,1740]
    for i in range(5):
        src+= [(12,ys[i]),(1036,ys[i])]; dst+=[isect(L_left,L_sep[i]),isect(L_right,L_sep[i])]
    src+= [(12,0),(1036,0),(12,2232),(1036,2232)]
    dst+= [isect(L_left,L_top),isect(L_right,L_top),isect(L_left,L_bot),isect(L_right,L_bot)]
    src=np.float32(src);dst=np.float32(dst)
    Hm,_=cv2.findHomography(src,dst,0)
    def proj(sx,sy):
        v=Hm@np.array([sx,sy,1.0]); return v[0]/v[2], v[1]/v[2]
    # ---------- 4. per-band decode: project line, detect transitions, snap, sample ----------
    bands=[(60,360),(400,700),(740,1040),(1080,1380),(1420,1720),(1760,2060)]
    out=[]
    for bi,(y0,y1) in enumerate(bands):
        sy=(y0+y1)/2
        arr=np.array([(proj(sx,sy)[0],proj(sx,sy)[1]) for sx in np.linspace(-200,1300,3000)])
        xs=np.arange(60,1439)
        py=np.interp(xs,arr[:,0],arr[:,1])
        gray=np.array([im[int(round(y))-4:int(round(y))+5, x-1:x+2].reshape(-1,3).mean(axis=0).min() for x,y in zip(xs,py)])
        white=(gray>105).astype(int)
        tr=[int(xs[i]) for i in range(1,len(white)) if white[i]!=white[i-1]]
        pred=np.array([proj(12+32*k,sy)[0] for k in range(33)])
        # anchors: sx -> photo x
        anch={}
        # content edges from green mask along the line: find margin ends
        row=int(round(proj(540,sy)[1]))
        # left: end of green run starting near left
        rowruns=runs_of(green[row],3)
        if rowruns and rowruns[0][0]<xL0+120: anch[12]=rowruns[0][1]+0.5
        if rowruns and rowruns[-1][1]>=xR0-90: anch[1036]=rowruns[-1][0]-0.5
        assigned=[]
        for tx in tr:
            k=int(np.argmin(np.abs(pred-tx)))
            if abs(pred[k]-tx)<14 and 0<k<32:
                anch[12+32*k]=tx-0.5; assigned.append((12+32*k,tx,round(tx-pred[k],1)))
        ks=sorted(anch)
        ax=np.array(ks,float); ay=np.array([anch[k] for k in ks])
        val=0; detail=[]
        for j in range(32):
            sc=12+32*j+16
            px=np.interp(sc,ax,ay); pyv=np.interp(px,arr[:,0],arr[:,1])
            x=int(round(px)); y=int(round(pyv))
            patch=im[y-8:y+9,x-3:x+4].reshape(-1,3).mean(axis=0)
            bit=1 if patch.min()>105 else 0
            detail.append(int(bit)); val=(val<<1)|bit
        out.append(val)
        print('band',bi,'val=0x%08x'%val,'anchors',len(ks),'snaps:',[a[2] for a in assigned[1:-1]][:20])
        if dump:
            print('   bits',''.join(map(str,detail)))
    print('DECODED:',['0x%08x'%v for v in out])
    return out

for f in sys.argv[1:]:
    print('====',f); decode(f)
