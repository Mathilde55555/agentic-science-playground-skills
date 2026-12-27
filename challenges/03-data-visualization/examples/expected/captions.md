# 图注（demo 示例，非正式案例结果）

## fig1 — line

**pH over sampling_date** x 轴为 sampling_date，y 轴为 pH；all: n=35。

files: fig1.pdf, fig1.png

## fig2 — panel

**pH 等 3 个结果按 site 的比较** x 轴为 site，y 轴为 pH；North: n=12，South: n=12，West: n=11。 (A) pH by site：pH 按 site 分组，n=12/12/11；误差线表示均值 ± 95% 置信区间（t 区间，菱形标记）；箱体为四分位距，须为 1.5×IQR。 3 组比较（单因素 ANOVA，F(2,32)=38.6524，p=2.91e-09；η²=0.7072）。 (B) hardness_mg_L by site：hardness_mg_L (mg/L) 按 site 分组，n=12/11/12；误差线表示均值 ± 95% 置信区间（t 区间，菱形标记）；箱体为四分位距，须为 1.5×IQR。 3 组比较（Kruskal–Wallis，H=19.6657，df=2，p=5.37e-05；ε²=0.5521）。 (C) nitrate_mg_L by site：nitrate_mg_L (mg/L) 按 site 分组，n=11/12/12；误差线表示均值 ± 95% 置信区间（t 区间，菱形标记）；箱体为四分位距，须为 1.5×IQR。 3 组比较（单因素 ANOVA，F(2,32)=119.6003，p=1.41e-15；η²=0.882）。

files: fig2.pdf, fig2.png

## fig3 — scatter

**hardness_mg_L vs pH** x 轴为 pH，y 轴为 hardness_mg_L (mg/L)；all: n=34。 Pearson r=0.1168（p=0.511，n=34），Spearman ρ=-0.6124。

files: fig3.pdf, fig3.png

## fig4 — heatmap

**Correlation matrix** x 轴为 variable，y 轴为 variable；columns: n=3，rows: n=33。 颜色之外还使用符号/填充纹理区分类别，灰度打印与色觉障碍下仍可辨。

files: fig4.pdf, fig4.png

## fig5 — hist

**Distribution of pH** x 轴为 pH，y 轴为 Count；North: n=12，South: n=12，West: n=11。 颜色之外还使用符号/填充纹理区分类别，灰度打印与色觉障碍下仍可辨。

files: fig5.pdf, fig5.png
