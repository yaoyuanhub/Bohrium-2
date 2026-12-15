from common import *


def chart(a):
    import matplotlib as mpl

    mpl.use("Agg")
    import numpy as np
    import matplotlib.pyplot as plt

    d = js(a.chart_spec)
    cols, rows, sheets = table(a.data, d.get("sheet"))

    def pick(*names):
        return next((d[k] for k in names if d.get(k)), None)

    x = pick("x_col", "x")
    y = pick("y_col", "y")
    g = pick("group_col", "group", "hue")
    err = pick("err_col", "yerr", "error_col")
    k = d.get("chart_type", "grouped_bar")
    if not x or not y or any(t and t not in cols for t in (x, y, g, err)):
        raise ValueError("Check columns: " + str(cols))
    if k not in "bar grouped_bar stacked_bar box line heatmap scatter".split():
        raise ValueError(k)
    if k == "heatmap" and not g:
        raise ValueError("heatmap needs group_col")

    def string(v):
        return (
            ""
            if v == None or str(v).strip().lower() in ("na", "nan", "none", "null")
            else str(v).strip()
        )

    def group(r):
        return string(r.get(g)) if g else d.get("series_label") or y

    X = uniq(filter(bool, [string(r.get(x)) for r in rows]))
    G = uniq(filter(bool, map(group, rows)))
    if not X or not G:
        raise ValueError("no categories")
    fonts = d.get("font_sans") or family(dict(data=[d, X, G]))
    if isinstance(fonts, str):
        fonts = [v.strip() for v in fonts.split(",") if v.strip() != "sans-serif"]
    mpl.rcParams.update(
        {
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.unicode_minus": False,
            "font.sans-serif": fonts + ["DejaVu Sans"],
            "xtick.labelsize": 8.5,
            "ytick.labelsize": 8.5,
        }
    )
    W = a.width_mm or d.get("width_mm", 174)
    H = d.get("height_mm", 105)
    fig, ax = plt.subplots(figsize=(W / 25.4, H / 25.4), layout="constrained")
    pal = "0072B2 E69F00 009E73 D55E00 CC79A7 56B4E9 333333 882255".split()
    series = []
    error_rows = []
    cells = {}
    mat = []
    xx = np.arange(len(X))
    step = min(0.75 / len(G), 0.36)
    for j, name in enumerate(G):
        c = d.get("color_map", {}).get(name, "#" + pal[j % 8])
        mk = "os^DvPX*"[j % 8]
        data = [
            (i, string(r.get(x)), num(r.get(y)), num(r.get(err)))
            for i, r in enumerate(rows, 1)
            if group(r) == name
            and string(r.get(x))
            and num(r.get(y)) != None
            and (k != "scatter" or num(r.get(x)) != None)
        ]
        means = []
        errors = []
        definitions = []
        med = []
        for v in X:
            sample = [t for t in data if t[1] == v]
            ys = [t[2] for t in sample]
            es = [t[3] for t in sample if t[3] != None]
            cells[v, name] = ys
            means.append(statistics.mean(ys) if ys else None)
            med.append(statistics.median(ys) if ys else None)
            errors.append(statistics.mean(es) if es else statistics.stdev(ys) if len(ys) > 1 else None)
            definitions.append(err if es else "sample SD" if len(ys) > 1 else None)
        mat.append(means)
        error_rows.append(errors)
        info = dict(
            label=name,
            color=c,
            marker=mk,
            observations=len(data),
            row_indices=[t[0] for t in data],
            x_values=X,
        )
        if k in ["bar", "grouped_bar", "line", "stacked_bar", "heatmap"]:
            info["y_means"] = [
                round(v, 4 if k == "heatmap" else 6) if v != None else None for v in means
            ]
        if k in ["bar", "grouped_bar", "line"]:
            info.update(
                y_errors=[round(v, 6) if v != None else None for v in errors],
                error_by_cell=definitions,
                error_definition=uniq(filter(bool, definitions)),
            )
        if k == "box":
            info["medians"] = med
        if k == "scatter":
            info.update(x_values=[float(t[1]) for t in data], y_values=[t[2] for t in data])
        series.append(info)
    if not any(s["observations"] for s in series):
        raise ValueError("no valid points")

    def title(key, col):
        return (d.get(key + "_label") or col) + (
            " (" + d[key + "_unit"] + ")" if d.get(key + "_unit") else ""
        )

    xl = title("x", x)
    yl = title("y", y)
    m = np.array(mat, float)
    numeric = k == "line" and all(num(v) != None for v in X)
    if k == "box":
        rng = np.random.default_rng(42)
        ticks = []
        for v in X:
            for j, name in enumerate(G):
                vals = cells[v, name]
                if not vals:
                    continue
                ticks.append(v + ("\n" + name if g else ""))
                i = len(ticks)
                col = series[j]["color"]
                ax.boxplot(
                    vals,
                    positions=[i],
                    widths=0.52,
                    patch_artist=True,
                    boxprops=dict(facecolor=col, alpha=0.55),
                    medianprops=dict(color="#111111"),
                    showfliers=False,
                )
                ax.scatter(i + rng.uniform(-0.14, 0.14, len(vals)), vals, color=col, zorder=4)
        ax.set_xticks(range(1, len(ticks) + 1), ticks)
    elif k == "heatmap":
        cmap = d.get("cmap") or ("coolwarm" if np.nanmin(m) < 0 < np.nanmax(m) else "viridis")
        im = ax.imshow(m, cmap=cmap, aspect="auto")
        fig.colorbar(im, ax=ax, label=yl)
        for (i, j), v in np.ndenumerate(m):
            if np.isfinite(v):
                color = im.cmap(im.norm(v))
                ax.text(
                    j,
                    i,
                    f"{v:.2f}",
                    ha="center",
                    va="center",
                    color="white" if np.dot(color[:3], [0.299, 0.587, 0.114]) < 0.52 else "black",
                )
        ax.set_yticks(range(len(G)), G)
        ax.set_xticks(xx, X)
    else:
        bottom = np.zeros(len(X))
        for j, s in enumerate(series):
            if not s["observations"]:
                continue
            kw = dict(color=s["color"], label=s["label"])
            if k == "scatter":
                ax.scatter(s["x_values"], s["y_values"], marker=s["marker"], s=38, alpha=0.88, **kw)
            elif k == "stacked_bar":
                vals = np.nan_to_num(m[j])
                ax.bar(xx, vals, width=0.58, bottom=bottom, **kw)
                bottom += vals
            else:
                ee = [v or 0 for v in error_rows[j]] if any(v != None for v in error_rows[j]) else None
                if k == "line":
                    ax.errorbar(
                        list(map(float, X)) if numeric else xx,
                        m[j],
                        yerr=ee,
                        marker=s["marker"],
                        lw=1.8,
                        ms=5.5,
                        capsize=3,
                        **kw,
                    )
                else:
                    ax.bar(
                        xx + (j - (len(G) - 1) / 2) * step, m[j], step * 0.92, yerr=ee, capsize=3, **kw
                    )
        if not numeric and k != "scatter":
            ax.set_xticks(xx, X)
        if len(G) > 1 or d.get("show_legend", True):
            ax.legend(
                title=d.get("legend_title"), loc=d.get("legend_loc", "best"), frameon=False, fontsize=8
            )
    if k != "heatmap":
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis="y", ls="--", color="#DFE6EC")
    ax.set_xlabel(xl, fontsize=9.5)
    ax.set_ylabel(g if k == "heatmap" else yl, fontsize=9.5)
    if d.get("title"):
        ax.set_title(d["title"], fontsize=11)
    if d.get("panel_label"):
        ax.text(-0.08, 1.03, d["panel_label"], transform=ax.transAxes, fontsize=13, fontweight="bold")
    if d.get("y_lim"):
        ax.set_ylim(d["y_lim"])
    prefix = P(a.out_prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    outputs = dict(dpi=a.dpi)
    for ext in ["svg", "pdf", "png"]:
        outputs[ext] = str(prefix) + "." + ext
        fig.savefig(outputs[ext], dpi=a.dpi)
    plt.close(fig)
    mapping = dict(
        schema_version="1.0.0",
        source_data=a.data,
        row_count=len(rows),
        sheet=d.get("sheet", sheets[0] if sheets else None),
        chart_type=k,
        axes=dict(x=x, y=y, group=g, error=err, x_label=xl, y_label=yl),
        series_count=len(series),
        series=series,
        outputs=outputs,
        legend_bijection_verified=False,
        legend_note="Check visible labels, zero-observation series and mixed errors by hand",
    )
    if k == "heatmap":
        mapping.update(cmap=cmap, cell_layer="raster matrix with editable labels")
    save(a.out_mapping or prefix.parent / "data_mapping.json", mapping)
    print(json.dumps(outputs))
    return 0
