"""Render source-backed statistical graphics and a data-to-mark mapping."""
from __future__ import annotations
import argparse
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ga_common import VERSION, read_json, report, rows_from

CHARTS=("bar","grouped_bar","stacked_bar","box","heatmap","line","scatter")
COLORS=("#0072B2","#E69F00","#009E73","#D55E00","#CC79A7","#56B4E9","#333333","#882255")
MARKERS=("o","s","^","D","v","P","X","*")


def chart_rows(file, sheet):
    suffix = Path(file).suffix.lower()
    if suffix==".xlsx":
        return rows_from(file,sheet)
    if suffix not in {".xlsx",".xls"}:
        if suffix==".json" and not isinstance(read_json(file),list):
            raise ValueError("JSON source data must be a list of row objects.")
        if suffix not in {".csv",".tsv",".json"}:
            raise ValueError(f"Unsupported data format: {suffix}")
        return rows_from(file,sheet)
    import pandas as pd
    frame=pd.read_excel(file,sheet_name=sheet or 0)
    return list(map(str,frame.columns)),frame.where(frame.notna(),None).to_dict("records")


def number(value):
    if value is None:
        return None
    text=str(value).strip()
    if text.lower() in {"","na","nan","null","none"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def render(file,spec,prefix,dpi):
    import hashlib
    digest=hashlib.sha256(Path(file).read_bytes()).hexdigest()
    columns,records=chart_rows(file,spec.get("sheet"))
    if hashlib.sha256(Path(file).read_bytes()).hexdigest()!=digest:
        raise ValueError("Source changed during reading")
    where=spec.get("where",{})
    if not isinstance(where,dict) or set(where)-set(columns) or len(columns)!=len(set(columns)):
        raise ValueError("Use a filter object with unique original headers")
    selected,excluded,skipped=[],[],[]
    plot_type=str(spec.get("chart_type","grouped_bar")).lower()
    x_col=spec.get("x_col") or spec.get("x")
    y_col=spec.get("y_col") or spec.get("y")
    group=spec.get("group_col") or spec.get("group") or spec.get("hue")
    error=spec.get("err_col") or spec.get("yerr") or spec.get("error_col")
    bad=[col for col in (x_col,y_col,group,error) if col and col not in columns]
    if not x_col or not y_col:
        raise KeyError(f"chart_spec must specify x_col/x and y_col/y. Available data columns: {columns}")
    if bad:
        raise KeyError(f"Column '{bad[0]}' not found in {Path(file)}. Available columns: {columns}")
    if plot_type not in CHARTS:
        raise ValueError(f"Unsupported chart_type '{plot_type}'. Use bar, grouped_bar, stacked_bar, box, heatmap, line, or scatter.")
    singles=str(spec.get("series_label") or y_col)
    groups={}
    categories={}
    for ordinal,row in enumerate(records,1):
        if any(str(row.get(k)).strip()!=str(v).strip() for k,v in where.items()):
            excluded.append(ordinal)
            continue
        x=str(row.get(x_col,"")).strip()
        series=str(row.get(group,"")).strip() if group else singles
        y=number(row.get(y_col))
        supplied_error=number(row.get(error)) if error else None
        if x:
            categories.setdefault(x,None)
        if series:
            groups.setdefault(series,defaultdict(list))
        if not x or not series or y is None or plot_type=="scatter" and number(x) is None:
            skipped.append(ordinal)
            continue
        if not np.isfinite(y) or (error and (supplied_error is None or not np.isfinite(supplied_error) or supplied_error<0)):
            raise ValueError(f"Invalid measurement or uncertainty at record {ordinal}")
        selected.append(ordinal)
        groups[series][x].append((ordinal,y,supplied_error))
    if not selected or (where and skipped):
        raise ValueError(f"No usable data or incomplete records in selected condition: {skipped}")
    if not group:
        groups.setdefault(singles,defaultdict(list))
    cats=list(categories)
    color_map=spec.get("color_map") or {}
    colors={s:color_map.get(s,COLORS[i%len(COLORS)]) for i,s in enumerate(groups)}
    fallback=["Arial","Helvetica","Liberation Sans","DejaVu Sans","Noto Sans CJK SC","Microsoft YaHei"]
    settings={"font.sans-serif":spec.get("font_sans",fallback),
              "svg.fonttype":"none","pdf.fonttype":42,"ps.fonttype":42,
              "axes.unicode_minus":False}
    with plt.rc_context(settings):
        result=draw(plot_type,groups,cats,colors,spec,records,file,prefix,dpi,x_col,y_col,group,error)
    result.update(source_sha256=digest,record_selection=dict(sheet=spec.get("sheet"),where=where,
                  selected=selected,excluded=excluded,incomplete=skipped))
    return result


def draw(kind,groups,cats,colors,spec,records,file,prefix,dpi,x_col,y_col,group_col,error_col):
    width,height=float(spec.get("width_mm",174)),float(spec.get("height_mm",105))
    if min(width,height,dpi)<=0:
        raise ValueError("Chart dimensions and DPI must be positive")
    fig,ax=plt.subplots(figsize=(width/25.4,height/25.4),layout="constrained")
    series_names=list(groups)
    n=len(series_names)
    totals={name:{x:float(np.mean([v for _,v,_ in vals])) for x,vals in grouped.items()} for name,grouped in groups.items()}
    mapping=[]
    for i,name in enumerate(series_names):
        points=[]
        for x in cats:
            vals=groups[name].get(x,[])
            if not vals:
                continue
            recorded=[e for _,_,e in vals if e is not None]
            spread=float(np.mean(recorded)) if recorded else float(np.std([v for _,v,_ in vals],ddof=1)) if len(vals)>1 else 0.0
            points.append(dict(x=x,y=totals[name][x],mean=totals[name][x],error=spread,n=len(vals),
                               has_error=bool(recorded) or len(vals)>1,
                               rows=[r for r,_,_ in vals],raw_values=[v for _,v,_ in vals],
                               observations=[dict(row=r,x=x,y=v,error=e) for r,v,e in vals]))
        if kind in ("grouped_bar","bar","stacked_bar","box","line","heatmap"):
            series_data=points
        else:
            series_data=sorted((dict(x=number(x),y=value,row=index) for x,values in groups[name].items()
                         for index,value,_ in values),key=lambda point:point["row"])
        mapping.append(dict(series=name,label=name,color=colors[name],
                            marker=MARKERS[i%len(MARKERS)],values=series_data,points=series_data))
    if kind in {"bar","grouped_bar","stacked_bar"}:
        bottoms=np.zeros(len(cats))
        positions=np.arange(len(cats))
        stack=kind=="stacked_bar"
        slot=min(.36,.75/max(1,n))
        for i, entry in enumerate(mapping):
            lookup={p["x"]:p for p in entry["points"]}
            values=np.array([totals[entry["series"]].get(x,0 if stack else np.nan) for x in cats])
            errors=[lookup[x]["error"] if x in lookup else 0 for x in cats]
            with_error=not stack and any(p["has_error"] for p in entry["points"])
            offset=0 if stack else (i-(n-1)/2)*slot
            ax.bar(positions+offset,values,bottom=bottoms if stack else None,width=.58 if stack else slot*.92,
                   color=entry["color"],edgecolor="#1E293B",linewidth=.6,label=entry["label"],
                   yerr=errors if with_error else None,capsize=3 if with_error else 0,
                   error_kw={"elinewidth":.9,"ecolor":"#1E293B"} if with_error else None)
            if stack:
                bottoms+=values
        ax.set_xticks(positions,cats,fontsize=8.5)
    elif kind=="box":
        combinations=[(entry,next((x for x in entry["points"] if x["x"]==cat),None))
                      for cat in cats for entry in mapping]
        combinations=[(entry,point) for entry,point in combinations if point is not None]
        raw=[p["raw_values"] for _,p in combinations]
        boxes=ax.boxplot(raw,patch_artist=True,widths=.52,showfliers=False,
                         medianprops={"color":"#0F172A","linewidth":1.6})
        random=np.random.default_rng(42)
        names=[]
        for i,((entry,point),patch) in enumerate(zip(combinations,boxes["boxes"]),1):
            patch.set(facecolor=entry["color"],edgecolor="#1E293B",alpha=.55)
            jitter=random.uniform(-.14,.14,point["n"])
            ax.scatter(i+jitter,point["raw_values"],s=22,color="#0F172A",alpha=.8,zorder=3)
            names.append(point["x"] if n==1 else f"{point['x']}\n{entry['series']}")
        ax.set_xticks(range(1,len(names)+1),names,fontsize=8)
    elif kind=="heatmap":
        if not group_col:
            raise ValueError("heatmap requires 'group_col' (row labels), 'x_col' (col labels), and 'y_col' (values).")
        matrix=np.array([[totals[name].get(x,np.nan) for x in cats] for name in series_names])
        cmap=spec.get("cmap","coolwarm" if np.nanmin(matrix)<0<np.nanmax(matrix) else "viridis")
        mesh=ax.imshow(matrix,aspect="auto",cmap=cmap)
        ax.set_xticks(np.arange(len(cats)),cats,fontsize=8.5,rotation=25,ha="right")
        ax.set_yticks(np.arange(n),series_names,fontsize=8.5)
        unit=f" ({spec['y_unit']})" if spec.get("y_unit") else ""
        colorbar=fig.colorbar(mesh,ax=ax,shrink=.88)
        colorbar.set_label(f"{spec.get('y_label',y_col)}{unit}",fontsize=9)
        for i,j in np.ndindex(matrix.shape):
            value=matrix[i,j]
            if np.isfinite(value):
                ax.text(j,i,f"{value:.2f}",ha="center",va="center",fontsize=8,color="#0F172A",
                        bbox=dict(boxstyle="round,pad=0.12",facecolor="white",alpha=.65,edgecolor="none"))
    elif kind=="line":
        numeric=all(number(x) is not None for x in cats)
        for i,entry in enumerate(mapping):
            vals=entry["points"]
            xx=[number(x) for x in cats] if numeric else range(len(cats))
            lookup={p["x"]:p for p in vals}
            yy=[lookup[x]["y"] if x in lookup else np.nan for x in cats]
            style=dict(color=entry["color"],label=entry["label"],marker=entry["marker"],linewidth=1.8,markersize=5.5)
            if any(p["has_error"] for p in vals):
                ax.errorbar(xx,yy,yerr=[lookup[x]["error"] if x in lookup else 0 for x in cats],capsize=3,**style)
            else:
                ax.plot(xx,yy,**style)
        if not numeric:
            ax.set_xticks(range(len(cats)),cats,fontsize=8.5)
    else:
        for entry in mapping:
            ax.scatter([v["x"] for v in entry["values"]],[v["y"] for v in entry["values"]],
                       marker=entry["marker"],s=38,color=entry["color"],edgecolors="#1E293B",linewidth=.5,
                       alpha=.88,label=entry["label"])
    axes={}
    for axis,col in (("x",x_col),("y",y_col)):
        unit=spec.get(axis+"_unit")
        label=spec.get(axis+"_label",col)
        axes.update({axis+"_col":col,axis+"_label":label,axis+"_unit":unit})
        getattr(ax,"set_"+axis+"label")(str(label)+(f" ({unit})" if unit else ""),fontsize=9.5,fontweight="bold")
    if spec.get("title"):
        ax.set_title(spec["title"],fontsize=11,fontweight="bold",pad=10)
    if spec.get("panel_label"):
        ax.text(-.12,1.06,spec["panel_label"],transform=ax.transAxes,fontsize=13,fontweight="bold",
                     va="top",ha="left")
    if spec.get("y_lim"):
        ax.set_ylim(spec["y_lim"])
    if kind!="heatmap":
        ax.spines[["top","right"]].set_visible(False)
        ax.spines[["left","bottom"]].set_linewidth(.9)
        ax.grid(axis="y",color="#94A3B8",alpha=.35,linewidth=.5,linestyle="--")
        ax.set_axisbelow(True)
    if (n>1 or spec.get("show_legend",True)) and kind not in {"heatmap","box"}:
        ax.legend(loc=spec.get("legend_loc","best"),title=spec.get("legend_title",group_col or ""),
                  fontsize=8.5,title_fontsize=8.5,facecolor="white",edgecolor="#CBD5E1",frameon=True)
    output=Path(prefix)
    output.parent.mkdir(parents=True,exist_ok=True)
    paths={ext:output.with_suffix("."+ext) for ext in ("svg","pdf","png")}
    try:
        for ext,path in paths.items():
            fig.savefig(path,format=ext,dpi=dpi if ext=="png" else "figure")
    finally:
        plt.close(fig)
    table=[]
    if kind=="box":
        for title,(entry,point) in zip(names,combinations):
            table.append(dict(series=title.replace("\n"," | "),color=entry["color"],marker="box",n_observations=point["n"],
                              median=round(float(np.median(point["raw_values"])),6),points=[point]))
    else:
        for ri,entry in enumerate(mapping):
            points=entry["points"]
            if kind=="scatter":
                table.append(dict(entry,n_observations=len(points)))
                continue
            lookup={v["x"]:v for v in points}
            errors=[round(float(lookup[x]["error"]),6) if x in lookup else 0.0 for x in cats]
            means=[round(lookup[x]["y"],6) if x in lookup else None for x in cats]
            count=sum(v["n"] for v in points)
            if kind=="heatmap":
                table.append(dict(entry,row_index=ri,values=[round(v,4) if v is not None else None for v in means]))
            elif kind=="stacked_bar":
                table.append(dict(entry,marker="stacked_bar",n_observations=count,y_means=[v if v is not None else 0.0 for v in means]))
            else:
                with_error=any(p["has_error"] for p in points)
                summary=dict(entry,n_observations=count,x_values=cats,y_means=means,y_errors=errors if with_error else None)
                if kind in ("bar","grouped_bar"):
                    definition=f"source column '{error_col}'" if error_col else "sample SD" if with_error else "none"
                    summary.update(marker="bar",error_definition=definition)
                table.append(summary)
    default_fields=["series","color","marker","n_observations"]
    field_order={
        "heatmap":["series","row_index","values"],
        "box":default_fields+["median"],
        "stacked_bar":default_fields+["y_means"],
        "line":default_fields+["x_values","y_means","y_errors"],
        "scatter":default_fields,
    }
    fields=field_order.get(kind,default_fields+["x_values","y_means","y_errors","error_definition"])
    table=[{key:row[key] for key in fields+["points"]} for row in table]
    result=dict(schema_version=VERSION,source_data=str(Path(file)),row_count=len(records),
                chart_type=kind,axes=axes,legend_bijection_verified=len(set(series_names))==len(mapping),
                series_count=len(table),series=table,outputs=dict(**{e:str(p) for e,p in paths.items()},dpi=dpi))
    return result


def main():
    p=argparse.ArgumentParser(description="Build an editable, source-bound scientific data chart.")
    for arg,description in (("data","Source CSV/TSV/XLSX/JSON path"),("chart-spec","Chart specification JSON path"),
                            ("out-prefix","Output file prefix (creates .svg, .pdf, .png)")):
        p.add_argument("--"+arg,required=True,help=description)
    p.add_argument("--out-mapping",default="",help="Output data_mapping.json path")
    p.add_argument("--dpi",type=int,default=300,help="PNG export DPI (default: 300)")
    a=p.parse_args()
    result=render(a.data,read_json(a.chart_spec),a.out_prefix,a.dpi)
    print(report(result,a.out_mapping))


if __name__=="__main__":
    main()
