# ELISAcalc-for-mac-libreoffice by Allen使用说明
# ELISAcalc for mac libreoffice by Allen使用说明

LibreOffice Calc 的 ELISA 标准曲线定量扩展，基于 LibreOffice 7.6。

## 使用说明

1. 打开 LibreOffice Calc，准备两列数据：
   - **左列**：标准品浓度（数值）
   - **右列**：对应的 OD / 信号值
   - 待测样品行：浓度列**留空或填 0**，只填信号值
2. 选中这两列数据区域（含表头也行，会自动跳过）
3. 菜单 **工具 → 扩展 → ELISAcalc**，选一个模型：
   - `4PL 四参数拟合` — 最常用，适用于 S 形 dose-response 曲线
   - `5PL 五参数拟合` — 曲线不对称时更贴合
   - `线性回归` — 简单线性标准曲线
   - `标准曲线拟合…` — 弹出对话框再选

结果会写到新建的 **ELISAcalc** 工作表里：R²、曲线参数、每个孔的拟合值/
反算浓度/标准品回收率，右侧还附一张"标准点 + 拟合曲线"图。**原始数据不会被修改。**

## 模型公式

```
4PL:  y = d + (a − d) / (1 + (x/c)^b)
y = Bottom + (Top − Bottom) / (1 + (x / EC₅₀)^Hill Slope)
5PL:  y = d + (a − d) / (1 + (x/c)^b)^g
y = Bottom + (Top − Bottom) / (1 + (x / EC₅₀)^Hill Slope)^Asymmetry
```

- `a` = 零浓度时的平台响应，`d` = 高浓度时的平台响应
- `c` = 半最大效应浓度（IC50 / EC50），`b` = 斜率因子，`g` = 不对称因子

## 关于 X 轴：为什么用对数刻度

图表里的浓度轴是**对数刻度**，这是 ELISA 4PL/5PL 的标准画法（Prism、SoftMax 等软件的默认设置）。

原因：标准品浓度通常跨 3~4 个数量级（如 0.5→3200）。**在线性轴上，拐点 c 会被挤到最左侧**，右边大半个图都是曲线的尾巴，整条 S 形会被视觉压成一条缓降的斜线，看起来像"线性拟合"。换成对数轴后每个数量级等宽，拐点回到中间，S 形才如实显现。

浓度全为正数时自动用对数轴；若浓度列含 0 或负值，会退回线性轴。

## 注意事项

- 标准品至少 **4 个**（5PL 需 5 个），覆盖范围越宽越好
- 同浓度多孔重复请先自己取平均，扩展按"一行一个数据点"处理
- 样品信号若落在标准曲线区间之外，会标 **"超出范围"**，需稀释重测
- 结果表每次运行会重建，旧结果会被覆盖

## 文件位置

| 文件    | 位置                                                               |
| ----- | ---------------------------------------------------------------- |
| 扩展安装包 | `~ELISAcalc.oxt`（重装用）                                            |
| 示例数据  | `~/ELISAcalc 示例.ods`                                             |
| 源代码   | `~/ELISAcalc 源码/`                                                |
| 已安装位置 | `~/Library/Application Support/LibreOffice/4/user/uno_packages/` |

## 卸载 / 重装

```bash
# 卸载
/Applications/LibreOffice.app/Contents/MacOS/unopkg remove org.elisacalc.librecalext

# 重新安装
/Applications/LibreOffice.app/Contents/MacOS/unopkg add ~/Desktop/ELISAcalc.oxt
```

装完后重启 LibreOffice，菜单才会刷新。

