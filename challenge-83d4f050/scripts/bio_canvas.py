#!/usr/bin/env python3
"""v5.4 composable 2D SVG vector diagramming engine (domain-agnostic, stdlib core)."""
from __future__ import annotations
import io,json,math,os,re,sys,tempfile
from pathlib import Path
from xml.sax.saxutils import escape as _xesc

os.environ.setdefault("MPLBACKEND","Agg")
sys.dont_write_bytecode=True
_HERE=Path(__file__).resolve().parent
if str(_HERE) not in sys.path:sys.path.insert(0,str(_HERE))
import _science
def _ensure_mpl_dir():
  try:_hm=os.environ.get("HOME") or str(Path.home())
  except Exception:_hm=""
  if not (_hm and os.path.isdir(_hm) and os.access(_hm,os.W_OK)):
    os.environ.setdefault("MPLCONFIGDIR",str(Path(tempfile.gettempdir())/"mplconfig"))
_ensure_mpl_dir()
try:
  from _svg_edit import (  # noqa: F401
    add_element,add_ptm_badge,compute_svg_diff,edit_drawio,ensure_marker,find_by_id,
    find_text,load_svg,remove_by_id,save_svg_and_diff,set_attr,set_edge_marker,set_style_prop,set_text)
except ImportError:pass

SVG_NS,XLINK_NS="http://www.w3.org/2000/svg","http://www.w3.org/1999/xlink"
PALETTE_PATH=_HERE.parent/"references"/"palettes_and_motifs.json"
FONT_STACK=("Arial, Helvetica, 'Liberation Sans', 'DejaVu Sans', 'Noto Sans CJK SC', 'Source Han Sans SC', "
  "'WenQuanYi Micro Hei', 'WenQuanYi Zen Hei', 'Noto Sans CJK JP', 'Noto Sans SC', "
  "'Droid Sans Fallback', 'Microsoft YaHei', sans-serif")
LAYERS=("layer-bg","layer-panels","layer-compartments","layer-membrane","layer-organelles","layer-edges",
  "layer-nodes","layer-badges","layer-annotations","layer-matplotlib","layer-legend","layer-chrome")
_LALIAS={**{l:l for l in LAYERS},**{l[6:]:l for l in LAYERS},"background":"layer-bg","panel":"layer-panels",
  "compartment":"layer-compartments","membranes":"layer-membrane","organelle":"layer-organelles",
  "edge":"layer-edges","node":"layer-nodes","badge":"layer-badges","annotation":"layer-annotations",
  "annot":"layer-annotations","notes":"layer-annotations","mpl":"layer-matplotlib","charts":"layer-matplotlib","title":"layer-chrome"}
_RDBU=((-1.0,"#2166AC"),(-0.75,"#4393C3"),(-0.5,"#92C5DE"),(-0.25,"#D1E5F0"),(0.0,"#F7F7F7"),
  (0.25,"#FDDBC7"),(0.5,"#F4A582"),(0.75,"#D6604D"),(1.0,"#B2182B"))
_PALIAS={"tbar":"inhibition","blunt":"inhibition","repress":"inhibition","repression":"inhibition","inhibit":"inhibition",
  "promote":"activation","activate":"activation","cleavage_degradation":"cleavage","degradation":"cleavage",
  "transport":"translocation","reaction":"conversion","metabolic":"conversion","plain":"unspecified","none":"unspecified"}
_MARKER_PULLBACK={"mk-activation":5.5,"mk-inhibition":4.8,"mk-catalysis":8.8,"mk-conversion":6.5,
  "mk-rev-end":5.5,"mk-rev-start":5.5,"mk-binding":8.0,"mk-recruitment":6.5,"mk-translocation":5.5,"mk-cleavage":9.5}
_NA_T=frozenset({"","na","n/a","nan","nd","n.d.","null","none","missing","-","—","\u2212","缺失"})
_HEX_R=re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_PAL=None
_DND={"fill":"#DCEBFA","stroke":"#1D4ED8","shape":"rect","en":"Protein","zh":"蛋白"}
_DED={"color":"#1E293B","marker_end":"mk-activation","pullback":5.5,"en":"Activation","zh":"激活"}
_DCP={"fill":"#F8FAFC","stroke":"#CBD5E1","title":"#334155"}
_DPTM={"fill":"#FEF3C7","stroke":"#D97706","text":"#92400E"}
_AMAP={"cls":"class","sw":"stroke-width","sd":"stroke-dasharray","fo":"fill-opacity","so":"stroke-opacity",
  "slc":"stroke-linecap","slj":"stroke-linejoin","ms":"marker-start","me":"marker-end","ls":"letter-spacing"}
_META_K=("members","req_id","column","main_path","geometry","condition","support","membrane_id","original_center","anchor_axis","declared_relation","declared_directness","noncausal","review_reason","entity_id","aliases","pval","confidence","evidence","weight","significance","size_scale")
_hp=math.hypot
def _q(a,b):return f"{a:.1f} {b:.1f}"
def _exm(d):return {k:d[k] for k in _META_K if d.get(k) is not None}
def _cm(ex,c,d="cytosol"):v=ex["in_"] if ex.get("in_") is not None and c in (None,d) else c;return str(v) if v is not None else None
def _sig_txt(s):
  if s is None or isinstance(s,bool):return ""
  try:p=float(s);return "" if math.isnan(p) or p<0 or p>=0.05 else "***" if p<0.001 else "**" if p<0.01 else "*"
  except (TypeError,ValueError):return str(s).strip()[:6]

def load_palette():
  global _PAL
  if _PAL is None:
    d={}
    try:
      if PALETTE_PATH.exists():d=json.loads(PALETTE_PATH.read_text(encoding="utf-8"))
    except Exception:pass
    for k,v in (("font_stack",{"sans":FONT_STACK}),("compartments",{"generic":_DCP,"t_cell":{**_DCP,"ring":"#DBE7F5"}}),("nodes",{"protein":_DND}),("edges",{"activation":_DED}),
      ("directness",{"direct":{"dasharray":None,"en":"","zh":""},"indirect":{"dasharray":"9,6","en":"indirect","zh":"间接"},"hypothetical":{"dasharray":"2,5.5","en":"hypothetical","zh":"推测"}}),
      ("ptm_badges",{"P":_DPTM}),("na_style",{"bg":"#E2E8F0","stripe":"#64748B","stroke":"#475569","dasharray":"4,2"}),("domain_colors",["#93C5FD","#6EE7B7","#FCD34D","#C4B5FD","#FCA5A5","#67E8F9","#FDBA74","#F9A8D4"])):d.setdefault(k,v)
    _PAL=d
  return _PAL

# --- Color, WCAG 2.x contrast, coercion & SVG micro-builders ---
def _safe_hex(c,fb="#1E293B"):
  if not (m:=_HEX_R.match(c.strip()) if isinstance(c,str) else None):return fb
  h=m.group(1).upper();return "#"+("".join(x*2 for x in h) if len(h)==3 else h)
def _rgb(c,fb="#1E293B"):h=_safe_hex(c,fb)[1:];return int(h[:2],16),int(h[2:4],16),int(h[4:6],16)
def _hex(r,g,b):return f"#{max(0,min(255,int(round(r)))):02X}{max(0,min(255,int(round(g)))):02X}{max(0,min(255,int(round(b)))):02X}"
def _dark(c,a=0.34):r,g,b=_rgb(c);f=1-max(0,min(1,a));return _hex(r*f,g*f,b*f)
def _lum(c):r,g,b=_rgb(c,"#F7F7F7");u=lambda x:x/3294.6 if x<=10.31475 else ((x/255+0.055)/1.055)**2.4;return 0.2126*u(r)+0.7152*u(g)+0.0722*u(b)
_LD=_lum("#0F172A")

def _best_text_color(hex_color:str)->str:
  """Return '#FFFFFF' or a dark text color improving WCAG 2.x contrast."""
  l=_lum(hex_color)
  if max(1.05/(l+0.05),(l+0.05)/(_LD+0.05))<4.5:return "#000000"
  return "#FFFFFF" if (1.05/(l+0.05))>((l+0.05)/(_LD+0.05)) else "#0F172A"

def map_rdbu_r(val:float,vlim:float=3.5)->tuple[str,str]:
  """Map scalar to 9-stop ColorBrewer RdBu_r -> (fill_hex, text_hex)."""
  try:fv,lim=float(val),max(abs(float(vlim)),1e-6)
  except (TypeError,ValueError):return "#E2E8F0","#0F172A"
  if math.isnan(fv) or math.isinf(fv):return "#E2E8F0","#0F172A"
  t=max(-1.0,min(1.0,fv/lim))
  for (p0,c0),(p1,c1) in zip(_RDBU,_RDBU[1:]):
    if p0<=t<=p1:
      u=0.0 if p1==p0 else (t-p0)/(p1-p0);a,b=_rgb(c0),_rgb(c1)
      hx=_hex(a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u,a[2]+(b[2]-a[2])*u);return hx,_best_text_color(hx)
  hx=_RDBU[-1][1] if t>0 else _RDBU[0][1];return hx,_best_text_color(hx)

def _cq(v,na=False):
  if na:return None,True
  if v is None or isinstance(v,bool):return None,False
  if isinstance(v,str):
    if (s:=v.strip()).lower() in _NA_T:return None,True
    v=s.replace("\u2212","-").replace("+","")
  try:fv=float(v)
  except (TypeError,ValueError):return None,True
  return (None,True) if math.isnan(fv) or math.isinf(fv) else (fv,False)

def _sgn(v,p=2):return f"{0.0:.{p}f}" if abs(v)<0.5*10**-p else (f"+{v:.{p}f}" if v>0 else f"\u2212{abs(v):.{p}f}")
def _esc(t):return _xesc(str(t),{'"':"&quot;","'":"&#39;"})
def _sid(r,px="el"):s=re.sub(r"[^A-Za-z0-9_.\-]","_",str(r or "").strip());return s if s and s[0].isalpha() else f"{px}_{s}"
def _ka(kw):return "".join(f' {_AMAP.get(k,k)}="{v}"' for k,v in kw.items() if v is not None and v!="")
def _rc(x,y,w,h,rx=0,fill="none",st=None,sw=1,**kw):
  return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"'+(f' rx="{rx:.1f}"' if rx>0 else "")+f' fill="{fill}"'+(f' stroke="{st}" stroke-width="{sw:g}"' if st else "")+_ka(kw)+"/>"
def _ln(x1,y1,x2,y2,st="#1E293B",sw=1,**kw):return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{st}" stroke-width="{sw:g}"'+_ka(kw)+"/>"
def _ci(cx,cy,r,fill="none",st=None,sw=1,**kw):return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}"'+(f' stroke="{st}" stroke-width="{sw:g}"' if st else "")+_ka(kw)+"/>"
def _pa(d,fill="none",st=None,sw=1.5,cap=True,**kw):return f'<path d="{d}" fill="{fill}"'+(f' stroke="{st}" stroke-width="{sw:g}"'+(' stroke-linecap="round"' if cap else "") if st else "")+_ka(kw)+"/>"

# --- CairoSVG dy sub/sup tspans & smart CJK+Latin wrapping (preserves '_') ---
_USUP,_USUB=str.maketrans("⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹","+-0123456789"),str.maketrans("₀₁₂₃₄₅₆₇₈₉","0123456789")
_USUP_R,_USUB_R=re.compile(r"[⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+"),re.compile(r"[₀₁₂₃₄₅₆₇₈₉]+")
_FMAP={"1O2":[("1","p"),("O","n"),("2","b")],**{k:[(a,"n"),(b,"b"),(c,"p")] for k,a,b,c in (("O2-","O","2","-"),("O2.-","O","2","·-"),("NH4+","NH","4","+"),("NO2-","NO","2","-"),("NO3-","NO","3","-"),("SO42-","SO","4","2-"),("PO43-","PO","4","3-"),("HCO3-","HCO","3","-"),("Xc-","X","c","-"))}}
for _f in "H2O2 H2O O2 CO2 N2 H2 H2S NH3 CH4 NO2 SO2 CCl4 CoQ10H2 CoQ10 FADH2 FMNH2 IP3 PIP2 PIP3 PGE2 PGD2 LTB4 TXA2".split():
  _FMAP[_f]=[(q,"b" if q.isdigit() else "n") for q in re.findall(r"\d+|[^\d]+",_f)]
for _f in "Fe2+ Fe3+ Ca2+ Mg2+ Zn2+ Cu+ Cu2+ Mn2+ Na+ K+ H+ Cl- OH- NAD+ NADP+ FAD+".split():
  _m=re.match(r"^([A-Za-z]+)(\d*[+-])$",_f)
  if _m:_FMAP[_f]=[(_m.group(1),"n"),(_m.group(2),"p")]
_RICH_R=re.compile(r"(\^\{[^}]+\}|_\{[^}]+\}|\^(?:\d*[+-]|[A-Za-z0-9]+)|(?<![A-Za-z0-9_])(?:"+"|".join(re.escape(k) for k in sorted(_FMAP,key=len,reverse=True))+r")(?![A-Za-z0-9_+-])|(?<![A-Za-z0-9_])(CD\d+[a-z]?)([+-]{1,2})(?![A-Za-z0-9_]))")

def _flat(t):
  s=str(t or "").replace("\u21cc","\u2194").replace("\u2297","(X)")
  s=_USUB_R.sub(lambda m:m.group(0).translate(_USUB),_USUP_R.sub(lambda m:m.group(0).translate(_USUP),s))
  return re.sub(r"\s+"," ",re.sub(r"\^(\d*[+-])",r"\1",re.sub(r"[\^_]\{([^}]+)\}",r"\1",s))).strip()

def _runs(t):
  s=_USUB_R.sub(lambda m:"_{"+m.group(0).translate(_USUB)+"}",_USUP_R.sub(lambda m:"^{"+m.group(0).translate(_USUP)+"}",str(t or "").replace("\u21cc","\u2194").replace("\u2297","(X)")))
  out,pos=[],0
  for m in _RICH_R.finditer(s):
    if m.start()>pos:out.append((s[pos:m.start()],"n"))
    tk=m.group(1)
    if m.group(2):out.extend([(m.group(2),"n"),(m.group(3),"p")])
    elif tk.startswith(("^{","_{")):out.append((tk[2:-1],"p" if tk[0]=="^" else "b"))
    elif tk.startswith("^"):out.append((tk[1:],"p"))
    else:out.extend(_FMAP.get(tk,[(tk,"n")]))
    pos=m.end()
  if pos<len(s):out.append((s[pos:],"n"))
  return [(c,k) for c,k in out if c]

def _hsup(t):return any(k=="p" for _,k in _runs(t))
def _rxml_o(rs,fs,off=0.0):
  u,d,sf,out=round(max(2.1,min(4.2,fs*0.27)),1),round(max(1.5,min(3.2,fs*0.19)),1),round(max(12.2,fs*0.85),1),[]
  for c,k in rs:
    tg=-u if k=="p" else d if k=="b" else 0.0;dd=round(tg-off,1);off=tg;da=f' dy="{dd:g}"' if abs(dd)>1e-6 else ""
    out.append(f'<tspan font-size="{sf:g}"{da}>{_esc(c)}</tspan>' if k!="n" else f'<tspan{da}>{_esc(c)}</tspan>' if da else _esc(c))
  return "".join(out),off
def _rxml(rs,fs):return _rxml_o(rs,fs)[0]
def _cjk(c):o=ord(c);return 0x2E80<=o<=0x9FFF or 0xF900<=o<=0xFAFF or 0xFF00<=o<=0xFFEF
def _mpx(t,fs,bd=False):
  sr=min(1.0,max(12.2,fs*0.85)/max(fs,1.0))
  return sum((1.02 if _cjk(c) else 0.30 if c in "iIl1|.,:;!'`" else 0.38 if c in "fjrt()[]{}-/ " else 0.84 if c in "mwMW@%#&" else 0.69 if "A"<=c<="Z" else 0.62 if 0x0370<=ord(c)<=0x03FF else 0.56)*(sr if k!="n" else 1) for ch,k in _runs(t) for c in ch)*fs*(1.07 if bd else 1)*1.04

_NONG=frozenset("gene genes mrna rna dna protein proteins locus loci promoter enhancer expression log2fc fc na nd fdr nes atp adp amp gtp gdp nad nadh nadp nadph fad fadh2 ros ecm tca oxphos utr tss orf cds chip aa kb bp".split())
_GTR=re.compile(r"^[A-Za-z][A-Za-z0-9\-]{1,11}$")
_MGR=re.compile(r"^([A-Za-z][A-Za-z0-9\-/, ]*?[A-Za-z0-9])(\s*(?:[\(（\u4e00-\u9fff]|[+\-\u2212]?\d+\.\d+|\b(?:gene|genes|mRNA|RNA|protein|locus|promoter|log2FC|NA)\b).*)$",re.I)
_CJK2="|".join("因子 蛋白 激酶 受体 通路 细胞 基因 表达 抑制 激活 代谢 转运 信号 氧化 还原 凋亡 自噬 炎症 小体 结合 裂解 降解 修饰 调控 催化 转化 分泌 招募 迁移 增殖 分化 突触 配体 抗体 抗原 药物 底物 产物 反应 循环 平衡 应激 损伤 修复 屏障 通道 转录 翻译 启动 增强 复合 磷酸 泛素 乙酰 甲基 糖基 纤维 线粒 胞质 胞核 胞膜 外泌 溶酶 内质 高尔 位点 结构 耐药 缺氧 免疫".split())
_TOK_R=re.compile(rf"(?:{_CJK2}|[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]|[^\s\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]+)")
_NOST=frozenset(")）]】}，。、；：！？%·—/")
_GLUE=re.compile(r"^-(?:[A-Z]{1,3}|\d+[a-z]?|I{1,3}|IV|[αβγκμ]|like|mediated|rich)$",re.I)
_NUM_R,_NA_R=re.compile(r"[+\-\u2212]?\d+\.\d+"),re.compile(r"(?:\bNA\b|\bn\.d\.?\b|缺失)",re.I)

def _isg(t):ts=[x for x in re.split(r"[\s/,·]+",str(t or "").strip()) if x];return bool(ts) and all(_GTR.match(x) and x.lower() not in _NONG for x in ts)
def _rich(t,fs,ig=False):
  if ig and (s:=t.strip()) and not any(_cjk(c) for c in s[:2]):
    if _isg(s):return f'<tspan font-style="italic">{_rxml(_runs(t),fs)}</tspan>'
    if (m:=_MGR.match(t)) and _isg(m.group(1)):
      x1,o1=_rxml_o(_runs(m.group(1)),fs);x2,_=_rxml_o(_runs(m.group(2)),fs,o1)
      return f'<tspan font-style="italic">{x1}</tspan>{x2}'
  return _rxml(_runs(t),fs)

def _wrap(t,mw,fs,bd=False):
  jn=lambda ts:"".join(("" if i==0 or _cjk(ts[i-1][-1]) or _cjk(x[0]) or ts[i-1][-1] in "/(" or x[0] in _NOST else " ")+x for i,x in enumerate(ts))
  out=[]
  for para in str(t or "").split("\n"):
    if not (p:=para.strip()):continue
    if _mpx(p,fs,bd)<=mw:out.append(p);continue
    tks=[]
    for tk in _TOK_R.findall(p):
      if tks and (_GLUE.match(tk) or (len(tk)==1 and tk in _NOST)):tks[-1]+=tk
      else:tks.append(tk)
    rows,cur=[],[]
    for tk in tks:
      if cur and _mpx(jn(cur+[tk]),fs,bd)>mw:rows.append(cur);cur=[tk]
      else:cur.append(tk)
    if cur:rows.append(cur)
    if len(rows)>=2 and len(rows[-1])==1 and len(rows[-1][0])==1 and _cjk(rows[-1][0]) and len(rows[-2])>=2:rows[-1].insert(0,rows[-2].pop())
    out.extend(jn(r) for r in rows if r)
  return out or [""]

# --- Layout & geometry ---
def _dist1(a,s,n,pad):
  k=int(n)
  if k<=0:return []
  if k==1:return [float(a)+float(s)/2.0]
  w,p=float(s),float(pad);cw,sp=((w-p*(k-1))/k,p) if w>p*(k-1)+k else (w/k,0.0)
  return [float(a)+i*(cw+sp)+cw/2.0 for i in range(k)]

def layout_grid(x:float,y:float,w:float,h:float,cols:int,rows:int,pad_x:float=16.0,pad_y:float=16.0)->list[list[tuple[float,float,float,float]]]:
  """Return [row][col] = (cx, cy, cell_w, cell_h) subdividing (x, y, w, h)."""
  cn,rn=max(1,int(cols)),max(1,int(rows));cw,ch=max(1.0,(float(w)-pad_x*(cn-1))/cn),max(1.0,(float(h)-pad_y*(rn-1))/rn)
  return [[(float(x)+c*(cw+pad_x)+cw/2,float(y)+r*(ch+pad_y)+ch/2,cw,ch) for c in range(cn)] for r in range(rn)]

def distribute_row(ix:float,y:float,iw:float,n:int,pad:float=24.0)->list[tuple[float,float]]:return [(v,float(y)) for v in _dist1(ix,iw,n,pad)]
def distribute_col(x:float,iy:float,ih:float,n:int,pad:float=20.0)->list[tuple[float,float]]:return [(float(x),v) for v in _dist1(iy,ih,n,pad)]

def _seg_rect(ax,ay,bx,by,x0,y0,x1,y1):
  dx,dy,t0,t1=bx-ax,by-ay,0.0,1.0
  for p,q in ((-dx,ax-x0),(dx,x1-ax),(-dy,ay-y0),(dy,y1-ay)):
    if abs(p)<1e-9:
      if q<0:return False
    else:
      r=q/p
      if p<0:
        if r>t1:return False
        t0=max(t0,r)
      else:
        if r<t0:return False
        t1=min(t1,r)
  return t0<=t1

def _seg_x(a,b,c,d):
  ux,uy,vx,vy=b[0]-a[0],b[1]-a[1],d[0]-c[0],d[1]-c[1];den=ux*vy-uy*vx;l1,l2=_hp(ux,uy),_hp(vx,vy)
  if l1<1e-6 or l2<1e-6 or abs(den)<0.15*l1*l2:return None
  wx,wy=c[0]-a[0],c[1]-a[1];t,s=(wx*vy-wy*vx)/den,(wx*uy-wy*ux)/den
  return (a[0]+t*ux,a[1]+t*uy) if 0.02<t<0.98 and 0.02<s<0.98 else None
def _psd(px,py,x1,y1,x2,y2):
  dx,dy=x2-x1,y2-y1;l2=dx*dx+dy*dy;u=0.0 if l2<1e-9 else max(0.0,min(1.0,((px-x1)*dx+(py-y1)*dy)/l2))
  return _hp(px-x1-u*dx,py-y1-u*dy)
def _inb(nd,qx,qy,pad=0.0):return bool(nd) and abs(qx-nd["cx"])<=nd["w"]/2+pad and abs(qy-nd["cy"])<=(16.0 if nd.get("shape")=="dna_tss" else nd["h"]/2)+pad
def _qlen(p0,qx,qy,p1):return 0.5*(_hp(p1[0]-p0[0],p1[1]-p0[1])+_hp(qx-p0[0],qy-p0[1])+_hp(p1[0]-qx,p1[1]-qy))

def _qpts(p0,qx,qy,p1,n=12):
  return [((1-t)**2*p0[0]+2*(1-t)*t*qx+t*t*p1[0],(1-t)**2*p0[1]+2*(1-t)*t*qy+t*t*p1[1]) for t in (k/n for k in range(n+1))]
def _qbez(ns,sx,sy,nd,dx,dy,cv,ps="auto",pd="auto"):
  ux,uy,_=_nv(dx-sx,dy-sy);qx,qy=(sx+dx)/2-uy*cv*2,(sy+dy)/2+ux*cv*2
  c0,c1=(_bpt(ns,qx,qy,ps) if ns else (sx,sy)),(_bpt(nd,qx,qy,pd) if nd else (dx,dy))
  bx,by,_=_nv(c1[0]-c0[0],c1[1]-c0[1]);return c0,(c0[0]+c1[0])/2-by*cv*1.8,(c0[1]+c1[1])/2+bx*cv*1.8,c1

def _nice(raw):m=max(abs(float(raw)),0.1);b=10**math.floor(math.log10(m));return round(next((s for s in (1,1.2,1.5,2,2.5,3,3.5,4,5,6,8,10) if m/b<=s+1e-9),10)*b,6)
def _nv(dx,dy):d=_hp(dx,dy);return (1.0,0.0,0.0) if d<1e-6 else (dx/d,dy/d,d)
def _hpts(cx,cy,w,h):hw,hh=w/2,h/2;b=min(hw*0.28,hh*0.62,16);return [(cx-hw+b,cy-hh),(cx+hw-b,cy-hh),(cx+hw,cy),(cx+hw-b,cy+hh),(cx-hw+b,cy+hh),(cx-hw,cy)]
def _dpts(cx,cy,w,h):return [(cx,cy-h/2),(cx+w/2,cy),(cx,cy+h/2),(cx-w/2,cy)]
def _ply(pts,ox=0.0):return " ".join(f"{a+ox:.1f},{b+ox:.1f}" for a,b in pts)

def _ptm_name(code,zh=False):
  names={'P':('Phosphorylation','磷酸化'),'Ub':('Ubiquitination','泛素化'),'Ac':('Acetylation','乙酰化'),'Me':('Methylation','甲基化'),'SUMO':('SUMOylation','SUMO 化')}
  return names[code][int(zh)] if code in names else ('修饰: ' if zh else 'PTM: ')+code

def _bpt(nd,tx,ty,port="auto"):
  cx,cy,w,h,sh=nd["cx"],nd["cy"],nd["w"],nd["h"],nd.get("shape","rect")
  hw,hh,pn,fr=w/2,h/2,str(port or "auto").strip().lower(),0.0
  if ":" in pn:
    pn,fs=pn.split(":",1)
    try:fr=max(-0.42,min(0.42,float(fs)))
    except ValueError:pass
  pn={"top":"n","bottom":"s","left":"w","right":"e"}.get(pn,pn)
  if sh=="dna_tss" and pn in ("n","auto") and ty<cy-4 and "anchor_top" in nd:
    ax,ay=nd["anchor_top"]
    if pn=="n" or abs(tx-ax)<w*0.7:return ax+fr*w*0.4,ay
  if pn in ("n","s","e","w"):return {"n":(cx+fr*w,cy-hh),"s":(cx+fr*w,cy+hh),"e":(cx+hw,cy+fr*h),"w":(cx-hw,cy+fr*h)}[pn]
  if pn in ("ne","nw","se","sw"):tx,ty=cx+(hw if "e" in pn else -hw),cy+(hh if "s" in pn else -hh)
  ux,uy,d=_nv(tx-cx,ty-cy)
  if d<1e-6:return cx+hw,cy
  if sh=="ellipse" or (sh=="pill" and hw<=hh+0.5):t=1/max(_hp(ux/max(hw,1e-6),uy/max(hh,1e-6)),1e-9);return cx+ux*t,cy+uy*t
  if sh=="pill":
    shx=hw-hh
    if abs(uy)>1e-9 and abs(ux*hh/abs(uy))<=shx+1e-6:return cx+ux*hh/abs(uy),cy+(hh if uy>0 else -hh)
    sc=shx if ux>=0 else -shx;t=ux*sc+math.sqrt(max(0,(ux*sc)**2-sc*sc+hh*hh));return cx+ux*t,cy+uy*t
  if sh in ("diamond","hex"):
    pts=(_dpts if sh=="diamond" else _hpts)(cx,cy,w,h);best=1e12
    for i,(px,py) in enumerate(pts):
      x1,y1,sx,sy=px-cx,py-cy,pts[(i+1)%len(pts)][0]-px,pts[(i+1)%len(pts)][1]-py;den=ux*sy-uy*sx
      if abs(den)>1e-9:
        t,u=(x1*sy-y1*sx)/den,(x1*uy-y1*ux)/den
        if 0<t<best and -1e-6<=u<=1+1e-6:best=t
    return (cx,cy) if best>=1e11 else (cx+ux*best,cy+uy*best)
  t=min(hw/abs(ux) if abs(ux)>1e-9 else 1e12,hh/abs(uy) if abs(uy)>1e-9 else 1e12);return cx+ux*t,cy+uy*t

def _rpoly(pts,rad=9):
  d=[f"M {_q(*pts[0])}"]
  for p0,p1,p2 in zip(pts,pts[1:],pts[2:]):
    u1x,u1y,l1=_nv(p0[0]-p1[0],p0[1]-p1[1]);u2x,u2y,l2=_nv(p2[0]-p1[0],p2[1]-p1[1]);r=min(rad,l1*0.45,l2*0.45)
    d.append(f"L {_q(*p1)}" if r<1 else f"L {_q(p1[0]+u1x*r,p1[1]+u1y*r)} Q {_q(*p1)} {_q(p1[0]+u2x*r,p1[1]+u2y*r)}")
  return " ".join(d+[f"L {_q(*pts[-1])}"])

def _pmid(pts):
  sg=[(a,b,_hp(b[0]-a[0],b[1]-a[1])) for a,b in zip(pts,pts[1:])];hf,ac=sum(s[2] for s in sg)/2,0.0
  for a,b,l in sg:
    if ac+l>=hf and l>1e-6:u=(hf-ac)/l;return a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u,(b[0]-a[0])/l,(b[1]-a[1])/l
    ac+=l
  ux,uy,_=_nv(pts[-1][0]-pts[0][0],pts[-1][1]-pts[0][1]);return (pts[0][0]+pts[-1][0])/2,(pts[0][1]+pts[-1][1])/2,ux,uy

# --- 1.40x userSpaceOnUse markers, bilayer pattern, cristae & SVG scoper ---
_MK={"mk-activation":("14 11 10.5 5.5",'<path d="M 1.2 1.2 L 13 5.5 L 1.2 9.8 L 3.8 5.5 Z" fill="{c}"/>'),
  "mk-translocation":("14 11 10.5 5.5",'<path d="M 1.2 1.2 L 13 5.5 L 1.2 9.8 L 3.8 5.5 Z" fill="{c}"/>'),
  "mk-conversion":("14 11 10.5 5.5",'<path d="M 1 1.4 L 12.8 5.5 L 1 9.6 L 4.5 5.5 Z" fill="{c}"/>'),
  "mk-inhibition":("10 18 5.5 9",'<path d="M 5.5 1.4 L 5.5 16.6" fill="none" stroke="{c}" stroke-width="3" stroke-linecap="round"/>'),
  "mk-catalysis":("13 13 6.5 6.5",'<circle cx="6.5" cy="6.5" r="4.8" fill="#FFFFFF" stroke="{c}" stroke-width="2.2"/>'),
  "mk-rev-end":("13 10 10 5",'<path d="M 1 1.2 L 12 5 L 1 8.8 L 3.6 5 Z" fill="{c}"/>'),
  "mk-rev-start":("13 10 3 5",'<path d="M 12 1.2 L 1 5 L 12 8.8 L 9.4 5 Z" fill="{c}"/>'),
  "mk-binding":("11 11 5.5 5.5",'<circle cx="5.5" cy="5.5" r="4" fill="{c}" stroke="#FFFFFF" stroke-width="1"/>'),
  "mk-recruitment":("16 12 12.5 6",'<path d="M 1.4 1.6 L 6.6 6 L 1.4 10.4 M 7.2 1.6 L 12.4 6 L 7.2 10.4" fill="none" stroke="{c}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'),
  "mk-cleavage":("15 15 7.5 7.5",'<circle cx="7.5" cy="7.5" r="5.5" fill="#FFFFFF" stroke="{c}" stroke-width="2"/><path d="M 3.7 11.3 L 11.3 3.7" stroke="{c}" stroke-width="2" stroke-linecap="round"/>'),
  "mk-cofactor":("9 8 7.2 4",'<path d="M 1 1 L 8.2 4 L 1 7 L 2.8 4 Z" fill="{c}"/>')}

def _mk_xml(mid,k,col):mw,mh,rx,ry=_MK[k][0].split();return f'<marker id="{mid}" markerUnits="userSpaceOnUse" markerWidth="{mw}" markerHeight="{mh}" refX="{rx}" refY="{ry}" orient="auto">{_MK[k][1].format(c=_safe_hex(col))}</marker>'
def _bilayer(pid,th):
  t=max(10.0,float(th));r=max(1.8,min(3.4,t*0.145));pt=max(6.8,round(r*3.1,2));cx,yt,yb,ym,dx=pt/2,r+0.5,t-r-0.5,t/2,max(0.8,r*0.36)
  tl="".join(_ln(cx+s*dx,y0,cx+s*dx*0.65,y1,"#D97706",0.8,so=0.52) for y0,y1 in ((yt+r,ym-0.7),(yb-r,ym+0.7)) for s in (-1,1))
  return f'<pattern id="{pid}" width="{pt:.2f}" height="{t:.2f}" patternUnits="userSpaceOnUse"><rect width="{pt:.2f}" height="{t:.2f}" fill="#FDF6E3"/>{tl}{_ci(cx,yt,r,"#F59E0B","#B45309",0.65)}{_ci(cx,yb,r,"#F59E0B","#B45309",0.65)}</pattern>'
def _lof(cx,cy,r=7.0):d=r*0.56;return _ci(cx,cy,r,"#FEE2E2","#B91C1C",1.6)+_pa(f"M {_q(cx-d,cy-d)} L {_q(cx+d,cy+d)} M {_q(cx+d,cy-d)} L {_q(cx-d,cy+d)}",st="#B91C1C",sw=1.6)

def _mito(x,y,w,h,r):
  r,dv,dh=max(8.0,min(r,w*0.3,h*0.32)),(max(11.0,min(h*0.21,30)) if h>=72 else max(5.0,h*0.14)),(max(11.0,min(w*0.14,28)) if w>=120 else max(5.0,w*0.1))
  hw,hh=max(4.2,min(w*0.028,7.2)),max(4.2,min(h*0.048,7.0))
  ev=lambda a,b,pt,cp:[] if b-a<pt*0.65 else [a+(b-a)*(i+1)/(min(cp,max(1,int((b-a)//pt)))+1) for i in range(min(cp,max(1,int((b-a)//pt))))]
  def fd(px,py,tx,ty,nx,ny,h0,dp):
    sh,tp,tb=h0*0.55,dp-h0,dp+h0*0.25;q=lambda a,b:_q(px+tx*a+nx*b,py+ty*a+ny*b)
    return f"L {q(-h0-sh,0)} C {q(-h0,0)} {q(-h0,sh)} {q(-h0,tp)} C {q(-h0,tb)} {q(h0,tb)} {q(h0,tp)} C {q(h0,sh)} {q(h0,0)} {q(h0+sh,0)}"
  txs,bxs=ev(x+max(r+12,w*0.58),x+w-r-12,max(38,hw*6.8),2),ev(x+r+12,x+w-r-12,max(36,hw*6.6),5)
  rys,lys=(ev(y+r+10,y+h-r-10,max(36,hh*6.4),2) if h>=92 else []),(ev(y+max(r+10,34),y+h-r-10,max(36,hh*6.4),2) if h>=100 else [])
  s=[f"M {_q(x+r,y)}",*(fd(p,y,1,0,0,1,hw,dv*0.92) for p in txs),f"L {_q(x+w-r,y)} Q {_q(x+w,y)} {_q(x+w,y+r)}",
     *(fd(x+w,p,0,1,-1,0,hh,dh) for p in rys),f"L {_q(x+w,y+h-r)} Q {_q(x+w,y+h)} {_q(x+w-r,y+h)}",
     *(fd(p,y+h,-1,0,0,-1,hw,dv) for p in reversed(bxs)),f"L {_q(x+r,y+h)} Q {_q(x,y+h)} {_q(x,y+h-r)}",
     *(fd(x,p,0,-1,1,0,hh,dh) for p in reversed(lys)),f"L {_q(x,y+r)} Q {_q(x,y)} {_q(x+r,y)} Z"]
  return " ".join(s),(dv*0.92 if txs else 0),(dv if bxs else 0),(dh if lys or rys else 0)

def _scope_svg(raw,px):
  rs=re.sub;s=rs(r"<!DOCTYPE[^>]*>","",rs(r"<\?xml[^>]*\?>","",raw.lstrip("\ufeff"),1),1).strip()
  if not (mo:=re.search(r"<svg\b([^>]*)>",s,re.I|re.S)):return "0 0 400 300",""
  at,mc=mo.group(1),s.rfind("</svg>");inn=s[mo.end():mc] if mc!=-1 else s[mo.end():]
  dm=lambda k,d:float(m.group(1))*(4/3 if m.group(2).lower()=="pt" else 96 if m.group(2).lower()=="in" else 1) if (m:=re.search(rf'\b{k}\s*=\s*"([0-9.]+)\s*([a-z%]*)"',at)) else d
  vb=mv.group(1).strip() if (mv:=re.search(r'viewBox\s*=\s*"([^"]+)"',at)) else f"0 0 {dm('width',400):.2f} {dm('height',300):.2f}"
  if im:={i:f"{px}{i}" for i in set(re.findall(r'\bid="([^"]+)"',inn))}:
    inn=rs(r'\bid="([^"]+)"',lambda m:f'id="{im.get(m.group(1),m.group(1))}"',inn)
    inn=rs(r'url\(\s*["\']?#([^)"\']+)["\']?\s*\)',lambda m:f'url(#{im.get(m.group(1),m.group(1))})',inn)
    inn=rs(r'\b((?:xlink:)?href)="#([^"]+)"',lambda m:f'{m.group(1)}="#{im.get(m.group(2),m.group(2))}"',inn)
  def _sc(m):
    css=rs(r"/\*.*?\*/","",m.group(1),flags=re.S).replace("<![CDATA[","").replace("]]>","")
    def _rl(rm):
      sl,bd=rm.group(1).strip(),rm.group(2)
      if not sl or sl.startswith("@"):return rm.group(0)
      ps=[f"#{px}root" if q.lower() in ("svg",":root") else f"#{px}root {q}" for x in sl.split(",") if (q:=rs(r"([.#])([A-Za-z_][A-Za-z0-9_\-]*)",lambda c:f"{c.group(1)}{px}{c.group(2)}",x.strip()))]
      return f"{', '.join(ps)}{{{bd}}}"
    return '<style type="text/css">'+rs(r"([^{}]+)\{([^{}]*)\}",_rl,css)+"</style>"
  inn=rs(r"<style[^>]*>(.*?)</style>",_sc,inn,flags=re.I|re.S)
  inn=rs(r'\bclass="([^"]+)"',lambda m:'class="'+" ".join(f"{px}{c}" for c in m.group(1).split())+'"',inn)
  return vb,rs(r'\bpaint\x2dorder\s*[:=]\s*("[^"]*"|[^;"}]+;?)',"",inn)

class Canvas:
  """Composable Nature Reviews-style 2D SVG diagramming engine."""
  def __init__(self,width=1320,height=840,title="",subtitle="",case_id="",quant_vlim=3.5,quant_label="log2FC",lang="en",bg="#FFFFFF",default_source_ref=None,**_extra):
    self.width,self.height,self.title,self.subtitle,self.case_id=float(width),float(height),str(title or ""),str(subtitle or ""),str(case_id or "")
    self.quant_vlim,self.quant_label=max(abs(float(quant_vlim or 3.5)),1e-6),str(quant_label or "log2FC")
    self.lang,self.bg,self.default_source_ref=("zh" if str(lang or "en").lower().startswith("zh") else "en"),_safe_hex(bg,"#FFFFFF"),default_source_ref
    self._sf=min(1.10,max(1.0,self.width/1320.0));self._fmin=min(13.4,round(max(12.2,self.width*4.75/510.24),1))
    self.palette=load_palette();self.font=self.palette["font_stack"].get("sans",FONT_STACK);self._fe=_esc(self.font)
    self._L={l:[] for l in LAYERS};self._cmk,self._bp,self._ed,self._ct={},{},[],[]
    self._observations=[];self._bindings=[];self._scales=[];self._requirements={}
    self._nodes,self._edges={},{};self._pn,self._cp,self._og,self._mm,self._ch,self.decisions=[],[],[],[],[],[]
    self._uk,self._ue,self._up,self._lboxes,self._erecs,self._cboxes,self._mems=[],[],[],[],[],[],[]
    self._has_log2fc_context=self._has_na=self._has_lof=self._has_conflict=self._ew_used=self._has_sig=False
    self._ew_rng=None;self._eseq=self._cs=0;self._bot=24.0
    if self.title or self.subtitle:
      mx,av,yr,ch=28.0,max(200.0,self.width-56),44.0,[_rc(28.0,8,self.width-56,3.5,1.75,fill="#1E3A8A")]
      tf0,sf0=round(max(19.0,self._fmin+5.5),1),round(max(12.6,self._fmin),1)
      if self.title:tc=_flat(self.title);ch.append(self._tx(mx,32.0,f"<tspan>{_esc(tc)}</tspan>",min(tf0,max(self._fmin+1.5,tf0*av/max(_mpx(tc,tf0,1),1))),"700",tid="fig-title"))
      if self.subtitle:sc=_flat(self.subtitle);ch.append(self._tx(mx,53.0,f"<tspan>{_esc(sc)}</tspan>",min(sf0,max(self._fmin,sf0*av/max(_mpx(sc,sf0),1))),fill="#475569",tid="fig-subtitle"));yr=63.0
      self._L["layer-chrome"].extend(ch+[_ln(mx,yr,self.width-mx,yr,"#E2E8F0")]);self._bot=yr+8

  @property
  def content_top(self):return 72.0 if self.title and self.subtitle else (50.0 if self.title else 20.0)
  def _tx(self,x,y,inn,fs=11,wt="400",fill="#0F172A",anc="",it=False,tid="",**kw):
    a=(f' id="{_esc(tid)}"' if tid else "")+(f' text-anchor="{anc}"' if anc and anc!="start" else "")+(f' font-weight="{wt}"' if wt and wt!="400" else "")+(' font-style="italic"' if it else "")+_ka(kw)
    return f'<text{a} x="{x:.1f}" y="{y:.1f}" font-family="{self._fe}" font-size="{fs:.1f}" fill="{fill}">{inn}</text>'
  def _tr(self,y):
    if y>self._bot:self._bot=float(y)
  def _tok(self,ch,nh):self._cs+=1;k=f"__BIO_CAT_{self._cs}__";self._ct.append((k,ch,nh));return k
  def _mkc(self,base,col,df):
    if not base:return None
    if (c:=_safe_hex(col,df)).upper()==df.upper():return base
    cid=f"{base}-{c[1:].lower()}";self._cmk.setdefault(cid,_mk_xml(cid,base,c));return cid
  def _reg(self,nid,sid,lbl,sub,k,sh,cx,cy,w,h,comp,sp,v,na,lof,ptm,cf,ref,**kw):
    sref=ref if ref is not None else self.default_source_ref
    self._nodes[nid]={"id":nid,"svg_id":sid,"label":lbl,"sublabel":sub,"kind":k,"shape":sh,"cx":float(cx),"cy":float(cy),"w":float(w),"h":float(h),"compartment":comp,"species":sp,"log2fc":v,"is_na":na,"lof":bool(lof),"ptm":ptm,"conflict":bool(cf),"source_ref":sref,"_ac":comp in (None,""),**kw}
  def _rcb(self,cid,k,lbl,x,y,w,h,pr):
    s=str(k or "").strip().lower()
    s="mitochondrion" if s in ("mitochondrion","mito","mitochondria") else s if s and s!="generic" else re.sub(r"\s+","_",_flat(lbl).lower()).strip("_") or str(cid)
    self._cboxes.append((cid,s,float(x),float(y),float(w),float(h),pr))
  def _infer_comp(self,n):
    c,ir=n.get("compartment"),n.get("kind")=="receptor" or n.get("_rec")
    if not n.get("_ac") and c:return c
    cx,cy=n["cx"],n["cy"]
    if n.get("anchor_axis") or any(_psd(cx,cy,*m[:4])<=m[4]*0.5+12.0 for m in self._mems):return "membrane"
    if hs:=[b for b in self._cboxes if b[2]<=cx<=b[2]+b[4] and b[3]<=cy<=b[3]+b[5]]:return min(hs,key=lambda b:(-b[6],b[4]*b[5]))[1]
    return c or "unknown"
  def raw(self,layer:str,xml:str)->None:
    """Append raw SVG to semantic layer (accepts 'layer-badges' or shorthand 'badges')."""
    k=str(layer or "annotations").strip().lower()
    (self._ed if k=="defs" else self._L[_LALIAS.get(k,"layer-annotations")]).append(str(xml))
  def require(self,req_id,description):
    if not req_id or req_id in self._requirements:raise ValueError("duplicate or empty requirement")
    self._requirements[req_id]=description

  def add_decision(self,text:str)->None:
    if s:=str(text or "").strip():self.decisions.append(s)

  def _ptm(self,cx,cy,code,fs=None,rec=True):
    fz,tx=round(max(float(fs) if fs is not None else 10.2*self._sf,self._fmin),1),_flat(code);ky=tx.split("-",1)[0].split(":",1)[0].strip()
    pm=self.palette["ptm_badges"];st=pm.get(ky) or pm.get("P",_DPTM);ph=round(max(15.5,fz*1.48),1);pw=max(ph+2.0,_mpx(tx,fz,1)+8.5)
    if rec:
      if (ky or tx) not in self._up:self._up.append(ky or tx)
      self._lboxes.append((cx-pw/2,cy-ph/2,pw,ph))
    return f'<g class="ptm-badge">{_rc(cx-pw/2,cy-ph/2,pw,ph,ph/2,st["fill"],st["stroke"],1.2)}{self._tx(cx,cy+fz*0.35,_esc(tx),fz,"700",st["text"],"middle")}</g>',pw

  def _badges(self,nid,cx,cy,w,h,ptm=None,ppos="ne",lof=False,cf=False,sig=None):
    hw,hh,pk=w/2,h/2,str(ppos or "ne").lower()
    pm={"ne":(cx+hw-4,cy-hh),"nw":(cx-hw+4,cy-hh),"se":(cx+hw-4,cy+hh),"sw":(cx-hw+4,cy+hh),"n":(cx,cy-hh-2),"s":(cx,cy+hh+2),"e":(cx+hw+3,cy),"w":(cx-hw-3,cy)}
    pl=[ptm.strip()] if isinstance(ptm,str) and ptm.strip() else [str(x).strip() for x in ptm if str(x).strip()] if isinstance(ptm,(list,tuple)) else []
    out=[]
    if pl:
      bx,by=pm.get(pk,pm["ne"]);sd=-1 if "e" in pk else 1
      for c in pl[:4]:x0,pw=self._ptm(bx,by,c);out.append(x0);bx+=sd*(pw+3)
    if lof:self._has_lof=True;out.append(f'<g class="lof-badge">{_lof(*pm["nw" if pl and pk=="ne" else "ne"],7.2)}</g>')
    if cf:self._has_conflict=True;fx,fy=pm["sw" if pl and pk=="se" else "se"];ff=self._fmin;cr=round(max(7.0,ff*0.66),1);out.append('<g class="conflict-badge">'+_ci(fx,fy,cr,"#FEF3C7","#D97706",1.3)+self._tx(fx,fy+ff*0.34,"\u2020",ff,"700","#92400E","middle")+"</g>")
    if (st_:=_sig_txt(sig)):
      self._has_sig=True;sf_=self._fmin;sw_,sh_=max(18.0,_mpx(st_,sf_,1)+8.0),round(max(15.0,sf_*1.26),1)
      sx_,sy_=cx+hw-sw_/2+4.0,(cy-hh-sh_-3.5 if (bool(pl) and pk=="ne") or (lof and not (pl and pk=="ne")) else cy-hh-sh_/2+1.0)
      out.append(f'<g class="sig-badge">{_rc(sx_-sw_/2,sy_-sh_/2,sw_,sh_,sh_/2,"#FFFFFF","#B91C1C",1.0,fo=0.95)}{self._tx(sx_,sy_+sf_*0.36,_esc(st_),sf_,"700","#B91C1C","middle")}</g>');self._lboxes.append((sx_-sw_/2,sy_-sh_/2,sw_,sh_))
    if out:self._L["layer-badges"].append(f'<g id="badges-{_sid(nid)}">{"".join(out)}</g>')

  def _ml(self,lns,cx,cy,col,na_a=None,tid=""):
    hs,gs=[],[]
    for i,(t,fs,_,_) in enumerate(lns):
      ex=round(max(2.6,fs*0.24),1) if _hsup(t) else 0;hs.append(fs*1.18+(ex/2 if i==0 else 0))
      if i:gs.append(2.2+ex)
    yc,rs,ts=cy-(sum(hs)+sum(gs))/2,[],[]
    for i,(t,fs,wt,ig) in enumerate(lns):
      by=yc+hs[i]*0.78
      if na_a:rw,rh=_mpx(t,fs,wt in ("600","700","bold"))+5,fs*1.06;rs.append((cx-rw/2,by-fs*0.84,rw,rh))
      ts.append(self._tx(cx,by,_rich(t,fs,ig),fs,wt,col,"middle",tid=tid if i==0 else ""));yc+=hs[i]+(gs[i] if i<len(gs) else 0)
    bds=[]
    if na_a and rs:
      tot=sum(a*b for _,_,a,b in rs);sc=math.sqrt(na_a*0.48/tot) if tot>na_a*0.48>0 else 1
      bds=[f'<path d="M {_q(rx+(rw-w_)/2,ry+(rh-h_)/2)} h {w_:.1f} v {h_:.1f} h -{w_:.1f} Z" fill="#FFFFFF" fill-opacity="0.88" data-role="na-halo"/>' for rx,ry,rw,rh in rs for w_,h_ in ((rw*sc,rh*min(1,max(0.76,sc))),)]
    return "".join(bds+ts)

  def _ovl(self,cx,cy,rw,rh,pd=2.5):
    x0,y0,x1,y1=cx-rw/2-pd,cy-rh/2-pd,cx+rw/2+pd,cy+rh/2+pd
    nv=sum(max(0.0,min(x1,n["cx"]+n["w"]/2)-max(x0,n["cx"]-n["w"]/2))*max(0.0,min(y1,n["cy"]+n["h"]/2)-max(y0,n["cy"]-n["h"]/2)) for n in self._nodes.values())
    lv=sum(max(0.0,min(x1,bx+bw)-max(x0,bx))*max(0.0,min(y1,by+bh)-max(y0,by)) for bx,by,bw,bh in self._lboxes)
    return nv+1.2*lv+(400.0 if cx-rw/2<6 or cx+rw/2>self.width-6 or cy-rh/2<6 or cy+rh/2>max(self.height,self._bot)-6 else 0.0)

  def _hlm(self,t,fs=None):
    fz=round(max(float(fs) if fs is not None else 10.5*self._sf,self._fmin),1);ls=_wrap(t,160,fz)
    return ls,fz,max((_mpx(l,fz) for l in ls),default=12)+9,len(ls)*fz*1.18+4.5+sum(round(max(2.6,fz*0.24),1) for l in ls if _hsup(l))

  def _ctab(self,x,y,w,label,fs,fg,st,tid="",tx_off=12.0,center=False):
    if not (s:=str(label or "").strip()):return 0.0
    f=min(fs,max(self._fmin,fs*max(40,w-32)/max(_mpx(s,fs,1),1)));tw,th=min(max(36.0,w-16.0),_mpx(s,f,1)+16.0),round(max(20.0,f*1.58),1)
    tx0,ty0=(x+(w-tw)/2 if center else max(x+6.0,min(x+w-tw-8.0,x+tx_off))),y-2.0
    self._L["layer-annotations"].append(f'<g class="container-tab">{_rc(tx0,ty0,tw,th,th/2,"#FFFFFF",st,1.3,fo=0.96)}{self._tx(tx0+tw/2,ty0+th/2+f*0.35,_rich(s,f),f,"700",fg,"middle",tid=tid)}</g>')
    self._lboxes.append((tx0,ty0,tw,th));return th

  # --- Containers ---
  def add_panel(self,pid,title,x,y,w,h,letter=None,fill="#FFFFFF",stroke="#CBD5E1",**_extra):
    pf,lf=round(max(13.0,self._fmin+1.0),1),round(max(12.2,self._fmin),1);sid,hdr=_sid(pid,"panel"),(round(max(30.0,pf*2.25),1) if title or letter else 0.0)
    p=[f'<g id="{sid}">',_rc(x+1.5,y+1.5,w,h,8,"#0F172A",fo=0.06),_rc(x,y,w,h,8,_safe_hex(fill,"#FFFFFF"),_safe_hex(stroke,"#CBD5E1"),1.3)]
    bw_l,bh_l=max(20.0,lf*1.65),max(19.0,lf*1.5);tx=x+(15+bw_l if letter else 12)
    if letter:yb=y+(hdr-bh_l)/2;p.append(_rc(x+9,yb,bw_l,bh_l,4,"#0F172A")+self._tx(x+9+bw_l/2,yb+bh_l/2+lf*0.35,_esc(_flat(letter)[:3]),lf,"700","#FFFFFF","middle"))
    if title:f=min(pf,max(self._fmin,pf*max(40,x+w-tx-10)/max(_mpx(title,pf,1),1)));p.append(self._tx(tx,y+hdr*0.67,_rich(title,f),f,"700",tid=f"{sid}-title"))
    if hdr:p.append(_ln(x+1,y+hdr,x+w-1,y+hdr,"#E2E8F0"))
    self._L["layer-panels"].append("".join(p)+"</g>");self._pn.append({"id":pid,"svg_id":sid,"req_id":_extra.get("req_id"),"letter":letter,"title":title,"x":x,"y":y,"w":w,"h":h});self._tr(y+h);return (x+12,y+hdr+12,max(10,w-24),max(10,h-hdr-24))

  def add_compartment(self,cid,label,x,y,w,h,kind="cytosol",dashed=False,fill=None,stroke=None,**_extra):
    cf,sid,c=round(max(12.2,self._fmin),1),_sid(cid,"comp"),self.palette["compartments"].get(kind,_DCP);st=_safe_hex(stroke,c["stroke"]) if stroke else c["stroke"]
    th=self._ctab(x,y,w,label,cf,c.get("title","#334155"),st,f"{sid}-label",12.0);hdr=round(max(22.0,th+2.0),1) if th else 0.0
    self._L["layer-compartments"].append(f'<g id="{sid}">'+_rc(x,y,w,h,10,_safe_hex(fill,c["fill"]) if fill else c["fill"],st,1.4,sd="7,4" if dashed else None)+"</g>")
    self._cp.append({"id":cid,"label":label,"kind":kind,"x":x,"y":y,"w":w,"h":h});self._rcb(cid,kind,label,x,y,w,h,1);self._tr(y+h);return (x+12,y+hdr+4,max(10,w-24),max(10,h-hdr-16))

  def add_membrane(self,mid,x1,y1,x2,y2,thickness=20.0,label=None,style="bilayer",**_extra):
    sid,dx,dy=_sid(mid,"mem"),float(x2)-float(x1),float(y2)-float(y1)
    ln,deg,t=max(1,_hp(dx,dy)),math.degrees(math.atan2(dy,dx)),max(6,float(thickness));ht=t/2
    if style=="dashed":bd=_ln(x1,y1,x2,y2,"#B45309",2.2,sd="8,5")
    else:
      if style=="bilayer":pk=f"pat-bilayer-h-{max(10,t):.1f}".replace(".","p");self._bp.setdefault(pk,_bilayer(pk,t));bf,bt,bsw=f"url(#{pk})",t,0.9
      else:bf,bt,bsw="#FEF3C7",t*0.55,1.2
      r_=lambda rx,ry:_rc(rx,ry,ln,bt,3,bf,"#B45309",bsw,id=f"{sid}-bilayer",cls="membrane-bilayer")
      bd=r_(min(x1,x2),y1-bt/2) if abs(dy)<1e-3 else f'<g transform="translate({x1:.1f},{y1:.1f}) rotate({deg:.3f})">{r_(0,-bt/2)}</g>'
    lx_xml=""
    if label:
      mf=round(max(10.2*self._sf,self._fmin),1);lw,lh,hz=_mpx(label,mf,1)+12,round(max(16.5,mf*1.5),1),abs(dy)<=abs(dx)
      lx=max(6+lw/2,min(self.width-6-lw/2,(max(x1,x2)-lw/2-8) if hz and ln>lw+28 else (x1+x2)/2));ly=max(10+lh/2,min(y1,y2)-(ht if hz else 0)-8-lh/2)
      lx_xml=_rc(lx-lw/2,ly-lh/2,lw,lh,3,"#FFFFFF","#E2B86A",0.8,fo=0.92)+self._tx(lx,ly+mf*0.35,_rich(label,mf),mf,"600","#92400E","middle")
      self._lboxes.append((lx-lw/2,ly-lh/2,lw,lh))
    self._L["layer-membrane"].append(f'<g id="{sid}">{bd}{lx_xml}</g>');self._mm.append({"id":mid,"x1":x1,"y1":y1,"x2":x2,"y2":y2,"thickness":t,"style":style});self._mems.append((float(x1),float(y1),float(x2),float(y2),float(t)));self._tr(max(y1,y2)+ht);return mid

  def add_cell(self,cid,label,x,y,w,h,kind="t_cell",membrane_thickness=11.0,row_label=None,**_extra):
    cm=self.palette["compartments"];sid,c=_sid(cid,"cell"),cm.get(kind,cm.get("t_cell",_DCP))
    st,tc,mt,ro=c["stroke"],c.get("title","#1E293B"),max(4,min(float(membrane_thickness),min(w,h)*0.14)),min(28,min(w,h)*0.18)
    p=[f'<g id="{sid}">',_rc(x,y,w,h,ro,c.get("ring","#E2E8F0"),st,1.9,cls="membrane-bilayer"),_rc(x+mt,y+mt,w-2*mt,h-2*mt,max(8,ro-mt*0.75),c["fill"],st,1.2,so=0.85)]
    rlw,rf,cf=0.0,self._fmin,round(max(12.4,self._fmin+0.5),1);rh_l=round(max(18.0,rf*1.55),1)
    if row_label:rlw=_mpx(row_label,rf,1)+14;rxp,ryp=x+w-mt-rlw-8,y+mt+6;p.append(_rc(rxp,ryp,rlw,rh_l,rh_l/2,"#FFFFFF",st)+self._tx(rxp+rlw/2,ryp+rh_l/2+rf*0.35,_rich(row_label,rf),rf,"700",tc,"middle"))
    if label:f=min(cf,max(self._fmin,cf*max(40,w-2*mt-rlw-28)/max(_mpx(label,cf,1),1)));p.append(self._tx(x+mt+12,y+mt+max(19.0,cf*1.5),_rich(label,f),f,"700",tc,tid=f"{sid}-label"))
    ck=(re.sub(r"\s+","_",_flat(label).lower()).strip("_") or "cytosol") if kind=="t_cell" and label and "t cell" not in _flat(label).lower() and "treg" not in _flat(label).lower() else kind
    self._L["layer-compartments"].append("".join(p)+"</g>");self._cp.append({"id":cid,"label":label,"kind":kind,"x":x,"y":y,"w":w,"h":h});self._rcb(cid,ck,label,x,y,w,h,2);self._tr(y+h)
    hdr,pd=(round(max(26.0,cf*2.05),1) if label or row_label else 0),mt+10;return (x+pd,y+mt+hdr+6,max(10,w-2*pd),max(10,h-2*mt-hdr-16))

  def add_organelle(self,oid,label,x,y,w,h,kind="mitochondrion",**_extra):
    sid,k,of,ct=_sid(oid,"org"),str(kind or "mitochondrion").lower(),round(max(11.8,self._fmin),1),self._ctab;p=[f'<g id="{sid}">']
    if k in ("mitochondrion","mito","mitochondria"):
      ro,pd=max(16,min(48,min(w,h)*0.28)),max(6,min(11,min(w,h)*0.055));ix,iy,iw,ih,ri=x+pd,y+pd,max(20,w-2*pd),max(20,h-2*pd),max(10,ro-pd*0.85)
      cd,dt,db,ds=_mito(ix,iy,iw,ih,ri);p.append(_rc(x,y,w,h,ro,"#F5E2E2","#B97575",2)+_pa(cd,"#FCF6F6","#C98A8A",1.6,0,slj="round"))
      th=ct(x,y,w,label,of,"#7F1D1D","#B97575",f"{sid}-label",max(16.0,ro*0.55));tc=max(24,dt+6,th-pd+8 if th else 14);ret=(ix+ds+6,iy+tc,max(16,iw-2*ds-12),max(16,ih-tc-db-6))
    elif k=="nucleus":
      ro,g=max(18,min(42,min(w,h)*0.22)),6.5
      p.append(_rc(x,y,w,h,ro,"#E9ECF8","#64748B",1.8,sd="14,6")+_rc(x+g,y+g,w-2*g,h-2*g,max(10,ro-g),"#F4F6FC","#475569",1.4,sd="9,5")+"".join(_rc(x+w*f-4,py,8,g+3,2,"#475569") for f,py in ((0.48,y-1.5),(0.72,y-1.5),(0.28,y+h-g-1.5),(0.52,y+h-g-1.5),(0.76,y+h-g-1.5))))
      th=ct(x,y,w,label,of,"#312E81","#64748B",f"{sid}-label",max(16.0,ro*0.55));th0=max(24.0,th-g+8 if th else 12.0);ret=(x+g+12,y+g+th0,max(16,w-2*g-24),max(16,h-2*g-th0-10))
    elif k in ("er","golgi"):
      is_e=k=="er";st_c="#9F8CC9" if is_e else "#7CB39D"
      p.append(_rc(x,y,w,h,16,"#F5F3FA" if is_e else "#F2F8F5",st_c,1.6 if is_e else 1.5))
      if is_e:
        st=max(3,int((w-30)//34));sw=(w-30)/st
        for i in range(2):
          if (yy:=y+h-12-i*11.5)>y+28:
            ts=" ".join(f"Q {_q(x+15+(j+0.5)*sw,yy-3.2+(3.4 if j%2==0 else -3.4))} {_q(x+15+(j+1)*sw,yy-3.2)}" for j in range(st))
            bs=" ".join(f"Q {_q(x+15+(j+0.5)*sw,yy+2.6+(3.4 if j%2==0 else -3.4))} {_q(x+15+j*sw,yy+2.6)}" for j in range(st-1,-1,-1))
            p.append(_pa(f"M {_q(x+15,yy-3.2)} {ts} C {_q(x+w-11,yy-3.2)} {_q(x+w-11,yy+2.6)} {_q(x+w-15,yy+2.6)} {bs} C {_q(x+11,yy+2.6)} {_q(x+11,yy-3.2)} {_q(x+15,yy-3.2)} Z","#EAE3FA","#8B72BE",1.15,0,slj="round"))
            if i==0:p.append("".join(_ci(x+15+(j+0.5)*sw,yy+4.8+(2.4 if j%2==0 else -1.0),1.5,"#6D28D9",fo=0.75) for j in range(st)))
      else:
        xc=x+w/2
        for i in range(3):
          gy,ghw=y+h-10-i*9.0,(w-38)*(1-i*0.13)/2
          if ghw>=14 and gy>y+28:
            ar=min(8.5,ghw*0.18);xl,xr=xc-ghw,xc+ghw
            p.append(_pa(f"M {_q(xl,gy-2.2)} Q {_q(xc,gy-ar-2)} {_q(xr,gy-2.2)} C {_q(xr+4.2,gy-2.2)} {_q(xr+4.2,gy+2.8)} {_q(xr,gy+2.8)} Q {_q(xc,gy-ar+2.2)} {_q(xl,gy+2.8)} C {_q(xl-4.2,gy+2.8)} {_q(xl-4.2,gy-2.2)} {_q(xl,gy-2.2)} Z","#D8F1E6","#0F766E",1.15,0,slj="round"))
        p.append("".join(_ci(a,b,r_,"#D1EFE3","#5CA389",1) for a,b,r_ in ((x+w-12,y+h-18,3.8),(x+w-19,y+h-28,2.6),(x+12,y+h-16,3.4))))
      th=ct(x,y,w,label,of,"#4C1D95" if is_e else "#065F46",st_c,f"{sid}-label",14.0);th0=max(24.0,th+6 if th else 12.0);ret=(x+12,y+th0,max(16,w-24),max(16,h-(th0+28 if is_e else th0+30)))
    else:
      fl,fi,st,tc=("#FDEBD8","#FEF6EE","#D97706","#9A3412") if k=="lysosome" else ("#DBEAFE","#EFF6FF","#3B82F6","#1E40AF");ro=min(w,h)*0.48
      p.append(_rc(x,y,w,h,ro,fl,st,1.6)+_rc(x+5,y+5,w-10,h-10,max(6,ro-5),fi,st,1,so=0.75))
      th=ct(x,y,w,label,of,tc,st,f"{sid}-label",center=True);th0=max(24.0,th+6 if th else 12.0);ret=(x+14,y+th0,max(12,w-28),max(12,h-th0-10))
    self._L["layer-organelles"].append("".join(p)+"</g>");self._og.append({"id":oid,"label":label,"kind":k,"x":x,"y":y,"w":w,"h":h});self._rcb(oid,k,label,x,y,w,h,3);self._tr(y+h);return ret

  # --- Entities ---
  def _es(self,k,lfc,na0,fov,sov):
    v,na=_cq(lfc,na0);c=self.palette["nodes"].get(k,_DND)
    if na:self._has_na=True;ns=self.palette["na_style"];return None,True,"url(#pat-na-hatch)",ns["stroke"],"#0F172A",ns["dasharray"]
    if v is not None:self._has_log2fc_context=True;fx,tx=map_rdbu_r(v,self.quant_vlim);return v,False,fx,(_dark(fx,0.34) if _lum(fx)<0.78 else "#475569"),tx,None
    if fov:fx=_safe_hex(fov,c["fill"]);return None,False,fx,(_safe_hex(sov,c["stroke"]) if sov else c["stroke"]),_best_text_color(fx),None
    return None,False,self._tok(c["fill"],"#F8FAFC" if k=="process" else "#F1F5F9"),(_safe_hex(sov,c["stroke"]) if sov else self._tok(c["stroke"],"#64748B")),_best_text_color(c["fill"]),None

  def _qs(self,lbl,sub,v,na):
    cb=f"{lbl} {sub or ''}";o=[cs] if sub and (cs:=re.sub(r"^\s*[·•]\s*|\s*[·•]\s*$","",str(sub).strip())) else []
    if na and not _NA_R.search(cb):o.append("NA")
    elif v is not None and not _NUM_R.search(cb):o.append(f"{self.quant_label} {_sgn(v,2)}")
    return o

  def add_node(self,nid,label,cx,cy,w=136,h=48,kind="protein",shape=None,sublabel=None,log2fc=None,is_na=False,
               lof=False,ptm=None,ptm_pos="ne",conflict=False,italic=None,auto_size=True,compartment=None,
               species="unknown",source_ref=None,fill=None,stroke=None,significance=None,size_scale=None,**_extra):
    if "weight" in _extra:
      import warnings
      warnings.warn("weight is edge-only. Use size_scale for node dimensions.", UserWarning, stacklevel=2)
    unknown=set(_extra)-set(_META_K)-{"in_"}
    if unknown: raise TypeError("unknown node option(s): "+str(sorted(unknown)))
    if log2fc is not None and is_na:raise ValueError("numeric and missing channels conflict")
    comp,k=_cm(_extra,compartment),str(kind or "protein").lower()
    sh=str(shape or self.palette["nodes"].get(k,_DND).get("shape","rect")).lower()
    sh=sh if sh in ("rect","pill","ellipse","diamond","hex","complex") else "rect"
    if k not in self._uk:self._uk.append(k)
    v,na,fl,st,tc,sd=self._es(k,log2fc,is_na,fill,stroke)
    if lof and not na:sd="5,3"
    ssv,ssna=_cq(size_scale);ss=max(0.85,min(1.35,ssv)) if ssv is not None and not ssna else 1.0
    fm,fs=round(max(12.2*self._sf,self._fmin+1.6),1),round(max(10.5*self._sf,self._fmin),1)
    px={"pill":22,"ellipse":22,"hex":24,"diamond":30}.get(sh,16);bw,bh,lbl=float(w)*(ss if ss<1 else 1.0),float(h)*(ss if ss<1 else 1.0),str(label or nid).strip();subs=self._qs(lbl,sublabel,v,na)
    ml,sl=_wrap(lbl,max(36,bw-2*px),fm,1),[l for s in subs for l in _wrap(s,max(36,bw-2*px),fs)]
    if auto_size:
      if (rw:=max([_mpx(l,fm,1) for l in ml]+[_mpx(l,fs) for l in sl]+[0])+2*px)>bw:
        bw=min(math.ceil(rw),360.0);ml,sl=_wrap(lbl,max(36,bw-2*px),fm,1),[l for s in subs for l in _wrap(s,max(36,bw-2*px),fs)]
      am=[(l,fm) for l in ml]+[(l,fs) for l in sl]
      bh=max(bh,math.ceil(sum(f*1.18+(round(max(2.6,f*0.24),1) if _hsup(t) else 0) for t,f in am)+max(0,len(am)-1)*2.2+2*(18 if sh=="diamond" else 12 if sh in ("ellipse","complex") else 9.5)))
      if sh=="diamond":bw=max(bw,bh*1.45)
    if ss>1.0:bw,bh=round(bw*ss,1),round(bh*ss,1)
    sid,x0,y0=_sid(nid,"node"),cx-bw/2,cy-bh/2;da=f' stroke-dasharray="{sd}"' if sd else ""
    rx_r=bh/2 if sh=="pill" else 8 if sh=="complex" else min(12.0,bh*0.34) if k=="tf" and sh=="rect" else 6
    if sh=="ellipse":shd,bd=f'<ellipse cx="{cx+1.5:.1f}" cy="{cy+1.5:.1f}" rx="{bw/2:.1f}" ry="{bh/2:.1f}" fill="#0F172A" fill-opacity="0.06"/>',f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{bw/2:.1f}" ry="{bh/2:.1f}" fill="{fl}" stroke="{st}" stroke-width="1.7"{da}/>'
    elif sh in ("diamond","hex"):pts=(_dpts if sh=="diamond" else _hpts)(cx,cy,bw,bh);shd,bd=f'<polygon points="{_ply(pts,1.5)}" fill="#0F172A" fill-opacity="0.06"/>',f'<polygon points="{_ply(pts)}" fill="{fl}" stroke="{st}" stroke-width="1.7"{da}/>'
    else:
      shd=_rc(x0+1.5,y0+1.5,bw,bh,rx_r,"#0F172A",fo=0.06)
      bd=_rc(x0,y0,bw,bh,rx_r,fl,st,1.7,sd=sd)+(_rc(x0+3.6,y0+3.6,max(4,bw-7.2),max(4,bh-7.2),5,"none",st,1,sd="4,3",so=0.82)+_pa(" ".join(f"M {_q(cx+s*(bw/2-8.5),cy-6)} L {_q(cx+s*(bw/2-6),cy-6)} L {_q(cx+s*(bw/2-6),cy+6)} L {_q(cx+s*(bw/2-8.5),cy+6)}" for s in (-1,1)),st=st,sw=1.25,so=0.78) if sh=="complex" else "")
    it=bool(italic) if italic is not None else k=="gene"
    self._L["layer-nodes"].append(f'<g id="{sid}" data-kind="{_esc(k)}">{shd}{bd}{self._ml([(l,fm,"700",it) for l in ml]+[(l,fs,"500",0) for l in sl],cx,cy,tc,bw*bh if na else None,f"{sid}-label")}</g>')
    self._badges(nid,cx,cy,bw,bh,ptm,ptm_pos,lof,conflict,significance);self._reg(nid,sid,lbl,sublabel,k,sh,cx,cy,bw,bh,comp,species,v,na,lof,ptm,conflict,source_ref,**_exm({**_extra,"significance":significance,"size_scale":size_scale}));self._tr(cy+bh/2+8);return nid

  def add_receptor(self,rid,label,cx,cy,w=130,h=46,orientation="h",archetype="dimer",kind="receptor",sublabel=None,
                   log2fc=None,is_na=False,lof=False,ptm=None,compartment=None,species="unknown",source_ref=None,**_extra):
    comp,k,ar,ori=_cm(_extra,compartment,"membrane"),str(kind or "receptor").lower(),str(archetype or "dimer").lower(),("v" if str(orientation or "h").lower().startswith("v") else "h")
    cx,cy,ori=_science.anchor(self._mm,ar,cx,cy,ori,_extra)
    if k not in self._uk:self._uk.append(k)
    v,na,fl,st,tc,sd=self._es(k,log2fc,is_na,_extra.get("fill"),_extra.get("stroke"))
    if lof and not na:sd="5,3"
    fm,fs=round(max(11.6*self._sf,self._fmin+0.8),1),round(max(10.2*self._sf,self._fmin),1)
    lbl=str(label or rid).strip();subs=self._qs(lbl,sublabel,v,na)
    bw,ph=max([float(w),_mpx(lbl,fm,1)+28]+[_mpx(s,fs)+24 for s in subs]),max(float(h),math.ceil(fm*1.22+len(subs)*(fs*1.22+2.4)+14))
    hw,hh,ov,sid=bw/2,ph/2,(0.0 if ar=="peripheral" else 12.5),_sid(rid,"rec");rm,sm=(hh if ori=="h" else hw),(hw if ori=="h" else hh);sy=rm+ov
    if ar=="single_pass":mf=_rc(cx-6,cy-sy+5,12,sy*2-10,4,fl,st,1.4,sd=sd)+_pa(f"M {_q(cx-14,cy-sy)} C {_q(cx-14,cy-rm-1)} {_q(cx+14,cy-rm-1)} {_q(cx+14,cy-sy)}",st=st,sw=2.2)+_pa(f"M {_q(cx-10,cy+rm)} C {_q(cx-10,cy+sy)} {_q(cx+10,cy+sy)} {_q(cx+10,cy+rm)}",fl,st,1.4)
    elif ar=="channel":
      gx=min(26,sm*0.44)
      mf="".join(_rc(cx+s*gx-(10 if s<0 else 0),cy-sy+1,10,sy*2-2,5,fl,st,1.5,sd=sd) for s in (-1,1))+_rc(cx-5,cy-sy+1,10,sy*2-2,2,"#FFFFFF",st,0.9,so=0.6)+_pa(" ".join(f"M {_q(cx+sx*11,cy+sy_*sy)} Q {_q(cx+sx*5,cy+sy_*(rm+2))} {_q(cx+sx*5,cy+sy_*rm)}" for sx in (-1,1) for sy_ in (-1,1)),st=st,sw=1.5)+"".join(_ln(cx,cy+s*(rm-1),cx,cy+s*(sy+1),st,1.5,sd="2.5,2") for s in (-1,1))
    elif ar=="gpcr":
      tw=min(sm*1.56,84);sp,sx,hb=tw/7,cx-tw/2,rm+5.5
      mf="".join(_rc(sx+i*sp+1,cy-hb,max(4.0,sp-2.2),hb*2,2.4,fl,st,1.15)+(_pa(f"M {_q(sx+(i+0.5)*sp,cy+(-hb if i%2==0 else hb))} Q {_q(sx+(i+1)*sp,cy+(-sy-3 if i%2==0 else sy+3))} {_q(sx+(i+1.5)*sp,cy+(-hb if i%2==0 else hb))}",st=st,sw=1.45,cap=0) if i<6 else "") for i in range(7))
    elif ar=="peripheral":mf=_pa(" ".join(f"M {_q(cx+s*10,cy+rm-1)} q {s*3} 5 0 10" for s in (-1,1)),st=st,sw=1.6)
    elif ar=="antibody_y":mf=_pa(" ".join(f"M {_q(cx+s*6,cy-rm)} L {_q(cx+s*20,cy-sy-1)} M {_q(cx+s*4,cy+rm)} L {_q(cx+s*4,cy+sy)}" for s in (-1,1))+f" M {_q(cx-4,cy+rm+4)} L {_q(cx+4,cy+rm+4)}",st=st,sw=2.8,slj="round")+_pa(" ".join(f"M {_q(cx+s*14,cy-rm-2)} L {_q(cx+s*27,cy-sy+3)}" for s in (-1,1)),st=st,sw=2.1)
    else:
      d=min(22,sm*0.36)
      mf="".join(_rc(cx+s*d-5,cy-sy+5,10,sy*2-10,4,fl,st,1.4,sd=sd) for s in (-1,1))+_pa(" ".join(f"M {_q(cx+s*(d+6),cy-sy)} Q {_q(cx+s*d,cy-rm-1)} {_q(cx+s*3,cy-rm-3)}" for s in (-1,1)),st=st,sw=2.1)+_pa(" ".join(f"M {_q(cx+s*d-7,cy+rm)} Q {_q(cx+s*d,cy+sy+1)} {_q(cx+s*d+7,cy+rm)}" for s in (-1,1)),fl,st,1.3)
    rot=f' transform="rotate(90 {_q(cx,cy)})"' if ori=="v" else ""
    self._L["layer-nodes"].append(f'<g id="{sid}" data-kind="{_esc(k)}" data-archetype="{_esc(ar)}"><g{rot}>{mf}</g>{_rc(cx-hw+1.5,cy-hh+1.5,bw,ph,8,"#0F172A",fo=0.06)}{_rc(cx-hw,cy-hh,bw,ph,8,fl,st,1.7,sd=sd)}{self._ml([(lbl,fm,"700",0)]+[(s,fs,"500",0) for s in subs],cx,cy,tc,bw*ph if na else None,f"{sid}-label")}</g>')
    ow,oh,cf=(bw if ori=="h" or ar=="peripheral" else bw+2*ov),(ph if ori=="v" or ar=="peripheral" else ph+2*ov),bool(_extra.get("conflict",False))
    self._badges(rid,cx,cy,bw,ph,ptm,_extra.get("ptm_pos","ne"),lof,cf,_extra.get("significance"));self._reg(rid,sid,lbl,sublabel,k,"rect",cx,cy,ow,oh,comp,species,v,na,lof,ptm,cf,source_ref,_rec=True,**_exm(_extra));self._tr(cy+oh/2+8);return rid

  def add_dna_tss(self,did,gene_label,cx,cy,w=170,motif=None,log2fc=None,is_na=False,compartment=None,species="unknown",source_ref=None,**_extra):
    comp=_cm(_extra,compartment,"nucleus")
    if "gene" not in self._uk:self._uk.append("gene")
    v,na,fl,st,tc,sd=self._es("gene",log2fc,is_na,_extra.get("fill"),_extra.get("stroke"))
    fm,fs=round(max(11.8*self._sf,self._fmin+0.8),1),self._fmin;lbl=str(gene_label or did).strip()
    gw=max(54,_mpx(lbl,fm,1)+18,_mpx(_sgn(v,2),fs,1)+16 if v is not None else 0);mw=_mpx(motif,fs,1)+14 if motif else 0;bw=max(float(w),mw+gw+46)
    x0,x1,yt,yb,sid=cx-bw/2,cx+bw/2,cy+3,cy+10,_sid(did,"dna")
    rg=" ".join(f"M {_q(x0+6+i*8.5,yt)} L {_q(x0+6+i*8.5,yb)}" for i in range(max(0,int((bw-11)//8.5))))
    p=[f'<g id="{sid}" data-kind="gene">',_pa(rg,st="#94A3B8",sw=0.9,cap=0) if rg else "",_pa(f"M {_q(x0,yt)} L {_q(x1,yt)} M {_q(x0,yb)} L {_q(x1,yb)}",st="#475569",sw=2)]
    if motif:mh=round(max(21.0,fs*1.75),1);mc,my0=x0+10+mw/2,(yt+yb-mh)/2;ax,ay,tx=mc,my0-0.5,mc+mw/2+10;p.append(_rc(mc-mw/2,my0,mw,mh,4,"#FEF3C7","#D97706",1.3)+self._tx(mc,my0+mh/2+fs*0.35,_rich(motif,fs),fs,"700","#78350F","middle"))
    else:tx,ax,ay=x0+18,x0+28,yt-18
    p.append(_pa(f"M {_q(tx,yt)} L {_q(tx,yt-18)} L {_q(tx+22,yt-18)}",st="#1E293B",sw=1.8,slj="round")+_pa(f"M {_q(tx+17,yt-22)} L {_q(tx+24,yt-18)} L {_q(tx+17,yt-14)} Z","#1E293B"))
    gx,gh=max(tx+12,x1-gw-6),(round(max(24.0,fm*1.75),1) if v is None and not na else round(max(34.0,(fm+fs)*1.45),1));gy=(yt+yb-gh)/2
    gl=[(lbl,fm,"700",1)]+([("NA",fs,"600",0)] if na else [(_sgn(v,2),fs,"600",0)] if v is not None else [])
    self._L["layer-nodes"].append("".join(p)+_rc(gx+1.5,gy+1.5,gw,gh,4,"#0F172A",fo=0.06)+_rc(gx,gy,gw,gh,4,fl,st,1.4,sd=sd)+self._ml(gl,gx+gw/2,gy+gh/2,tc,gw*gh if na else None,f"{sid}-label")+"</g>")
    self._reg(did,sid,lbl,motif,"gene","dna_tss",cx,cy,bw,max(46,gh+22),comp,species,v,na,0,None,0,source_ref,anchor_top=(ax,ay),**_exm(_extra));self._tr(max(yb+8,gy+gh+6));return did

  def add_domain_bar(self,bid,protein_label,x,y,w,length_aa,domains,sites=None,h=30.0,source_ref=None,**_extra):
    ft,fd,tx_=round(max(12.2,self._fmin+0.8),1),self._fmin,self._tx;sid,tot,bh,dc=_sid(bid,"dom"),max(1,float(length_aa)),max(16,float(h),fd*2.1),self.palette["domain_colors"]
    xp=lambda u:x+max(0,min(1,float(u)/tot))*w;st_sp=max(19.0,fd*1.65);by,th=float(y)+max(20.0,ft+8.0)+(max(48.0,st_sp*2.7) if sites else 4.0),max(6,bh*0.34)
    p=[f'<g id="{sid}">',tx_(x,y+ft+1,_rich(protein_label,ft),ft,"700",tid=f"{sid}-label"),tx_(x+w,y+ft+1,f"{int(round(tot))} aa",fd,"500","#475569","end"),_rc(x,by+(bh-th)/2,w,th,th/2,"#E2E8F0","#94A3B8")]
    if sites:
      tr,lx=[-1e9]*3,[]
      for pa,sl,sc0 in sorted(sites,key=lambda q:float(q[0])):
        px,sc,tw=xp(pa),(_safe_hex(sc0,"#B91C1C") if sc0 else "#B91C1C"),_mpx(str(sl),fd,1)+8
        ti=next((i for i,r in enumerate(tr) if px-tw/2>=r+6),2);tr[ti]=max(tr[ti],px+tw/2);py,txc=by-(16+ti*st_sp),max(x+tw/2,min(x+w-tw/2,px))
        p.append(_ln(px,by,px,py,sc,1.3)+_ci(px,py,3.6,sc,"#FFFFFF",0.9));lx.append(_rc(txc-tw/2+1,py-fd-5.2,tw-2,fd+2.5,2,"#FFFFFF",fo=0.88)+tx_(txc,py-5.8,_rich(str(sl),fd),fd,"600",anc="middle"))
      p.extend(lx)
    cl=[]
    for i,dm in enumerate(domains):
      d0=xp(dm[0]);dw=max(4,xp(dm[1])-d0);fl=_safe_hex(dm[3],dc[i%len(dc)]) if len(dm)>3 and dm[3] else dc[i%len(dc)];p.append(_rc(d0,by,dw,bh,4,fl,_dark(fl,0.36),1.2))
      if _mpx(str(dm[2]),fd,1)<=dw-6:p.append(tx_(d0+dw/2,by+bh/2+fd*0.35,_rich(str(dm[2]),fd),fd,"700",_best_text_color(fl),"middle"))
      else:cl.append((d0+dw/2,str(dm[2])))
    sy,lr=by+bh+(max(23.0,fd*2.1) if cl else 10.0),-1e9
    for cx0,dn in sorted(cl):
      cw=_mpx(dn,fd,1)+6;tx=min(x+w-cw/2,max(x+cw/2,cx0,lr+cw/2+4));lr=tx+cw/2;p.append(_ln(cx0,by+bh,tx,by+bh+8,"#64748B",0.9)+tx_(tx,by+bh+8+fd,_rich(dn,fd),fd,"600","#334155","middle"))
    p.append(_ln(x,sy,x+w,sy,"#94A3B8"));st,tv,tks=_nice(tot/5),0.0,[0.0]
    while (tv:=tv+st)<tot*0.92:tks.append(tv)
    for tv in tks+[tot]:tx=x+tv/tot*w;p.append(_ln(tx,sy,tx,sy+4,"#64748B")+tx_(tx,sy+fd+4.5,str(int(round(tv))),fd,fill="#64748B",anc="middle"))
    self._L["layer-nodes"].append("".join(p)+"</g>");self._reg(bid,sid,protein_label,f"{int(round(tot))} aa","protein","rect",x+w/2,by+bh/2,w,bh,None,"unknown",None,0,0,None,0,source_ref,**_exm(_extra));self._tr(sy+fd+12);return bid

  def _an(self,sp,nid,cx,cy,w0,h0,k0,comp):
    g=sp.get;return self.add_node(nid,str(g("label",nid)),cx,cy,float(g("w",w0)),float(g("h",h0)),str(g("kind",k0)),g("shape"),g("sublabel"),g("log2fc"),bool(g("is_na",0)),bool(g("lof",0)),g("ptm"),str(g("ptm_pos","ne")),bool(g("conflict",0)),g("italic"),bool(g("auto_size",1)),g("compartment") if g("compartment") is not None else comp,str(g("species","unknown")),g("source_ref"),g("fill"),g("stroke"),**_exm(sp))

  def add_cycle_nodes(self,prefix,items,cx,cy,rx,ry,start_deg=-90.0,clockwise=True,auto_edges=True,edge_polarity="conversion",compartment=None,**_extra):
    comp,n,ni,ei=_cm(_extra,compartment),len(items),[],[]
    for i,it in enumerate(items):
      a=math.radians(start_deg+(1 if clockwise else -1)*360*i/n);nid=str(it.get("id") or f"{prefix}_{i}")
      ni.append(self._an(it,nid,cx+rx*math.cos(a),cy+ry*math.sin(a),118,40,"metabolite",comp))
    if auto_edges and n>=2:
      sg=max(14,min(58,0.5*(float(rx)+float(ry))*(1-math.cos(math.pi/n))*1.45))*(-1 if clockwise else 1)
      ei=[self.add_edge(ni[i],ni[(i+1)%n],str(it.get("edge_polarity",edge_polarity)),str(it.get("edge_directness","direct")),it.get("edge_label"),it.get("edge_ptm"),"curve",curve=float(it.get("curve",sg)),source_ref=it.get("source_ref"))[0] for i,it in enumerate(items)]
    return ni,ei

  def place_ring_enzymes(self,eids,specs,offset=76.0,kind="enzyme",compartment=None,**_extra):
    """Place enzymes radially outside cycle edges and attach catalysis edges automatically."""
    comp,ve=_cm(_extra,compartment),[self._edges[e] for e in (eids or ()) if e in self._edges]
    if not ve or not specs:return [],[]
    ctr=_extra.get("center");rcx,rcy=(float(ctr[0]),float(ctr[1])) if isinstance(ctr,(tuple,list)) and len(ctr)>=2 else (sum(e["mx"] for e in ve)/len(ve),sum(e["my"] for e in ve)/len(ve))
    nids,ceids=[],[]
    for idx,item in enumerate(specs):
      if isinstance(item,(tuple,list)) and len(item)==2 and isinstance(item[1],dict):ref,sp=item;eid=eids[ref] if isinstance(ref,int) and 0<=ref<len(eids) else str(ref)
      elif isinstance(item,dict) and idx<len(eids):eid,sp=eids[idx],item
      else:continue
      if eid not in self._edges:raise KeyError(f"Unknown edge id {eid!r}")
      ed=self._edges[eid];mx,my=ed["mx"],ed["my"];ox,oy,dist=_nv(mx-rcx,my-rcy)
      if dist<1e-3:ox,oy=-ed["ty"],ed["tx"]
      g=sp.get;off=float(g("offset",offset));nid=str(g("id") or f"enz_{eid}")
      nids.append(self._an(sp,nid,mx+ox*off,my+oy*off,116,40,kind,comp))
      ceids.append(self.add_catalysis_to_edge(nid,eid,label=g("edge_label"),polarity=str(g("polarity","catalysis")),curve=float(g("curve",0.0)),source_ref=g("source_ref")))
    return nids,ceids

  # --- Edges, midpoint catalysis & cofactor arcs ---
  def _ep(self,r):
    if isinstance(r,(tuple,list)) and len(r)>=2:return None,float(r[0]),float(r[1])
    k=str(r)
    if k in self._nodes:n=self._nodes[k];return n,n["cx"],n["cy"]
    if k in self._edges:return None,self._edges[k]["mx"],self._edges[k]["my"]
    for cid,_,x,y,w,h,_ in self._cboxes:
      if str(cid)==k:cx,cy=x+w/2,y+h/2;return {"id":k,"cx":cx,"cy":cy,"w":w,"h":h,"shape":"rect"},cx,cy
    raise KeyError(f"Unknown endpoint {r!r}")

  def _auto_curve(self,ns,sx,sy,nd,dx,dy,ps="auto",pd="auto",exc=()):
    p0,p1=(_bpt(ns,dx,dy,ps) if ns else (sx,sy)),(_bpt(nd,sx,sy,pd) if nd else (dx,dy))
    nobs=[(x0,y0,x1,y1) for nid,n in self._nodes.items() if nid not in exc for x0,y0,x1,y1 in ((n["cx"]-n["w"]/2,n["cy"]-n["h"]/2,n["cx"]+n["w"]/2,n["cy"]+n["h"]/2),) if not ((ns is None and x0<=p0[0]<=x1 and y0<=p0[1]<=y1) or (nd is None and x0<=p1[0]<=x1 and y0<=p1[1]<=y1))]
    lobs=[(bx,by,bx+bw,by+bh) for bx,by,bw,bh in self._lboxes if not ((bx-2<=p0[0]<=bx+bw+2 and by-2<=p0[1]<=by+bh+2) or (bx-2<=p1[0]<=bx+bw+2 and by-2<=p1[1]<=by+bh+2))]
    if not nobs and not lobs:return 0.0
    def _sc(pts):
      inn,sc=pts[1:-1],0.0
      for a,b,c,d in nobs:
        if nh:=sum(a-5<=px<=c+5 and b-5<=py<=d+5 for px,py in inn):sc+=10.0*nh
        elif any(_seg_rect(u[0],u[1],v[0],v[1],a,b,c,d) for u,v in zip(pts,pts[1:])):sc+=4.0
      for a,b,c,d in lobs:sc+=2.5*sum(a-2<=px<=c+2 and b-2<=py<=d+2 for px,py in inn)
      return sc+(6.0 if any(px<6 or px>self.width-6 or py<6 or py>max(self.height,self._bot)-6 for px,py in inn) else 0.0)
    if (s0:=_sc([(p0[0]+(p1[0]-p0[0])*k/18.0,p0[1]+(p1[1]-p0[1])*k/18.0) for k in range(19)]))<=0.0:return 0.0
    best=(s0,0.0)
    for cv in (24.0,-24.0,42.0,-42.0,64.0,-64.0,92.0,-92.0,124.0,-124.0):
      sc=_sc(_qpts(*_qbez(ns,sx,sy,nd,dx,dy,cv,ps,pd),18))
      if sc<=0.0:return cv
      if sc+0.002*abs(cv)<best[0]:best=(sc+0.002*abs(cv),cv)
    return best[1]

  def _rec_e(self,ep,epts,ds,sw,wv=None):xs,ys=[q[0] for q in epts],[q[1] for q in epts];self._erecs.append((len(self._L["layer-edges"])-1,ep,epts,(min(xs),min(ys),max(xs),max(ys)),ds,float(sw),wv))

  def _hl(self,cx,cy,t,fs=None,col="#1E293B",reg=True):
    if not (s:=str(t or "").strip()):return ""
    ls,fz,rw,rh=self._hlm(s,fs);lx,ly=max(6+rw/2,min(self.width-6-rw/2,cx)),max(6+rh/2,min(max(self.height,self._bot)-6-rh/2,cy))
    if reg:self._lboxes.append((lx-rw/2,ly-rh/2,rw,rh))
    return '<g class="edge-label">'+_rc(lx-rw/2,ly-rh/2,rw,rh,3,"#FFFFFF","#E2E8F0",0.6,fo=0.92)+self._ml([(l,fz,"600",0) for l in ls],lx,ly,col)+"</g>"

  def _place_lbl(self,mx,my,tx,ty,elen,rw,rh,pref_s=None):
    nx,ny=-ty,tx;osg=pref_s if pref_s in (-1,1) else -1 if ny<0 or (abs(ny)<0.15 and nx>0) else 1
    off,ts,tmax,best=abs(nx)*rw*0.5+abs(ny)*rh*0.5+5.5,min(34.0,max(12.0,elen*0.18)),max(14.0,elen*0.38),None
    for nl in (0.0,10.0,22.0):
      for s in (osg,-osg):
        for td in (0.0,-ts,ts,-ts*2,ts*2,-ts*3,ts*3):
          if abs(td)>tmax:continue
          cx_,cy_=mx+nx*s*(off+nl)+tx*td,my+ny*s*(off+nl)+ty*td;sc=self._ovl(cx_,cy_,rw,rh)+(0.0 if s==osg else 0.5)+abs(td)*0.06+nl*0.5
          if best is None or sc<best[0]:best=(sc,cx_,cy_,s)
          if sc<=0.0:return cx_,cy_,s
    if best[0]>=25.0:
      for td in (0.0,-ts,ts,-ts*2,ts*2):
        if abs(td)<=tmax and (sc:=self._ovl(mx+tx*td,my+ty*td,rw,rh)+30.0+abs(td)*0.06)<best[0]:best=(sc,mx+tx*td,my+ty*td,osg)
    return best[1],best[2],best[3]

  def add_edge(self,src,dst,polarity="unspecified",directness="direct",label=None,ptm=None,style="auto",
               port_src="auto",port_dst="auto",via=None,curve=0.0,stroke_w=2.2,color=None,source_ref=None,eid=None,
               weight=None,confidence=None,**_extra):
    pr,dk=str(polarity or "unspecified").strip().lower(),str(directness or "direct").strip().lower()
    unknown=set(_extra)-set(_META_K)-{"conflict"}
    if unknown:raise TypeError("unknown edge option(s): "+str(sorted(unknown)))
    _extra["_with_ptm"]=bool(ptm)
    pol,dk,label=_science.relation(pr,dk,label,_extra,self.palette,_PALIAS)
    self._eseq+=1;edge_id=str(eid or f"e{self._eseq}");sid,ec,dc=_sid(edge_id,"edge"),self.palette["edges"][pol],self.palette["directness"][dk]
    col=_safe_hex(color,ec["color"]) if color else ec["color"];ms,me=self._mkc(ec.get("marker_start"),col,ec["color"]),self._mkc(ec.get("marker_end"),col,ec["color"])
    wv,wna=_cq(weight if weight is not None else confidence);sw,wrec=float(stroke_w),None
    if wv is not None and not wna and wv>=0:
      self._ew_used=True;wrec=wv;self._ew_rng=(wv,wv) if self._ew_rng is None else (min(self._ew_rng[0],wv),max(self._ew_rng[1],wv));sw=round(1.5+2.5*min(1.0,wv),2)
    ns,sx,sy=self._ep(src);nd,dx,dy=self._ep(dst);cv,sm=float(curve or 0),str(style or "auto").lower();bp=lambda n,x,y,p:_bpt(n,x,y,p) if n else (x,y)
    if sm=="auto" and cv==0 and not via and isinstance(src,str) and isinstance(dst,str) and any(e["src"]==dst and e["dst"]==src and e["curve"]==0 for e in self._edges.values()):cv=22.0
    if sm=="auto" and abs(cv)<=1e-6 and not via:cv=self._auto_curve(ns,sx,sy,nd,dx,dy,port_src,port_dst,{x for x in (src,dst) if isinstance(x,str)})
    pbe=_MARKER_PULLBACK.get(ec.get("marker_end") or "",2.5) if nd else 0;pbs=_MARKER_PULLBACK.get(ec.get("marker_start") or "",0) if ns and ec.get("marker_start") else 0
    tex=lambda ux,uy:7.4*abs(2*ux*uy) if pol=="inhibition" and nd else 0
    md=[(float(q[0]),float(q[1])) for q in via] if via else []
    if md:
      md=[q for i,q in enumerate(md) if i==0 or _hp(q[0]-md[i-1][0],q[1]-md[i-1][1])>1e-3]
      while md and _inb(ns,*md[0],pbs+1.0):md.pop(0)
      while md and _inb(nd,*md[-1],pbe+1.0):md.pop()
    if md or (not via and sm=="ortho"):
      if md:
        p0,p1=bp(ns,*md[0],port_src),bp(nd,*md[-1],port_dst);u0x,u0y,d0=_nv(md[0][0]-p0[0],md[0][1]-p0[1]);sb=min(d0*0.45,pbs)
        if ns and ns.get("shape")!="dna_tss" and _inb(ns,p0[0]+u0x*sb,p0[1]+u0y*sb,-0.5):p0=_bpt(ns,*md[0],"auto");u0x,u0y,d0=_nv(md[0][0]-p0[0],md[0][1]-p0[1]);sb=min(d0*0.45,pbs)
        u1x,u1y,d1=_nv(p1[0]-md[-1][0],p1[1]-md[-1][1]);eb=pbe+tex(u1x,u1y)
        if nd and nd.get("shape")!="dna_tss" and (d1<eb+1.0 or _inb(nd,p1[0]-u1x*eb,p1[1]-u1y*eb,-0.5)):p1=_bpt(nd,*md[-1],"auto");u1x,u1y,d1=_nv(p1[0]-md[-1][0],p1[1]-md[-1][1]);eb=pbe+tex(u1x,u1y)
        eb=min(d1*0.45,eb)
      else:
        p0,p1=bp(ns,dx,dy,port_src),bp(nd,sx,sy,port_dst);ps,pd=str(port_src).lower()[:1],str(port_dst).lower()[:1]
        if ps in ("n","s") and ps==pd:oy=(min(p0[1],p1[1])-24) if ps=="n" else (max(p0[1],p1[1])+24);md=[(p0[0],oy),(p1[0],oy)]
        elif ps in ("e","w") and ps==pd:ox=(max(p0[0],p1[0])+24) if ps=="e" else (min(p0[0],p1[0])-24);md=[(ox,p0[1]),(ox,p1[1])]
        elif abs(p1[0]-p0[0])>=abs(p1[1]-p0[1]) and ps not in ("n","s"):md=[((p0[0]+p1[0])/2,p0[1]),((p0[0]+p1[0])/2,p1[1])]
        else:md=[(p0[0],(p0[1]+p1[1])/2),(p1[0],(p0[1]+p1[1])/2)]
        u0x,u0y,_=_nv(md[0][0]-p0[0],md[0][1]-p0[1]);u1x,u1y,_=_nv(p1[0]-md[-1][0],p1[1]-md[-1][1]);sb,eb=pbs,pbe
      pts=[(p0[0]+u0x*sb,p0[1]+u0y*sb)]+md+[(p1[0]-u1x*eb,p1[1]-u1y*eb)];ds,(mx,my,tx,ty)=_rpoly(pts,10 if via else 9),_pmid(pts)
      elen,epts=sum(_hp(b[0]-a[0],b[1]-a[1]) for a,b in zip(pts,pts[1:])),pts
    elif abs(cv)>1e-6 or sm=="curve":
      cv=20.0 if abs(cv)<=1e-6 else math.copysign(max(18.0,abs(cv)*max(60.0,_hp(dx-sx,dy-sy)*0.42)),cv) if abs(cv)<=1.2 else cv
      p0,qx,qy,p1=_qbez(ns,sx,sy,nd,dx,dy,cv,port_src,port_dst);u0x,u0y,_=_nv(qx-p0[0],qy-p0[1]);u1x,u1y,_=_nv(p1[0]-qx,p1[1]-qy);eb=pbe+tex(u1x,u1y)
      p0,p1=(p0[0]+u0x*pbs,p0[1]+u0y*pbs),(p1[0]-u1x*eb,p1[1]-u1y*eb);ds=f"M {_q(*p0)} Q {_q(qx,qy)} {_q(*p1)}"
      mx,my=0.25*p0[0]+0.5*qx+0.25*p1[0],0.25*p0[1]+0.5*qy+0.25*p1[1];tx,ty,_=_nv(p1[0]-p0[0],p1[1]-p0[1]);elen,epts=_qlen(p0,qx,qy,p1),_qpts(p0,qx,qy,p1,12)
    else:
      p0,p1=bp(ns,dx,dy,port_src),bp(nd,sx,sy,port_dst)
      if (p1[0]-p0[0])*(dx-sx)+(p1[1]-p0[1])*(dy-sy)<=1e-6 and _hp(dx-sx,dy-sy)>1e-6:ux,uy,_=_nv(dx-sx,dy-sy);cxm,cym=(p0[0]+p1[0])/2,(p0[1]+p1[1])/2;p0,p1=(cxm-ux*3.0,cym-uy*3.0),(cxm+ux*3.0,cym+uy*3.0)
      else:ux,uy,sl=_nv(p1[0]-p0[0],p1[1]-p0[1]);es,ee=min(sl*0.35,pbs),min(sl*0.4,pbe+tex(ux,uy));p0,p1=(p0[0]+ux*es,p0[1]+uy*es),(p1[0]-ux*ee,p1[1]-uy*ee)
      ds,mx,my,tx,ty,elen,epts=f"M {_q(*p0)} L {_q(*p1)}",(p0[0]+p1[0])/2,(p0[1]+p1[1])/2,ux,uy,_hp(p1[0]-p0[0],p1[1]-p0[1]),[p0,p1]
    self._L["layer-edges"].append(f'<g id="{sid}" data-polarity="{pol}" data-directness="{dk}">'+_pa(ds,st=col,sw=sw,id=f"{sid}-path",slj="round",sd=dc.get("dasharray"),ms=f"url(#{ms})" if ms else None,me=f"url(#{me})" if me else None)+"</g>")
    self._rec_e({edge_id}|{x for x in (src,dst) if isinstance(x,str)},epts,ds,sw,wrec)
    ef,pf,lsg=round(max(10.5*self._sf,self._fmin),1),round(max(10.2*self._sf,self._fmin),1),None
    if label and str(label).strip():_,_,rw,rh=self._hlm(str(label),ef);lx,ly,lsg=self._place_lbl(mx,my,tx,ty,elen,rw,rh);self._L["layer-annotations"].append(self._hl(lx,ly,str(label),ef))
    if ptm and str(ptm).strip():
      ph_=round(max(15.5,pf*1.48),1);pw_=max(ph_+2.0,_mpx(_flat(ptm),pf,1)+8.5)
      px_,py_=(mx,my) if lsg is None and self._ovl(mx,my,pw_,ph_)<=0 else self._place_lbl(mx,my,tx,ty,elen,pw_,ph_,-lsg if lsg is not None else None)[:2]
      badge=self._ptm(px_,py_,str(ptm),pf)[0]
      self._L["layer-annotations"].append(f'<g id="{sid}-modification" data-owner="{sid}">{badge}</g>')
    elif dk=="hypothetical" and not (label and str(label).strip()):qf=self._fmin;qr=round(max(7.5,qf*0.68),1);self._L["layer-annotations"].append('<g class="edge-label">'+_ci(mx,my,qr,"#FFFFFF",col,1.1)+self._tx(mx,my+qf*0.34,"?",qf,"700",col,"middle")+"</g>")
    if (pol,dk) not in self._ue:self._ue.append((pol,dk))
    self._edges[edge_id]={"id":edge_id,"svg_id":sid,"main_path":sid+"-path","geometry":ds,"src":src if isinstance(src,str) else list(src),"dst":dst if isinstance(dst,str) else list(dst),"polarity":pol,"directness":dk,"label":label,"ptm":ptm,"mx":mx,"my":my,"tx":tx,"ty":ty,"len":elen,"curve":cv,"cat":[],"source_ref":(source_ref if source_ref is not None else self.default_source_ref),**_exm({**_extra,"weight":weight,"confidence":confidence})}
    return edge_id,(mx,my)

  def add_catalysis_to_edge(self,enzyme_id,target_edge_id,label=None,polarity="catalysis",style="curve",curve=0.0,source_ref=None,**_extra):
    if target_edge_id not in self._edges:raise KeyError(f"Unknown target_edge_id {target_edge_id!r}")
    ted,(nz,ex,ey)=self._edges[target_edge_id],self._ep(enzyme_id);mx,my,tx,ty=ted["mx"],ted["my"],ted["tx"],ted["ty"]
    pr=str(polarity or "catalysis").strip().lower()
    dk=str(_extra.get("directness","direct")).strip().lower()
    pol,dk,label=_science.relation(pr,dk,label,_extra,self.palette,_PALIAS)
    if pol not in ("inhibition","activation","catalysis","unspecified"):
      pol="unspecified";_extra["review_reason"]="check reaction modifier type"
    if dk=="hypothetical" and not label:label="?"
    ec=self.palette["edges"][pol];col=_safe_hex(_extra.get("color"),ec["color"]) if _extra.get("color") else ec["color"];me=self._mkc(ec.get("marker_end"),col,ec["color"])
    self._eseq+=1;eid=str(_extra.get("eid") or f"e{self._eseq}");sid,cv,pb=_sid(eid,"cat"),float(curve or 0),(0 if pol=="catalysis" else 6)
    if abs(cv)<=1e-6:cv=self._auto_curve(nz,ex,ey,None,mx,my,"auto","auto",{enzyme_id} if isinstance(enzyme_id,str) else set())
    if abs(cv)>1e-6:
      if abs(cv)<=1.2:cv=math.copysign(max(14.0,abs(cv)*max(45.0,_hp(mx-ex,my-ey)*0.4)),cv)
      p0,qx,qy,_=_qbez(nz,ex,ey,None,mx,my,cv);u1x,u1y,_=_nv(mx-qx,my-qy);p1=(mx-u1x*pb,my-u1y*pb)
      ds,lx,ly,elen,epts=f"M {_q(*p0)} Q {_q(qx,qy)} {_q(*p1)}",0.3*p0[0]+0.5*qx+0.2*p1[0],0.3*p0[1]+0.5*qy+0.2*p1[1],_qlen(p0,qx,qy,p1),_qpts(p0,qx,qy,p1,12)
      ted["cat"].append(1 if (qx-mx)*(-ty)+(qy-my)*tx>=0 else -1)
    else:
      p0=_bpt(nz,mx,my) if nz else (ex,ey);u1x,u1y,elen=_nv(mx-p0[0],my-p0[1]);p1=(mx-u1x*pb,my-u1y*pb)
      ds,lx,ly,epts=f"M {_q(*p0)} L {_q(*p1)}",p0[0]+(p1[0]-p0[0])*0.45,p0[1]+(p1[1]-p0[1])*0.45,[p0,p1];ted["cat"].append(1 if (ex-mx)*(-ty)+(ey-my)*tx>=0 else -1)
    ef=round(max(10.5*self._sf,self._fmin),1)
    self._L["layer-edges"].append(f'<g id="{sid}" data-polarity="{pol}" data-directness="{dk}" data-target-edge="{_esc(target_edge_id)}">{_ci(mx,my,5.4,"#FFFFFF",fo=0.9)}{_pa(ds,st=col,sw=1.95,sd=self.palette["directness"][dk].get("dasharray"),id=f"{sid}-path",me=f"url(#{me})" if me else None)}</g>')
    self._rec_e({eid,target_edge_id}|{x for x in (enzyme_id,ted["src"],ted["dst"]) if isinstance(x,str)},epts,ds,1.95)
    if label and str(label).strip():ctx,cty,_=_nv(p1[0]-p0[0],p1[1]-p0[1]);clx,cly,_=self._place_lbl(lx,ly,ctx,cty,elen,*self._hlm(str(label),ef)[2:]);self._L["layer-annotations"].append(self._hl(clx,cly,str(label),ef,col))
    if (pol,dk) not in self._ue:self._ue.append((pol,dk))
    self._edges[eid]={"id":eid,"svg_id":sid,"main_path":sid+"-path","geometry":ds,"src":enzyme_id,"dst":target_edge_id,"polarity":pol,"directness":dk,"label":label,"ptm":None,"mx":lx,"my":ly,"tx":u1x,"ty":u1y,"len":elen,"curve":cv,"cat":[],"source_ref":(source_ref if source_ref is not None else self.default_source_ref),**_exm(_extra)};return eid

  def add_cofactor_arc(self,target_edge_id,substrate,product,side="auto",radius=26.0,font_size=None,**_extra):
    if target_edge_id not in self._edges:raise KeyError(f"Unknown target_edge_id {target_edge_id!r}")
    sub_s,prod_s=str(substrate or "").strip(),str(product or "").strip()
    if not sub_s and not prod_s:return
    t=self._edges[target_edge_id];mx,my,tx,ty,sk=t["mx"],t["my"],t["tx"],t["ty"],str(side or "auto").lower();nx0,ny0=-ty,tx
    fs,r=round(max(float(font_size) if font_size is not None else 10.5*self._sf,self._fmin),1),max(12.0,min(float(radius),max(16.0,float(t.get("len") or 80.0)*0.34)))
    sw0,sh0=self._hlm(sub_s,fs)[2:] if sub_s else (0.0,0.0);sw1,sh1=self._hlm(prod_s,fs)[2:] if prod_s else (0.0,0.0)
    ht=lambda cx,cy,rw,rh:1.0 if self._ovl(cx,cy,rw,rh,3.0)>0 else 0.0
    def _geom(sg):
      ax,ay=nx0*sg,ny0*sg;kx,ky=mx+ax*4,my+ay*4;p0x,p0y=kx-tx*r*0.92+ax*r*0.78,ky-ty*r*0.92+ay*r*0.78;p1x,p1y=kx+tx*r*0.92+ax*r*0.78,ky+ty*r*0.92+ay*r*0.78
      n0=max(10.0,abs(ax)*sw0*0.38+abs(ay)*sh0*0.46+4.5) if sub_s else 0.0;n1=max(10.0,abs(ax)*sw1*0.38+abs(ay)*sh1*0.46+4.5) if prod_s else 0.0
      return ax,ay,kx,ky,p0x,p0y,p1x,p1y,p0x-tx*8+ax*n0,p0y-ty*8+ay*n0,p1x+tx*10+ax*n1,p1y+ty*10+ay*n1
    sl,st_=(1 if nx0<0 or abs(nx0)<0.1 and ny0<0 else -1),(1 if ny0<0 else -1);smap={"left":sl,"right":-sl,"top":st_,"up":st_,"n":st_,"bottom":-st_,"down":-st_,"s":-st_}
    def _sc(s):
      ax,ay,kx,ky,p0x,p0y,p1x,p1y,s0x,s0y,s1x,s1y=_geom(s)
      return 3.0*sum(c==s for c in t["cat"])+2.0*((ht(p0x,p0y,8,8) if sub_s else 0)+(ht(p1x,p1y,8,8) if prod_s else 0)+ht(kx+ax*r*0.35,ky+ay*r*0.35,8,8)+(ht(s0x,s0y,sw0,sh0) if sub_s else 0)+(ht(s1x,s1y,sw1,sh1) if prod_s else 0))+2.0*sum(1.0/max(12.0,_hp(n["cx"]-mx-ax*r,n["cy"]-my-ay*r)) for n in self._nodes.values())
    nx,ny,kx,ky,p0x,p0y,p1x,p1y,s0x,s0y,s1x,s1y=_geom(smap[sk] if sk in smap else min((1,-1),key=_sc))
    def _nd(cx,cy,rw,rh,td=1):
      if (ov0:=self._ovl(cx,cy,rw,rh,3.0))<=0:return cx,cy
      best=(ov0,cx,cy)
      for dn in (0,8,16,24,34,-8,-16):
        for dt in (0,td*10,td*20,td*32,-td*10,-td*20,-td*32):
          nx_,ny_=cx+nx*dn+tx*dt,cy+ny*dn+ty*dt;ov=self._ovl(nx_,ny_,rw,rh,3.0);sc=ov+0.08*_hp(dn,dt)+(3.0 if dn<0 else 0.0)
          if sc<best[0]:best=(sc,nx_,ny_)
          if ov<=0 and dn>=0 and dt==0:return nx_,ny_
      return best[1],best[2]
    col=_safe_hex(_extra.get("color"),"#475569");mk=self._mkc("mk-cofactor",col,"#475569")
    if sub_s and prod_s:dp=f"M {_q(p0x,p0y)} Q {_q(2*kx-(p0x+p1x)/2,2*ky-(p0y+p1y)/2)} {_q(p1x,p1y)}"
    else:sg1=-1 if sub_s else 1;ka,kb=mx+nx*5.5+sg1*tx*2,my+ny*5.5+sg1*ty*2;a_,b_=((p0x,p0y),(ka,kb)) if sub_s else ((ka,kb),(p1x,p1y));dp=f"M {_q(*a_)} Q {_q(ka+sg1*tx*r*0.58+nx*r*0.12,kb+sg1*ty*r*0.58+ny*r*0.12)} {_q(*b_)}"
    self._L["layer-annotations"].append(f'<g class="cofactor-arc" data-target-edge="{_esc(target_edge_id)}">'+_pa(dp,st=col,sw=1.45,me=f"url(#{mk})")+(self._hl(*_nd(s0x,s0y,sw0,sh0,-1),sub_s,fs,"#334155") if sub_s else "")+(self._hl(*_nd(s1x,s1y,sw1,sh1,1),prod_s,fs,"#334155") if prod_s else "")+"</g>")

  # --- Annotations & charts ---
  def add_text_note(self,text,x,y,w=None,fs=None,color="#334155",bold=False,italic=False,align="start",bg=None,border=None,**_extra):
    fz,col,anc,pd=round(max(float(fs) if fs is not None else 11.0*self._sf,self._fmin),1),_safe_hex(color,"#334155"),(align if align in ("start","middle","end") else "start"),(7 if bg or border else 0)
    ls=_wrap(str(text or ""),max(30,float(w)-2*pd if w else self.width-x-16),fz,bold);bw,bh=(float(w) if w else max((_mpx(l,fz,bold) for l in ls),default=20)+2*pd),sum(fz*1.32+(2.8 if _hsup(l) else 0) for l in ls)+2*pd
    bx,tx=(x if anc=="start" else x-bw/2 if anc=="middle" else x-bw),(x+pd if anc=="start" else x if anc=="middle" else x-pd)
    p,yc=['<g class="text-note">']+([_rc(bx,y,bw,bh,5,_safe_hex(bg,"#FFFFFF") if bg else "none",_safe_hex(border,"#CBD5E1") if border else None)] if bg or border else []),y+pd
    for l in ls:yc+=(2.8 if _hsup(l) else 0)+fz*0.98;p.append(self._tx(tx,yc,_rich(l,fz),fz,"700" if bold else "400",col,anc,italic));yc+=fz*0.34
    self._L["layer-annotations"].append("".join(p)+"</g>");self._tr(y+bh+4)
    if bw*bh<45000:self._lboxes.append((bx,float(y),bw,bh))
    return (bx,float(y),bw,bh)

  def add_conflict_callout(self,x,y,w,items,title="Notes & Data Conflicts",fs=None,**_extra):
    self._has_conflict=True;fz,bw=round(max(float(fs) if fs is not None else 10.5*self._sf,self._fmin),1),max(140,float(w))
    wb,cr,hdr=[_wrap(str(i),bw-34,fz) for i in items if str(i).strip()],round(max(7.5,fz*0.7),1),round(max(32.0,fz*2.8),1)
    uh=hdr+6+max(10,sum(len(b)*fz*1.34+3+sum(2.5 for l in b if _hsup(l)) for b in wb));p,yc=['<g class="conflict-callout">',_rc(x,y,bw,uh,6,"#FFFBEB","#D97706",1.3),_rc(x,y,4.5,uh,2,"#D97706"),_ci(x+19,y+hdr*0.52,cr,"#FEF3C7","#D97706",1.3),self._tx(x+19,y+hdr*0.52+fz*0.34,"\u2020",fz,"700","#92400E","middle"),self._tx(x+22+cr,y+hdr*0.52+fz*0.36,_rich(title,fz+0.8),fz+0.8,"700","#92400E")],y+hdr
    for b in wb:
      for li,l in enumerate(b):yc+=(2.5 if _hsup(l) else 0)+fz*0.95;p.append((_ci(x+16.5,yc-fz*0.34,2.1,"#B45309") if li==0 else "")+self._tx(x+24.5,yc,_rich(l,fz),fz,fill="#451A03"));yc+=fz*0.39
      yc+=3
    self._L["layer-annotations"].append("".join(p)+"</g>");self._tr(y+uh+6);return uh

  def add_diverging_bar_panel(self,x,y,w,h,items,title="Quantitative Summary",metric_label="NES",vlim=None,letter=None,show_balance=False,summary_bullets=None,**_extra):
    pid,ps,fb=str(_extra.get("pid") or f"bar_{len(self._ch)+1}"),[],self._fmin
    import figure_inputs as fi
    items=list(items)
    if set(_extra)-{"pid","req_id"}:raise TypeError("unknown chart option")
    bound=any("datum" in it for it in items)
    axis=_sid(pid,"bar")+"-zero"
    if bound:
      scale=items[0]["scale"]
      if scale["midpoint"]!=0 or scale["domain"][1]<=0 or scale["mode"]=="absent" or scale["clipped"]:
        raise ValueError("bars require a nonempty symmetric range covering all values; use nodes for NA-only or zero-only groups")
      vlim=scale["domain"][1]
      metric_label=scale["metric"]+(" ("+scale["unit"]+")" if scale["unit"] else "")
      if any(it.get("sem_datum") for it in items):metric_label+=" ± SEM"
    for it in items:
      if bound:
        if set(it)-{"id","label","italic","datum","scale","sem_datum"}:raise TypeError("do not re-enter measured values")
        d=it["datum"];sm=it.get("sem_datum")
        fi.paint(d,scale)
        if not it.get("id") or it["scale"]!=scale:raise ValueError("missing bar id or mixed scales")
        if sm and (sm["state"]!="number" or sm["value"]<0 or sm["unit"]!=d["unit"] or "sem" not in sm["metric"].lower() or any(sm[k]!=d[k] for k in ("row_key","file","sheet","row","condition")) or d["value"] is None):raise ValueError("unverified SEM")
        if abs(d["value"] or 0)+(sm["value"] if sm else 0)>vlim:raise ValueError("widen domain to include errors")
        it=dict(it,value=d["value"],is_na=d["state"]=="na",sem=sm["value"] if sm else None)
      v,na=_cq(it.get("value"),bool(it.get("is_na",0)));sv,sn=_cq(it.get("sem"));pv,an=it.get("pval"),(_sgn(v,2) if v is not None and not na else "")
      if an and pv is not None:
        if isinstance(pv,str) and pv.strip():an+=f" {pv.strip()}"
        else:
          try:pf=float(pv);an+=" (p<0.001)" if pf<0.001 else f" (p={pf:.3f})"
          except (TypeError,ValueError):pass
      ps.append({"lb":str(it.get("label","")),"v":v,"na":na or v is None,"sm":abs(sv) if sv is not None and not sn else 0.0,"an":an,"it":bool(it.get("italic",0))})
    vl=[r for r in ps if not r["na"]];dm=max((abs(r["v"])+r["sm"] for r in vl),default=1.0)
    al=max(1e-6,abs(float(vlim)) if vlim is not None and abs(float(vlim))>=dm-1e-9 else _nice(max(dm,abs(float(vlim)) if vlim is not None else dm)*1.04))
    nested=letter is None and any(q["x"]-2<=x and q["y"]-2<=y and x+w<=q["x"]+q["w"]+2 and y+h<=q["y"]+q["h"]+2 for q in self._pn)
    use_bal,nr=bool(show_balance and vl),max(1,len(ps))
    pf0=round(max(12.2,fb+0.4),1) if nested else round(max(13.0,fb+1.0),1)
    ch_h=(round(max(22.0,pf0*1.75),1)+10.0 if title else 10.0) if nested else (round(max(30.0,pf0*2.25),1) if title or letter else 0.0)+24.0
    def _lay(f,bal):
      bh_=round(f*1.28,1);bs_=[_wrap(str(b),max(80,w-(18 if nested else 34)),f) for b in (summary_bullets or ()) if str(b).strip()]
      bu_=sum(len(b)*bh_+2.5 for b in bs_)+(6 if bs_ else 0);bb_=round(f+22.0,1) if bal else 0.0;th_,ah_,rm_=round(max(26.5,f*2.3),1),round(f+12.0,1),max(f*1.25,16.0)
      return bh_,bs_,bu_,bb_,th_,ah_,rm_,ch_h+th_+nr*rm_+ah_+bb_+bu_
    blh,bls,bu,bb_full,top_h,ax_h,rmin,req=_lay(fb,use_bal)
    eh=float(h) if nested or float(h)>=150 else max(float(h),round(max(96.0,fb*8.5)+max(48.0,len(ps)*max(20.0,fb*2.0))+bb_full+bu,1))
    if eh<req:
      for cf in (round(fb-0.4,1),round(fb-0.8,1),round(fb-1.2,1),10.8):
        fb=max(10.8,cf);blh,bls,bu,bb_full,top_h,ax_h,rmin,req=_lay(fb,use_bal)
        if eh>=req:break
      if eh<req and use_bal and eh>=(t_:=_lay(fb,False))[7]:use_bal=False;blh,bls,bu,bb_full,top_h,ax_h,rmin,req=t_
      if eh<req:eh=math.ceil(req+4.0)
    tx,p=self._tx,[f'<g id="{_sid(pid,"bar")}-chart">']
    if nested:
      pf=round(max(12.2,fb+0.4),1);hdr=round(max(22.0,pf*1.75),1) if title else 0.0
      if title:f=min(pf,max(fb,pf*max(40,w-12)/max(_mpx(title,pf,1),1)));p.extend([tx(x+4,y+hdr*0.72,_rich(title,f),f,"700","#1E293B",tid=f"{_sid(pid,'bar')}-title"),_ln(x+2,y+hdr,x+w-2,y+hdr,"#E2E8F0")])
      ix,iy,iw,ih=x+6,y+hdr+6,max(10,w-12),max(10,eh-hdr-10)
    else:ix,iy,iw,ih=self.add_panel(pid,title,x,y,w,eh,letter=letter)
    rw=min(130,iw*0.42);rx,ry=ix+iw-rw-4,iy+1;cbt=ry+10.5+fb
    p.extend([tx(rx-6,ry+fb,_esc(metric_label),fb,"600","#475569","end"),_rc(rx,ry+1,rw,8.5,2,"url(#grad-rdbu-r)","#94A3B8",0.6),_ln(rx+rw/2,ry+0.5,rx+rw/2,ry+10,"#475569",0.9),tx(rx,cbt,f"\u2212{al:g}",fb,fill="#475569"),tx(rx+rw/2,cbt,"0",fb,fill="#475569",anc="middle"),tx(rx+rw,cbt,f"+{al:g}",fb,fill="#475569",anc="end")])
    avail=ih-top_h-ax_h-bb_full-bu;yt0,ph0=iy+top_h,max(nr*rmin,avail);rh=min(40.0,max(rmin,ph0/nr));ph=rh*nr;yt=yt0+max(0.0,(ph0-ph)*0.30)
    lw=max(iw*0.22,min(iw*0.36,max((_mpx(r["lb"],fb,1) for r in ps),default=40)+10))
    lp=min(108,max((_mpx(r["an"],fb)+8 for r in vl if r["v"]<0 and abs(r["v"])+r["sm"]>al*0.45),default=8));rp=min(108,max((_mpx(r["an"],fb)+8 for r in vl if r["v"]>=0 and abs(r["v"])+r["sm"]>al*0.45),default=14))
    px0,pw=ix+lw+lp,max(72,iw-lw-lp-rp);zx=px0+pw/2;xof=lambda u:zx+u/al*pw/2;ftk=lambda tv:"0" if abs(tv)<1e-9 else f"+{tv:g}" if tv>0 else f"\u2212{abs(tv):g}"
    for fr in ((-1,0,1) if pw/4.0<max(_mpx(ftk(fr*al),fb) for fr in (-1,-0.5,0,0.5,1))+8 else (-1,-0.5,0,0.5,1)):
      gx=xof(fr*al);p.append(_ln(gx,yt,gx,yt+ph,"#475569" if fr==0 else "#E2E8F0",1.2 if fr==0 else 0.9,id=axis if fr==0 else None,sd=None if fr==0 else "3,3")+tx(gx,yt+ph+fb+3.5,ftk(fr*al),fb,fill="#475569",anc="middle"))
    p.append(_ln(px0,yt+ph,px0+pw,yt+ph,"#94A3B8"));bh0=max(7.5,min(24,rh*0.60))
    for i,r in enumerate(ps):
      ob=items[i];bid=_sid(pid+"-"+str(ob.get("id",i)),"bar")
      p.append(f'<g id="{bid}">')
      if bound:self._bindings.append(dict(svg_id=bid,kind="bar",datum=ob["datum"],scale=scale,zero=zx,pixels_per_unit=pw/(2*al),axis=axis,sem=ob.get("sem_datum"),chart=_sid(pid,"bar")+"-chart",label=r["lb"]))
      rcy=yt+(i+0.5)*rh;yl=_wrap(r["lb"],lw-8,fb,1)[:2]
      p.append("".join(tx(ix+lw-6,rcy+fb*(0.34 if len(yl)==1 else (-0.26 if j==0 else 1.02)),_rich(l,fb),fb,"600","#1E293B","end",r["it"]) for j,l in enumerate(yl)))
      if r["na"]:self._has_na=True;p.append(_rc(zx-11,rcy-bh0*0.42,22,bh0*0.84,2,"url(#pat-na-hatch)","#64748B",0.9,sd="3,1.5")+tx(zx+15,rcy+fb*0.33,"NA",fb,"600","#64748B")+"</g>");continue
      v,sm,bt=r["v"],r["sm"],xof(r["v"]);fl,_=map_rdbu_r(v,al);p.append(_rc(zx if v>=0 else bt,rcy-bh0/2,abs(bt-zx),bh0,2,fl,_dark(fl,0.25) if _lum(fl)<0.82 else "#64748B",0.8));tp=bt
      if sm>1e-9:el_,er_,ch=xof(v-sm),xof(v+sm),min(4,bh0*0.34);p.append(_ln(el_,rcy,er_,rcy,"#FFFFFF",3.6,slc="round")+_pa(f"M {_q(el_,rcy)} L {_q(er_,rcy)} M {_q(el_,rcy-ch)} L {_q(el_,rcy+ch)} M {_q(er_,rcy-ch)} L {_q(er_,rcy+ch)}",st="#0F172A",sw=1.3,cap=0));tp=er_ if v>=0 else el_
      ax,anc,aw=(tp+6,"start",_mpx(r["an"],fb)) if v>=0 else (tp-6,"end",_mpx(r["an"],fb))
      if v<0 and ax-aw<ix+lw+1:ax,anc=zx+5,"start"
      elif v>=0 and ax+aw>ix+iw:ax,anc=zx-5,"end"
      p.append(tx(ax,rcy+fb*0.33,_esc(r["an"]),fb,fill="#334155",anc=anc)+"</g>")
    ya=yt+ph+ax_h
    if use_bal:
      nt,np_,nn=len(vl),sum(r["v"]>0 for r in vl),sum(r["v"]<0 for r in vl);nna=len(ps)-nt;wn,wz,wp=iw*nn/nt,iw*(nt-np_-nn)/nt,iw*np_/nt
      cap=f"Chart balance (n={nt}): Down {nn}/{nt} ({round(100*nn/nt)}%) | Up {np_}/{nt} ({round(100*np_/nt)}%)"+(f" | NA {nna}" if nna else "")
      p.extend([tx(ix,ya+fb,_esc(cap),fb,"600","#475569"),_rc(ix,ya+fb+4,iw,8,3,"#E2E8F0")]+[_rc(bx_,ya+fb+4,bw_,8,rx_,fc_) for bx_,bw_,rx_,fc_ in ((ix,wn,2,"#2166AC"),(ix+wn,wz,0,"#CBD5E1"),(ix+wn+wz,wp,2,"#B2182B")) if bw_]);ya+=fb+19
    for b in bls:
      for li,l in enumerate(b):ya+=blh;p.append((_ci(ix+4,ya-fb*0.33,1.8,"#475569") if li==0 else "")+tx(ix+10.5,ya,_rich(l,fb),fb,fill="#334155"))
      ya+=2.5
    self._L["layer-matplotlib"].append("".join(p)+"</g>");self._ch.append({"id":pid,"type":"diverging_bar","title":title,"n_items":len(ps),"axis_lim":al,"svg_id":_sid(pid,"bar")+"-chart","req_id":_extra.get("req_id"),"bound":bound,"items":[_sid(pid+"-"+str(o.get("id",i)),"bar") for i,o in enumerate(items)]});self._tr(max(y+eh,ya+8));return (x,y,w,eh)

  def add_matplotlib_panel(self,fig,x,y,w,h,panel_id="mpl",letter=None,title=None,pad=8.0,**_extra):
    _ensure_mpl_dir();import matplotlib as mpl;sp=_sid(panel_id,"mpl")
    if title or letter:ix,iy,iw,ih=self.add_panel(sp,title or "",x,y,w,h,letter=letter);ex,ey,ew,eh=ix+pad/2,iy+pad/2,max(10,iw-pad),max(10,ih-pad)
    else:self._L["layer-panels"].append(_rc(x+1.5,y+1.5,w,h,6,"#0F172A",fo=0.06)+_rc(x,y,w,h,6,"#FFFFFF","#CBD5E1",1.1,id=f"{sp}-frame"));ex,ey,ew,eh=x+pad,y+pad,max(10,w-2*pad),max(10,h-2*pad)
    buf=io.BytesIO();la,cj=["Arial","Liberation Sans","DejaVu Sans"],["Noto Sans CJK SC","Source Han Sans SC","WenQuanYi Micro Hei","WenQuanYi Zen Hei","Microsoft YaHei","SimHei"]
    with mpl.rc_context({"svg.fonttype":"none","svg.hashsalt":f"bio_{sp}","axes.unicode_minus":False,"font.family":"sans-serif","font.sans-serif":(cj+la if self.lang=="zh" else la+cj)}):fig.savefig(buf,format="svg",bbox_inches="tight",facecolor="white")
    vb,inn=_scope_svg(buf.getvalue().decode("utf-8",errors="replace"),f"mpl_{sp}_")
    self._L["layer-matplotlib"].append(f'<svg id="mpl_{sp}_root" x="{ex:.1f}" y="{ey:.1f}" width="{ew:.1f}" height="{eh:.1f}" viewBox="{_esc(vb)}" preserveAspectRatio="xMidYMid meet">{inn}</svg>')
    self._ch.append({"id":panel_id,"type":"matplotlib","title":title or "","x":x,"y":y,"w":w,"h":h});self._tr(y+h);return (ex,ey,ew,eh)

  # --- Auto-legend & export ---
  def add_auto_legend(self,x=24.0,y=None,w=None,lang=None,extra_items=None,show_italic_rule=False,**_extra):
    tx=self._tx;lg,lw,fs,tk=("zh" if str(lang or self.lang).lower().startswith("zh") else "en"),(float(w) if w is not None else max(200,self.width-2*float(x))),round(max(10.6*self._sf,self._fmin),1),[]
    zh=lg=="zh";lt=lambda o,c,s:tx(o,c+fs*0.35,_esc(s),fs,fill="#1E293B")
    for pol,dk in self._ue:
      ec,dc=self.palette["edges"][pol],self.palette["directness"][dk];lb=ec[lg]+(f" ({dc[lg]})" if dc[lg] else "")
      kw={"sd":dc.get("dasharray"),"ms":f"url(#{ec['marker_start']})" if ec.get("marker_start") else None,"me":f"url(#{ec['marker_end']})" if ec.get("marker_end") else None}
      tk.append((58+_mpx(lb,fs),lambda o,c,_c=ec["color"],_k=kw,_l=lb:_ln(o+(7 if _k["ms"] else 1),c,o+(28 if _k["me"] else 34),c,_c,2,**_k)+lt(o+40,c,_l)))
    nk_items,seen_nk=[],{}
    for k in self._uk:
      nc=self.palette["nodes"].get(k,_DND);sh,lb=nc.get("shape","rect"),nc[lg];nf="#F8FAFC" if k=="process" else "#F1F5F9"
      if self._has_log2fc_context or self._bindings:
        vis=(sh,nf,"#64748B")
        if vis in seen_nk:
          if lb not in seen_nk[vis][3]:seen_nk[vis][3].append(lb)
        else:seen_nk[vis]=[sh,nf,"#64748B",[lb]];nk_items.append(seen_nk[vis])
      else:nk_items.append([sh,self._tok(nc["fill"],nf),self._tok(nc["stroke"],"#64748B"),[lb]])
    def _sw(o,c,s,f,t):
      if s=="ellipse":return f'<ellipse cx="{o+11:.1f}" cy="{c:.1f}" rx="11" ry="6.5" fill="{f}" stroke="{t}" stroke-width="1.3"/>'
      if s in ("hex","diamond"):return f'<polygon points="{_ply((_hpts if s=="hex" else _dpts)(o+11,c,22,13))}" fill="{f}" stroke="{t}" stroke-width="1.3"/>'
      return _rc(o,c-6.5,22,13,6.5 if s=="pill" else 3,f,t,1.3)+(_rc(o+2.5,c-4,17,8,1.5,"none",t,0.8,sd="2.5,2") if s=="complex" else "")
    for sh,ft,st,lbs in nk_items:ml=" / ".join(lbs[:4]);tk.append((43+_mpx(ml,fs),lambda o,c,_s=sh,_f=ft,_t=st,_l=ml:_sw(o,c,_s,_f,_t)+lt(o+27,c,_l)))
    if self._has_log2fc_context:
      qw=_mpx(self.quant_label,fs,1);smin,smax=f"\u2212{self.quant_vlim:g}",f"+{self.quant_vlim:g}";gx0=qw+11+_mpx(smin,fs);tx1=gx0+85
      tk.append((tx1+_mpx(smax,fs)+16,lambda o,c,_q=qw,_g=gx0,_t1=tx1,_sn=smin,_sx=smax:tx(o,c+fs*0.34,_esc(self.quant_label),fs,"700","#1E293B")+tx(o+_q+6,c+fs*0.35,_sn,fs,fill="#475569")+_rc(o+_g,c-5,80,10,2,"url(#grad-rdbu-r)","#94A3B8",0.7)+_ln(o+_g+40,c-5.5,o+_g+40,c+6.5,"#475569",1)+tx(o+_g+40,c+fs+4.5,"0",fs,fill="#64748B",anc="middle")+tx(o+_t1,c+fs*0.35,_sx,fs,fill="#475569")))
    if self._has_na:nl="来源标为 NA" if zh else "NA (source)";tk.append((43+_mpx(nl,fs),lambda o,c,_l=nl:_rc(o,c-6.5,22,13,3,"url(#pat-na-hatch)","#475569",1.2,sd="4,2")+lt(o+27,c,_l)))
    if self._has_lof:ll="功能缺失 (LOF)" if zh else "Loss-of-function (LOF)";tk.append((36+_mpx(ll,fs),lambda o,c,_l=ll:_lof(o+7.5,c,6.8)+lt(o+19.5,c,_l)))
    for cd in list(self._up):
      pl=_ptm_name(cd,zh);pw=max(fs*1.8,_mpx(cd,fs,1)+12)
      tk.append((pw+18+_mpx(pl,fs),lambda o,c,_d=cd,_l=pl,_w=pw:(lambda q:q[0]+lt(o+max(_w,q[1])+6,c,_l))(self._ptm(o+_w/2,c,_d,fs,0))))
    if self._ew_used:
      w0,w1=self._ew_rng;wl=("线宽: 低 — 高" if zh else "Width: low — high")+(f" ({w0:g}–{w1:g})" if w1>w0 else "")
      tk.append((44+_mpx(wl,fs),lambda o,c,_l=wl:_ln(o+1,c,o+14,c,"#475569",1.5)+_ln(o+18,c,o+32,c,"#1E293B",4.0)+lt(o+38,c,_l)))
    if self._has_conflict:cl="数据冲突 / 注释" if zh else "Data conflict / note";cr=round(max(6.8,fs*0.65),1);tk.append((cr*2+22+_mpx(cl,fs),lambda o,c,_l=cl,_r=cr:_ci(o+_r,c,_r,"#FEF3C7","#D97706",1.2)+tx(o+_r,c+fs*0.34,"\u2020",fs,"700","#92400E","middle")+lt(o+_r*2+6,c,_l)))
    if any(_science.question(e) for e in self._edges.values()):
      hint="？ 表示推测或未确定" if zh else "? = tentative or unresolved"
      tk.append((16+_mpx(hint,fs),lambda o,c,_h=hint:lt(o,c,_h)))
    for ex in (extra_items or ()):
      el,ef,es=(str(ex.get("label","")),_safe_hex(ex.get("fill"),"#E2E8F0"),_safe_hex(ex.get("stroke"),"#475569")) if isinstance(ex,dict) else (str(ex[0]),_safe_hex(ex[1],"#E2E8F0"),"#475569") if isinstance(ex,(tuple,list)) and len(ex)>=2 else (str(ex),"#E2E8F0","#475569")
      if el:tk.append((36+_mpx(el,fs),lambda o,c,_f=ef,_s=es,_l=el:_rc(o,c-5.5,14,11,2.5,_f,_s,1.1)+tx(o+19,c+fs*0.35,_rich(_l,fs),fs,fill="#1E293B")))
    rows,cur,cw=[],[],0.0
    for wi,fn in tk:
      if cur and cw+wi>lw-28:rows.append(cur);cur,cw=[(wi,fn)],wi
      else:cur.append((wi,fn));cw+=wi
    if cur:rows.append(cur)
    rh_l,hy0=round(max(24.0,fs*2.2),1),round(fs*2.4+4,1);lh=round(hy0+max(1,len(rows))*rh_l+(fs*1.55+4 if show_italic_rule else 6),1);ly=float(y) if y is not None else math.ceil(self._bot+16)
    if ly+lh+26>self.height:self.height=math.ceil(ly+lh+26)
    p=['<g id="auto-legend">',_rc(x,ly,lw,lh,8,"#F8FAFC","#CBD5E1",1.1),tx(x+14,ly+fs+7,"图例" if zh else "LEGEND",fs,"700","#475569",ls="0.6")]
    for ri,row in enumerate(rows):
      ox=x+14.0
      for wi,fn in row:p.append(fn(ox,ly+hy0+ri*rh_l));ox+=wi
    if show_italic_rule:p.append(tx(x+14,ly+lh-fs*0.55,_esc("斜体 = 基因符号；正体 = 蛋白 / 复合物 / 代谢物" if zh else "Italic = gene symbol; Upright = protein / complex / metabolite"),fs,fill="#64748B",it=1))
    self._L["layer-legend"].append("".join(p)+"</g>");self._tr(ly+lh)
    if self._bindings:
      import figure_inputs
      figure_inputs.scale_legend(self)
    return (float(x),ly,lw,lh)

  def to_svg(self)->str:
    """Assemble standalone UTF-8 LF-only SVG 1.1 with automatic quant fill neutralization."""
    if self._bot+26>self.height:self.height=math.ceil(self._bot+26)
    na,em=self.palette["na_style"],self.palette["edges"];st="".join(f'<stop offset="{(p+1)*50:g}%" stop-color="{c}"/>' for p,c in _RDBU)
    df=[f'<linearGradient id="grad-rdbu-r" x1="0%" y1="0%" x2="100%" y2="0%">{st}</linearGradient>',
        f'<pattern id="pat-na-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="8" height="8" fill="{na["bg"]}"/><line x1="0" y1="0" x2="0" y2="8" stroke="{na["stripe"]}" stroke-width="2.1" stroke-opacity="0.72"/></pattern>',
        *(_mk_xml(f"mk-{k}",f"mk-{k}",em.get(k,_DED)["color"]) for k in ("activation","inhibition","catalysis","conversion","binding","recruitment","translocation","cleavage")),
        *(_mk_xml(m,m,em.get("reversible",_DED)["color"]) for m in ("mk-rev-start","mk-rev-end")),_mk_xml("mk-cofactor","mk-cofactor","#475569"),*self._cmk.values(),*self._bp.values(),*self._ed]
    ws,hs=f"{self.width:g}",f"{self.height:g}";bg=f'<rect id="canvas-bg" x="0" y="0" width="{ws}" height="{hs}" fill="{self.bg}"/>';el,cr,er=list(self._L["layer-edges"]),set(),list(self._erecs)
    if self._ew_rng and self._ew_rng[1]>1.0:
      wm=self._ew_rng[1]
      for i,(idx,ep,pts,bb,ds,sw,wv) in enumerate(er):
        if wv is not None and 0<=idx<len(el):nsw=round(1.5+2.5*wv/wm,2);el[idx]=el[idx].replace(f'stroke-width="{sw:g}"',f'stroke-width="{nsw:g}"',1);er[i]=(idx,ep,pts,bb,ds,nsw,wv)
    for i in range(len(er)):
      _,epi,pi,bi,_,_,_=er[i]
      for j in range(i+1,len(er)):
        _,epj,pj,bj,_,_,_=er[j]
        if j in cr or (epi&epj) or bi[2]<bj[0] or bj[2]<bi[0] or bi[3]<bj[1] or bj[3]<bi[1]:continue
        if any((ip:=_seg_x(a,b,c,d)) and min(_hp(ip[0]-q[0],ip[1]-q[1]) for q in (pi[0],pi[-1],pj[0],pj[-1]))>7.0 for a,b in zip(pi,pi[1:]) for c,d in zip(pj,pj[1:])):cr.add(j)
    for j in cr:
      idxj,_,_,_,dsj,swj,_=er[j]
      if 0<=idxj<len(el):el[idxj]=el[idxj].replace("<path ",f'<path d="{dsj}" fill="none" stroke="#FFFFFF" stroke-width="{swj+3.4:g}" stroke-opacity="0.82" stroke-linecap="butt" stroke-linejoin="round"/><path ',1)
    bl=[f'<g id="{l}">\n'+"\n".join(b)+"\n</g>" if (b:=[bg]+self._L[l] if l=="layer-bg" else el if l=="layer-edges" else self._L[l]) else f'<g id="{l}"/>' for l in LAYERS]
    svg=f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" width="{ws}" height="{hs}" viewBox="0 0 {ws} {hs}">\n<defs>\n'+"\n".join(df)+"\n</defs>\n"+"\n".join(bl)+"\n</svg>\n"
    for tk,ch,nh in self._ct:svg=svg.replace(tk,nh if self._has_log2fc_context else ch)
    # Keep provenance in the editable SVG, also when separated from the report.
    if getattr(self,"_linked",False):
      attrs={}
      for obj in [*self._nodes.values(),*self._edges.values(),*self._observations,*self._ch]:
        sid=obj["svg_id"]
        a={"ref":obj.get("source_ref"),"entity":obj.get("entity_id"),"species":obj.get("species"),
           "source-id":obj.get("src"),"target-id":obj.get("dst",obj.get("target")),"condition":obj.get("condition",obj.get("context"))}
        attrs[sid]="".join(f' data-{k}="{_esc(v)}"' for k,v in a.items() if v and v!="unknown")
      for item in self._bindings:
        d=item["datum"];sid=item["svg_id"]
        attrs[sid]=attrs.get(sid,"")+f' data-row="{int(d["row"])}" data-metric="{_esc(d["metric"])}"'
      svg=re.sub(r'<g id="([^"]+)"',lambda m:m[0]+attrs.get(m[1],""),svg)
    return svg.replace("\r\n","\n").replace("\r","\n")

  def to_manifest(self)->dict:
    nk=("id","svg_id","label","sublabel","kind","shape","cx","cy","w","h","compartment","species","log2fc","is_na","lof","ptm","conflict","source_ref");dr=self.default_source_ref
    nl=[{**{k:n[k] for k in nk},"compartment":self._infer_comp(n),"source_ref":(n["source_ref"] if n["source_ref"] is not None else dr),**_exm(n)} for n in self._nodes.values()]
    el=[{**{k:e[k] for k in ("id","svg_id","src","dst","polarity","directness","label","ptm")},"midpoint":[round(e["mx"],1),round(e["my"],1)],"source_ref":(e["source_ref"] if e["source_ref"] is not None else dr),**_exm(e)} for e in self._edges.values()]
    lg,ep,dp="zh" if str(self.lang).lower().startswith("zh") else "en",self.palette["edges"],self.palette["directness"]
    lgi=([{"group":"edge","polarity":p,"directness":d,"label":ep[p][lg]+(f" ({dp[d][lg]})" if dp[d][lg] else "")} for p,d in self._ue]
         +[{"group":"node","kind":k,"label":self.palette["nodes"].get(k,_DND)[lg]} for k in self._uk]
         +([{"group":"quant","label":f"{self.quant_label} [-{self.quant_vlim:g}, +{self.quant_vlim:g}]"}] if self._has_log2fc_context else [])
         +([{"group":"na","label":"NA (source)"}] if self._has_na else [])+([{"group":"lof","label":"Loss-of-function (LOF)"}] if self._has_lof else [])
         +[{"group":"ptm","label":_ptm_name(cd,lg=="zh")} for cd in self._up]
         +([{"group":"edge_weight","label":f"Width: {self._ew_rng[0]:g}-{self._ew_rng[1]:g}"}] if self._ew_used else [])
         +([{"group":"conflict","label":"Data conflict / note"}] if self._has_conflict else []))
    srf=[];[srf.append(s) for s in [*(str(x.get("source_ref") or "").strip() for x in nl+el+self._observations+self._ch)] if s and s not in srf]
    ef={"three_axis":True,"quant_rdbu_r":self._has_log2fc_context,"na_hatch":self._has_na,"lof_cross":self._has_lof,"conflict_disclosed":self._has_conflict,"edge_weight":self._ew_used,"significance":self._has_sig,"italic_gene_rule":True}
    if any(_science.question(e) for e in self._edges.values()):
      lgi.append({"group":"support","label":"？ 表示推测或未确定" if lg=="zh" else "? = tentative or unresolved"})
    return {"observations":self._observations,"requirements":self._requirements,"bindings":self._bindings,"scales":self._scales,"schema_version":"bio-canvas-manifest/v6.0","case_id":self.case_id,"title":self.title,"subtitle":self.subtitle,"lang":self.lang,"canvas":{"width":self.width,"height":self.height,"bg":self.bg},"quant":{"label":self.quant_label,"vlim":self.quant_vlim,"used":self._has_log2fc_context,"na_used":self._has_na},"source_refs":srf,"encoding_flags":ef,"legend_items":lgi,"panels":self._pn,"compartments":self._cp,"organelles":self._og,"membranes":self._mm,"entities":nl,"nodes":nl,"edges":el,"embedded_charts":self._ch,"decisions":list(self.decisions),"counts":{"nodes":len(nl),"entities":len(nl),"edges":len(el),"panels":len(self._pn),"compartments":len(self._cp),"organelles":len(self._og),"quant_nodes":sum(n["log2fc"] is not None for n in nl),"na_nodes":sum(n["is_na"] for n in nl),"lof_nodes":sum(n["lof"] for n in nl),"conflict_nodes":sum(n["conflict"] for n in nl)}}

  def save(self,svg_path,manifest_path=None):
    sp=Path(svg_path);sp.parent.mkdir(parents=True,exist_ok=True);sp.write_text(self.to_svg(),encoding="utf-8",newline="\n")
    if manifest_path is None:return str(sp),None
    mp=Path(manifest_path);mp.parent.mkdir(parents=True,exist_ok=True);mp.write_text(json.dumps(self.to_manifest(),ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n");return str(sp),str(mp)
