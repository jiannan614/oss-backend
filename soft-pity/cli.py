#!/usr/bin/env python3
"""抽卡软保底模拟器 · 命令行入口（零依赖，仅标准库）。

用法示例：
    python cli.py list                      # 列全部 25 条预设
    python cli.py list --group mi           # 只看米式软保底组
    python cli.py report mihoyo-role        # 米家角色池双层报表
    python cli.py report mihoyo-role --padded 70
    python cli.py custom --p0 0.4 --H 100 --template hard
    python cli.py custom --p0 0.6 --H 90 --M 74 --template linear --delta 6 --up-q 50
    python cli.py csv -o dual-layer.csv     # 全 25 条双层对照表
    python cli.py csv --preset fgo          # 单款曲线逐抽数据（打到 stdout）

CLI 里的概率参数用百分数（0.6 表示 0.6%），与网页版界面单位一致。
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from typing import Optional

from core import (
    Analysis,
    PityConfig,
    analyze,
    analyze_up,
    build_p,
    conscience_band,
    padded_stats,
    same_endpoint_shapes,
)
from presets import (
    GROUPS,
    PRESETS,
    Preset,
    b_mechanism,
    get_preset,
    preset_analysis,
    target_expectation,
)


def _pct(x: float, digits: int = 2) -> str:
    return f"{x * 100:.{digits}f}%"


def _pct_small(x: float) -> str:
    """吃满比例的展示：太小显示 <0.01%，与网页版一致。"""
    if x == 0:
        return "0%"
    if x < 0.0001:
        return "<0.01%"
    return _pct(x, 2)


def _report_curve(a: Analysis, layer_name: str, *, no_pity: bool = False) -> list[str]:
    lines = [
        f"曲线层（{layer_name}）：",
        f"  平均 {a.E:.1f} 抽 · 中位 {a.median} 抽 · "
        f"90% 的人在 {a.quantile(0.9)} 抽内 · 99% 在 {a.quantile(0.99)} 抽内",
    ]
    if no_pity:
        lines.append(
            f"  没有保底：抽满 {a.H} 抽还没出的比例 {_pct(a.S[a.H])}，"
            "概率再小也永远不是零"
        )
    else:
        lines.append(f"  吃满保底（一路抽到第 {a.H} 抽）的人占 {_pct_small(a.full)}")
    if a.conscience is None:
        lines.append("  良心指数：无保底 · 无定义")
    else:
        lines.append(
            f"  良心指数 {a.conscience:.3f}（{conscience_band(a.conscience)}；"
            "含主观阈值，跨不同 H 不可直接比较）"
        )
    return lines


def cmd_list(args: argparse.Namespace) -> int:
    for g in GROUPS:
        if args.group and g.id != args.group:
            continue
        print(f"\n【{g.name}】{g.sub}")
        for pr in PRESETS:
            if pr.group != g.id:
                continue
            a = preset_analysis(pr)
            b_e = target_expectation(pr, a)
            b_txt = f"{b_e:.1f}" if b_e is not None else (pr.b_avg_note or "未建模")
            print(
                f"  {pr.id:<18} {pr.name}  [{pr.tag} · {pr.curve}层曲线]  "
                f"曲线平均 {a.E:.1f} 抽 · 目标平均 {b_txt}"
                + (" 抽" if b_e is not None else "")
            )
    print("\nA 层 = 小保底（任意最高稀有度），B 层 = 大保底 / 当期目标，两层不混比。")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    try:
        pr = get_preset(args.preset)
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    a = preset_analysis(pr)
    no_pity = bool(pr.cfg.get("noPity"))
    print(f"{pr.name}  [{pr.tag}]")
    print(f"A 层 · {pr.a_name}：最坏 {pr.a_worst}")
    print(f"  {pr.a_desc}")
    print(f"B 层 · {pr.b_name}：最坏 {pr.b_worst}（{b_mechanism(pr)}）")
    print(f"  {pr.b_desc}")
    print(f"歪了怎么办：{pr.miss}")
    print()
    layer_name = pr.a_name if pr.curve == "A" else pr.b_name
    print("\n".join(_report_curve(a, f"{pr.curve} 层 · {layer_name}", no_pity=no_pity)))
    b_e = target_expectation(pr, a)
    if b_e is not None and pr.curve == "A" and pr.b_kind != "full":
        print(f"目标层（{pr.b_name}）：平均 {b_e:.1f} 抽，最坏 {pr.b_worst}")
    elif b_e is None:
        print(f"目标层（{pr.b_name}）：平均未建模（{pr.b_avg_note or '见口径说明'}），不编数")
    if pr.up_q is not None:
        u = analyze_up(a, pr.up_q / 100)
        print(
            f"  锁定卷积：中位 {u.median} 抽 · 90% 分位 {u.p90} 抽 · "
            f"一个硬保底（{a.H} 抽）内拿到 {_pct(u.within_H, 1)}"
        )
    if args.padded:
        ps = padded_stats(a, args.padded, no_pity=no_pity, p0=pr.cfg["p0"] / 100)
        if ps is None:
            print(f"\n已垫 {args.padded} 抽：不在可算范围（需 0 < 已垫 < {a.H}）。")
        else:
            print(f"\n已垫 {ps.padded} 抽还没出：")
            print(f"  非到这里的人占 {_pct(ps.reach_rate, 1)}")
            print(f"  还需期望 {ps.remaining_E:.1f} 抽 · 接下来 10 抽内出货 {_pct(ps.next_10_rate, 1)}")
            if ps.full_rate is not None:
                print(f"  一路吃满到硬保底 {_pct(ps.full_rate, 1)}")
            print(f"  下一抽概率 {_pct(ps.next_p)}")
    print(f"\n口径：{pr.note}")
    return 0


def cmd_custom(args: argparse.Namespace) -> int:
    cfg = PityConfig(
        p0=args.p0 / 100,
        H=args.H,
        M=args.M,
        p_end=args.p_end / 100,
        template=args.template,
        delta=args.delta / 100,
        lin_mode=args.lin_mode,
        step_len=args.step_len,
        alpha=args.alpha,
        custom_text=args.custom_text or "",
        no_pity=args.no_pity,
    )
    try:
        p = build_p(cfg)
    except ValueError as e:
        print(f"参数错误：{e}", file=sys.stderr)
        return 2
    a = analyze(p, no_pity=cfg.no_pity, p0=cfg.p0)
    print(
        f"自定义：p0={args.p0:g}% · H={args.H} · 模板 {args.template}"
        + (f" · M={args.M}" if args.template not in ("hard", "custom") else "")
        + (" · 无保底" if args.no_pity else "")
    )
    print("\n".join(_report_curve(a, "自定义曲线", no_pity=cfg.no_pity)))
    print(f"  S({args.H - 1}) = {a.S[args.H - 1]:.4f}（抽 {args.H - 1} 抽还没出的比例）")
    if args.up_q is not None:
        if cfg.no_pity:
            e_up = (2 - args.up_q / 100) / cfg.p0 if cfg.p0 > 0 else float("inf")
            print(f"大小保底（{args.up_q:g}/{100 - args.up_q:g}）：无保底时目标期望 "
                  f"(2-q)/p0 = {e_up:.1f} 抽，最坏无上限")
        else:
            u = analyze_up(a, args.up_q / 100)
            print(
                f"大小保底（{args.up_q:g}/{100 - args.up_q:g}，歪后必 UP）："
                f"目标平均 {u.E:.1f} 抽 · 中位 {u.median} · 90% 分位 {u.p90} · 最坏 {u.worst} 抽"
            )
    if args.shapes and not cfg.no_pity:
        print("\n同端点不同命（p0 / M / p(H-1) / H 全同，只换形状）：")
        for name, sa in same_endpoint_shapes(cfg.p0, cfg.H, cfg.M, cfg.p_end):
            print(
                f"  {name:<14} 平均 {sa.E:6.2f} 抽 · 中位 {sa.median:3d} · "
                f"吃满 {_pct_small(sa.full):>7} · 良心指数 {sa.conscience:.3f}"
            )
    return 0


def _dual_csv_text() -> str:
    buf = io.StringIO()
    buf.write(f"# 抽卡软保底模拟器 · 双层对照表（全 {len(PRESETS)} 条，A/B 不混层，未建模留空）\n")
    buf.write("# 不预测官方未公示的真实 p_k；社区模型/校准估算类非官方逐抽公示\n")
    w = csv.writer(buf)
    w.writerow([
        "game", "source", "curve_layer", "A_base_rate", "A_soft_start", "A_worst",
        "A_E", "B_mechanism", "B_worst", "B_E", "curve_median",
        "curve_full_S_Hminus1",
    ])
    for pr in PRESETS:
        a = preset_analysis(pr)
        a_e = a.E if pr.curve == "A" else None
        b_e = target_expectation(pr, a)
        if pr.cfg.get("noPity"):
            soft = "无保底"
        elif pr.cfg["template"] == "hard":
            soft = "无"
        else:
            soft = f"M = {pr.cfg['M']}"
        w.writerow([
            pr.name,
            pr.tag,
            "A=B" if pr.b_kind == "full" else pr.curve,
            pr.a_rate or f"{pr.cfg['p0']:g}%",
            soft,
            pr.a_worst,
            "" if a_e is None else f"{a_e:.4f}",
            b_mechanism(pr),
            pr.b_worst,
            "" if b_e is None else f"{b_e:.4f}",
            a.median,
            f"{a.S[a.H]:.6f}" if a.no_pity else f"{a.full:.6f}",
        ])
    return buf.getvalue()


def _curve_csv_text(pr: Preset) -> str:
    a = preset_analysis(pr)
    buf = io.StringIO()
    buf.write(f"# {pr.name} · {pr.curve} 层曲线（{pr.tag}）\n")
    buf.write(f"# {pr.note}\n")
    w = csv.writer(buf)
    w.writerow(["n", "p_n", "S_n", "pmf_n"])
    for n in range(0, a.H + 1):
        w.writerow([
            n,
            "" if n == 0 else f"{a.p[n - 1]:.6f}",
            f"{a.S[n]:.6f}",
            f"{a.pmf[n]:.6f}",
        ])
    return buf.getvalue()


def cmd_csv(args: argparse.Namespace) -> int:
    if args.preset:
        try:
            text = _curve_csv_text(get_preset(args.preset))
        except KeyError as e:
            print(e.args[0], file=sys.stderr)
            return 2
    else:
        text = _dual_csv_text()
    if args.output:
        with open(args.output, "w", encoding="utf-8-sig", newline="") as f:
            f.write(text)
        print(f"已写入 {args.output}（{len(text.splitlines())} 行）")
    else:
        sys.stdout.write(text)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="抽卡软保底模拟器：留存曲线精确连乘，双层口径分开算。"
        "概率参数用百分数（0.6 表示 0.6%）。",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列全部预设（按机制分组）")
    p_list.add_argument("--group", choices=[g.id for g in GROUPS],
                        help="只看某一组：mi/official/hard/ceiling/special/demo")
    p_list.set_defaults(func=cmd_list)

    p_report = sub.add_parser("report", help="单个预设的双层报表")
    p_report.add_argument("preset", help="预设 id，如 mihoyo-role（list 可查）")
    p_report.add_argument("--padded", type=int, default=0,
                          help="已垫抽数，附条件概率")
    p_report.set_defaults(func=cmd_report)

    p_custom = sub.add_parser("custom", help="自定义参数算一条曲线")
    p_custom.add_argument("--p0", type=float, required=True, help="基础概率（百分数）")
    p_custom.add_argument("--H", type=int, required=True, help="硬保底抽数")
    p_custom.add_argument("--M", type=int, default=66, help="软保底起点（默认 66）")
    p_custom.add_argument("--p-end", type=float, default=30.0,
                          help="终点概率 p(H-1)（百分数，默认 30）")
    p_custom.add_argument("--template", default="hard",
                          choices=["hard", "linear", "step", "exp", "power", "custom"],
                          help="模板（默认 hard 纯硬）")
    p_custom.add_argument("--delta", type=float, default=6.0,
                          help="linear/delta 模式每抽增量（百分点，默认 6）")
    p_custom.add_argument("--lin-mode", default="end", choices=["end", "delta"],
                          help="linear 模式：end 按终点插值 / delta 按增量爬坡")
    p_custom.add_argument("--step-len", type=int, default=5, help="step 模板每阶抽数")
    p_custom.add_argument("--alpha", type=float, default=2.0,
                          help="power 模板指数 α（默认 2 二次加速）")
    p_custom.add_argument("--custom-text", default="",
                          help='custom 模板序列（百分数，支持 "0.4*65, 2, …, 100"）')
    p_custom.add_argument("--no-pity", action="store_true",
                          help="无保底模式（H 仅展示上限，曲线不归零）")
    p_custom.add_argument("--up-q", type=float, default=None,
                          help="大小保底：出货是 UP 的概率（百分数，如 50 或 75）")
    p_custom.add_argument("--shapes", action="store_true",
                          help="附同端点不同形状对比")
    p_custom.set_defaults(func=cmd_custom)

    p_csv = sub.add_parser("csv", help="导出 CSV（默认全 25 条双层对照表）")
    p_csv.add_argument("--preset", default=None,
                       help="只导单个预设的逐抽曲线（n, p_n, S_n, pmf_n）")
    p_csv.add_argument("-o", "--output", default=None, help="输出文件（默认 stdout）")
    p_csv.set_defaults(func=cmd_csv)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
