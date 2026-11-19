"""Python EDA visualization suite (matplotlib/seaborn):
1. Correlation Heatmap
2. Bar Chart (metric distribution across categorical feature)
3. Line Chart (time trend / volatility)
4. Boxplot (outliers & spread)
5. Combo Bar + Line Chart (2 metrics across 1 feature)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import numpy as np
import pandas as pd
import seaborn as sns

from src.analytics.profiler import detect_outliers_summary, is_date_like_series, is_id_column

# Luxury Minimalist Monochrome Editorial Styling (Adelaide font preferred)
sns.set_theme(style="whitegrid", context="notebook")
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Adelaide", "DejaVu Sans", "Segoe UI", "Arial"]
plt.rcParams["figure.dpi"] = 150
plt.rcParams["savefig.dpi"] = 150
plt.rcParams["figure.facecolor"] = "#FFFFFF"
plt.rcParams["axes.facecolor"] = "#FFFFFF"
plt.rcParams["axes.edgecolor"] = "#CCCCCC"
plt.rcParams["axes.linewidth"] = 0.8
plt.rcParams["grid.color"] = "#EBEBEB"
plt.rcParams["grid.linewidth"] = 0.6
plt.rcParams["text.color"] = "#111111"
plt.rcParams["axes.labelcolor"] = "#262626"
plt.rcParams["xtick.color"] = "#333333"
plt.rcParams["ytick.color"] = "#333333"
plt.rcParams["axes.titlesize"] = 12.5
plt.rcParams["axes.titleweight"] = "bold"
plt.rcParams["axes.labelsize"] = 9.5

MONO_HEATMAP_CMAP = LinearSegmentedColormap.from_list(
    "editorial_mono", ["#D9D9D9", "#FFFFFF", "#1A1A1A"]
)


def _monochrome_bar_palette(n: int) -> List[str]:
    """Return a sleek dark-to-light charcoal gradient for n bars."""
    if n <= 1:
        return ["#111111"]
    shades = np.linspace(0x14, 0xA8, n).astype(int)
    return [f"#{v:02x}{v:02x}{v:02x}" for v in shades]


def _select_analysis_columns(df: pd.DataFrame) -> Dict[str, Any]:
    """Choose best date, categorical, and numeric columns for the 5 EDA charts."""
    id_cols = {c for c in df.columns if is_id_column(df[c], c, len(df))}
    date_cols = [c for c in df.columns if is_date_like_series(df[c], c)[0]]

    numeric_cols = [
        c
        for c in df.select_dtypes(include=[np.number]).columns
        if c not in id_cols and df[c].nunique(dropna=True) > 2
    ]

    # Prefer categorical columns with moderate cardinality (2..15) for readable charts
    cat_candidates = []
    for c in df.select_dtypes(include=["object", "string", "category", "bool"]).columns:
        if c in id_cols or c in date_cols or c.lower() == "attention_tag":
            continue
        nu = int(df[c].nunique(dropna=True))
        if 2 <= nu <= 20:
            cat_candidates.append((abs(nu - 6), nu, c))
    cat_candidates.sort()
    cat_cols = [c for _, _, c in cat_candidates]

    return {
        "date_col": date_cols[0] if date_cols else None,
        "numeric_cols": numeric_cols,
        "cat_cols": cat_cols,
    }


def generate_eda_charts(
    df: pd.DataFrame,
    output_dir: str | Path,
    dataset_name: str = "dataset",
) -> List[Dict[str, Any]]:
    """Generate the 5 core EDA charts in Python and return chart metadata + factual stats."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    selected = _select_analysis_columns(df)
    date_col: Optional[str] = selected["date_col"]
    num_cols: List[str] = selected["numeric_cols"]
    cat_cols: List[str] = selected["cat_cols"]

    charts: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # 1. Correlation Heatmap (Biểu đồ nhiệt tương quan)
    # ------------------------------------------------------------------
    if len(num_cols) >= 2:
        corr = df[num_cols].corr(numeric_only=True)
        fig, ax = plt.subplots(figsize=(max(6.5, len(num_cols) * 1.15), max(5.0, len(num_cols) * 0.9)))
        mask = np.triu(np.ones_like(corr, dtype=bool), k=1)
        sns.heatmap(
            corr,
            mask=mask,
            annot=True,
            fmt=".2f",
            cmap=MONO_HEATMAP_CMAP,
            center=0,
            vmin=-1,
            vmax=1,
            linewidths=0.8,
            linecolor="#F0F0F0",
            square=True,
            cbar_kws={"shrink": 0.82},
            ax=ax,
        )
        ax.set_title(f"Correlation Heatmap — {dataset_name}", pad=12)
        plt.tight_layout()
        p1 = out_path / "01_correlation_heatmap.png"
        fig.savefig(p1, bbox_inches="tight")
        plt.close(fig)

        # Extract strongest correlation pair
        strongest_pair = None
        strongest_val = 0.0
        for i in range(len(num_cols)):
            for j in range(i + 1, len(num_cols)):
                v = float(corr.iloc[i, j])
                if not np.isnan(v) and abs(v) > abs(strongest_val):
                    strongest_val = v
                    strongest_pair = (num_cols[i], num_cols[j])

        fact_text = (
            f"Cặp tương quan mạnh nhất: `{strongest_pair[0]}` vs `{strongest_pair[1]}` (r = {strongest_val:.2f})."
            if strongest_pair
            else "Không có cặp biến định lượng tương quan đáng kể."
        )
        charts.append(
            {
                "id": "correlation_heatmap",
                "title": "Biểu đồ nhiệt tương quan (Correlation Heatmap)",
                "chart_type": "Heatmap",
                "file_path": str(p1),
                "filename": p1.name,
                "key_finding": fact_text,
                "metrics_used": num_cols,
            }
        )

    # ------------------------------------------------------------------
    # 2. Bar Chart (So sánh phân bổ chỉ số qua 1 feature phân loại)
    # ------------------------------------------------------------------
    if cat_cols and num_cols:
        cat_col = cat_cols[0]
        metric_col = num_cols[0]
        grouped = (
            df.groupby(cat_col, dropna=False)[metric_col]
            .agg(["count", "sum", "mean"])
            .sort_values("sum", ascending=False)
            .head(10)
        )

        fig, ax = plt.subplots(figsize=(9, 4.8))
        bars = sns.barplot(
            x=grouped.index.astype(str),
            y=grouped["sum"].values,
            palette=_monochrome_bar_palette(len(grouped)),
            hue=grouped.index.astype(str),
            legend=False,
            ax=ax,
        )
        for p in bars.patches:
            h = p.get_height()
            ax.annotate(
                f"{h:,.1f}",
                (p.get_x() + p.get_width() / 2.0, h),
                ha="center",
                va="bottom",
                fontsize=8.8,
                fontweight="bold",
                color="#111111",
                xytext=(0, 4),
                textcoords="offset points",
            )
        ax.set_title(f"Phân bổ tổng {metric_col} theo {cat_col}", pad=12)
        ax.set_xlabel(cat_col)
        ax.set_ylabel(f"Tổng {metric_col}")
        ax.xaxis.grid(False)
        sns.despine(ax=ax, top=True, right=True)
        plt.xticks(rotation=25, ha="right")
        plt.tight_layout()
        p2 = out_path / "02_bar_distribution.png"
        fig.savefig(p2, bbox_inches="tight")
        plt.close(fig)

        top_cat = str(grouped.index[0])
        top_val = float(grouped["sum"].iloc[0])
        bottom_cat = str(grouped.index[-1])
        bottom_val = float(grouped["sum"].iloc[-1])
        total_sum = float(grouped["sum"].sum()) or 1.0
        share_pct = top_val / total_sum * 100

        charts.append(
            {
                "id": "bar_distribution",
                "title": f"Biểu đồ cột: Phân bổ `{metric_col}` theo `{cat_col}`",
                "chart_type": "Bar Chart",
                "file_path": str(p2),
                "filename": p2.name,
                "key_finding": (
                    f"Nhóm dẫn đầu là `{top_cat}` đạt {top_val:,.2f} (chiếm {share_pct:.1f}% trong Top {len(grouped)}), "
                    f"trong khi nhóm thấp nhất là `{bottom_cat}` đạt {bottom_val:,.2f}."
                ),
                "metrics_used": [cat_col, metric_col],
            }
        )

    # ------------------------------------------------------------------
    # 3. Line Chart (Mức độ biến động & xu hướng theo thời gian)
    # ------------------------------------------------------------------
    if num_cols:
        metric_col = num_cols[0]
        fig, ax = plt.subplots(figsize=(9.5, 4.8))
        if date_col:
            tmp = df[[date_col, metric_col]].copy()
            tmp["_dt"] = pd.to_datetime(tmp[date_col], errors="coerce", format="mixed")
            tmp = tmp.dropna(subset=["_dt"])
            tmp["YearMonth"] = tmp["_dt"].dt.strftime("%Y-%m")
            trend = tmp.groupby("YearMonth")[metric_col].agg(["sum", "mean", "count"]).reset_index().sort_values("YearMonth")
            x_labels = trend["YearMonth"].tolist()
            y_vals = trend["sum"].values
            x_axis_name = f"Tháng ({date_col})"
        else:
            trend = df[[metric_col]].reset_index()
            x_labels = [str(i) for i in trend.index[:50]]
            y_vals = trend[metric_col].values[:50]
            x_axis_name = "Thứ tự bản ghi"

        ax.plot(
            x_labels,
            y_vals,
            marker="o",
            markersize=5.5,
            markerfacecolor="#FFFFFF",
            markeredgecolor="#111111",
            markeredgewidth=1.8,
            linewidth=2.2,
            color="#111111",
            label=f"Tổng {metric_col}",
        )
        mean_val = float(np.mean(y_vals)) if len(y_vals) else 0.0
        ax.axhline(mean_val, color="#737373", linestyle="--", linewidth=1.3, label=f"Trung bình ({mean_val:,.1f})")
        ax.fill_between(range(len(x_labels)), y_vals, alpha=0.06, color="#111111")

        for idx, val in enumerate(y_vals):
            ax.annotate(
                f"{val:,.0f}",
                (idx, val),
                textcoords="offset points",
                xytext=(0, 8),
                ha="center",
                fontsize=8.2,
                color="#262626",
            )

        ax.set_title(f"Biến động {metric_col} theo {x_axis_name}", pad=12)
        ax.set_xlabel(x_axis_name)
        ax.set_ylabel(f"Tổng {metric_col}")
        ax.xaxis.grid(False)
        ax.legend(frameon=False)
        sns.despine(ax=ax, top=True, right=True)
        plt.xticks(rotation=30, ha="right")
        plt.tight_layout()
        p3 = out_path / "03_line_trend.png"
        fig.savefig(p3, bbox_inches="tight")
        plt.close(fig)

        if len(y_vals) > 0:
            peak_idx = int(np.argmax(y_vals))
            trough_idx = int(np.argmin(y_vals))
            std_pct = (float(np.std(y_vals)) / mean_val * 100) if mean_val else 0.0
            trend_fact = (
                f"Đỉnh cao nhất tại `{x_labels[peak_idx]}` ({y_vals[peak_idx]:,.2f}), "
                f"thấp nhất tại `{x_labels[trough_idx]}` ({y_vals[trough_idx]:,.2f}), "
                f"hệ số biến động CV ≈ {std_pct:.1f}%."
            )
        else:
            trend_fact = "Không đủ dữ liệu để tính xu hướng."

        charts.append(
            {
                "id": "line_trend",
                "title": f"Biểu đồ đường: Xu hướng biến động `{metric_col}`",
                "chart_type": "Line Chart",
                "file_path": str(p3),
                "filename": p3.name,
                "key_finding": trend_fact,
                "metrics_used": [date_col or "index", metric_col],
            }
        )

    # ------------------------------------------------------------------
    # 4. Boxplot (Phát hiện Ngoại lai - Outliers)
    # ------------------------------------------------------------------
    if num_cols:
        outlier_stats = {o["column"]: o for o in detect_outliers_summary(df)}
        plot_cols = num_cols[:6]
        n_plots = len(plot_cols)
        n_cols_grid = min(3, n_plots)
        n_rows_grid = int(np.ceil(n_plots / n_cols_grid))

        fig, axes = plt.subplots(n_rows_grid, n_cols_grid, figsize=(4.5 * n_cols_grid, 4.0 * n_rows_grid))
        axes_list = np.atleast_1d(axes).flatten()

        outlier_notes = []
        for idx, col in enumerate(plot_cols):
            ax = axes_list[idx]
            sns.boxplot(
                y=df[col].dropna(),
                ax=ax,
                color="#E5E5E5",
                linecolor="#111111",
                linewidth=1.3,
                flierprops={
                    "marker": "o",
                    "markerfacecolor": "#111111",
                    "markeredgecolor": "#111111",
                    "markersize": 4.5,
                    "alpha": 0.8,
                },
            )
            info = outlier_stats.get(col)
            out_cnt = info["iqr_outlier_count"] if info else 0
            out_pct = info["iqr_outlier_pct"] if info else 0.0
            ax.set_title(f"{col}\nOutliers IQR: {out_cnt} ({out_pct}%)", fontsize=10.5)
            ax.set_ylabel(col)
            sns.despine(ax=ax, top=True, right=True)
            if out_cnt > 0:
                outlier_notes.append(f"`{col}` ({out_cnt} điểm, {out_pct}%)")

        for idx in range(n_plots, len(axes_list)):
            axes_list[idx].set_visible(False)

        fig.suptitle(f"Boxplot kiểm tra phân tán & ngoại lai (Outliers) — {dataset_name}", fontsize=14, fontweight="bold", y=1.02)
        plt.tight_layout()
        p4 = out_path / "04_boxplot_outliers.png"
        fig.savefig(p4, bbox_inches="tight")
        plt.close(fig)

        box_fact = (
            "Các biến xuất hiện ngoại lai rõ rệt (IQR): " + ", ".join(outlier_notes) + "."
            if outlier_notes
            else "Không phát hiện điểm ngoại lai đáng kể theo quy tắc IQR trên các biến định lượng chính."
        )
        charts.append(
            {
                "id": "boxplot_outliers",
                "title": "Biểu đồ hộp (Boxplot): Kiểm tra phân phối & Ngoại lai (Outliers)",
                "chart_type": "Boxplot",
                "file_path": str(p4),
                "filename": p4.name,
                "key_finding": box_fact,
                "metrics_used": plot_cols,
            }
        )

    # ------------------------------------------------------------------
    # 5. Combo Bar + Line Chart (Tương quan 2 chỉ số trong 1 feature)
    # ------------------------------------------------------------------
    feature_col = cat_cols[1] if len(cat_cols) >= 2 else (cat_cols[0] if cat_cols else None)
    if feature_col and len(num_cols) >= 2:
        m1, m2 = num_cols[0], num_cols[1]
        combo = (
            df.groupby(feature_col, dropna=False)
            .agg(metric_bar=(m1, "sum"), metric_line=(m2, "mean"))
            .sort_values("metric_bar", ascending=False)
            .head(10)
        )

        x = np.arange(len(combo))
        labels = combo.index.astype(str).tolist()

        fig, ax1 = plt.subplots(figsize=(9.5, 5.0))
        ax1.bar(
            x,
            combo["metric_bar"].values,
            color="#BFBFBF",
            edgecolor="#8C8C8C",
            linewidth=0.6,
            width=0.52,
            label=f"Tổng {m1} (Cột)",
        )
        ax1.set_xlabel(feature_col)
        ax1.set_ylabel(f"Tổng {m1}", color="#404040", fontweight="bold")
        ax1.tick_params(axis="y", labelcolor="#404040")
        ax1.set_xticks(x)
        ax1.set_xticklabels(labels, rotation=25, ha="right")
        ax1.xaxis.grid(False)
        ax1.spines["top"].set_visible(False)

        ax2 = ax1.twinx()
        ax2.plot(
            x,
            combo["metric_line"].values,
            color="#111111",
            marker="D",
            markerfacecolor="#FFFFFF",
            markeredgecolor="#111111",
            markeredgewidth=1.8,
            linewidth=2.3,
            markersize=6.0,
            label=f"TB {m2} (Đường)",
        )
        ax2.set_ylabel(f"Trung bình {m2}", color="#111111", fontweight="bold")
        ax2.tick_params(axis="y", labelcolor="#111111")
        ax2.grid(False)
        ax2.spines["top"].set_visible(False)

        for idx, val in enumerate(combo["metric_line"].values):
            ax2.annotate(
                f"{val:,.2f}",
                (idx, val),
                textcoords="offset points",
                xytext=(0, 9),
                ha="center",
                fontsize=8.3,
                color="#111111",
                fontweight="bold",
            )

        # Combined legend
        h1, l1 = ax1.get_legend_handles_labels()
        h2, l2 = ax2.get_legend_handles_labels()
        ax1.legend(h1 + h2, l1 + l2, loc="upper right", frameon=False)
        ax1.set_title(f"So sánh tổng {m1} & trung bình {m2} theo {feature_col}", pad=12)
        plt.tight_layout()
        p5 = out_path / "05_combo_bar_line.png"
        fig.savefig(p5, bbox_inches="tight")
        plt.close(fig)

        top_bar_lbl = labels[0]
        top_line_idx = int(np.argmax(combo["metric_line"].values))
        top_line_lbl = labels[top_line_idx]
        combo_fact = (
            f"Theo `{feature_col}`: `{top_bar_lbl}` có tổng `{m1}` lớn nhất ({combo['metric_bar'].iloc[0]:,.2f}), "
            f"trong khi `{top_line_lbl}` đạt trung bình `{m2}` cao nhất ({combo['metric_line'].iloc[top_line_idx]:,.2f})."
        )
        charts.append(
            {
                "id": "combo_bar_line",
                "title": f"Biểu đồ đường-cột (Combo): `{m1}` vs `{m2}` theo `{feature_col}`",
                "chart_type": "Combo Bar + Line Chart",
                "file_path": str(p5),
                "filename": p5.name,
                "key_finding": combo_fact,
                "metrics_used": [feature_col, m1, m2],
            }
        )

    return charts
