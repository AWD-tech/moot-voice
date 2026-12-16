"""Small deterministic, offline rule search for ARC-style color grids.

The only supervision is the supplied examples. No IDs, corpus, expected test
answers, previous requests, provider requests or desktop controls are used.
"""
from collections import Counter
import time
import numpy as np


def _grid(rows):
    if (type(rows) is not list or not 1 <= len(rows) <= 30
            or type(rows[0]) is not list or not 1 <= len(rows[0]) <= 30
            or not all(type(row) is list and len(row)==len(rows[0])
                       and all(type(n) is int and 0<=n<=9 for n in row) for row in rows)):
        raise ValueError("Use a rectangular 1–30 by 1–30 grid of integers from 0 to 9.")
    return np.array(rows,dtype=np.int16)


def _views(x):
    for rotation in range(4):
        y=np.rot90(x,rotation)
        yield y
        yield np.fliplr(y)


def _crop(x,mask):
    r,c=np.nonzero(mask)
    if len(r):
        return x[r.min():r.max()+1,c.min():c.max()+1]


def _objects(x,bg,diagonal):
    h,w=x.shape
    seen=x==bg
    edges=[(-1,0),(0,1),(1,0),(0,-1)]
    if diagonal:edges.extend([(-1,-1),(-1,1),(1,-1),(1,1)])
    for i,j in zip(*np.nonzero(~seen)):
        if seen[i,j]:continue
        todo=[(int(i),int(j))]
        seen[i,j]=True
        for r,c in todo:
            for dr,dc in edges:
                a,b=r+dr,c+dc
                if 0<=a<h and 0<=b<w and not seen[a,b]:
                    seen[a,b]=True
                    todo.append((a,b))
        yield todo


def _scenes(x,bg):
    foreground=x!=bg
    if not foreground.any():return
    yield 'bounds',_crop(x,foreground)
    yield 'stencil',foreground.astype(np.int16)
    yield 'trim',x[foreground.any(axis=1)][:,foreground.any(axis=0)]
    yield 'counts',np.array([[np.count_nonzero(foreground)]],dtype=np.int16)
    for axis in (0,1):
        z=x if axis==0 else x.T
        packed=np.full_like(z,bg)
        opposite=packed.copy()
        linked=z.copy()
        extended=z.copy()
        for i,row in enumerate(z):
            colors=row[row!=bg]
            packed[i,:len(colors)]=colors
            if len(colors):opposite[i,-len(colors):]=colors
            if len(colors) and np.all(colors==colors[0]):extended[i]=colors[0]
            for value in np.unique(colors):
                a=np.flatnonzero(row==value)
                if len(a)>1:linked[i,a[0]:a[-1]+1]=value
        yield ('pack',axis),packed if axis==0 else packed.T
        yield ('join',axis),linked if axis==0 else linked.T
        yield ('extend',axis),extended if axis==0 else extended.T
        yield ('reverse_pack',axis),opposite if axis==0 else opposite.T
    for i,view in enumerate(_views(x)):
        if i and x.shape==view.shape:
            yield ('reflect',i),np.where(foreground,x,view)
    # Distinguish enclosed regions from background connected to a boundary.
    holes=x.copy()
    h,w=x.shape
    for points in _objects(foreground.astype(np.int16),1,False):
        if all(0<row<h-1 and 0<col<w-1 for row,col in points):
            holes[tuple(zip(*points))]=-1
    yield 'holes',holes
    box=x.copy()
    for color in np.unique(x[foreground]):
        where=x==color
        _crop(box,where)[:]=color
        yield ('only',int(color)),_crop(np.where(where,x,bg),where)
    yield 'filled_boxes',box
    for diagonal in (True,False):
        objects=list(_objects(x,bg,diagonal))
        yield ('object_count',diagonal),np.array([[len(objects)]])
        ranked=sorted(objects,key=len)
        diverse=max(objects,key=lambda obj:len({x[r,c] for r,c in obj}))
        for name,obj in (('small',ranked[0]),('large',ranked[-1]),
                         ('first',objects[0]),('last',objects[-1]),('multicolor',diverse)):
            mask=np.zeros_like(foreground)
            mask[tuple(zip(*obj))]=True
            yield ('object',diagonal,name),_crop(np.where(mask,x,bg),mask)
            yield ('region',diagonal,name),_crop(x,mask)
        if 2<=len(ranked)<=10:
            for axis in (0,1):
                tiles=[]
                for obj in ranked:
                    mask=np.zeros_like(foreground)
                    mask[tuple(zip(*obj))]=True
                    tiles.append(_crop(np.where(mask,x,bg),mask))
                if len({a.shape[1-axis] for a in tiles})==1:
                    yield ('sorted',diagonal,axis),np.concatenate(tiles,axis=axis)


def _parts(x):
    yield 'whole',x
    if min(x.shape)>2:yield 'inner',x[1:-1,1:-1]
    rows=np.r_[True,np.any(x[1:]!=x[:-1],axis=1)]
    cols=np.r_[True,np.any(x[:,1:]!=x[:,:-1],axis=0)]
    yield 'dedupe',x[rows][:,cols]
    for mode,bg in [('black',0),('common',np.bincount(x.ravel()).argmax())]:
        for key,piece in _scenes(x,bg):
            yield (mode,key),piece
        if max(x.shape)<=5:
            yield ('self',mode),np.where(np.kron(x!=bg,np.ones_like(x))!=0,np.tile(x,x.shape),bg)
            yield ('copy',mode),np.where(np.tile(x!=bg,x.shape),np.kron(x,np.ones_like(x)),bg)
    for axis in (0,1):
        n=x.shape[axis]
        for sep in (0,1):
            for count in (2,3,4):
                if (n+sep)%count:continue
                step=(n+sep)//count
                if step<=sep:continue
                key=('panel',axis,sep,count)
                tiles=[np.take(x,range(i*step,(i+1)*step-sep),axis=axis) for i in range(count)]
                for i,tile in enumerate(tiles):yield (key,i),tile
                for reverse in (False,True):
                    overlay=np.zeros_like(tiles[0])
                    for tile in tiles[::(-1 if reverse else 1)]:
                        overlay=np.where(tile!=0,tile,overlay)
                    yield (key,'overlay',reverse),overlay
                yield (key,'occupied'),sum((t!=0).astype(np.int16) for t in tiles)
                yield (key,'mask'),sum((t!=0).astype(np.int16)*(1<<i) for i,t in enumerate(tiles))
                if count==2:yield (key,'pair'),10*tiles[0]+tiles[1]


def _mosaic(train,test):
    # Infer the orientation of each tile jointly from all examples. Repeated
    # cells may instead be scaled pixels or color-specific replacement tiles.
    shape=None
    for x,y in train:
        h,w=x.shape
        if y.shape[0]%h or y.shape[1]%w:return
        ratio=y.shape[0]//h,y.shape[1]//w
        if shape is not None and ratio!=shape:return
        shape=ratio
    r,c=shape
    if r*c<=1 or r*test.shape[0]>30 or c*test.shape[1]>30:return
    if all(np.array_equal(np.repeat(np.repeat(x,r,0),c,1),y) for x,y in train):
        return np.repeat(np.repeat(test,r,0),c,1)
    choices=[set(range(8)) for _ in range(r*c)]
    patches={}
    consistent=True
    for x,y in train:
        h,w=x.shape
        candidates=list(_views(x))
        for i,j in np.ndindex(r,c):
            dst=y[i*h:(i+1)*h,j*w:(j+1)*w]
            choices[i*c+j].intersection_update([k for k,a in enumerate(candidates) if np.array_equal(a,dst)])
        for i,j in np.ndindex(h,w):
            patch=y[i*r:(i+1)*r,j*c:(j+1)*c]
            if not np.array_equal(patches.setdefault(x[i,j],patch),patch):consistent=False
    if all(choices):
        variants=list(_views(test))
        if all(variants[min(options)].shape==test.shape for options in choices):
            return np.block([[variants[min(choices[i*c+j])] for j in range(c)] for i in range(r)])
    if consistent and set(test.ravel())<=patches.keys():
        return np.block([[patches[value] for value in row] for row in test])


def _mapping(source,target):
    rules={}
    for origin,value in zip(source.ravel(),target.ravel()):
        if rules.setdefault(int(origin),int(value))!=value:return None
    return rules


def _local_rules(pairs,test):
    """Try a shared cellular rule, with changes supported by multiple scenes."""
    if len(pairs)<2 or not all(x.shape==y.shape for x,y in pairs):return

    def context(x,r,c,mode):
        h,w=x.shape
        neighbors=[int(x[r+i,c+j]) if 0<=r+i<h and 0<=c+j<w else -1
                   for i,j in ((0,-1),(0,1),(-1,0),(1,0),(-1,-1),(1,1),(-1,1),(1,-1))]
        options=[(sum(n>0 for n in neighbors[:4]),),(sum(n>0 for n in neighbors),),
                 tuple(neighbors[:2]),tuple(neighbors[2:4]),tuple(sorted(neighbors[:4])),
                 tuple(neighbors[:4]),tuple(neighbors)]
        return (int(x[r,c]),)+options[mode]

    for mode in range(7):
        rules={}
        support={}
        valid=True
        for n,(x,y) in enumerate(pairs):
            for pos in np.ndindex(x.shape):
                key=context(x,*pos,mode)
                v=int(y[pos])
                if rules.setdefault(key,v)!=v:
                    valid=False
                    break
                if key[0]!=v:support.setdefault(key,set()).add(n)
            if not valid:break
        if valid and support and all(len(seen)>1 for seen in support.values()):
            answer=test.copy()
            for pos in np.ndindex(test.shape):
                answer[pos]=rules.get(context(test,*pos,mode),test[pos])
            return answer.tolist()



def _segments(lines):
    result=[]
    for i,divider in enumerate(lines):
        if divider:continue
        if not i or lines[i-1]:result.append([])
        result[-1].append(i)
    return result


def _panes(x,bg):
    """Summarize or combine cells partitioned by uniform delimiter lines."""
    index=Counter()
    for color in sorted(np.unique(x),key=lambda c:-int(c)):
        rows=np.all(x==color,axis=1)
        cols=np.all(x==color,axis=0)
        if not (rows.any() or cols.any()):continue
        a,b=_segments(rows),_segments(cols)
        if not a or not b or len(a)*len(b)<2:continue
        # Keep names stable even when delimiter colors differ between examples.
        key=('panes',index[color==bg],color==bg)
        index[color==bg]+=1
        panes=[x[np.ix_(r,c)] for r in a for c in b]
        shape=(len(a),len(b))
        if len({z.shape for z in panes})!=1:continue
        stack=np.array(panes)
        fg=stack!=bg
        frequencies=np.array([np.bincount(z.ravel(),minlength=10) for z in panes])
        yield (key,'mode'),frequencies.argmax(1).reshape(shape)
        frequencies[:,bg]=0
        yield (key,'ink'),np.where(fg.any((1,2)),frequencies.argmax(1),bg).reshape(shape)
        yield (key,'density'),(-1-fg.sum((1,2))).reshape(shape)
        yield (key,'different'),(-1-(frequencies>0).sum(1)).reshape(shape)
        yield (key,'centers'),stack[:,stack.shape[1]//2,stack.shape[2]//2].reshape(shape)
        yield (key,'overlap'),-1-fg.sum(0)
        for kind,f in [('size',fg.sum((1,2))),('colors',(frequencies>0).sum(1))]:
            yield (key,kind,'min'),panes[np.argmin(f)]
            yield (key,kind,'max'),panes[np.argmax(f)]
            yield (key,kind,'odd'),np.where((f!=Counter(f).most_common(1)[0][0]).reshape(shape),-1,bg)
        # Position-independent structural anomaly, ignoring color.
        for kind,blocks in [('exact',stack),('mask',fg)]:
            signatures=[z.tobytes() for z in blocks]
            tally=Counter(signatures)
            odd=np.array([tally[v]==1 for v in signatures])
            if odd.sum()==1:yield (key,kind,'odd-pane'),stack[odd][0]
            yield (key,kind,'odd-map'),np.where(odd.reshape(shape),-1,bg)


def _components(x,bg,connected,mono):
    if not mono:
        yield from _objects(x,bg,connected)
        return
    for color in np.unique(x[x!=bg]):
        yield from _objects(x==color,False,connected)


def _pieces(x,bg,connected,mono,same):
    """Compare objects by geometry, palette, multiplicity and boundary."""
    parts=list(_components(x,bg,connected,mono))
    if not parts or len(parts)>80:return
    h,w=x.shape
    labels=np.zeros_like(x)
    descriptors=[]
    tiles=[]
    for i,pts in enumerate(parts,1):
        idx=tuple(zip(*pts))
        labels[idx]=i
        top,left=map(min,idx)
        bottom,right=map(max,idx)
        colors=x[idx]
        view=x[top:bottom+1,left:right+1]
        mask=labels[top:bottom+1,left:right+1]==i
        tile=np.where(mask,view,bg)
        tiles.append(tile)
        height,width=tile.shape
        signature=min((v.shape,v.tobytes()) for v in _views(mask))
        descriptors.append(dict(size=len(pts),height=height,width=width,
            perimeter=height+width,area=height*width,full=int(mask.all()),
            square=int(height==width),wide=int(width>height),palette=len(set(colors)),
            boundary=int(top==0 or left==0 or bottom==h-1 or right==w-1),
            top=top,left=left,bottom=bottom,right=right,shape=signature,
            color=int(np.bincount(colors).argmax()),signature=(mask.shape,mask.tobytes())))
    for key in descriptors[0]:
        values=[d[key] for d in descriptors]
        counts=Counter(values)
        if key in ('color','shape','signature'):
            values=[counts[v] for v in values]
        if len(set(values))>1:
            for mode,fn in [('min',min),('max',max)]:
                extremum=fn(values)
                indices=[i for i,v in enumerate(values) if v==extremum]
                if len(indices)==1:
                    i=indices[0]
                    yield (key,mode,'tile'),tiles[i]
                    yield (key,mode,'region'),_crop(x,labels==i+1)
                    z=tiles[i]
                    if min(z.shape)>2:yield (key,mode,'interior'),z[1:-1,1:-1]
                if same:
                    selected=np.array([False]+[v==extremum for v in values])[labels]
                    yield (key,mode,'isolate'),np.where(selected,x,bg)
                    yield (key,mode,'highlight'),np.where(selected,-1,x)
        if same:
            yield (key,'property'),np.where(labels,np.array([0]+[-1-v for v in values])[labels],bg)
    if not same:return
    filled=x.copy()
    outlined=x.copy()
    gravity=[np.full_like(x,bg) for _ in range(4)]
    for i,(d,tile) in enumerate(zip(descriptors,tiles),1):
        a,b,c,e=d['top'],d['bottom']+1,d['left'],d['right']+1
        ink=d['color']
        filled[a:b,c:e]=ink
        outlined[[a,b-1],c:e]=ink
        outlined[a:b,[c,e-1]]=ink
        for j,(r,col) in enumerate(((0,c),(h-b+a,c),(a,0),(a,w-e+c))):
            target=gravity[j][r:r+b-a,col:col+e-c]
            target[tile!=bg]=tile[tile!=bg]
    yield 'box',filled
    yield 'outline',outlined
    yield 'new-box',np.where(filled!=x,-1,x)
    for i,z in enumerate(gravity):yield ('slide',i),z


def _paths(x,bg):
    """Dynamic scans along lines. A ray carries the most recent visible ink."""
    h,w=x.shape
    blank=x==bg
    empty=np.full_like(x,bg)
    left,right,up,down,ul,dr,ur,dl=[empty.copy() for _ in range(8)]
    for v,out in ((x,left),(x[:,::-1],right[:,::-1]),(x.T,up.T),(x.T[:,::-1],down.T[:,::-1])):
        for i in range(1,v.shape[1]):
            out[:,i]=np.where(v[:,i-1]!=bg,v[:,i-1],out[:,i-1])
    for v,out in ((x,ul),(x[::-1,::-1],dr[::-1,::-1]),(x[:,::-1],ur[:,::-1]),(x[::-1],dl[::-1])):
        for i in range(1,h):
            out[i,1:]=np.where(v[i-1,:-1]!=bg,v[i-1,:-1],out[i-1,:-1])
    axes=[(left,right),(up,down),(ul,dr),(ur,dl)]
    for i,ray in enumerate(sum(axes,())):
        yield ('ray',i),np.where(blank,ray,x)
        yield ('trail',i),np.where(blank & (ray!=bg),-1,x)
    for kind,subset in [('horizontal',axes[:1]),('vertical',axes[1:2]),('plus',axes[:2]),
                        ('diagonal',axes[2:]),('all',axes)]:
        for join in ('same','between','extend'):
            result=x.copy()
            count=np.zeros_like(x)
            for a,b in subset:
                ink=np.where(a!=bg,a,b)
                valid=(ink!=bg) if join=='extend' else (a!=bg)&(b!=bg)
                if join=='same':valid&=a==b
                count+=valid
                result[blank&valid]=ink[blank&valid]
            yield (kind,join,'ink'),result
            yield (kind,join,'new'),np.where(blank&(count>0),-1,x)
            if len(subset)>1:
                yield (kind,join,'intersect'),np.where(blank&(count>1),-1,result)
                yield (kind,join,'cross'),np.where(blank&(count>1),-1,x)
    for group,indices in [('horizontal-vertical',(1,4)),('rotation',(2,4,6)),('diagonal',(3,7)),('all',range(1,8))]:
        orientations=list(_views(x))
        complete=x.copy()
        for i in indices:
            a=orientations[i]
            if a.shape==x.shape:complete[complete==bg]=a[complete==bg]
        yield ('symmetry',group),complete
        yield ('extra',group),np.where(complete!=x,-1,x)
    padded=np.pad(x,1,constant_values=bg)
    edges=[padded[a:a+h,b:b+w] for a,b in ((0,1),(1,0),(1,2),(2,1),(0,0),(2,0),(2,2),(0,2))]
    for num in (4,8):
        shell=sum((v!=bg).astype(int) for v in edges[:num])
        yield ('outline',num),np.where(blank&(shell>0),-1,x)
        yield ('degree',num),np.where(blank,x,-1-shell)
        yield ('border',num),np.where(~blank&(shell<num),-1,x)
        grown=x.copy()
        for neighbor in edges[:num]:grown[(grown==bg)&(neighbor!=bg)]=neighbor[(grown==bg)&(neighbor!=bg)]
        yield ('dilate',num),grown


def _periodic(x,hole):
    """Repair missing cells via the shortest consistent repeating pattern."""
    h,w=x.shape
    rows,cols=np.indices(x.shape)
    valid=x!=hole
    if not valid.any() or valid.all():return
    for a,b in sorted(((a,b) for a in range(1,h+1) for b in range(1,w+1)
                        if a*b<=valid.sum()),key=lambda t:t[0]*t[1]):
        indices=rows%a*b+cols%b
        palette=np.full(a*b,-1)
        palette[indices[valid]]=x[valid]
        if (palette<0).any():continue
        completed=palette[indices]
        if np.array_equal(completed[valid],x[valid]):
            yield 'periodic',completed
            yield 'periodic-patch',_crop(completed,~valid)
            return



def _broadcast(x,bg):
    """Use the bounding box of one color as a reusable shape template."""
    colors=sorted(np.unique(x[x!=bg]),key=lambda c:-np.count_nonzero(x==c))
    if len(colors)<2:return
    for rank,color in [('common',colors[0]),('rare',colors[-1])]:
        mask=x==color
        stencil=_crop(mask,mask)
        a,b=stencil.shape
        if not 1<stencil.size<=100:continue
        markers=np.argwhere((x!=color)&(x!=bg))
        if len(markers)>64:continue
        for preserve in (False,True):
            for align,(i,j) in enumerate(((a//2,b//2),(0,0),(a-1,b-1))):
                for tint in ('marker','template'):
                    out=x.copy() if preserve else np.full_like(x,bg)
                    sy,sx=np.nonzero(stencil)
                    for r,c in markers:
                        y,xs=sy+r-i,sx+c-j
                        ok=(y>=0)&(y<x.shape[0])&(xs>=0)&(xs<x.shape[1])
                        out[y[ok],xs[ok]]=x[r,c] if tint=='marker' else color
                    yield (rank,preserve,align,tint),out


def _mirrors(x,bg):
    """Complete a reflected shape around an internal axis or edge."""
    h,w=x.shape
    for direction,a in enumerate([x,x.T]):
        for color in np.unique(a[a!=bg]):
            idx=np.flatnonzero((a==color).all(axis=1))
            if len(idx)!=1:continue
            axis=idx[0]
            mirrored=2*axis-np.arange(len(a))
            valid=(mirrored>=0)&(mirrored<len(a))
            out=a.copy()
            out[valid]=np.where(a[valid]==bg,a[mirrored[valid]],a[valid])
            yield ('divider',direction,int(color)),out if not direction else out.T
        for count,reverse in enumerate([False,True]):
            source=a[::-1] if reverse else a
            for offset in (0,1):
                pattern=np.r_[source,source[::-1][offset:]]
                if len(pattern)>30:continue
                if reverse:pattern=pattern[::-1]
                yield ('unfold',direction,count,offset),pattern.T if direction else pattern
    for ink in np.unique(x):
        damaged=x==ink
        for k,v in enumerate(_views(x)):
            if k==0 or x.shape!=v.shape:continue
            repair=np.where(damaged,v,x)
            yield ('repair',k,int(ink)),repair
            yield ('recover',k,int(ink)),_crop(repair,damaged)


def _advanced(x,same,shape):
    counts=np.bincount(x.ravel(),minlength=10)
    palette=np.flatnonzero(counts)
    common=counts.argmax()
    for order,colors in [('descending',sorted(palette,key=lambda c:-counts[c])),
                         ('ascending',sorted(palette,key=lambda c:counts[c])),
                         ('scan',list(dict.fromkeys(x.flat)))]:
        for remove in [None,0,common]:
            ink=[v for v in colors if v!=remove]
            if not ink:continue
            key=('palette',order,'all' if remove is None else 'black' if remove==0 else 'mode')
            yield (key,'colors'),np.array([ink])
            yield (key,'first'),np.array([[ink[0]]])
            yield (key,'last'),np.array([[ink[-1]]])
            if max(counts[ink])<=30:
                yield (key,'histogram'),np.array([[v if n<counts[v] else 0 for n in range(max(counts[ink]))] for v in ink])
            if same:
                lookup=np.arange(10)
                lookup[ink]=ink[::-1]
                yield (key,'invert'),lookup[x]
    if shape:
        oh,ow=shape
        if x.shape[0]%oh==0 and x.shape[1]%ow==0 and (oh,ow)!=x.shape:
            blocks=x.reshape(oh,x.shape[0]//oh,ow,x.shape[1]//ow).transpose(0,2,1,3).reshape(oh,ow,-1)
            for name,fn in [('min',np.min),('max',np.max)]:
                yield ('reduce',name),fn(blocks,axis=2)
            yield ('reduce','count'),-1-(blocks!=0).sum(2)
            yield ('reduce','majority'),np.apply_along_axis(lambda a:np.bincount(a).argmax(),2,blocks)
    for mode,bg in [('black',0),('mode',common)]:
        if not (x!=bg).any():continue
        for key,p in _panes(x,bg):yield (mode,key),p
        for key,p in _mirrors(x,bg):yield (mode,'mirrors',key),p
        if same:
            for key,p in _broadcast(x,bg):yield (mode,'stamps',key),p
        for connected in (False,True):
            for mono in (False,True):
                for key,p in _pieces(x,bg,connected,mono,same):
                    yield (mode,connected,mono,key),p
        if same:
            for key,p in _paths(x,bg):yield (mode,key),p
        for rank,ink in enumerate(sorted((v for v in palette if v!=bg),key=lambda v:-counts[v])):
            mask=x==ink
            yield (mode,'color',rank),_crop(x,mask)
            yield (mode,'clean',rank),_crop(np.where(mask,ink,bg),mask)
            yield (mode,'remove',rank),_crop(x,~mask) if (~mask).any() else x
            if same:
                yield (mode,'erase',rank),np.where(mask,bg,x)
                yield (mode,'fill',rank),np.where(x==bg,ink,x)
            if rank==0 or rank==len(palette)-2:
                for key,p in _periodic(x,ink):yield (mode,key,'main' if rank==0 else 'rare'),p
        for key,p in _periodic(x,bg):yield (mode,key),p


def _search(pairs,test,parts,deadline):
    fits=None
    for x,y in pairs:
        surviving={}
        for key,piece in parts(x):
            if time.monotonic()>deadline:return
            if piece.size!=y.size:continue
            if fits is not None and key not in available:continue
            for i,view in enumerate(_views(piece)):
                rule=key,i
                if view.shape!=y.shape or fits is not None and rule not in fits:continue
                colors=_mapping(view,y)
                if colors is None:continue
                prior=fits[rule] if fits is not None else {}
                if all(prior.get(a,b)==b for a,b in colors.items()):
                    surviving[rule]={**prior,**colors}
        fits=surviving
        if not fits:return
        available={key for key,i in fits}
    pieces={}
    for key,piece in parts(test):
        if time.monotonic()>deadline:return
        if key in available:pieces[key]=piece
    for (key,i),color in sorted(fits.items(),key=lambda item:sum(k!=v for k,v in item[1].items())):
        if key not in pieces:continue
        view=list(_views(pieces[key]))[i]
        if max(view.shape)>30:continue
        result=[[color.get(int(v),int(v)) for v in row] for row in view]
        if all(0<=v<=9 for row in result for v in row):return result



def _signals(x):
    """Relational pixel properties, independent of absolute scene coordinates."""
    h,w=x.shape
    rows,cols=np.indices(x.shape)
    common=np.bincount(x.ravel()).argmax()
    fields=[x]
    for bg in (0,common):
        fg=x!=bg
        fields.append(fg)
        padded=np.pad(x,1,constant_values=bg)
        neighbors=[padded[a:a+h,b:b+w] for a,b in ((0,1),(1,0),(1,2),(2,1),(0,0),(2,2),(2,0),(0,2))]
        for count in (4,8):
            fields.extend([sum((n!=bg).astype(int) for n in neighbors[:count]),
                           sum((n==x).astype(int) for n in neighbors[:count])])
        for a in (x,x.T):
            mask=a!=bg
            left=np.cumsum(mask,axis=1)-mask
            right=np.cumsum(mask[:,::-1],axis=1)[:,::-1]-mask
            lines=[left>0,right>0,(left>0)&(right>0),left,right,left+right]
            for z in (a,a[:,::-1]):
                prev=np.maximum.accumulate(np.where(z!=bg,np.arange(z.shape[1]),-1),axis=1)
                prev=np.pad(prev[:,:-1],((0,0),(1,0)),constant_values=-1)
                ray=np.where(prev<0,bg,np.take_along_axis(z,prev,axis=1))
                lines.append(ray if z is a else ray[:,::-1])
            lines.append((lines[-1]==lines[-2])&(lines[-1]!=bg))
            fields.extend(v if a is x else v.T for v in lines)
        for connected in (False,True):
            size=np.zeros_like(x)
            border=np.zeros_like(x)
            for points in _objects(x,bg,connected):
                idx=tuple(zip(*points))
                size[idx]=len(points)
                border[idx]=int(any(not r or not c or r==h-1 or c==w-1 for r,c in points))
            fields.extend([border,size,size==1])
    fields.extend([np.bincount(x.ravel())[x],rows%2,cols%2,(rows+cols)%2,
                   (rows==0)|(cols==0)|(rows==h-1)|(cols==w-1)])
    fields.extend(neighbors)
    return np.stack(fields).reshape(len(fields),-1).astype(np.int32)


def _induce(pairs,test,deadline):
    """Induce a small categorical decision tree with whole-scene validation.

    A leaf may leave a pixel unchanged. Every withheld demonstration must
    reproduce exactly and every inferred tree must agree on the query.
    """
    if len(pairs)<3 or not all(x.shape==y.shape for x,y in pairs):return
    inputs=[_signals(x) for x,y in pairs]
    query=_signals(test)
    def grow(features,labels,depth):
        if time.monotonic()>=deadline:return
        if (labels==labels[0]).all():return int(labels[0])
        if depth==0:return
        # Weighted Gini impurity. Prefer low-cardinality properties.
        best=float('inf')
        selected=None
        for i,row in enumerate(features):
            if i%15==0 and time.monotonic()>=deadline:return
            if row.min()==row.max() or row.max()>60:continue
            table=np.bincount(row*11+labels,minlength=(int(row.max())+1)*11).reshape(-1,11)
            groups=table[table.sum(1)>0]
            if len(groups)>10:continue
            loss=len(labels)-((groups**2).sum(1)/groups.sum(1)).sum()+.15*len(groups)
            if loss<best:
                best=loss
                selected=i
                if loss<=.30001:break
        if selected is None:return
        tree={}
        row=features[selected]
        for value in np.unique(row):
            mask=row==value
            child=grow(features[:,mask],labels[mask],depth-1)
            if child is None:return
            tree[value]=child
        return selected,tree
    def apply(tree,matrix):
        if isinstance(tree,int):return np.full(matrix.shape[1],tree)
        i,branches=tree
        pred=np.full(matrix.shape[1],-1)
        for value,branch in branches.items():
            mask=matrix[i]==value
            if mask.any():pred[mask]=apply(branch,matrix[:,mask])
        return pred
    for changed in (True,False):
        labels=[np.where(x==y,10,y).ravel() if changed else y.ravel() for x,y in pairs]
        consensus=None
        for j,(_,expected) in enumerate(pairs):
            if time.monotonic()>=deadline:return
            tree=grow(np.concatenate(inputs[:j]+inputs[j+1:],axis=1),
                      np.concatenate(labels[:j]+labels[j+1:]),4)
            if tree is None:break
            trial=apply(tree,inputs[j])
            if not np.array_equal(np.where(trial==10,inputs[j][0],trial),expected.ravel()):break
            guess=apply(tree,query)
            guess=np.where(guess==10,query[0],guess)
            if (guess<0).any() or consensus is not None and not np.array_equal(guess,consensus):break
            consensus=guess
        else:return consensus.reshape(test.shape).tolist()


def solve(train,test_input):
    """Return one supported grid prediction or None if no consistent rule fits."""
    if type(train) is not list or not 1<=len(train)<=12:
        raise ValueError("Provide 1–12 input/output examples.")
    if not all(type(p) is dict and set(p)=={'input','output'} for p in train):
        raise ValueError("Each example must contain input and output.")
    pairs=[(_grid(p['input']),_grid(p['output'])) for p in train]
    test=_grid(test_input)
    deadline=time.monotonic()+2
    prediction=_mosaic(pairs,test)
    if prediction is not None:return prediction.tolist()
    # A rule is a common extraction, orientation and consistent palette map.
    # Prefer unchanged colors, then simpler candidates in enumeration order.
    answer=_search(pairs,test,_parts,deadline)
    if answer is not None:return answer
    same=all(x.shape==y.shape for x,y in pairs)
    shape=pairs[0][1].shape if len({y.shape for x,y in pairs})==1 else None
    answer=_search(pairs,test,lambda x:_advanced(x,same,shape),deadline)
    if answer is not None:return answer
    if time.monotonic()<deadline:
        decision=_induce(pairs,test,deadline)
        if decision is not None:return decision
    if time.monotonic()<deadline:return _local_rules(pairs,test)


if __name__=='__main__':
    import json,sys
    data=json.load(sys.stdin)
    print(json.dumps(solve(data['train'],data['test_input'])))
