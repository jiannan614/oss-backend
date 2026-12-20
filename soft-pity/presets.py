"""抽卡软保底模拟器 · 25 条游戏预设数据。

数据与网页版（https://jnna.uk/static/soft-pity.html）逐条一致，口径以它为准。

双层口径
--------
curve 标明曲线算的是哪一层：
- "A" 小保底周期：任意最高稀有度（任意五星 / 六星 / SSR）。
- "B" 大保底 / 当期目标：指定的当期 UP、天井兑换目标等。
两层不混比：B 层曲线类的 A 层未单独建模时，A 层期望留空不编数；
锁定类 B 层期望 = (2 - q) * E_A，100% UP 时 A = B；
无锁定 / 占比随池而异等未建模项，目标期望为 None（见 target_expectation）。

口径标签 tag：官方公示 / 社区统计模型 / 校准估算 / 天井兑换 / 验收基准 / 匿名示例。
标「社区统计模型」「校准估算」的逐抽曲线非官方逐抽公示，是玩家统计或按
官方综合概率倒推的近似，官方改了不会自动更新。

作用域边界（全部预设通用）
--------------------------
只算单个保底周期 / 单个目标；不含四星保底、副产物返还、免费抽、累抽赠送、
命座 / 重复、多目标混池定向、心愿单。捕获明光、定轨细节、混池定向、突破 /
满破、命运池浮动保底等未建模项在各条 note / b_desc 里显式标注。

单位：cfg 里的 p0 / pEnd / delta 为百分数 / 百分点（网页版界面单位），
preset_config() 负责换算成 core 的小数。up.q 为百分数（50 表示 50/50）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from core import Analysis, PityConfig, analyze, build_p
from core import target_expectation as _target_expectation

__all__ = [
    "SCOPE_NOTE",
    "Group",
    "Preset",
    "GROUPS",
    "PRESETS",
    "get_preset",
    "preset_config",
    "preset_analysis",
    "target_expectation",
    "b_mechanism",
]

SCOPE_NOTE = (
    "只算单个保底周期 / 单个目标；不含四星保底、副产物返还、免费抽、累抽赠送、"
    "命座 / 重复、多目标混池定向、心愿单。软保底逐抽曲线为社区模型或校准估算的，"
    "非官方逐抽公示；天井为兑换不是概率保底；不预测官方未公示的真实 p_k。"
)


@dataclass(frozen=True)
class Group:
    """机制分组。"""

    id: str
    name: str
    sub: str


@dataclass(frozen=True)
class Preset:
    """一条卡池预设（A/B 双层口径）。

    curve: 曲线层，"A" 小保底 / "B" 目标。
    a_name/a_worst/a_desc: A 层名称、最坏抽数文案、说明。
    b_name/b_worst/b_kind/b_desc: B 层名称、最坏抽数文案、机制类型、说明。
      b_kind 取值：lock 歪后锁定 / full 100% UP / ceiling 天井兑换 /
      target 目标硬保底 / exchange 无锁定+限定兑换 / nolock 无锁定封顶 /
      nopity 无保底 / demo 演示不设目标。
    tag: 口径标签（官方公示 / 社区统计模型 / 校准估算 / 天井兑换 …）。
    cfg: 曲线参数（百分数单位，见模块 docstring）。
    up_q: 锁定类出货是 UP 的概率（百分数），非锁定类为 None。
    a_rate: A 层基础率文案（B 层曲线类专用，如 "3%"），None 时用 cfg.p0。
    b_avg_note: B 层平均留空时的原因文案（未建模 / 随池而异 …）。
    """

    id: str
    group: str
    name: str
    short: str
    tag: str
    curve: str
    a_name: str
    a_worst: str
    a_desc: str
    b_name: str
    b_worst: str
    b_kind: str
    b_desc: str
    miss: str
    note: str
    cfg: dict
    up_q: Optional[float] = None
    a_rate: Optional[str] = None
    b_avg_note: Optional[str] = None
    b_mech: Optional[str] = None


GROUPS: tuple[Group, ...] = (
    Group(id='mi', name='米式软保底', sub='低基础率，临近保底才猛涨'),
    Group(id='official', name='官方递增', sub='递增规则写在公示里（或按公示校准）'),
    Group(id='hard', name='纯硬保底 · 无软保底', sub='概率一路恒定，末尾系统发卡'),
    Group(id='ceiling', name='天井兑换', sub='攒满点数/券直接换目标'),
    Group(id='special', name='特殊机制', sub='无锁定封顶 / 干脆没有保底'),
    Group(id='demo', name='演示基准', sub='不绑定具体游戏，用来对照'),
)

# 25 条预设：米式软保底 9 / 官方递增 3 / 纯硬无软 4 / 天井兑换 5 / 特殊 2 / 演示 2
PRESETS: tuple[Preset, ...] = (
    # ---------- 米式软保底 ----------
    Preset(
        id='mihoyo-role',
        group='mi',
        name='原神 / 崩铁 / 绝区零 · 角色池',
        short='米家角色池',
        tag='社区统计模型',
        curve='A',
        a_name='任意五星角色',
        a_worst='90 抽',
        a_desc='基础 0.6%，社区统计约 74 抽起每抽 +6 个百分点，90 抽必出五星。原神另有「捕获明光」未建模，实际拿目标的平均抽数略低。',
        b_name='当期 UP 角色',
        b_worst='180 抽',
        b_kind='lock',
        b_desc='50/50：出一半概率是当期 UP，歪了下一张必定是 UP。所以目标最坏是两轮小保底。',
        miss='歪了不白歪：下一张五星必定是当期 UP，但要再走一轮小保底。',
        note='A 层曲线。社区统计模型，非官方逐抽公示：p₀=0.6%，74 抽起每抽 +6 个百分点（p₇₄=6.6%），H=90。B 层 50/50 歪后锁定，最坏 180、期望 1.5E。捕获明光未建模。',
        cfg={'p0': 0.6, 'H': 90, 'M': 74, 'pEnd': 96.6, 'template': 'linear', 'linMode': 'delta', 'delta': 6},
        up_q=50,
    ),
    Preset(
        id='genshin-weapon',
        group='mi',
        name='原神 · 武器池',
        short='原神武器池',
        tag='社区统计模型',
        curve='A',
        a_name='任意五星武器',
        a_worst='80 抽',
        a_desc='基础 0.7%，社区统计约 63 抽起每抽 +7 个百分点，80 抽必出五星武器。',
        b_name='定轨的指定武器',
        b_worst='160 抽',
        b_kind='lock',
        b_desc='75/25 加定轨：歪满命定值后下一张必是指定武器。平均抽数按 75/25 锁定近似，定轨细节未建模。',
        miss='歪了会攒命定值，攒满后下一张五星必是定轨武器。',
        note='A 层曲线。社区统计模型：p₀=0.7%，63 抽起 +7 个百分点/抽，H=80。B 层 75/25+定轨，最坏 160；期望按 75/25 锁定近似（1.25E），定轨未逐抽建模。',
        cfg={'p0': 0.7, 'H': 80, 'M': 63, 'pEnd': 100, 'template': 'linear', 'linMode': 'delta', 'delta': 7},
        up_q=75,
        b_mech='75/25 歪后锁定 + 定轨',
    ),
    Preset(
        id='hsr-lc',
        group='mi',
        name='崩坏：星穹铁道 · 光锥池',
        short='崩铁光锥',
        tag='社区统计模型',
        curve='A',
        a_name='任意五星光锥',
        a_worst='80 抽',
        a_desc='基础 0.8%，社区统计约 66 抽起每抽 +7 个百分点，80 抽必出。',
        b_name='当期 UP 光锥',
        b_worst='160 抽',
        b_kind='lock',
        b_desc='75/25：四分之三概率是当期光锥，歪了下一张必定是它。',
        miss='歪了下一张必定是当期光锥，最多再走一轮。',
        note='A 层曲线。社区统计模型：p₀=0.8%，66 抽起 +7 个百分点/抽，H=80。B 层 75/25 歪后锁定，最坏 160、期望 1.25E。',
        cfg={'p0': 0.8, 'H': 80, 'M': 66, 'pEnd': 98.8, 'template': 'linear', 'linMode': 'delta', 'delta': 7},
        up_q=75,
    ),
    Preset(
        id='zzz-engine',
        group='mi',
        name='绝区零 · 音擎池',
        short='绝区零音擎',
        tag='社区统计模型',
        curve='A',
        a_name='任意 S 级音擎',
        a_worst='80 抽',
        a_desc='基础 1.0%，社区统计约 65 抽起每抽 +6 个百分点，80 抽必出。',
        b_name='当期 UP 音擎',
        b_worst='160 抽',
        b_kind='lock',
        b_desc='75/25，歪了下一张必定是当期音擎。',
        miss='歪了下一张必定是当期音擎，最多再走一轮。',
        note='A 层曲线。社区统计模型：p₀=1.0%，65 抽起 +6 个百分点/抽，H=80。B 层 75/25 歪后锁定，最坏 160、期望 1.25E。',
        cfg={'p0': 1, 'H': 80, 'M': 65, 'pEnd': 91, 'template': 'linear', 'linMode': 'delta', 'delta': 6},
        up_q=75,
    ),
    Preset(
        id='wuwa-role',
        group='mi',
        name='鸣潮 · 角色池',
        short='鸣潮角色',
        tag='社区统计模型',
        curve='A',
        a_name='任意五星角色',
        a_worst='80 抽',
        a_desc='基础 0.8%，社区分段模型：66 抽起分三段爬坡，79 抽基本到 100%，名义 80 抽必出。',
        b_name='当期 UP 角色',
        b_worst='160 抽',
        b_kind='lock',
        b_desc='50/50，歪了下一张必定是当期 UP。名义最坏 160，按此模型 79 抽封顶、实际约 158。',
        miss='歪了下一张必定是当期 UP，但要再走一轮。',
        note='A 层曲线。社区分段模型，非官方逐抽公示：p₀=0.8%，66–70 抽 +4、71–75 抽 +8、76 抽起 +10 个百分点，p₇₉ 截断 100%（名义 H=80）。另有 +6 线性简化口径，结论接近。B 层 50/50，最坏 160。',
        cfg={'p0': 0.8, 'H': 80, 'M': 66, 'pEnd': 100, 'template': 'custom', 'customText': '0.8*65, 4.8, 8.8, 12.8, 16.8, 20.8, 28.8, 36.8, 44.8, 52.8, 60.8, 70.8, 80.8, 90.8, 100, 100'},
        up_q=50,
    ),
    Preset(
        id='wuwa-weapon',
        group='mi',
        name='鸣潮 · 武器池',
        short='鸣潮武器',
        tag='社区统计模型',
        curve='A',
        a_name='任意五星武器',
        a_worst='80 抽',
        a_desc='曲线和角色池同口径：基础 0.8%，66 抽起分段爬坡，80 抽必出。',
        b_name='当期 UP 武器',
        b_worst='80 抽',
        b_kind='full',
        b_desc='100% UP：出的五星武器必定是当期的，不存在歪。所以小保底就是大保底。',
        miss='不歪。出了就是当期武器，没有第二轮。',
        note='A=B。曲线同鸣潮社区分段模型（p₀=0.8%，M=66 分段，H=80），武器池 100% UP，最坏 80，期望即曲线 E。',
        cfg={'p0': 0.8, 'H': 80, 'M': 66, 'pEnd': 100, 'template': 'custom', 'customText': '0.8*65, 4.8, 8.8, 12.8, 16.8, 20.8, 28.8, 36.8, 44.8, 52.8, 60.8, 70.8, 80.8, 90.8, 100, 100'},
    ),
    Preset(
        id='lads',
        group='mi',
        name='恋与深空 · 限定五星',
        short='恋与深空',
        tag='校准估算',
        curve='A',
        a_name='任意限定五星',
        a_worst='70 抽',
        a_desc='基础 1%，70 抽必出五星。软保底每抽涨多少官方没公示，这里按官方综合概率 2.1% 倒推：61 抽起每抽 +8 个百分点。',
        b_name='定向的当期五星',
        b_worst='140 抽',
        b_kind='lock',
        b_desc='50/50 歪后锁定。多男主混池的定向细节未建模，混池真实体感比单目标更绕。',
        miss='歪了下一张锁定目标；但混池定向没算进来，实际以池子规则为准。',
        note='A 层曲线。校准估算：p₀=1%，M=61，Δ=+8 个百分点/抽（按综合 2.1% 校准，本模型 1/E=2.11%），H=70。B 层 50/50 歪后锁定，最坏 140；混池定向不建模。',
        cfg={'p0': 1, 'H': 70, 'M': 61, 'pEnd': 73, 'template': 'linear', 'linMode': 'delta', 'delta': 8},
        up_q=50,
    ),
    Preset(
        id='gfl2',
        group='mi',
        name='少女前线2 · 限定精英人形',
        short='少女前线2',
        tag='校准估算',
        curve='A',
        a_name='任意精英人形',
        a_worst='80 抽',
        a_desc='基础 0.6%，80 抽必出。软保底按官方综合概率 1.89% 倒推：59 抽起每抽 +4 个百分点，爬坡比米家早、也缓。',
        b_name='当期限定人形',
        b_worst='160 抽',
        b_kind='lock',
        b_desc='50/50，歪了下一张必定是当期限定。',
        miss='歪了下一张必定是当期限定，但要再走一轮。',
        note='A 层曲线。校准估算：p₀=0.6%，M=59，Δ=+4 个百分点/抽（按综合 1.89% 校准，本模型 1/E≈1.88%），H=80。B 层 50/50，最坏 160。',
        cfg={'p0': 0.6, 'H': 80, 'M': 59, 'pEnd': 84.6, 'template': 'linear', 'linMode': 'delta', 'delta': 4},
        up_q=50,
    ),
    Preset(
        id='snowbreak-mi',
        group='mi',
        name='尘白禁区 · 限定角色（米池）',
        short='尘白米池',
        tag='校准估算',
        curve='A',
        a_name='任意五星角色',
        a_worst='80 抽',
        a_desc='基础 0.7%，80 抽必出。软保底为校准估算：66 抽起每抽 +6 个百分点。',
        b_name='当期限定角色',
        b_worst='160 抽',
        b_kind='lock',
        b_desc='50/50，歪了下一张必定是当期限定。另有特选不歪池，见纯硬组。',
        miss='歪了下一张必定是当期限定；嫌歪可以对比特选不歪池。',
        note='A 层曲线。校准估算：p₀=0.7%，M=66，Δ=+6 个百分点/抽，H=80。B 层 50/50，最坏 160。',
        cfg={'p0': 0.7, 'H': 80, 'M': 66, 'pEnd': 84.7, 'template': 'linear', 'linMode': 'delta', 'delta': 6},
        up_q=50,
    ),
    # ---------- 官方递增 ----------
    Preset(
        id='arknights',
        group='official',
        name='明日方舟 · 六星寻访',
        short='明日方舟',
        tag='官方公示',
        curve='A',
        a_name='任意六星',
        a_worst='99 抽',
        a_desc='基础 2% 本来就高，50 抽没出六星，51 抽起每抽 +2 个百分点，99 抽 100%。规则全写在公示里。',
        b_name='当期 UP / 限定六星',
        b_worst='300 抽（限定池兑换）',
        b_kind='exchange',
        b_desc='标准池没有歪后锁定这回事，UP 占比随池而异；限定池 300 抽可兑换限定干员。所以「出六星」便宜，「出指定的」另算。',
        miss='标准池歪了没有锁定，只能继续抽；限定池攒到 300 抽可直接兑换。',
        note='A 层曲线。官方公示递增：p₀=2%，51 抽起 +2 个百分点/抽（p₅₁=4%），第 99 抽 100%。B 层：标准池无 UP 锁定概念，限定池 300 天井兑换；UP 占比随池而异，未建模期望。',
        cfg={'p0': 2, 'H': 99, 'M': 51, 'pEnd': 98, 'template': 'linear', 'linMode': 'delta', 'delta': 2},
        b_avg_note='随池而异',
    ),
    Preset(
        id='r1999',
        group='official',
        name='重返未来：1999 · 六星',
        short='重返未来1999',
        tag='官方公示',
        curve='A',
        a_name='任意六星',
        a_worst='70 抽',
        a_desc='1–60 抽恒定 1.5%，61 抽跳到 4%，之后每抽 +2.5 个百分点，70 抽必出。涨幅温和，相当一部分人是第 70 抽被直接发卡的。',
        b_name='当期 UP 六星',
        b_worst='140 抽',
        b_kind='lock',
        b_desc='50/50，歪了下一张必定是当期 UP。',
        miss='歪了下一张必定是当期 UP，但软保底温和，第二轮也可能抽深。',
        note='A 层曲线。官方公示：1–60 抽 1.5%，p₆₁=4%，之后 +2.5 个百分点/抽，H=70。B 层 50/50 歪后锁定，最坏 140、期望 1.5E。',
        cfg={'p0': 1.5, 'H': 70, 'M': 61, 'pEnd': 24, 'template': 'custom', 'customText': '1.5*60, 4, 6.5, 9, 11.5, 14, 16.5, 19, 21.5, 24, 100'},
        up_q=50,
    ),
    Preset(
        id='pathtonowhere',
        group='official',
        name='无期迷途 · 狂级禁闭者',
        short='无期迷途',
        tag='校准估算',
        curve='A',
        a_name='任意狂级',
        a_worst='80 抽',
        a_desc='基础 2%，官方只说 50 抽后概率提升、80 抽必出，没给每抽涨多少。这里按每抽 +1 个百分点估算，形状仅供参考。',
        b_name='当期 UP 狂级',
        b_worst='160 抽',
        b_kind='lock',
        b_desc='50/50，歪了下一张必定是当期 UP。',
        miss='歪了下一张必定是当期 UP，但要再走一轮。',
        note='A 层曲线。校准估算：p₀=2%，官方仅公示 50 抽后提升，Δ=+1 个百分点/抽为估算（M=51），H=80。B 层 50/50，最坏 160。',
        cfg={'p0': 2, 'H': 80, 'M': 51, 'pEnd': 31, 'template': 'linear', 'linMode': 'delta', 'delta': 1},
        up_q=50,
    ),
    # ---------- 纯硬保底 · 无软保底 ----------
    Preset(
        id='pgr',
        group='hard',
        name='战双帕弥什 · 保底池 S 级',
        short='战双保底池',
        tag='官方公示',
        curve='A',
        a_name='限定 S 级',
        a_worst='60 抽',
        a_desc='基础 0.5% 且没有软保底，概率一路恒定，60 抽必出。结果是大多数人真的一路抽到 60。',
        b_name='当期限定 S 级',
        b_worst='60 抽',
        b_kind='full',
        b_desc='保底池 100% UP，出的就是当期的。便宜在不歪，贵在几乎人人吃满。命运池 1.5%、80–100 浮动保底未建模。',
        miss='不歪，但别指望提前出——这池子的常态就是吃满 60。',
        note='A=B。p₀=0.5% 纯硬，H=60，100% UP。命运池（1.5%、80–100 浮动保底）不建模。',
        cfg={'p0': 0.5, 'H': 60, 'M': 50, 'pEnd': 30, 'template': 'hard'},
    ),
    Preset(
        id='hi3',
        group='hard',
        name='崩坏3 · 扩充池 S 级女武神',
        short='崩坏3',
        tag='官方公示',
        curve='B',
        a_name='任意 S 级女武神',
        a_worst='100 抽内',
        a_desc='扩充池 S 级基础率 1.5%，没有软保底。曲线按目标口径展示，基础率取池子 S 级率近似，精确 UP 占比以游戏内公示为准。',
        b_name='当期 S 级女武神',
        b_worst='100 抽',
        b_kind='target',
        b_desc='扩充池 100 抽必出当期 S 级。没有软保底，提前出全靠 1.5% 硬碰。',
        miss='保底点必是当期 S；中途出的 S 级是不是当期的，以池子公示占比为准。',
        note='B 层目标口径曲线（扩充池）：p₀=1.5% 纯硬，H=100 必出当期 S。基础率取池子 S 级率近似，未拆 UP/常驻占比。',
        cfg={'p0': 1.5, 'H': 100, 'M': 66, 'pEnd': 30, 'template': 'hard'},
        a_rate='1.5%（S 级率近似）',
        b_mech='目标硬保底 100',
    ),
    Preset(
        id='snowbreak-select',
        group='hard',
        name='尘白禁区 · 特选不歪池',
        short='尘白特选池',
        tag='官方公示',
        curve='A',
        a_name='特选五星角色',
        a_worst='100 抽',
        a_desc='基础只有 0.1%，没有软保底，100 抽必出。这基本是明码标价：概率部分是装饰，保底才是本体。',
        b_name='特选目标角色',
        b_worst='100 抽',
        b_kind='full',
        b_desc='100% UP 不歪。平均抽数被保底主导——平均和最坏贴得很近，惊喜和惊吓都很少。',
        miss='不歪。代价是几乎人人抽到 100 附近，提前出是彩票。',
        note='A=B。p₀=0.1% 纯硬，H=100，100% UP。明码标价型：期望被保底主导。',
        cfg={'p0': 0.1, 'H': 100, 'M': 66, 'pEnd': 30, 'template': 'hard'},
    ),
    Preset(
        id='fgo',
        group='hard',
        name='FGO · 当期 UP 五星',
        short='FGO',
        tag='官方公示',
        curve='B',
        a_name='任意 SSR（五星）',
        a_worst='无单独保底',
        a_desc='任意 SSR 总率 1%，没有软保底，也没有「任意五星」的单独硬保底。曲线算的是右边那层：0.8% 的当期 UP。',
        b_name='当期 UP 五星',
        b_worst='330 抽',
        b_kind='target',
        b_desc='单抽 0.8% 一路恒定，330 抽必得当期 UP。没有软保底缓冲，长尾全在后段。',
        miss='没有歪后锁定这套：要么 0.8% 碰上，要么 330 抽必得。',
        note='B 层目标曲线。官方机制：UP 五星 0.8% 纯硬，330 抽必得；A 层任意 SSR 1%、无单独保底。良心指数 0.648 与明日方舟几乎同分，期望却贵得多——跨 H 失真标本。',
        cfg={'p0': 0.8, 'H': 330, 'M': 66, 'pEnd': 30, 'template': 'hard'},
        a_rate='1%（任意 SSR）',
        b_mech='无锁定 + 330 必得',
    ),
    # ---------- 天井兑换 ----------
    Preset(
        id='bluearchive',
        group='ceiling',
        name='蔚蓝档案 · 当期学生',
        short='蔚蓝档案',
        tag='天井兑换',
        curve='B',
        a_name='任意三星学生',
        a_worst='无单独保底',
        a_desc='任意三星总率 3%，出彩本身不难。难的是指定的那一个，所以曲线算目标那层。',
        b_name='当期学生',
        b_worst='200 抽兑换',
        b_kind='ceiling',
        b_desc='当期学生单抽 0.7%，200 点兑换。兑换不清掉概率进度，真实成本略低于曲线。',
        miss='出别的三星不算歪、也不锁定：点数攒满 200 直接换当期。',
        note='B 层天井曲线：目标 0.7% 纯硬，200 点兑换（A 层任意三星 3%）。兑换不清空概率，真实成本略低于曲线。',
        cfg={'p0': 0.7, 'H': 200, 'M': 66, 'pEnd': 30, 'template': 'hard'},
        a_rate='3%',
    ),
    Preset(
        id='priconne',
        group='ceiling',
        name='公主连结 · 当期三星',
        short='公主连结',
        tag='天井兑换',
        curve='B',
        a_name='任意三星',
        a_worst='无单独保底',
        a_desc='任意三星总率约 3%。曲线算的是指定当期角色那层。',
        b_name='当期三星角色',
        b_worst='200 抽兑换',
        b_kind='ceiling',
        b_desc='当期目标单抽 0.7%，200 抽天井兑换。日式天井的典型长相：中途全靠碰，200 封顶。',
        miss='没有锁定，点数攒满 200 直接换。',
        note='B 层天井曲线：目标 0.7% 纯硬，H=200 兑换（A 层任意三星 3%）。',
        cfg={'p0': 0.7, 'H': 200, 'M': 66, 'pEnd': 30, 'template': 'hard'},
        a_rate='约 3%',
    ),
    Preset(
        id='umamusume',
        group='ceiling',
        name='赛马娘 · 当期三星 / SSR 支援卡',
        short='赛马娘',
        tag='天井兑换',
        curve='B',
        a_name='任意三星 / SSR',
        a_worst='无单独保底',
        a_desc='任意三星或 SSR 支援卡总率约 3%。曲线算指定当期那层；支援卡还要叠突破，一张远不是终点，这里只算第一张。',
        b_name='当期目标（第一张）',
        b_worst='200 抽兑换',
        b_kind='ceiling',
        b_desc='目标单抽 0.75%，200 抽天井兑换。满破要多张，成本成倍，未建模。',
        miss='没有锁定，200 抽兑换一张；想要满破请把账乘上张数再看。',
        note='B 层天井曲线：目标 0.75% 纯硬，H=200 兑换（A 层 3%）。只算第一张，突破/满破不建模。',
        cfg={'p0': 0.75, 'H': 200, 'M': 66, 'pEnd': 30, 'template': 'hard'},
        a_rate='约 3%',
    ),
    Preset(
        id='gbf',
        group='ceiling',
        name='碧蓝幻想 · 当期 SSR',
        short='碧蓝幻想',
        tag='天井兑换',
        curve='B',
        a_name='任意 SSR',
        a_worst='无单独保底',
        a_desc='任意 SSR 率随时段变化（通常期与 Fes 期不同），未建模。曲线只算当期目标。',
        b_name='当期 SSR',
        b_worst='300 抽兑换',
        b_kind='ceiling',
        b_desc='目标单抽 0.3%（Fes 期约 0.6%），300 抽天井兑换——「天井」这个词就是从它这里来的。',
        miss='没有锁定，300 抽兑换；Fes 期概率翻倍，抽之前先看时段。',
        note='B 层天井曲线：目标 0.3% 纯硬（Fes 期 0.6%），H=300 兑换。天井制度起源。A 层率随时段变化，未建模。',
        cfg={'p0': 0.3, 'H': 300, 'M': 66, 'pEnd': 30, 'template': 'hard'},
        a_rate='随时段变',
    ),
    Preset(
        id='nikke',
        group='ceiling',
        name='NIKKE · SSR 与里程券',
        short='NIKKE',
        tag='天井兑换',
        curve='A',
        a_name='任意 SSR',
        a_worst='无概率保底',
        a_desc='SSR 单抽 4%，高基础率下曲线前段就塌完了。图上的 200 是右边里程券的兑换封顶，不是 SSR 的概率保底。',
        b_name='指定当期角色',
        b_worst='200 抽里程券兑换',
        b_kind='ceiling',
        b_desc='200 黄金里程券兑换当期角色，券可跨池累积不清零——所以目标的真实成本比「一池抽满 200」灵活得多。',
        miss='券不清空：这池没抽满，攒着下池继续用。',
        note='A 层曲线（任意 SSR 4% 纯硬），H=200 为里程券兑换封顶展示点、非概率保底。B 层 200 券兑换目标，券跨池累积。',
        cfg={'p0': 4, 'H': 200, 'M': 66, 'pEnd': 30, 'template': 'hard'},
        b_avg_note='另算（券跨池）',
    ),
    # ---------- 特殊机制 ----------
    Preset(
        id='endfield',
        group='special',
        name='明日方舟：终末地 · 特许寻访',
        short='终末地',
        tag='社区统计模型',
        curve='A',
        a_name='任意六星',
        a_worst='80 抽',
        a_desc='基础 0.8%，社区口径 66 抽起每抽 +5 个百分点，80 抽必出六星。',
        b_name='当期 UP 六星',
        b_worst='120 抽封顶',
        b_kind='nolock',
        b_desc='没有歪后锁定：每次出六星都独立判定是不是 UP，120 抽必得 UP 兜底，且进度不继承到下个池子。',
        miss='歪了不锁定，下一张还是独立判定；唯一的兜底是本池 120 抽，换池清零。',
        note='A 层曲线。社区/wiki 口径：p₀=0.8%，66 抽起 +5 个百分点/抽，H=80。B 层无锁定独立判定 + 120 封顶、不继承；UP 占比未建模，故不给目标期望。',
        cfg={'p0': 0.8, 'H': 80, 'M': 66, 'pEnd': 70.8, 'template': 'linear', 'linMode': 'delta', 'delta': 5},
        b_avg_note='未建模',
    ),
    Preset(
        id='onmyoji',
        group='special',
        name='阴阳师 · SSR（无保底）',
        short='阴阳师',
        tag='官方公示',
        curve='A',
        a_name='任意 SSR',
        a_worst='没有上限',
        a_desc='SSR 单抽 1%，没有软保底，也没有硬保底。曲线永远碰不到零：500 抽还不出 SSR 的概率约 0.66%，人少，但真实存在。非酋成就不是保底。',
        b_name='指定 SSR',
        b_worst='没有上限',
        b_kind='nopity',
        b_desc='无保底、无锁定（各类活动规则未建模）。想要指定的那一个，数学上不保证任何抽数内能拿到。',
        miss='没有兜底。抽多少都只是概率变大，永远不是必出。',
        note='A 层无保底特例：p₀=1%，p_H 不强制为 1，H=600 仅展示上限、非保底。S(500)≈0.66%，E=1/p₀=100 抽，良心指数无定义。非酋成就不是保底。',
        cfg={'p0': 1, 'H': 600, 'M': 66, 'pEnd': 30, 'template': 'hard', 'noPity': True},
        b_avg_note='—',
    ),
    # ---------- 演示基准 ----------
    Preset(
        id='hard',
        group='demo',
        name='纯硬保底基准（演示）',
        short='纯硬基准',
        tag='验收基准',
        curve='A',
        a_name='任意最高稀有度（演示）',
        a_worst='100 抽',
        a_desc='基础 0.4%、100 抽必出、没有软保底。三分之二的人会一路抽到保底门口——这是本工具的裁决数。',
        b_name='无（演示不设目标）',
        b_worst='—',
        b_kind='demo',
        b_desc='演示基准只算一轮保底，不设 UP、不设歪。',
        miss='演示基准，没有歪这回事。',
        note='p₀=0.4%、H=100、无软保底。S(99)=0.996⁹⁹=67.25% 的人吃满，期望 82.55 抽——本工具的裁决数。',
        cfg={'p0': 0.4, 'H': 100, 'M': 66, 'pEnd': 30, 'template': 'hard'},
    ),
    Preset(
        id='slow',
        group='demo',
        name='前缓后陡示例（匿名演示）',
        short='前缓后陡',
        tag='匿名示例',
        curve='A',
        a_name='任意最高稀有度（演示）',
        a_worst='100 抽',
        a_desc='基础 0.4%，66 抽起慢慢涨、末尾才陡，100 抽必出。端点看着给了软保底，前段体感却和没有软保底几乎一样。',
        b_name='无（演示不设目标）',
        b_worst='—',
        b_kind='demo',
        b_desc='匿名演示，不绑定具体游戏，只算一轮保底的形状。',
        miss='演示示例，没有歪这回事。',
        note='p₀=0.4%、M=66 起二次加速（α=2）到 p₉₉=30%、H=100。端点看着给了软保底，前段留存却和纯硬几乎重合——不绑定具体游戏。',
        cfg={'p0': 0.4, 'H': 100, 'M': 66, 'pEnd': 30, 'template': 'power', 'alpha': 2},
    ),
)


def get_preset(preset_id: str) -> Preset:
    """按 id 取预设，不存在抛 KeyError。"""
    for pr in PRESETS:
        if pr.id == preset_id:
            return pr
    raise KeyError(f"没有这个预设：{preset_id}（用 cli.py list 看全部 id）")


def preset_config(pr: Preset) -> PityConfig:
    """把预设的百分数参数换算成 core 的小数参数。"""
    c = pr.cfg
    return PityConfig(
        p0=c["p0"] / 100,
        H=c["H"],
        M=c["M"],
        p_end=c.get("pEnd", 30) / 100,
        template=c["template"],
        delta=c.get("delta", 6) / 100,
        lin_mode=c.get("linMode", "end"),
        step_len=c.get("stepLen", 5),
        alpha=c.get("alpha", 2),
        custom_text=c.get("customText", ""),
        no_pity=bool(c.get("noPity", False)),
    )


def preset_analysis(pr: Preset) -> Analysis:
    """预设曲线的精确分析（曲线层口径见 pr.curve）。"""
    cfg = preset_config(pr)
    return analyze(build_p(cfg), no_pity=cfg.no_pity, p0=cfg.p0)


def target_expectation(pr: Preset, a: Analysis) -> Optional[float]:
    """B 层（当期目标）期望抽数，未建模返回 None 不编数。

    锁定类 E_B = (2 - q) * E_A；100% UP 时 A = B；B 层曲线类即曲线 E；
    无锁定 / 占比随池而异 / 券跨池等返回 None，原因见 pr.b_avg_note 与 pr.note。
    """
    return _target_expectation(
        pr.curve, pr.b_kind, pr.up_q / 100 if pr.up_q is not None else None, a.E
    )


def b_mechanism(pr: Preset) -> str:
    """B 层机制的一句话文案（对照表用）。"""
    if pr.b_mech:
        return pr.b_mech
    q = pr.up_q if pr.up_q is not None else 50
    return {
        "lock": f"{q:g}/{100 - q:g} 歪后锁定",
        "full": "100% UP · A = B",
        "ceiling": "里程券兑换" if pr.id == "nikke" else "天井点数兑换",
        "nolock": "无锁定 + 120 封顶 · 不继承",
        "nopity": "无保底",
        "exchange": "无 UP 锁定 / 限定 300 兑换",
        "demo": "演示 · 不设目标",
    }.get(pr.b_kind, pr.b_kind)
