# -*- coding: utf-8 -*-
"""ELISAcalc —— LibreOffice Calc 的 ELISA 标准曲线定量扩展（Python UNO 组件）。

菜单 工具 > 扩展 > ELISAcalc 触发，命令经 Addons.xcu 的
service:org.elisacalc.librecalext?<command> 传进来。

单文件自包含：曲线拟合、界面、结果写回全在这里，便于打包成一个 .oxt。
"""

import math
import os
import sys

import uno
import unohelper

from com.sun.star.lang import XServiceInfo
from com.sun.star.beans import PropertyValue
from com.sun.star.awt import XActionListener
from com.sun.star.task import XJobExecutor

IMPL_NAME = "org.elisacalc.librecalext.ElisaCalcComponent"
SERVICE_NAMES = ("com.sun.star.task.Job",)


# ================================================================ 拟合算法

def _solve(A, b):
    """高斯消元解 A x = b，奇异返回 None。"""
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-300:
            return None
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for r in range(col + 1, n):
            f = M[r][col] / pv
            if f:
                for c in range(col, n + 1):
                    M[r][c] -= f * M[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (M[r][n] - sum(M[r][c] * x[c] for c in range(r + 1, n))) / M[r][r]
    return x


def f4pl(p, x):
    a, b, c, d = p
    if x <= 0:
        return a if b > 0 else d
    try:
        return d + (a - d) / (1.0 + (x / c) ** b)
    except (OverflowError, ZeroDivisionError):
        return d


def f5pl(p, x):
    a, b, c, d, g = p
    if x <= 0:
        return a if b > 0 else d
    try:
        return d + (a - d) / (1.0 + (x / c) ** b) ** g
    except (OverflowError, ZeroDivisionError):
        return d


def _guess(xs, ys, npar):
    y_hi, y_lo = max(ys), min(ys)
    pos = [x for x in xs if x > 0]
    xmax = max(pos) if pos else 1.0
    xmin = min(pos) if pos else 1.0
    c0 = math.sqrt(max(xmin * xmax, 1e-30))
    up = (ys[-1] - ys[0]) / (xs[-1] - xs[0]) if len(xs) > 1 and xs[-1] != xs[0] else 1.0
    a0, d0 = (y_lo, y_hi) if up >= 0 else (y_hi, y_lo)
    return [a0, 1.0, c0, d0] if npar == 4 else [a0, 1.0, c0, d0, 1.0]


def _sse(f, p, xs, ys):
    try:
        return sum((y - f(p, x)) ** 2 for x, y in zip(xs, ys))
    except (ValueError, ZeroDivisionError, OverflowError):
        return float("inf")


def _jac(f, p, xs):
    cols = []
    for i in range(len(p)):
        h = max(abs(p[i]) * 1e-6, 1e-9)
        pp, pm = p[:], p[:]
        pp[i] += h
        pm[i] -= h
        cols.append([(f(pp, x) - f(pm, x)) / (2 * h) for x in xs])
    return [[cols[j][i] for j in range(len(p))] for i in range(len(xs))]


def fit_curve(xs, ys, model):
    """Levenberg-Marquardt。返回 (params, r2)。"""
    f = f4pl if model == "4PL" else f5pl
    npar = 4 if model == "4PL" else 5
    p = _guess(xs, ys, npar)
    cur, lam = _sse(f, p, xs, ys), 1e-3
    for _ in range(300):
        J = _jac(f, p, xs)
        r = [y - f(p, x) for x, y in zip(xs, ys)]
        JtJ = [[sum(J[k][i] * J[k][j] for k in range(len(xs))) for j in range(npar)]
               for i in range(npar)]
        Jtr = [sum(J[k][i] * r[k] for k in range(len(xs))) for i in range(npar)]
        improved = False
        for _t in range(12):
            A = [row[:] for row in JtJ]
            for i in range(npar):
                A[i][i] += lam * (JtJ[i][i] if JtJ[i][i] > 0 else 1.0)
            delta = _solve(A, Jtr)
            if delta is None:
                lam *= 10
                continue
            cand = [p[i] + delta[i] for i in range(npar)]
            if cand[2] <= 0:
                lam *= 10
                continue
            s = _sse(f, cand, xs, ys)
            if s < cur:
                p, cur = cand, s
                lam = max(lam / 10.0, 1e-12)
                improved = True
                break
            lam *= 10
        if not improved:
            break
    ybar = sum(ys) / len(ys)
    sst = sum((y - ybar) ** 2 for y in ys)
    return p, (1.0 - cur / sst if sst > 0 else float("nan"))


def fit_line(xs, ys):
    n = len(xs)
    sx, sy = sum(xs), sum(ys)
    sxx = sum(x * x for x in xs)
    sxy = sum(x * y for x, y in zip(xs, ys))
    den = n * sxx - sx * sx
    if abs(den) < 1e-30:
        return [0.0, 0.0], float("nan")
    m = (n * sxy - sx * sy) / den
    b = (sy - m * sx) / n
    ybar = sy / n
    sst = sum((y - ybar) ** 2 for y in ys)
    ssr = sum((y - (m * x + b)) ** 2 for x, y in zip(xs, ys))
    return [m, b], (1.0 - ssr / sst if sst > 0 else float("nan"))


def invert_curve(p, y, model):
    """由信号反算浓度；超出曲线范围返回 None。"""
    a, b, c, d = p[0], p[1], p[2], p[3]
    if a == d or y == d:
        return None
    g = p[4] if model == "5PL" else 1.0
    if g == 0:
        return None
    outer = (a - d) / (y - d)
    if outer <= 0:
        return None
    if model == "5PL":
        t = outer ** (1.0 / g) - 1.0
    else:
        t = outer - 1.0
    if t <= 0:
        return None
    try:
        return c * t ** (1.0 / b)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


# ================================================================ 界面工具

def _msg(ctx, parent, text, title="ELISAcalc", kind="infobox"):
    try:
        tk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.awt.Toolkit", ctx)
        tk.createMessageBox(parent, kind, 1, title, text).execute()
        return True
    except Exception:
        print("[ELISAcalc] " + text)
        return False


def _peer(frame):
    try:
        return frame.getComponentWindow()
    except Exception:
        return None


class _Radio(unohelper.Base, XActionListener):
    def __init__(self, dialog):
        self.dialog = dialog

    def actionPerformed(self, ev):
        src = ev.Source.getModel().Name
        for n in ("rb4", "rb5", "rbl"):
            if n != src:
                try:
                    self.dialog.getControl(n).State = 0
                except Exception:
                    pass


def ask_model(ctx, peer):
    """模型选择对话框；任何异常都退化为 4PL，保证可用。"""
    try:
        smgr = ctx.ServiceManager
        m = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialogModel", ctx)
        m.Title = "ELISAcalc"
        m.Width, m.Height, m.PositionX, m.PositionY = 175, 100, 220, 160

        def add(kind, name, x, y, w, h, props=None):
            c = m.createInstance("com.sun.star.awt.UnoControl%sModel" % kind)
            c.PositionX, c.PositionY, c.Width, c.Height = x, y, w, h
            c.Name = name
            for k, v in (props or {}).items():
                setattr(c, k, v)
            m.insertByName(name, c)

        add("FixedText", "lbl", 8, 8, 158, 12, {"Label": "选择标准曲线拟合模型："})
        add("RadioButton", "rb4", 14, 26, 76, 12, {"Label": "4PL 四参数", "State": 1})
        add("RadioButton", "rb5", 96, 26, 70, 12, {"Label": "5PL 五参数"})
        add("RadioButton", "rbl", 14, 42, 76, 12, {"Label": "线性回归"})
        add("FixedText", "tip", 8, 58, 158, 20,
            {"Label": "左列 = 浓度（样品留空/填 0），右列 = 信号值", "MultiLine": True})
        add("Button", "ok", 48, 80, 34, 14, {"Label": "拟合", "PushButtonType": 1})
        add("Button", "cancel", 92, 80, 34, 14, {"Label": "取消", "PushButtonType": 2})

        dlg = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialog", ctx)
        dlg.setModel(m)
        dlg.createPeer(smgr.createInstanceWithContext("com.sun.star.awt.Toolkit", ctx), peer)
        h = _Radio(dlg)
        for n in ("rb4", "rb5", "rbl"):
            dlg.getControl(n).addActionListener(h)
        dlg.execute()
        if dlg.getControl("rb5").State:
            return "5PL"
        if dlg.getControl("rbl").State:
            return "线性"
        return "4PL"
    except Exception as e:
        print("[ELISAcalc] dialog fallback:", e)
        return "4PL"


# ================================================================ 表格读写

def _is_num(cell):
    try:
        return cell.getType().value in ("VALUE", "FORMULA", 1, 3)
    except Exception:
        return False


def _size(addr):
    return (addr.EndColumn - addr.StartColumn + 1, addr.EndRow - addr.StartRow + 1)


def expand(addr, sheet):
    """只选中一格时，向外扩到连续有数据的块。"""
    w, h = _size(addr)
    if w >= 2 and h >= 2:
        return addr
    col, row = addr.StartColumn, addr.StartRow
    while row > 0 and _is_num(sheet.getCellByPosition(col, row - 1)):
        row -= 1
    end = row
    while end + 1 < 10000 and _is_num(sheet.getCellByPosition(col, end + 1)):
        end += 1
    if end == row:
        while end + 1 < 10000 and _is_num(sheet.getCellByPosition(col + 1, end + 1)):
            end += 1
    width = 1
    while col + width < 64 and _is_num(sheet.getCellByPosition(col + width, row)):
        width += 1
    a = uno.createUnoStruct("com.sun.star.table.CellRangeAddress")
    a.Sheet = addr.Sheet
    a.StartColumn, a.StartRow = col, row
    a.EndColumn = col + max(width, 2) - 1
    a.EndRow = end
    return a


def read_table(sheet, addr):
    """[(浓度或None, 信号, 源行号)]，自动跳过表头与非数值行。"""
    out = []
    _w, h = _size(addr)
    for r in range(h):
        y = addr.StartRow + r
        c1 = sheet.getCellByPosition(addr.StartColumn, y)
        c2 = sheet.getCellByPosition(addr.StartColumn + 1, y)
        if not _is_num(c2):
            continue
        sig = float(c2.getValue())
        conc = float(c1.getValue()) if _is_num(c1) and float(c1.getValue()) > 0 else None
        out.append((conc, sig, y))
    return out


def results_sheet(doc, name="ELISAcalc"):
    sheets = doc.getSheets()
    idx = next((i for i in range(sheets.getCount())
                if sheets.getByIndex(i).Name == name), None)
    if idx is not None:
        sheets.removeByName(name)
    else:
        idx = sheets.getCount()
    sheets.insertNewByName(name, idx)
    return sheets.getByName(name)


def put(sheet, row, col, value):
    cell = sheet.getCellByPosition(col, row)
    if isinstance(value, bool):
        cell.setString(str(value))
    elif isinstance(value, (int, float)):
        if math.isnan(value) or math.isinf(value):
            cell.setString("—")
        else:
            cell.setValue(float(value))
    else:
        cell.setString(str(value))


def bold(sheet, row, col):
    try:
        c = sheet.getCellByPosition(col, row)
        c.CharWeight = 150.0
        c.CharHeight = 11
    except Exception:
        pass


# ================================================================ 主流程

def run(ctx, doc, model):
    controller = doc.getCurrentController()
    peer = _peer(controller.getFrame())
    try:
        addr = controller.getSelection().getRangeAddress()
    except Exception:
        _msg(ctx, peer, "请先在工作表里选中数据区域。", kind="errorbox")
        return

    sheet = doc.getSheets().getByIndex(addr.Sheet)
    rows = read_table(sheet, expand(addr, sheet))
    stds = [(c, s) for c, s, _ in rows if c is not None]
    need = {"4PL": 4, "5PL": 5, "线性": 2}[model]
    if len(stds) < need:
        _msg(ctx, peer,
             "标准品数量不足：识别到 %d 个，%s 模型至少需要 %d 个。\n\n"
             "请确认：左列 = 标准品浓度（>0），右列 = 对应信号值；\n样品行的浓度留空或填 0。"
             % (len(stds), model, need), kind="errorbox")
        return

    pairs = sorted(stds, key=lambda t: t[0])
    xs = [c for c, _ in pairs]
    ys = [s for _, s in pairs]

    if model == "线性":
        p, r2 = fit_line(xs, ys)
        back = lambda x: p[0] * x + p[1]
        inv = (lambda y: (y - p[1]) / p[0]) if abs(p[0]) > 1e-30 else (lambda y: None)
        names = ("斜率 m", "截距 b")
        formula = "y = m·x + b"
    else:
        p, r2 = fit_curve(xs, ys, model)
        f = f4pl if model == "4PL" else f5pl
        back = lambda x: f(p, x)
        inv = lambda y: invert_curve(p, y, model)
        names = ("a", "b", "c", "d") if model == "4PL" else ("a", "b", "c", "d", "g")
        formula = ("y = d + (a−d)/(1+(x/c)^b)" if model == "4PL"
                   else "y = d + (a−d)/(1+(x/c)^b)^g")

    out = results_sheet(doc)
    put(out, 0, 0, "ELISAcalc 定量结果"); bold(out, 0, 0)
    put(out, 1, 0, "拟合模型"); put(out, 1, 1, model)
    put(out, 2, 0, "公式");     put(out, 2, 1, formula)
    put(out, 3, 0, "R²");       put(out, 3, 1, float(r2) if not math.isnan(r2) else "—")
    for i, (nm, v) in enumerate(zip(names, p)):
        put(out, 4 + i, 0, nm); put(out, 4 + i, 1, float(v))
    base = 4 + len(p)
    put(out, base, 0, "标准点数"); put(out, base, 1, len(stds))

    hdr = base + 2
    for j, h in enumerate(("行号", "类型", "输入浓度", "信号(OD)", "拟合值", "计算浓度", "回收率 %")):
        put(out, hdr, j, h); bold(out, hdr, j)

    r_out = hdr + 1
    for conc, sig, src in rows:
        put(out, r_out, 0, src + 1)
        put(out, r_out, 3, float(sig))
        if conc is not None:
            bf = back(conc)
            put(out, r_out, 1, "标准品")
            put(out, r_out, 2, float(conc))
            put(out, r_out, 4, float(bf))
            put(out, r_out, 5, "—")
            put(out, r_out, 6, float(bf / sig * 100.0) if sig else "—")
        else:
            cv = inv(sig)
            put(out, r_out, 1, "样品")
            put(out, r_out, 2, "—")
            put(out, r_out, 4, "—")
            put(out, r_out, 5, float(cv) if cv and cv > 0 else "超出范围")
            put(out, r_out, 6, "—")
        r_out += 1

    put(out, r_out + 1, 0,
        "注：计算浓度由信号反算；“超出范围”表示信号落在标准曲线区间之外，需稀释重测。")
    try:
        for j, w in enumerate((3200, 3000, 3200, 3200, 3200, 3800, 3200)):
            out.getColumns().getByIndex(j).Width = w
    except Exception:
        pass

    try:
        add_chart(doc, out, xs, ys, back, model)
    except Exception as e:
        print("[ELISAcalc] chart skipped:", e)

    n_sample = sum(1 for c, _, _ in rows if c is None)
    _msg(ctx, peer,
         "%s 拟合完成，R² = %s。\n标准品 %d 个，样品 %d 个。\n\n结果已写入新建的“ELISAcalc”工作表。"
         % (model, ("%.4f" % r2) if not math.isnan(r2) else "—", len(stds), n_sample))



def add_chart(doc, sheet, xs, ys, back, model):
    """在结果表右侧画「标准点（散点）+ 拟合曲线（连线）」。

    数据布局（每列一段，互不混排）：
        J 列 : 曲线用 X（对数或线性网格）
        K 列 : 曲线的 Y  = back(x)
        M 列 : 标准点的 X
        N 列 : 标准点的 Y
    两个序列各用一组 (X, Y)，散点图会把每组的第一列当 X。
    """
    from com.sun.star.awt import Rectangle

    N = 120
    first = 1                       # 第 0 行放表头
    xcol, ycol = 9, 10              # 曲线 X / Y
    sxcol, sycol = 12, 13           # 标准点 X / Y

    put(sheet, 0, xcol, "曲线X")
    put(sheet, 0, ycol, "曲线Y")
    put(sheet, 0, sxcol, "标准点X")
    put(sheet, 0, sycol, "标准点Y")

    lo, hi = min(xs), max(xs)
    if hi <= lo:
        hi = lo * 10.0 if lo > 0 else lo + 1.0
    use_log = lo > 0
    for i in range(N):
        t = i / (N - 1)
        x = (lo * (hi / lo) ** t) if use_log else (lo + (hi - lo) * t)
        put(sheet, first + i, xcol, float(x))
        put(sheet, first + i, ycol, float(back(x)))
    for k, (xv, yv) in enumerate(zip(xs, ys)):
        put(sheet, first + k, sxcol, float(xv))
        put(sheet, first + k, sycol, float(yv))
    # 清掉标准点区域之后可能残留的旧数据，避免图表把空行当数据点
    for r in range(first + len(xs), first + N):
        for c in (sxcol, sycol):
            try:
                sheet.getCellByPosition(c, r).setString("")
            except Exception:
                pass

    # SortByXValues 在「两个独立数据段」的情况下会让散点按全局顺序重排，
    # 画出一团乱线。关掉它，按表内顺序绘制即可（曲线本身已按 X 递增排列）。

    ranges = []
    for c1, c2, n in ((xcol, ycol, N), (sxcol, sycol, len(xs))):
        a = uno.createUnoStruct("com.sun.star.table.CellRangeAddress")
        a.Sheet = sheet.getRangeAddress().Sheet
        a.StartColumn, a.EndColumn = c1, c2
        a.StartRow, a.EndRow = first, first + n - 1
        ranges.append(a)

    charts = sheet.getCharts()
    if charts.hasByName("ELISAcalcChart"):
        charts.removeByName("ELISAcalcChart")
    charts.addNewByName("ELISAcalcChart", Rectangle(700, 7600, 11500, 8200),
                        tuple(ranges), True, True)

    ch = charts.getByName("ELISAcalcChart").getEmbeddedObject()
    dg = ch.createInstance("com.sun.star.chart.XYDiagram")
    dg.SymbolType = 3
    dg.Lines = True
    dg.HasXAxisGrid = True
    dg.HasYAxisGrid = True
    dg.SortByXValues = False
    ch.Diagram = dg

    # 序列 0 = 拟合曲线：只画线；序列 1 = 标准点：只画点
    try:
        p0 = ch.getDiagram().getDataRowProperties(0)
        p0.LineStyle = uno.Enum("com.sun.star.drawing.LineStyle", "SOLID")
        p0.LineColor = 0xD62728
        p0.LineWidth = 55
        p0.SymbolType = 0
    except Exception as e:
        print("[ELISAcalc] 曲线样式:", e)
    try:
        p1 = ch.getDiagram().getDataRowProperties(1)
        p1.LineStyle = uno.Enum("com.sun.star.drawing.LineStyle", "NONE")
        p1.SymbolType = 3
        sz = uno.createUnoStruct("com.sun.star.awt.Size")
        sz.Width, sz.Height = 300, 300
        p1.SymbolSize = sz
    except Exception as e:
        print("[ELISAcalc] 散点样式:", e)

    # 浓度跨度大时用对数横轴——线性轴上 S 形会被挤成近似直线
    if use_log:
        try:
            xa = ch.getDiagram().queryInterface(
                uno.getTypeByName("com.sun.star.chart.XAxisXSupplier")).getXAxis()
            xa.Logarithmic = True
            xa.AutoMin = True
            xa.AutoMax = True
        except Exception as e:
            print("[ELISAcalc] 对数轴:", e)

    try:
        ch.HasMainTitle = True
        ch.Title.String = "ELISA 标准曲线 (%s)" % model
        ch.HasXAxisTitle = True
        ch.XAxisTitle.String = "浓度（对数轴）" if use_log else "浓度"
        ch.HasYAxisTitle = True
        ch.YAxisTitle.String = "信号"
    except Exception:
        pass


def show_help(ctx, doc):
    peer = _peer(doc.getCurrentController().getFrame()) if doc else None
    _msg(ctx, peer,
         "ELISAcalc —— ELISA 标准曲线定量\n\n"
         "1. 准备两列：左列 = 标准品浓度（样品行留空或填 0）\n"
         "              右列 = 对应孔的 OD / 信号值\n"
         "2. 选中这两列的数据区域\n"
         "3. 工具 > 扩展 > ELISAcalc → 4PL / 5PL / 线性\n\n"
         "扩展会拟合标准曲线、给出 R²，并在新建的“ELISAcalc”工作表中\n"
         "反算样品浓度、给出标准品回收率、画出标准曲线图。原始数据不改动。\n\n"
         "提示：标准品至少 4 个（5PL 需 5 个）；同浓度多孔重复请先取平均；\n"
         "信号落在标准曲线范围外的样品需稀释重测。",
         title="ELISAcalc 使用说明")


# ================================================================ UNO 组件

# 与 LibreOffice 内置向导（wizards/*/CallWizard.py）同一套机制：
# 组件实现 com.sun.star.task.Job + XJobExecutor，菜单 URL 写成
#   service:<实现名>?<命令>
# 框架负责创建组件并调用 trigger(args)，命令就在 args 里。
class ElisaCalcJob(unohelper.Base, XServiceInfo, XJobExecutor):
    def __init__(self, ctx):
        self.ctx = ctx

    # --- XServiceInfo
    def getImplementationName(self):
        return IMPL_NAME

    def supportsService(self, name):
        return name in SERVICE_NAMES

    def getSupportedServiceNames(self):
        return SERVICE_NAMES

    # --- XJobExecutor
    def trigger(self, args):
        try:
            self._handle(args)
        except Exception as e:
            import traceback
            traceback.print_exc()
            try:
                _msg(self.ctx, None, "执行失败：\n%s" % e, kind="errorbox")
            except Exception:
                pass

    def _handle(self, args):
        cmds = {"run_4pl": "4PL", "run_5pl": "5PL", "run_linear": "线性"}
        known = tuple(cmds) + ("run_dialog", "run_help")

        # args 可能是字符串 'run_4pl'、字符串元组、或整串 URL。
        if isinstance(args, str):
            items = [args]
        else:
            items = list(args or ())
        cmd = None
        for a in items:
            text = str(a).strip()
            if "?" in text:
                text = text.partition("?")[2].split("#")[0].strip()
            if text in known:
                cmd = text
                break

        frame = _current_frame(_desktop(self.ctx))
        doc = None
        try:
            if frame is not None and frame.getController() is not None:
                doc = frame.getController().getModel()
        except Exception:
            pass

        if cmd == "run_help":
            show_help(self.ctx, doc)
            return

        if doc is None:
            _msg(self.ctx, _peer(frame),
                 "没有可用的文档。\n请先打开一个 Calc 表格并选中数据区域。", kind="errorbox")
            return
        if not doc.supportsService("com.sun.star.sheet.SpreadsheetDocument"):
            _msg(self.ctx, _peer(frame), "ELISAcalc 只能在 Calc 里使用。", kind="errorbox")
            return

        model = cmds.get(cmd)
        if model is None:
            model = ask_model(self.ctx, _peer(frame))
            if model is None:
                return
        run(self.ctx, doc, model)


def _desktop(ctx):
    try:
        return ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.Desktop", ctx)
    except Exception:
        return None


def _as_list(coll):
    """UNO 集合/枚举统一转成 Python list（getCount+getByIndex 或直接迭代）。"""
    if coll is None:
        return []
    out = []
    try:
        n = coll.getCount()
        return [coll.getByIndex(i) for i in range(n)]
    except Exception:
        pass
    try:
        for x in coll:
            out.append(x)
        return out
    except Exception:
        return out


def _current_frame(desktop):
    """返回当前活动文档所在的 frame（优先 Calc）。"""
    if desktop is None:
        return None
    frames = _as_list(desktop.getFrames())
    if not frames:
        return None

    def usable(fr):
        try:
            return fr.getController() is not None and fr.getController().getModel() is not None
        except Exception:
            return False

    # 1) 优先：活动文档是 Calc
    try:
        cur = desktop.CurrentComponent
        for fr in frames:
            if usable(fr) and fr.getController().getModel() is cur:
                return fr
    except Exception:
        pass
    # 2) 任意 Calc 文档
    for fr in frames:
        try:
            if usable(fr) and fr.getController().getModel().supportsService(
                    "com.sun.star.sheet.SpreadsheetDocument"):
                return fr
        except Exception:
            pass
    # 3) 任意可用 frame
    for fr in frames:
        if usable(fr):
            return fr
    return None


g_ImplementationHelper = unohelper.ImplementationHelper()
g_ImplementationHelper.addImplementation(
    ElisaCalcJob,
    IMPL_NAME,
    ("com.sun.star.task.Job",),
)
