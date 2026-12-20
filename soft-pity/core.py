"""抽卡软保底模拟器 · 核心数学（纯逻辑，零依赖，仅标准库）。

模型
----
逐抽概率序列 p_1..p_H：第 k 抽出货（最高稀有度 / 目标，口径见预设）的概率。
留存曲线 S(N) = ∏_{k=1..N} (1 - p_k)：抽了 N 抽还没出货的比例，S(0) = 1。
这是精确连乘，不是蒙特卡洛抽样，没有抽样噪声。

约定
----
- 本模块所有概率均为小数（0.006 表示 0.6%），百分点增量同理（0.06 = +6 个百分点）。
  预设数据（presets.py）沿用网页版的百分数单位，转换在 presets.preset_config 里做。
- p 是长度为 H 的 list，p[k-1] 是第 k 抽的概率；S 长度为 H+1，S[N] 是抽 N 抽还没出的比例。
- 有硬保底时强制 p_H = 1、p 单调不减、截断到 [0, 1]，故 S(H) = 0。
- 无保底模式（no_pity）下 H 只是展示上限，p_H 不强制为 1，曲线不归零。

双层口径
--------
A 层 = 小保底周期（任意最高稀有度）；B 层 = 大保底 / 当期目标。
两层期望分开算、不混比：锁定类（50/50、75/25 歪后必 UP）E_B = (2 - q)·E_A，
100% UP 时 A = B，天井兑换 / 目标曲线本身即 B 层，未建模的返回 None 不编数。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Optional, Sequence

__all__ = [
    "PityConfig",
    "Analysis",
    "UpAnalysis",
    "PaddedStats",
    "TEMPLATES",
    "build_p",
    "parse_custom",
    "analyze",
    "analyze_up",
    "target_expectation",
    "padded_stats",
    "conscience_band",
    "same_endpoint_shapes",
]

TEMPLATES = ("hard", "linear", "step", "exp", "power", "custom")
"""六种逐抽概率模板：纯硬 / 线性 / 阶梯 / 指数 / 幂加速（二次加速 α=2）/ 自定义序列。"""


@dataclass
class PityConfig:
    """逐抽概率序列的生成参数（概率均为小数）。

    p0: 基础概率（软保底前的单抽率）。
    H: 硬保底抽数（无保底模式下仅为展示上限），2–2000。
    M: 软保底起点，从第 M 抽开始涨（hard / custom 模板不用）。
    p_end: 终点概率 p_{H-1}（linear 的 delta 模式不用）。
    template: 见 TEMPLATES。
    delta: linear/delta 模式下每抽增量（小数，0.06 = +6 个百分点）。
    lin_mode: "end" 按终点线性插值；"delta" 按每抽增量爬坡。
    step_len: step 模板每阶抽数。
    alpha: power 模板指数，α<1 前陡后平，α>1 前缓后陡。
    custom_text: custom 模板的百分数序列文本，支持 "0.4*65" 简写。
    no_pity: 无保底模式，p_H 不强制为 1。
    """

    p0: float
    H: int
    M: int = 66
    p_end: float = 0.30
    template: str = "hard"
    delta: float = 0.06
    lin_mode: str = "end"
    step_len: int = 5
    alpha: float = 2.0
    custom_text: str = ""
    no_pity: bool = False


def _clamp(v: float, a: float, b: float) -> float:
    return min(b, max(a, v))


def build_p(cfg: PityConfig) -> list[float]:
    """按模板生成逐抽概率序列 p_1..p_H（返回长度 H 的 list）。

    强制 p_H = 1（no_pity 除外）、单调不减、截断 [0, 1]。
    参数非法时抛 ValueError（中文信息），不静默修正。
    """
    H, M, p0, p_end = cfg.H, cfg.M, cfg.p0, cfg.p_end
    errors: list[str] = []
    if cfg.template not in TEMPLATES:
        errors.append(f"未知模板「{cfg.template}」，可选：{', '.join(TEMPLATES)}。")
    if not (2 <= H <= 2000):
        errors.append("硬保底 H 需在 2–2000 之间。")
    if not (0 <= p0 <= 1):
        errors.append("基础概率 p₀ 需在 0%–100% 之间。")
    if cfg.template not in ("hard", "custom"):
        if not (1 <= M <= H - 1):
            errors.append(f"软保底起点 M 需在 1 到 H−1（{H - 1}）之间。")
        need_end = cfg.template != "linear" or cfg.lin_mode == "end"
        if need_end and not (p0 <= p_end <= 1):
            errors.append("终点概率 p(H−1) 不能低于 p₀，也不能超过 100%。")
        if cfg.template == "linear" and cfg.lin_mode == "delta" and not cfg.delta > 0:
            errors.append("每抽增量 Δ 必须大于 0。")
        if cfg.template == "step" and not cfg.step_len >= 1:
            errors.append("每阶抽数至少为 1。")
        if cfg.template == "power" and not cfg.alpha > 0:
            errors.append("α 必须大于 0。")
    if errors:
        raise ValueError("；".join(errors))

    if cfg.template == "custom":
        p = parse_custom(cfg.custom_text, H)
    elif cfg.template == "hard":
        p = [p0] * H
    else:
        p = [0.0] * H
        for k in range(1, H):  # 第 1..H-1 抽，第 H 抽在下面强制
            if k < M:
                p[k - 1] = p0
                continue
            t = (k - M + 1) / (H - M)
            if cfg.template == "linear":
                p[k - 1] = (
                    p0 + cfg.delta * (k - M + 1)
                    if cfg.lin_mode == "delta"
                    else p0 + (p_end - p0) * t
                )
            elif cfg.template == "step":
                j = (k - M) // cfg.step_len + 1
                big_j = math.ceil((H - M) / cfg.step_len)
                p[k - 1] = p0 + (p_end - p0) * j / big_j
            elif cfg.template == "exp":
                p[k - 1] = (
                    p0 * (p_end / p0) ** t
                    if p0 > 0
                    else p_end * (math.exp(3 * t) - 1) / (math.exp(3) - 1)
                )
            elif cfg.template == "power":
                p[k - 1] = p0 + (p_end - p0) * t**cfg.alpha

    # 第 H 抽：硬保底强制 100%；无保底特例 H 仅展示上限，曲线不归零
    if cfg.no_pity:
        p[H - 1] = p0 if cfg.template == "hard" else (p[H - 2] or p0)
    else:
        p[H - 1] = 1.0
    for k in range(H):
        p[k] = _clamp(p[k], 0.0, 1.0)
        if k > 0 and p[k] < p[k - 1]:
            p[k] = p[k - 1]  # 单调不减兜底（自定义已在解析时报错，不会走到这）
    return p


def parse_custom(text: str, H: int) -> list[float]:
    """解析自定义逐抽概率序列（百分数），返回长度 H 的小数 list。

    逗号 / 空格 / 换行分隔，支持 "0.4*65" 简写（0.4% 重复 65 次）。
    长度必须恰好为 H、单调不减、每项在 0–100 之间，非法输入抛 ValueError。
    第 H 抽会被 build_p 强制为 100%（硬保底），这里原样返回填写值。
    """
    tokens = [t for t in re.split(r"[\s,，;；]+", text or "") if t]
    if not tokens:
        raise ValueError("自定义序列是空的。按百分数填写每抽概率，如 0.4*65, 2, 5, …, 100")
    vals: list[float] = []
    errors: list[str] = []
    for tok in tokens:
        m = re.match(r"^([0-9]*\.?[0-9]+)(?:\*([0-9]+))?$", tok)
        if not m:
            errors.append(f"看不懂的记号「{tok}」。只接受数字（百分数）或 数字*次数，如 0.4*65。")
            continue
        v = float(m.group(1))
        n = int(m.group(2)) if m.group(2) else 1
        if v < 0 or v > 100:
            errors.append(f"「{tok}」超出 0–100（按百分数填，0.4 表示 0.4%）。")
            continue
        if n < 1 or n > 5000:
            errors.append(f"「{tok}」的次数不合理。")
            continue
        vals.extend([v / 100.0] * n)
    if errors:
        raise ValueError("；".join(errors))
    if len(vals) != H:
        diff = f"少 {H - len(vals)}" if H > len(vals) else f"多 {len(vals) - H}"
        raise ValueError(
            f"序列长度是 {len(vals)}，但 H={H}，需要恰好 {H} 个数"
            f"（第 1 抽到第 {H} 抽）。差{diff} 个。"
        )
    for k in range(1, len(vals)):
        if vals[k] < vals[k - 1] - 1e-12:
            raise ValueError(
                f"第 {k + 1} 抽概率 {vals[k] * 100:.2f}% 低于第 {k} 抽 "
                f"{vals[k - 1] * 100:.2f}%：软保底序列必须单调不减。"
            )
    return vals


@dataclass
class Analysis:
    """一轮保底周期的精确分析结果。

    S: 留存曲线，S[N] = 抽 N 抽还没出货的比例（长度 H+1，S[0]=1）。
    E: 期望抽数 Σ_{i=0}^{H-1} S(i)；无保底时为几何分布真实期望 1/p0。
    conscience: 良心指数 1 − Σ_{i=0}^{H} S(i)/H；无保底时为 None（无定义）。
       含主观阈值、跨不同 H 不可直接比较（长 H 会灌水），仅同 H / 同端点可比。
    median: 中位数抽数（50% 的人在此抽数内出货）。
    full: 吃满比例 S(H−1)，一路抽到第 H 抽靠系统发卡的比例。
    pmf: pmf[k] = 第 k 抽恰好出货的概率（pmf[0] 恒为 0，长度 H+1）。
    """

    p: list[float]
    H: int
    S: list[float]
    E: float
    conscience: Optional[float]
    no_pity: bool
    pmf: list[float] = field(repr=False)
    median: int = 0
    full: float = 0.0

    def quantile(self, q: float) -> int:
        """分位数：q 比例的人在第几抽（含）之前出货，q ∈ (0, 1]。"""
        if not (0 < q <= 1):
            raise ValueError("分位数 q 需在 (0, 1] 之间。")
        for n in range(1, self.H + 1):
            if 1 - self.S[n] >= q - 1e-12:
                return n
        return self.H


def analyze(p: Sequence[float], *, no_pity: bool = False, p0: float = 0.0) -> Analysis:
    """对逐抽概率序列做精确连乘分析。

    p 长度即 H。no_pity 时 E 取几何分布真实期望 1/p0（需传 p0），
    良心指数为 None；否则 E = Σ_{i=0}^{H-1} S(i)。
    """
    H = len(p)
    S = [1.0] * (H + 1)
    for k in range(1, H + 1):
        S[k] = S[k - 1] * (1 - p[k - 1])
    e_trunc = sum(S[:H])
    E = 1.0 / p0 if (no_pity and p0 > 0) else e_trunc
    conscience = None if no_pity else 1 - (e_trunc + S[H]) / H
    pmf = [0.0] * (H + 1)
    for m in range(1, H + 1):
        pmf[m] = S[m - 1] * p[m - 1]
    a = Analysis(
        p=list(p), H=H, S=S, E=E, conscience=conscience,
        no_pity=no_pity, pmf=pmf, full=S[H - 1],
    )
    a.median = a.quantile(0.5)
    return a


@dataclass
class UpAnalysis:
    """大小保底（锁定类）的目标分布：q 概率一张 UP，1−q 两张，卷积精确值。"""

    E: float
    median: int
    p90: int
    p99: int
    within_H: float  # 一个硬保底（H 抽）内拿到目标的概率
    worst: int  # 最坏抽数（q<1 时 2H，q=1 时 H）
    cdf: list[float] = field(repr=False)


def analyze_up(a: Analysis, q: float) -> UpAnalysis:
    """大小保底卷积：出货是 UP 的概率为 q，歪了下一张必 UP。

    期望满足 E_B = (2 − q)·E_A（50/50 时 1.5E，75/25 时 1.25E，100% UP 时 A=B）。
    定轨 / 捕获明光 / 兑换等细节不在此模型内。
    """
    if not (0 < q <= 1):
        raise ValueError("UP 概率 q 需在 (0, 1] 之间。")
    H, f = a.H, a.pmf
    up = [0.0] * (2 * H + 1)
    for i in range(1, H + 1):
        up[i] += q * f[i]
    for i in range(1, H + 1):
        if f[i] > 0:
            fi = (1 - q) * f[i]
            for j in range(1, H + 1):
                up[i + j] += fi * f[j]
    E = sum(i * up[i] for i in range(2 * H + 1))
    cdf: list[float] = []
    c = 0.0
    for i in range(2 * H + 1):
        c += up[i]
        cdf.append(c)

    def quantile(qq: float) -> int:
        for n in range(1, 2 * H + 1):
            if cdf[n] >= qq - 1e-12:
                return n
        return 2 * H

    return UpAnalysis(
        E=E, median=quantile(0.5), p90=quantile(0.9), p99=quantile(0.99),
        within_H=cdf[H], worst=H if q >= 1 else 2 * H, cdf=cdf,
    )


def target_expectation(
    curve_layer: str, b_kind: str, up_q: Optional[float], curve_E: float
) -> Optional[float]:
    """B 层（当期目标）期望抽数，未建模返回 None 不编数。

    curve_layer: 曲线画的是哪一层，"A" 小保底 / "B" 目标。
    b_kind: B 层机制，full=100% UP，lock=歪后锁定，其余（天井/无锁定/兑换…）见预设。
    up_q: 锁定类出货是 UP 的概率（小数），非锁定类传 None。
    """
    if curve_layer == "B":
        return curve_E
    if b_kind == "full":
        return curve_E
    if up_q is not None:
        return curve_E * (2 - up_q)
    return None


@dataclass
class PaddedStats:
    """已垫 n 抽还没出货时的条件统计。"""

    padded: int
    reach_rate: float  # 非到这里的人占 S(n)
    remaining_E: float  # 还需期望抽数
    next_10_rate: float  # 接下来 10 抽内出货的概率
    full_rate: Optional[float]  # 一路吃满到硬保底的概率；无保底为 None
    next_p: float  # 下一抽的概率 p_{n+1}


def padded_stats(
    a: Analysis, n: int, *, no_pity: bool = False, p0: float = 0.0
) -> Optional[PaddedStats]:
    """已垫抽数条件概率；n 不在 (0, H) 内或 S(n)=0 时返回 None。

    无保底时几何分布无记忆性：还需期望恒为 1/p0，垫多少都一样。
    """
    H = a.H
    if n <= 0 or n >= H or a.S[n] <= 0:
        return None
    if no_pity and p0 > 0:
        remaining = 1.0 / p0
    else:
        remaining = sum(a.S[k] / a.S[n] for k in range(n, H))
    return PaddedStats(
        padded=n,
        reach_rate=a.S[n],
        remaining_E=remaining,
        next_10_rate=1 - a.S[min(n + 10, H)] / a.S[n],
        full_rate=None if no_pity else a.S[H - 1] / a.S[n],
        next_p=a.p[n],
    )


def conscience_band(c: Optional[float]) -> str:
    """良心指数的分档文案（含主观阈值，仅供参考）。"""
    if c is None:
        return "无保底 · 无定义"
    if c < 0.20:
        return "很苛刻"
    if c < 0.30:
        return "偏苛刻"
    if c < 0.45:
        return "中等"
    if c < 0.60:
        return "较宽松"
    return "宽松 · 留意长 H 灌水"


# 同端点不同命：端点（p0 / M / p_{H-1} / H）全同、只换形状的枚举。
_SHAPES: list[tuple[str, dict]] = [
    ("前陡后平 α=0.5", {"template": "power", "alpha": 0.5}),
    ("线性", {"template": "linear", "lin_mode": "end"}),
    ("阶梯（5 抽/阶）", {"template": "step", "step_len": 5}),
    ("二次加速 α=2", {"template": "power", "alpha": 2.0}),
    ("指数", {"template": "exp"}),
    ("四次 α=4", {"template": "power", "alpha": 4.0}),
    ("极端前缓 α=8", {"template": "power", "alpha": 8.0}),
]


def same_endpoint_shapes(
    p0: float, H: int, M: int, p_end: float
) -> list[tuple[str, Analysis]]:
    """枚举与给定端点完全一致的多种曲线形态，返回 [(形状名, 分析), ...]。

    官方只公示端点时，形状不公示就无法验证软保底的含金量：
    端点一模一样，期望可以差出数抽，前段体感可以和没有软保底无异。
    末尾附纯硬保底参照（同 p0 / H、无软保底）。
    """
    M = int(_clamp(M, 1, H - 1))
    p_end = max(p_end, p0)
    out: list[tuple[str, Analysis]] = []
    for name, over in _SHAPES:
        cfg = PityConfig(p0=p0, H=H, M=M, p_end=p_end, **over)
        out.append((name, analyze(build_p(cfg))))
    hard = analyze(build_p(PityConfig(p0=p0, H=H, template="hard")))
    out.append(("纯硬保底（参照）", hard))
    return out
