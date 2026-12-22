"""Deterministic motion graphics, shared by preview and export."""
import math
import os
import random
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

sin, cos, pi = math.sin, math.cos, math.pi


@lru_cache
def font_path():
    if os.getenv("VIDEOMD_FONT"):
        return os.environ["VIDEOMD_FONT"]
    for path in ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/System/Library/Fonts/PingFang.ttc", "C:/Windows/Fonts/msyh.ttc",
                 str(Path(__file__).resolve().parents[1] / "fonts/Hiragino Sans GB.ttc")]:
        if Path(path).is_file():
            return path
    try:
        return subprocess.check_output(["fc-match", "-f", "%{file}", "sans:lang=zh"]).decode()
    except (OSError, subprocess.CalledProcessError):
        return "DejaVuSans.ttf"


@lru_cache(maxsize=128)
def font(px):
    path = font_path()
    return ImageFont.truetype(path, max(6, px), index=2 if path.endswith("NotoSansCJK-Regular.ttc") else 0)


def gradient(w, h, a, b):
    ramp = Image.new("RGB", (1, h))
    ramp.putdata([tuple(int(x+(y-x)*i/h) for x, y in zip(a, b)) for i in range(h)])
    return ramp.resize((w, h))


def ease(t):
    return 1 - (1 - min(1, max(0, t)))**3


MAX_CAPTION_LINES = 3
MAX_CODE_LINES = 12


def caption_layout(text, size):
    n = max(8, int(size[0] / (32 * (min(size) / 720)) * .90))
    return [text[i:i+n] for i in range(0, len(text), n)]


class Canvas:
    def __init__(self, image):
        self.image = image
        self.d = ImageDraw.Draw(image, "RGBA")
        self.w, self.h = image.size
        self.u = min(image.size) / 720

    def text(self, x, y, s, size, fill="white", width=.85, anchor="lm", bold=False):
        px = int(size * self.u)
        f = font(px)
        if f.getlength(s) > width * self.w:
            px = max(7, int(px * width * self.w / f.getlength(s)))
            f = font(px)
        self.d.text((self.w*x, self.h*y), s, fill, f, anchor=anchor,
                    stroke_width=int(bold and px >= 26))

    def caption(self, s):
        if not s:
            return
        lines = caption_layout(s, (self.w, self.h))
        if len(lines) > MAX_CAPTION_LINES:
            raise ValueError("字幕超过三行，请拆分镜头")
        for i, line in enumerate(reversed(lines)):
            y = self.h*.916 - i*43*self.u
            f = font(int(29*self.u))
            r = f.getlength(line)/2+19*self.u
            self.d.rounded_rectangle((self.w/2-r, y-21*self.u, self.w/2+r, y+22*self.u),
                                     6*self.u, (6, 21, 34, 198))
            self.text(.5, y/self.h, line, 29, anchor="mm", width=.94)


def cyclist(c, x, y, scale, t):
    """Local coordinates have the road at y=0. Pedals drive a two-link leg."""
    d = c.d
    def point(a, b):
        return x+a*scale, y+b*scale

    def line(pts, color, width):
        d.line([point(*p) for p in pts], color, max(1, round(width*scale)), joint="curve")

    def circle(a, b, r, color, width=0):
        box = [point(a-r, b-r), point(a+r, b+r)]
        if width:
            d.ellipse(box, outline=color, width=max(1, round(width*scale)))
        else:
            d.ellipse(box, fill=color)

    ink, frame, skin = "#152f43", "#cc4331", "#ee9761"
    d.ellipse([point(-127, -7), point(120, 6)], (12, 25, 33, 110))
    for a in [-60, 60]:
        for j in range(12):
            b = pi*j/6 + t*6
            line([(a,-40), (a+38*cos(b), -40+38*sin(b))], (43,63,70,130), 1.2)
        circle(a, -40, 40, ink, 5)
        circle(a, -40, 35, "#f8cd81", 1)
        circle(a, -40, 4, ink)
    for phase in (pi, 0):
        if not phase:
            line([(-60,-40), (-21,-86), (40,-82), (-5,-38), (-60,-40)], frame, 5)
            line([(-5,-38),(-24,-97)], ink, 4)
            line([(60,-40),(37,-98),(54,-100)], ink, 5)
            line([(-35,-96),(-12,-96)], ink, 7)
            circle(-5,-38,13,ink,3)
        a = t*3.5+phase
        foot = (-5+15*cos(a), -43+15*sin(a))
        line([(-5,-38), foot], ink, 3)
        dx, dy = foot[0]+20, foot[1]+101
        dist = math.hypot(dx,dy)
        offset = math.sqrt(max(0, 38**2 - dist**2/4))/dist
        knee = (-20+dx*.5+dy*offset, -101+dy*.5-dx*offset)
        line([(-20,-101), knee, foot], "#11283a" if phase else "#254868", 14)
        line([foot,(foot[0]+14,foot[1]+2)], "#fff2d2", 7)
    bob = sin(t*7)*2
    line([(-22,-98),(-10,-127+bob),(4,-139+bob)], "#ec572e", 30)
    line([(-37,-115),(-18,-145+bob)], ink, 23)
    line([(-39,-124),(-29,-137)], "#346277", 12)
    line([(6,-136+bob),(21,-111),(48,-100)], skin, 9)
    line([(4,-141+bob),(22,-112)], "#ff773c", 14)
    circle(14,-160+bob,17,skin)
    circle(9,-167+bob,18,ink)
    line([(14,-170+bob),(35,-171+bob)], ink, 7)
    circle(26,-158+bob,1.6,ink)
    line([(0,-143+bob),(-37,-156),(-66,-151+sin(t*6)*5)], "#ffba3d", 6)


def ride(c, motion, p):
    w, h, u, d = c.w, c.h, c.u, c.d
    close = motion == "close"
    t = p * {"sky":3, "close":4, "wide":4, "rainbow":4}.get(motion, 4)
    rng = random.Random(11)
    def oval(x, y, rx, ry, color):
        d.ellipse((x-rx, y-ry, x+rx, y+ry), color)

    sunx, suny = .68*w, h*(.34-.012*t)
    for r, alpha in [(155,19),(120,25),(92,38)]:
        oval(sunx,suny,r*u,r*u,(255,247,178,alpha))
    oval(sunx,suny,64*u,64*u,"#fff6bf")
    if motion in ("rainbow","wide"):
        k = ease(p*1.6) if motion == "rainbow" else 1
        for i, rgb in enumerate([(253,105,74),(255,163,60),(253,229,103),
                                 (109,209,156),(57,176,208),(105,119,208),(159,120,208)]):
            r = (338-i*11)*u
            x = .58*w - t*4*u
            d.arc((x-r,.56*h-r,x+r,.56*h+r),180,180+180*k,(*rgb,172),max(1,int(12*u)))
    for i in range(12):
        x, y = rng.random()*w-t*5*u, rng.uniform(.10,.41)*h
        for j in range(9):
            a = rng.uniform(9,93)*u
            oval(x+rng.uniform(-86,86)*u,y-a*.13,a,a*.18,(255,247,218,100))
    for j in range(7):
        x = w*(.23+j*.036)+t*u*32
        y = h*(.20+.035*sin(j*8))-t*6*u
        k = (3+sin(t*5+j)*4)*u
        d.line([(x-10*u,y-k),(x,y),(x+9*u,y-k)],"#344753",max(1,int(2*u)))
    for j, col in enumerate(["#d69878","#ab7970","#716577","#385767"]):
        pts = []
        for i in range(-4,w+8,4):
            q = (i/u+t*(j+1)*4)/153
            y = .45+j*.047+.053*sin(q*1.63+j)+.021*sin(q*3.7)+.009*cos(q*9)+rng.random()*.008
            pts.append((i,h*y))
        d.polygon(pts+[(w,h),(0,h)], col)
    d.rectangle((0,h*.637,w,h), "#72a6a6")
    for i in range(155):
        x = rng.uniform(-.08,1.04)
        y = rng.uniform(.64,.79)
        color = "#ffe2a6" if abs(x-.68)<rng.random()*.15 else "#a4c7b6"
        d.line([(x*w-t*6*u,y*h),(x*w+(rng.uniform(4,48)-t*6)*u,y*h)],color,max(1,int(2*u)))
    def pine(x,y,a,col):
        d.polygon([(x-a*.19,y),(x,y-a),(x+a*.19,y)],col)
    for j in range(75):
        x = (rng.random()*1.4*w-t*35*u)%(w*1.4)-.2*w
        a = rng.uniform(16,84)*u*(1+cos(x/w*7))
        pine(x,h*.788,a,"#245660")
    for i in range(math.ceil(w/(173*u))+1):
        x = ((i*173-75*t)*u)%((math.ceil(w/(173*u))+1)*173*u)-85*u
        if i%3:
            continue
        a, y = 35*u, .78*h
        d.rectangle((x-a,y-a,x+a,y),"#ffe1a0")
        d.polygon([(x-1.3*a,y-a),(x,y-1.75*a),(x+1.3*a,y-a)],"#b54830")
        d.rectangle((x-6*u,y-22*u,x+5*u,y),"#194856")
    d.rectangle((0,h*.766,w,h), "#4b8060")
    d.rectangle((0,h*.794,w,h), "#ffd27c")
    d.rectangle((0,h*.803,w,h), "#875b50")
    d.rectangle((0,h*.816,w,h), "#584455")
    for i in range(math.ceil(w/(190*u))+1):
        x = ((i*190-t*275)*u)%((math.ceil(w/(190*u))+1)*190*u)-95*u
        d.line([(x,h*.866),(x+85*u,h*.866)],"#dea472",max(1,int(4*u)))
    if motion != "sky":
        scale = (2.18 if close else .88 if motion=="rainbow" else .72)*u
        cyclist(c, (.44 + (.04 if close else .26)*p)*w, h*.856, scale, t)
    for i in range(350):
        x = (rng.random()*w-t*380*u)%w
        a = rng.uniform(.005,.085)*h
        d.polygon([(x-25*u,h),(x+6*u,h-a),(x+22*u,h)],rng.choice(["#112f40","#224653","#153948"]))
        if i%6==0:
            oval(x+6*u,h-a,4*u,3*u,"#ffb748")


def graphic(c, s, p):
    w,h,u,d = c.w,c.h,c.u,c.d
    accent = s.color
    for x in range(0,w,max(1,int(60*u))):
        d.line([(x,0),(x,h)], (140,190,212,13))
    for y in range(0,h,max(1,int(60*u))):
        d.line([(0,y),(w,y)], (140,190,212,13))
    c.text(.075,.09,"VIDEO  /  MD     +     " + s.id.upper(),21,accent)
    c.text(.075,.48-.05*ease(p*3) if s.visual=="title" else .21,s.title,
           72 if s.visual=="title" else 45,bold=True)
    lines = s.body.splitlines()
    if s.visual == "title":
        c.text(.078,.57,"  ·  ".join(lines),30,accent)
        for i in range(9):
            x = w*.075+i*13*u
            d.line([(x,h*.32),(x,h*.32-(12+sin(i+p*9)*9)*u)],accent,max(2,int(6*u)))
    if s.visual == "bars":
        values = [r.rsplit(None,1) for r in lines]
        peak = max(1,max(float(v) for _,v in values))
        for i,(name,val) in enumerate(values):
            y = (.34+i*.44/len(lines))
            c.text(.075,y,name,25,width=.19)
            x = .3+.49*float(val)/peak*ease(p*2.2-.13*i)
            d.rounded_rectangle((w*.30,h*y-13*u,w*x+2,h*y+13*u),5*u,accent)
            c.text(.82,y,val,27,width=.14)
    if s.visual == "code":
        if len(lines)>MAX_CODE_LINES:
            raise ValueError("每个代码镜头最多显示 12 行")
        n = min(len(lines), 1+int(len(lines)*p*1.4))
        for i, line in enumerate(lines[:n]):
            y = .34+i*min(.075,.47/len(lines))
            c.text(.075,y,f"{i+1:02}",19,"#718992")
            c.text(.16,y,line, min(32,.43*h/u/len(lines)),
                   accent if i==n-1 else "#e7effd",width=.77)
    if s.visual == "flow":
        portrait = h>w
        for i,line in enumerate(lines):
            x = .5 if portrait else .5+.86*((i+.5)/len(lines)-.5)
            y = .32+.45*(i+.5)/len(lines) if portrait else .53
            a = .36 if portrait else .36/len(lines)
            b = .036 if portrait else .083
            active = i<=p*len(lines)*1.17
            if i:
                d.line([(prev[0]*w,prev[1]*h),((x-a*(not portrait))*w,
                        (y-b*portrait)*h)],accent if active else "#40516c",max(2,int(3*u)))
            prev = (x+a*(not portrait),y+b*portrait)
            d.rounded_rectangle(((x-a)*w,(y-b)*h,(x+a)*w,(y+b)*h),14*u,
                                accent if active else "#27354d")
            c.text(x,y,line,26,"#081c2b" if active else "#c5d2e5",1.75*a,"mm",True)
    d.rectangle((0,h-max(3,int(6*u)),w*p,h),accent)


@lru_cache(maxsize=8)
def background(w,h,land):
    if land:
        top = gradient(w, int(h*.65), (94,172,187), (255,218,151))
        img = Image.new("RGB",(w,h))
        img.paste(top)
        return img
    return gradient(w,h,(12,19,37),(21,42,57))


def frame(shot, size, p, media=None):
    final = size
    if shot.visual == "ride" and min(size) <= 720:
        size = tuple(v*3//2 for v in size)
    if media is not None:
        z = 1 if shot.motion == "still" or shot.visual=="video" else 1+.075*ease(p)
        img = ImageOps.fit(media, tuple(round(k*z) for k in size))
        left, top = (img.width-size[0])//2, (img.height-size[1])//2
        img = img.crop((left,top,left+size[0],top+size[1]))
    else:
        img = background(*size, shot.visual=="ride").copy()
    c = Canvas(img)
    if shot.visual == "ride":
        ride(c,shot.motion,p)
    elif media is None:
        graphic(c,shot,p)
    if final != size:
        img = img.resize(final, Image.Resampling.LANCZOS)
        c = Canvas(img)
    c.caption(shot.caption)
    return img
