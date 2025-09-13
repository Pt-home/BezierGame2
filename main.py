#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bézier Pen Trainer
"""

import os, sys, math, random, re, tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import ttk

# ---------- Math helpers ----------
def dist2(a, b): dx, dy = a[0]-b[0], a[1]-b[1]; return dx*dx + dy*dy
def dist(a, b): return math.hypot(a[0]-b[0], a[1]-b[1])
def lerp(a, b, t): return (a[0] + (b[0]-a[0])*t, a[1] + (b[1]-a[1])*t)

def snap_angle(dx, dy, steps=8):
    ang = math.atan2(dy, dx); step = 2*math.pi/steps
    ang_s = round(ang/step)*step; r = math.hypot(dx, dy)
    return (math.cos(ang_s)*r, math.sin(ang_s)*r)

def vsub(a, b): return (a[0]-b[0], a[1]-b[1])
def vadd(a, b): return (a[0]+b[0], a[1]+b[1])
def vscale(v, s): return (v[0]*s, v[1]*s)
def vlen(v): return math.hypot(v[0], v[1])
def vnorm(v):
    L = vlen(v)
    return (0.0, 0.0) if L == 0 else (v[0]/L, v[1]/L)

def angle_between(v1, v2):
    x1,y1=v1; x2,y2=v2
    dot=x1*x2+y1*y2; det=x1*y2-y1*x2
    return abs(math.atan2(det, dot))

def is_colinear_opposite(v1, v2, tol_deg=8.0):
    if vlen(v1)==0 or vlen(v2)==0: return False
    ang = angle_between(v1, v2)
    return abs(ang - math.pi) <= math.radians(tol_deg)

# ---------- Curve sampling ----------
def cubic_point(p0, p1, p2, p3, t):
    u=1-t
    return (u*u*u*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t*t*t*p3[0],
            u*u*u*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t*t*t*p3[1])

def quad_point(p0, p1, p2, t):
    u=1-t
    return (u*u*p0[0] + 2*u*t*p1[0] + t*t*p2[0],
            u*u*p0[1] + 2*u*t*p1[1] + t*t*p2[1])

def _rotate(vx, vy, c, s): return (vx*c - vy*s, vx*s + vy*c)

def _arc_center(p0, p1, rx, ry, phi, large_arc, sweep):
    c=math.cos(phi); s=math.sin(phi)
    x1p,y1p = _rotate((p0[0]-p1[0])/2, (p0[1]-p1[1])/2, c, s)
    rx=abs(rx); ry=abs(ry)
    if rx==0 or ry==0: return None
    lam=(x1p*x1p)/(rx*rx)+(y1p*y1p)/(ry*ry)
    if lam>1: k=math.sqrt(lam); rx*=k; ry*=k
    sign=-1 if large_arc==sweep else 1
    num=rx*rx*ry*ry - rx*rx*y1p*y1p - ry*ry*x1p*x1p
    den=rx*rx*y1p*y1p + ry*ry*x1p*x1p or 1e-9
    coef=sign*math.sqrt(max(0,num/den))
    cxp = coef*(rx*y1p)/ry; cyp = coef*(-ry*x1p)/rx
    cx,cy = _rotate(cxp, cyp, c, -s); cx+=(p0[0]+p1[0])/2; cy+=(p0[1]+p1[1])/2
    def _angle(u,v): return math.atan2(u[0]*v[1]-u[1]*v[0], u[0]*v[0]+u[1]*v[1])
    ux=(x1p-cxp)/rx; uy=(y1p-cyp)/ry; vx=(-x1p-cxp)/rx; vy=(-y1p-cyp)/ry
    theta1=_angle((1,0),(ux,uy)); delta=_angle((ux,uy),(vx,vy))
    if (not sweep and delta>0): delta-=2*math.pi
    if (sweep and delta<0): delta+=2*math.pi
    return (cx,cy,rx,ry,phi,theta1,delta)

def arc_to_points(p0, rx, ry, x_axis_rotation, large_arc, sweep, p1, steps=24):
    phi=math.radians(x_axis_rotation)
    ac=_arc_center(p0,p1,rx,ry,phi,large_arc,sweep)
    if ac is None: return [p0,p1]
    cx,cy,rx,ry,phi,theta1,delta=ac
    pts=[]
    for i in range(steps+1):
        t=i/steps; th=theta1+delta*t
        x= cx + rx*math.cos(th)*math.cos(phi) - ry*math.sin(th)*math.sin(phi)
        y= cy + rx*math.cos(th)*math.sin(phi) + ry*math.sin(th)*math.cos(phi)
        pts.append((x,y))
    return pts

# ---------- SVG parsing ----------
_token_re = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])|([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)|([, \t\r\n]+)|(.)", re.X)

def parse_svg_path(d):
    tokens=[]
    for m in _token_re.finditer(d):
        cmd,num,sp,other=m.groups()
        if cmd: tokens.append(cmd)
        elif num: tokens.append(float(num))
        elif sp: continue
        elif other: raise ValueError(f"Bad path char: {other}")
    i=0; out=[]; curr=(0.0,0.0); start=(0.0,0.0); last_ctrl=None
    def getn(n): nonlocal i; vals=tokens[i:i+n]; i+=n; return vals
    while i<len(tokens):
        t=tokens[i]; i+=1; rel=t.islower(); cmd=t.upper()
        if cmd=='M':
            x,y=getn(2); 
            if rel: x+=curr[0]; y+=curr[1]
            curr=(x,y); start=curr; out.append(('M',curr))
            while i<len(tokens) and isinstance(tokens[i],float):
                x,y=getn(2); 
                if rel: x+=curr[0]; y+=curr[1]
                out.append(('L',(curr,(x,y)))); curr=(x,y); last_ctrl=None
        elif cmd=='L':
            while i<len(tokens) and isinstance(tokens[i],float):
                x,y=getn(2); 
                if rel: x+=curr[0]; y+=curr[1]
                out.append(('L',(curr,(x,y)))); curr=(x,y); last_ctrl=None
        elif cmd=='H':
            while i<len(tokens) and isinstance(tokens[i],float):
                x=getn(1)[0]; 
                if rel: x+=curr[0]
                p2=(x,curr[1]); out.append(('L',(curr,p2))); curr=p2; last_ctrl=None
        elif cmd=='V':
            while i<len(tokens) and isinstance(tokens[i],float):
                y=getn(1)[0]; 
                if rel: y+=curr[1]
                p2=(curr[0],y); out.append(('L',(curr,p2))); curr=p2; last_ctrl=None
        elif cmd=='C':
            while i<len(tokens) and isinstance(tokens[i],float):
                x1,y1,x2,y2,x,y=getn(6)
                if rel: x1+=curr[0]; y1+=curr[1]; x2+=curr[0]; y2+=curr[1]; x+=curr[0]; y+=curr[1]
                out.append(('C',(curr,(x1,y1),(x2,y2),(x,y)))); curr=(x,y); last_ctrl=(x2,y2)
        elif cmd=='S':
            while i<len(tokens) and isinstance(tokens[i],float):
                x2,y2,x,y=getn(4)
                if rel: x2+=curr[0]; y2+=curr[1]; x+=curr[0]; y+=curr[1]
                x1,y1=curr
                if last_ctrl: x1=2*curr[0]-last_ctrl[0]; y1=2*curr[1]-last_ctrl[1]
                out.append(('C',(curr,(x1,y1),(x2,y2),(x,y)))); curr=(x,y); last_ctrl=(x2,y2)
        elif cmd=='Q':
            while i<len(tokens) and isinstance(tokens[i],float):
                x1,y1,x,y=getn(4)
                if rel: x1+=curr[0]; y1+=curr[1]; x+=curr[0]; y+=curr[1]
                out.append(('Q',(curr,(x1,y1),(x,y)))); curr=(x,y); last_ctrl=(x1,y1)
        elif cmd=='T':
            while i<len(tokens) and isinstance(tokens[i],float):
                x,y=getn(2)
                if rel: x+=curr[0]; y+=curr[1]
                x1,y1=curr
                if last_ctrl: x1=2*curr[0]-last_ctrl[0]; y1=2*curr[1]-last_ctrl[1]
                out.append(('Q',(curr,(x1,y1),(x,y)))); curr=(x,y); last_ctrl=(x1,y1)
        elif cmd=='A':
            while i<len(tokens) and isinstance(tokens[i],float):
                rx,ry,rot,laf,swf,x,y=getn(7)
                laf=bool(int(laf)); swf=bool(int(swf))
                if rel: x+=curr[0]; y+=curr[1]
                out.append(('A',(curr,rx,ry,rot,laf,swf,(x,y)))); curr=(x,y); last_ctrl=None
        elif cmd=='Z':
            out.append(('Z',(curr,start))); curr=start; last_ctrl=None
        else:
            raise ValueError(f"Unsupported cmd {cmd}")
    return out

# keep subpaths separate
def sample_svg_path_paths(segments, sc=48, sl=16, sa=36):
    paths=[]; cur=[]
    for t,data in segments:
        if t=='M':
            if cur: paths.append(cur); cur=[]
            cur.append(data)
        elif t=='L':
            p0,p1=data
            for i in range(1,sl+1): cur.append(lerp(p0,p1,i/sl))
        elif t=='C':
            p0,c1,c2,p3=data
            for i in range(1,sc+1): cur.append(cubic_point(p0,c1,c2,p3,i/sc))
        elif t=='Q':
            p0,c1,p2=data
            for i in range(1,sc+1): cur.append(quad_point(p0,c1,p2,i/sc))
        elif t=='A':
            p0,rx,ry,rot,laf,swf,p1=data
            arc=arc_to_points(p0,rx,ry,rot,laf,swf,p1,steps=sa)
            cur.extend(arc[1:])
        elif t=='Z':
            p0,p1=data
            for i in range(1,sl+1): cur.append(lerp(p0,p1,i/sl))
            if cur: paths.append(cur); cur=[]
    if cur: paths.append(cur)
    return paths

def flatten(paths): return [p for path in paths for p in path]
def bbox_paths(paths):
    pts=flatten(paths)
    if not pts: return (0,0,0,0)
    xs=[p[0] for p in pts]; ys=[p[1] for p in pts]
    return (min(xs),min(ys),max(xs),max(ys))

def transform_paths(paths, s=1.0, dx=0.0, dy=0.0):
    return [[(p[0]*s+dx, p[1]*s+dy) for p in path] for path in paths]



# ---------- Model ----------
class Anchor:
    def __init__(self, p):
        self.p=p; self.h_in=p; self.h_out=p
        self.broken=False  # True=corner (independent handles)

class PenPath:
    def __init__(self):
        self.anchors=[]; self.closed=False
    def as_cubics(self):
        segs=[]; n=len(self.anchors)
        if n<2: return segs
        for i in range(n - (0 if self.closed else 1)):
            a0=self.anchors[i % n]; a1=self.anchors[(i+1) % n]
            segs.append(('C',(a0.p,a0.h_out,a1.h_in,a1.p)))
        return segs
    def sample(self, steps=48):
        pts=[]
        for _,(p0,c1,c2,p3) in self.as_cubics():
            for i in range(1,steps+1): pts.append(cubic_point(p0,c1,c2,p3,i/steps))
        return pts

# ---------- App ----------
class TrainerApp:
    BASE_FIT_W=960; BASE_FIT_H=640; CANVAS_SCALE=1.5
    W=int(BASE_FIT_W*CANVAS_SCALE); H=int(BASE_FIT_H*CANVAS_SCALE)

    # colors
    PRESET_COLOR = "#888888"  # soft gray (looks semi-transparent on dark bg)
    PRESET_WIDTH = 12

    # ordered sequence (tutorial → stages 1..10)
    SEQUENCE = [
        "line","corner", "house","circle","heart", 
        "car","plane","paperclip","wrench","cloud","profile","duck","cap","letter_s","flag","spiral"
    ]

    def __init__(self, root):
        self.root=root; root.title("Bézier Pen Trainer — Tkinter")
        self.frame=ttk.Frame(root); self.frame.pack(fill="both", expand=True)

        self.canvas=tk.Canvas(self.frame,width=self.W,height=self.H,bg='#111111',highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)

        self.sidebar=ttk.Frame(self.frame,width=300,padding=(10,10)); self.sidebar.pack(side="right", fill="y")

        ttk.Label(self.sidebar,text="Bézier Trainer",font=("Segoe UI",13,"bold")).pack(anchor="w",pady=(0,6))
        self.info_lbl=ttk.Label(self.sidebar,
            text="Pen: drag sets OUT; IN mirrors.\n"
                 "Alt mid-drag → freeze opposite & corner.\n"
                 "Edit: drag nodes/handles.\n"
                 "Auto-smooth only when colinear.\n"
                 "Shift=snap.\n"
                 "Re-click start to close (drag START.in).\n"
                 "Score to compare.",
            justify="left", wraplength=260)
        self.info_lbl.pack(anchor="w",pady=(0,10))

        ttk.Separator(self.sidebar).pack(fill="x",pady=6)
        btns1=ttk.Frame(self.sidebar); btns1.pack(fill="x")
        ttk.Button(btns1,text="🎲 Random (all)",command=self.load_random_any).pack(fill="x",pady=3)
        ttk.Button(btns1,text="⏭ Next step",command=self.next_step).pack(fill="x",pady=3)
        ttk.Button(btns1,text="📂 Open SVG…",command=self.open_svg).pack(fill="x",pady=3)
        ttk.Button(btns1,text="⟲ Close path",command=lambda:self.try_close(via_button=True)).pack(fill="x",pady=3)

        ttk.Separator(self.sidebar).pack(fill="x",pady=6)
        self.show_handles_var=tk.BooleanVar(value=True)
        self.edit_mode_var=tk.BooleanVar(value=False)
        self.break_mode=False; self.shift_mode=False

        ttk.Checkbutton(self.sidebar,text="Show handles",variable=self.show_handles_var,command=self.redraw).pack(anchor="w")
        ttk.Checkbutton(self.sidebar,text="Edit mode (drag nodes/handles)",variable=self.edit_mode_var).pack(anchor="w",pady=(2,6))

        ttk.Separator(self.sidebar).pack(fill="x",pady=6)
        btns2=ttk.Frame(self.sidebar); btns2.pack(fill="x")
        ttk.Button(btns2,text="↶ Undo",command=self.undo).pack(side="left",expand=True,fill="x",padx=(0,4))
        ttk.Button(btns2,text="↷ Redo",command=self.redo).pack(side="left",expand=True,fill="x",padx=(4,0))
        ttk.Button(self.sidebar,text="🧹 Clear",command=self.clear_user).pack(fill="x",pady=6)

        ttk.Separator(self.sidebar).pack(fill="x",pady=6)
        ttk.Button(self.sidebar,text="✅ Score",command=lambda:self.score_and_info(show_box=True)).pack(fill="x")

        # state
        self.user=PenPath()
        self.history=[]; self.redo_stack=[]
        self.dragging=False; self.drag_anchor_index=None
        self.drag_kind=None   # 'placing'|'anchor'|'hin'|'hout'|'closing'
        self.closed_scored=False

        # flags for "freeze opposite on Alt" during placing
        self._freeze_opposite=False
        self._frozen_handle=None

        # reference
        self.ref_segments=[]
        self.ref_paths=[]
        self._ref_norm_paths=[]
        self._shape_w=0.0; self._shape_h=0.0

        # sequence index
        self.seq_index = 0  # points to 'line' at start

        # bindings
        self.canvas.bind("<Button-1>", self.on_click)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<Alt-B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

        root.bind("<KeyPress-Shift_L>", lambda e:self._set_shift(True))
        root.bind("<KeyRelease-Shift_L>", lambda e:self._set_shift(False))
        root.bind("<KeyPress-Shift_R>", lambda e:self._set_shift(True))
        root.bind("<KeyRelease-Shift_R>", lambda e:self._set_shift(False))
        root.bind("<KeyPress-Alt_L>", lambda e:self._set_break(True))
        root.bind("<KeyRelease-Alt_L>", lambda e:self._set_break(False))
        root.bind("<KeyPress-Alt_R>", lambda e:self._set_break(True))
        root.bind("<KeyRelease-Alt_R>", lambda e:self._set_break(False))
        root.bind("<Control-z>", lambda e:self.undo())
        root.bind("<Control-y>", lambda e:self.redo())
        root.bind("<Key-x>", lambda e:self.clear_user())
        root.bind("<Return>", lambda e:self.try_close())
        root.bind("<Key-b>", lambda e:self._toggle_break())

        # keep centered
        self.canvas.bind("<Configure>", self._on_canvas_resize)

        # start with 'line'
        self.load_builtin("line")
        self.push_history()

    # ---------- Presets (BUILTIN) ----------
    BUILTIN={
        # Tutorials
        "line":"M 100 300 L 860 300 Z",
        "corner": "M 13.229166,13.369565 H 118.92209 V 119.0625",
        "house":"m 110.21948,66.13169 v 42.68818 H 24.843122 V 66.13169 L 67.531301,23.44351 Z",
        "circle":"M 150 210 C 150 149.248677522 199.248677522 100 260 100 C 320.751322478 100 370 149.248677522 370 210 C 370 270.751322478 320.751322478 320 260 320 C 199.248677522 320 150 270.751322478 150 210 Z",
        "heart":"m 122.81599,39.756519 c 0,31.160942 -50.649779,47.369356 -56.859256,83.409381 C 61.146868,87.125878 9.097472,70.917463 9.0974731,39.756519 9.0974731,8.5955757 50.474824,0.87475568 65.781782,36.739826 74.977514,0.47144266 122.81599,8.5955776 122.81599,39.756519 Z",

        
        "car": "M 59.622201 41.16803 C 34.609653 40.546461 18.879766 56.769779 14.226005 70.761572 L 10.51512 70.761572 L 10.51512 77.442301 L 18.179252 77.442301 A 10.639011 10.144174 0 0 0 28.729513 86.396277 A 10.639011 10.144174 0 0 0 39.279256 77.442301 L 88.412174 77.442301 A 10.639011 10.144174 0 0 0 98.967603 86.472758 A 10.639011 10.144174 0 0 0 109.52303 77.442301 L 123.33821 77.442301 L 123.33821 70.761572 L 119.08317 70.761572 C 116.28956 60.351761 106.87736 53.596825 84.617057 53.937276 L 79.916052 45.030326 C 72.599379 42.512584 65.825616 41.322186 59.622201 41.16803 z ",
        "plane": "m 45.035494,46.239038 -7.413162,3.631464 13.440701,17.148663 -16.484782,5.632731 -14.450723,-8.504907 -7.887448,3.762044 c 0,0 10.079374,11.735633 12.706201,14.367599 2.626826,2.631965 9.455727,4.671498 12.986804,3.464904 L 109.21297,61.384884 c 3.53108,-1.206594 12.91337,-7.587624 11.70678,-11.118702 -1.2066,-3.531077 -12.53202,-2.835433 -16.0631,-1.628841 L 75.971073,58.50754 Z",
        "paperclip": "M 29.431112,75.837696 75.606676,29.400016 C 81.607927,23.24152 91.896943,23.108468 98.173871,29.225127 104.4508,35.341787 103.53006,45.52749 97.759622,51.44912 91.989189,57.37075 59.083935,90.419739 51.359289,98.591348 41.734316,108.77324 26.044945,93.7662 35.96305,83.588221 L 82.011109,36.333609 c 4.500941,-4.618875 13.820827,1.692318 7.934985,7.732381 -5.885842,6.040063 -45.71393,45.963948 -45.71393,45.963948",
        "wrench": "M 103.20303,12.096812 C 86.572515,9.1377213 67.992373,13.293488 59.938108,32.637371 51.883836,51.981253 70.318346,54.772946 49.638491,67.923899 8.0842067,94.803966 5.0282511,104.64076 15.361533,115.49049 c 10.333236,10.84979 20.415026,8.00742 48.753932,-32.566007 13.877097,-20.199753 16.011724,-1.678355 35.629453,-9.04055 19.617732,-7.362191 24.431342,-25.782389 22.064752,-42.5075 0,0 -14.26917,14.046587 -22.6799,21.888238 C 89.982385,51.675067 82.660933,43.806331 80.523121,33.98505 88.658533,25.858123 103.20303,12.096812 103.20303,12.096812 Z",
        "cloud": "m 53.495442,27.285156 c -20.350429,-1e-6 -30.923426,19.083947 -29.326892,33.087902 -8.705192,0.237376 -15.5695918,7.751854 -15.5695918,17.939053 0,10.187199 7.4121468,17.599346 16.6191408,17.599346 h 79.871091 c 9.207,0 19.58238,-7.503857 18.20664,-17.776692 -1.19172,-8.89883 -8.11076,-13.48189 -16.43775,-14.403772 C 104.49217,48.501484 90.28603,41.42158 79.280431,42.877486 74.073627,33.255982 64.205624,27.288744 53.495442,27.285156 Z",
        "profile": "m 36.049479,13.394531 c 21.575993,-17.1878509 61.350259,7.689453 62.590493,-5.8704426 5.208988,0.4960938 7.358728,10.8313806 1.488278,16.9498696 3.22461,8.516276 6.69727,18.024739 7.028,22.324218 0.33073,4.29948 -3.14193,5.539714 -1.98438,7.358724 1.15756,1.819011 10.25261,12.898438 9.26042,15.296224 -0.99219,2.397787 -5.53971,2.315104 -6.86263,3.803385 -1.32292,1.488282 0.82682,4.134115 0.82682,5.622396 0,1.488281 -2.39778,1.322917 -2.39778,2.563151 0,1.240235 2.48047,1.653646 1.24023,3.141927 -1.24023,1.488282 -2.97656,4.134115 -2.39779,5.953125 0.57878,1.819011 2.96336,11.013542 -10.831376,9.921872 -11.492838,-0.909502 -13.394531,1.07487 -14.717447,3.14193 -0.8035,1.25547 -1.488279,4.54753 1.570966,10.91406 3.22296,6.70724 -48.534504,14.38672 -47.790364,-4.05143 C 33.817057,92.025389 38.729925,88.584555 28.608073,76.89453 16.867188,63.334635 14.473486,30.582382 36.049479,13.394531 Z",       
        "duck": "m 8.0681988,76.355563 16.0194672,23.269152 79.161894,0.23386 C 106.75747,81.61743 89.217909,54.957297 89.217909,54.957297 c 4.911077,-0.11693 11.225321,-2.45554 13.914711,-6.080383 4.09257,0.584653 14.73324,2.455538 18.8258,-5.612661 C 108.35303,45.429895 102.1665,37.864369 97.636898,30.635771 93.107293,23.407173 56.126598,23.503014 81.032779,72.73072 65.831825,56.24353 38.119316,54.021852 8.0681988,76.355563 Z",
        "cap": "M 33.015979,81.13856 7.7482921,89.340634 C 2.721213,65.660447 15.421203,33.910474 39.498263,29.677146 c -0.79375,-4.762497 6.879163,-5.688537 7.805203,-1.322915 23.018729,-2.778123 38.099966,5.688538 49.212456,37.835383 11.244778,6.217703 13.502658,6.94351 22.754148,12.69999 5.95312,3.704162 8.73125,22.092686 -20.10831,1.322915 C 95.060713,77.037521 74.296464,98.224328 62.656027,98.20417 51.01559,98.184013 39.101387,88.811467 33.015979,81.13856 Z",
        "letter_s": "m 61.108062,123.9807 c -9.55492,0.13218 -19.305825,-2.12173 -27.286699,-7.38867 -1.420403,1.78011 -2.840806,3.56022 -4.26121,5.34032 h -5.980645 l 7.32629,-35.553392 h 6.055404 c 0.505844,10.12717 3.02579,21.525962 12.040724,27.707512 7.379539,4.7869 17.184397,4.83633 25.387741,2.20251 8.890623,-2.8521 14.411577,-11.8908 14.005093,-20.838785 C 88.693224,87.934202 83.606482,80.795175 76.359001,78.343039 66.307793,73.910141 54.328494,72.037385 46.818465,63.459398 38.065602,53.745773 39.883264,38.17101 48.467813,28.940178 60.138136,15.738164 80.75356,12.834872 97.066694,19.109672 c 2.995606,1.152252 6.924796,3.520866 8.540076,1.724867 1.14155,-1.269274 2.27331,-3.462294 4.44193,-3.733319 1.49489,-0.186826 4.46229,-0.05586 3.59692,2.05352 l -7.30893,33.353394 h -6.0554 c -0.71925,-8.35993 -0.735106,-17.738906 -6.459561,-24.550406 -5.94043,-6.683145 -16.49575,-7.627909 -24.602415,-4.748224 -9.24843,3.653341 -14.624887,14.195885 -12.129498,23.629107 1.182954,6.700627 7.622833,10.355843 13.549902,12.600971 10.046831,3.792618 21.184418,6.789837 28.370687,15.234556 7.397455,8.559014 5.587385,21.51404 0.04934,30.538262 -7.751955,12.57643 -23.34071,18.97866 -37.951696,18.7683 z",
        "flag": "M 9.5732171,128.78292 V 76.870726 c 0,-25.150231 113.5312729,34.506484 113.5312729,3.848517 V 64.983071 C 116.4765,94.91599 20.47735,38.471059 9.5732171,61.134553 c 0,0 0,-10.03466 0,-15.05199 0,-25.150232 113.5312729,34.50647 113.5312729,3.848517 V 34.194908 C 116.4765,64.127827 20.47735,7.6828955 9.5732171,30.34639 V 14.610217 c 0,-25.15023 106.9032829,33.781438 113.5312729,3.848517",
        "spiral":"m 56.594318,55.658878 c -2e-6,4.473229 -6.029824,2.20693 -7.4348,-4e-6 C 45.35212,49.678219 50.834017,42.622838 56.594327,40.789278 66.898171,37.509469 76.813766,45.833753 78.898719,55.658892 81.958471,70.077677 70.469198,83.189829 56.594301,85.398079 38.101246,88.341329 21.702375,73.58218 19.420318,55.658856 16.548581,33.104182 34.622249,13.381376 56.594345,11.050077 83.205497,8.2265625 106.27141,29.637651 108.63792,55.658909 111.42676,86.324061 86.664979,112.74435 56.594283,115.13728",
    }

    def load_builtin(self,name):
        d=self.BUILTIN.get(name)
        if not d:
            # fallback to first sequence item
            name=self.SEQUENCE[0]; d=self.BUILTIN[name]
        segs=parse_svg_path(d)
        self.set_reference(segs)
        # sync sequence index if this key is in sequence
        if name in self.SEQUENCE:
            self.seq_index = self.SEQUENCE.index(name)

    def open_svg(self):
        path=filedialog.askopenfilename(title="Open SVG",filetypes=[("SVG files","*.svg")])
        if not path: return
        try:
            d=self._extract_first_path_d(path)
        except Exception as e:
            messagebox.showerror("SVG error", f"Cannot read path from {os.path.basename(path)}:\n{e}"); return
        segs=parse_svg_path(d); self.set_reference(segs)
        # do not change seq_index when opening arbitrary SVG

    def load_random_any(self):
        # collect builtins + external svg files
        choices=[]
        # builtin keys
        for k in self.BUILTIN.keys():
            choices.append(("builtin", k))
        # external files
        folder=os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])),"presets")
        if os.path.isdir(folder):
            for fn in os.listdir(folder):
                if fn.lower().endswith(".svg"):
                    choices.append(("file", os.path.join(folder,fn)))

        if not choices:
            self.load_builtin(random.choice(self.SEQUENCE))
            return

        kind, val = random.choice(choices)
        if kind=="builtin":
            self.load_builtin(val)
        else:
            try:
                d=self._extract_first_path_d(val); segs=parse_svg_path(d); self.set_reference(segs)
            except Exception as e:
                messagebox.showerror("SVG error", f"Cannot parse: {e}\nUsing builtin.")
                self.load_builtin(random.choice(self.SEQUENCE))

    def next_step(self):
        # advance in predefined sequence (wrap around)
        self.seq_index = (self.seq_index + 1) % len(self.SEQUENCE)
        self.load_builtin(self.SEQUENCE[self.seq_index])

    def _extract_first_path_d(self, filepath):
        with open(filepath,"r",encoding="utf-8") as f: txt=f.read()
        m=re.search(r'<path[^>]*\sd\s*=\s*["\']([^"\']+)["\']',txt,re.I)
        if not m: raise ValueError("No <path d='...'> found")
        return m.group(1)

    def set_reference(self, segments):
        paths=sample_svg_path_paths(segments, sc=48, sl=16, sa=36)
        if not paths: return
        minx,miny,maxx,maxy=bbox_paths(paths)
        pad=40
        fit_w,fit_h=self.BASE_FIT_W,self.BASE_FIT_H
        sx=(fit_w-2*pad)/(maxx-minx) if maxx>minx else 1.0
        sy=(fit_h-2*pad)/(maxy-miny) if maxy>miny else 1.0
        s=min(sx,sy)
        self._ref_norm_paths=transform_paths(paths, s, -minx*s, -miny*s)
        self._shape_w=(maxx-minx)*s; self._shape_h=(maxy-miny)*s
        self.ref_segments=segments
        # reset user and edit mode
        self.user=PenPath(); self.redo_stack.clear(); self.history.clear()
        self.push_history(); self.closed_scored=False; self.edit_mode_var.set(False)
        self._center_ref_paths()
        self.redraw()

    def _center_ref_paths(self):
        cw=self.canvas.winfo_width() or self.W
        ch=self.canvas.winfo_height() or self.H
        dx=(cw - self._shape_w)/2.0
        dy=(ch - self._shape_h)/2.0
        self.ref_paths=transform_paths(self._ref_norm_paths, 1.0, dx, dy)

    def _on_canvas_resize(self, event):
        if self._ref_norm_paths:
            self._center_ref_paths()
            self.redraw()

    # ---------- History ----------
    def snapshot(self):
        return {"closed":self.user.closed,
                "anchors":[(a.p,a.h_in,a.h_out,a.broken) for a in self.user.anchors]}
    def restore(self, data):
        self.user=PenPath(); self.user.closed=data["closed"]
        for p,hi,ho,br in data["anchors"]:
            a=Anchor(p); a.h_in=hi; a.h_out=ho; a.broken=br; self.user.anchors.append(a)
        self.redraw()
    def push_history(self):
        self.history.append(self.snapshot())
        if len(self.history)>200: self.history.pop(0)
    def undo(self):
        if len(self.history)>1:
            self.redo_stack.append(self.history.pop())
            self.restore(self.history[-1])
    def redo(self):
        if self.redo_stack:
            st=self.redo_stack.pop(); self.history.append(st); self.restore(st)

    # ---------- Helpers ----------
    def _set_break(self,v): self.break_mode=v
    def _toggle_break(self): self.break_mode=not self.break_mode
    def _set_shift(self,v): self.shift_mode=v
    def near_start(self,p,tol=14):
        return bool(self.user.anchors) and dist(p,self.user.anchors[0].p)<=tol

    def find_hit(self,p,r_anchor=10,r_handle=10):
        best=(None,None,1e9)
        for i,a in enumerate(self.user.anchors):
            da=dist(p,a.p)
            if da<best[2] and da<=r_anchor: best=('anchor',i,da)
            dhin=dist(p,a.h_in)
            if dhin<best[2] and dhin<=r_handle: best=('hin',i,dhin)
            dhout=dist(p,a.h_out)
            if dhout<best[2] and dhout<=r_handle: best=('hout',i,dhout)
        return (best[0],best[1])

    # ---------- Mouse ----------
    def on_click(self, e):
        p=(e.x,e.y)
        # reset freeze flags on every new drag
        self._freeze_opposite=False
        self._frozen_handle=None

        # Edit mode
        if self.edit_mode_var.get():
            kind,idx=self.find_hit(p)
            if kind is None: return
            self.dragging=True; self.drag_kind=kind; self.drag_anchor_index=idx
            self.redo_stack.clear(); return

        # Close by re-clicking start (preview while dragging)
        if len(self.user.anchors)>=2 and self.near_start(p) and not self.user.closed:
            self.dragging=True; self.drag_kind='closing'; self.drag_anchor_index=0
            self.redo_stack.clear()
            return

        # Start new path if previous closed
        if self.user.closed:
            self.user=PenPath(); self.closed_scored=False; self.push_history(); self.redraw()

        # Place new anchor
        a=Anchor(p); self.user.anchors.append(a)
        self.dragging=True; self.drag_anchor_index=len(self.user.anchors)-1
        self.drag_kind='placing'; self.redo_stack.clear(); self.redraw()

    def on_drag(self, e):
        if not self.dragging: return
        idx=self.drag_anchor_index; a=self.user.anchors[idx]; p=(e.x,e.y)

        if self.drag_kind=='closing':
            v=(p[0]-a.p[0], p[1]-a.p[1])
            if self.shift_mode: v=snap_angle(v[0],v[1],steps=8)
            if self.break_mode:
                a.h_in=a.p; a.broken=True
            else:
                a.h_in=vadd(a.p,v)
                vin=vsub(a.h_in,a.p); vout=vsub(a.h_out,a.p)
                if is_colinear_opposite(vin,vout,tol_deg=8):
                    L=vlen(vout); a.h_out=vadd(a.p, vscale(vnorm(vin), -L)); a.broken=False
            self.redraw(); return

        if self.edit_mode_var.get():
            if self.drag_kind=='anchor':
                dx,dy=p[0]-a.p[0], p[1]-a.p[1]
                a.p=p; a.h_in=(a.h_in[0]+dx,a.h_in[1]+dy); a.h_out=(a.h_out[0]+dx,a.h_out[1]+dy)
            else:
                v=(p[0]-a.p[0], p[1]-a.p[1])
                if self.shift_mode: v=snap_angle(v[0],v[1],steps=8)
                if self.drag_kind=='hin': a.h_in=vadd(a.p,v)
                else: a.h_out=vadd(a.p,v)
                if not self.break_mode:
                    vin=vsub(a.h_in,a.p); vout=vsub(a.h_out,a.p)
                    if is_colinear_opposite(vin,vout,tol_deg=8):
                        if self.drag_kind=='hin':
                            L=vlen(vout); a.h_out=vadd(a.p, vscale(vnorm(vin), -L))
                        else:
                            L=vlen(vin); a.h_in=vadd(a.p, vscale(vnorm(vout), -L))
                        a.broken=False
                if self.break_mode: a.broken=True
            self.redraw(); return

        # Pen placing: OUT follows drag; IN mirrors — UNLESS Alt pressed (freeze opposite).
        v=(e.x-a.p[0], e.y-a.p[1])
        if self.shift_mode: v=snap_angle(v[0],v[1],steps=8)

        if idx==0:
            a.h_out=vadd(a.p,v); a.h_in=a.p; a.broken=False
        else:
            a.h_out=vadd(a.p,v)
            if self.break_mode:
                if not self._freeze_opposite:
                    a.h_in = vadd(a.p, (-v[0], -v[1]))
                    self._frozen_handle = a.h_in
                    self._freeze_opposite = True
                else:
                    a.h_in = self._frozen_handle
                a.broken = True
            else:
                if not self._freeze_opposite:
                    a.h_in = vadd(a.p, (-v[0], -v[1])); a.broken=False
                else:
                    a.h_in = self._frozen_handle; a.broken=True

        self.redraw()

    def on_release(self, e):
        if not self.dragging: return
        if self.drag_kind=='closing' and not self.user.closed and len(self.user.anchors)>=2:
            self.user.closed=True
            self.push_history(); self.redraw()
            self.root.after_idle(lambda: self.score_and_info(show_box=True))
        else:
            self.push_history()
        self.dragging=False; self.drag_kind=None
        self._freeze_opposite=False; self._frozen_handle=None

    def try_close(self, via_button=False):
        if len(self.user.anchors)>=2 and not self.user.closed:
            self.user.closed=True; self.push_history(); self.redraw()
            self.root.after_idle(lambda: self.score_and_info(show_box=True))

    def clear_user(self):
        self.user=PenPath(); self.redo_stack.clear(); self.push_history()
        self.closed_scored=False; self.redraw()

    # ---------- Drawing ----------
    def draw_reference(self):
        if not self.ref_paths: return
        for path in self.ref_paths:
            if len(path)<2: continue
            flat=[]; [flat.extend(p) for p in path]
            self.canvas.create_line(*flat, fill=self.PRESET_COLOR, width=self.PRESET_WIDTH,
                                    smooth=True, splinesteps=36, capstyle="round")

    def draw_user(self):
        for (p0,c1,c2,p3) in [s[1] for s in self.user.as_cubics()]:
            S=30; prev=p0
            for i in range(1,S+1):
                t=i/S; cur=cubic_point(p0,c1,c2,p3,t)
                self.canvas.create_line(prev[0],prev[1],cur[0],cur[1], fill="#22ccff", width=3)
                prev=cur

        # Live preview of closing segment
        if (self.dragging and self.drag_kind=='closing' and len(self.user.anchors)>=2 and not self.user.closed):
            start = self.user.anchors[0]
            last  = self.user.anchors[-1]
            p0, c1, c2, p3 = last.p, last.h_out, start.h_in, start.p
            S=30; prev=p0
            for i in range(1,S+1):
                t=i/S; cur=cubic_point(p0,c1,c2,p3,t)
                self.canvas.create_line(prev[0],prev[1],cur[0],cur[1], fill="#88e5ff", width=3, dash=(3,2))
                prev=cur

        if self.show_handles_var.get():
            for i,a in enumerate(self.user.anchors):
                sel=(self.dragging and i==self.drag_anchor_index)
                line_col="#ffbb33" if not a.broken else "#ff6633"
                self.canvas.create_line(a.h_in[0],a.h_in[1], a.p[0],a.p[1], fill=line_col, dash=(4,2))
                self.canvas.create_line(a.p[0],a.p[1], a.h_out[0],a.h_out[1], fill=line_col, dash=(4,2))
                self._dot(a.h_in,3,"#ffaa00" if not sel else "#ffd580")
                self._dot(a.h_out,3,"#ffaa00" if not sel else "#ffd580")
                self._dot(a.p,5,"#ffffff" if not sel else "#a0e0ff")
        else:
            for i,a in enumerate(self.user.anchors):
                sel=(self.dragging and i==self.drag_anchor_index); self._dot(a.p,4,"#ffffff" if not sel else "#a0e0ff")

    def _dot(self,p,r,color): self.canvas.create_oval(p[0]-r,p[1]-r,p[0]+r,p[1]+r,fill=color,outline="")
    def _draw_grid(self):
        w=self.canvas.winfo_width() or self.W; h=self.canvas.winfo_height() or self.H; step=40
        for x in range(step,w,step): self.canvas.create_line(x,0,x,h, fill="#202020")
        for y in range(step,h,step): self.canvas.create_line(0,y,w,y, fill="#202020")

    def _draw_hud(self):
        n=len(self.user.anchors); mode="EDIT" if self.edit_mode_var.get() else "PEN"
        # show current step name from sequence if applicable
        step_name = self.SEQUENCE[self.seq_index] if 0 <= self.seq_index < len(self.SEQUENCE) else "custom"
        txt=f"Step: {step_name}   Nodes: {n}   Closed: {'yes' if self.user.closed else 'no'}   Mode: {mode}"
        if self.closed_scored: txt+=f"  |  Error: {self.last_err_px:.1f}px"
        self.canvas.create_text(10,10,anchor='nw',text=txt,fill="#dddddd",font=("Segoe UI",11, "bold"))

    def redraw(self):
        self.canvas.delete("all"); self._draw_grid(); self.draw_reference(); self.draw_user(); self._draw_hud()

    # ---------- Scoring ----------
    def score_and_info(self, show_box: bool = True):
        import math
        from metrics_spill import spill_rate_raster

        user_pts = self.user.sample(steps=48)
        ref_pts  = flatten(self.ref_paths)

        if len(user_pts) < 1 or not ref_pts:
            self.last_err_px = 0.0
            self.closed_scored = True
            if show_box:
                messagebox.showinfo("Score", "No path to score yet.")
            return

        # Параметри з існуючих атрибутів (із запасними дефолтами)
        tol_px = float(getattr(self, "tolerance_px", 3.0))
        user_w = int(getattr(self, "USER_STROKE", 2))
        ref_w  = int(getattr(self, "PRESET_WIDTH", 2))

        # Розмір канви (для растрової метрики)
        try:
            cw = int(self.canvas.winfo_width())  or 1
            ch = int(self.canvas.winfo_height()) or 1
        except Exception:
            cw, ch = 1, 1

        spill_pct = spill_rate_raster(
            user_poly=user_pts,
            ref_poly=ref_pts,
            canvas_w=cw, canvas_h=ch,
            tol_px=int(round(tol_px)),
            user_w=user_w, ref_w=ref_w,
            SS=4,
        )

        # Збереження результату (кладемо відсоток у last_metrics;
        # last_err_px залишимо як числовий індикатор, якщо десь використовується)
        self.last_metrics = {"spill_raster_pct": spill_pct}
        self.last_err_px = float(spill_pct) if spill_pct == spill_pct else 0.0  # NaN check
        self.closed_scored = True

        # Повідомлення
        def fmt_pct(v):
            return "—" if (v is None or (isinstance(v, float) and math.isnan(v))) else f"{v:.1f} %"

        if show_box:
            messagebox.showinfo(
                "Score",
                "Nodes: {}\nTolerance: {:.1f} px\n\nQUALITY: {}".format(
                    len(self.user.anchors), tol_px, fmt_pct(100 - spill_pct)
                )
            )




# ---------- main ----------
def main():
    root=tk.Tk(); root.minsize(980,640)
    app=TrainerApp(root); root.mainloop()

if __name__=="__main__":
    main()
