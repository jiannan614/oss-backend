# 🐑 羊毛看板（yangmao）

> 今天又能白嫖啥？

一个零依赖的羊毛巡检 + 展示小站：定时抓公开渠道的免费福利（游戏限免、AI 免费额度、学生福利、新用户福利、中转站免费模型……），整理成普通人能看懂的卡片。拿不准真假的，点「📋 复制去问 AI」，粘贴给任意 AI 帮你核实、教怎么薅。

- **爬虫**：`patrol.py`，纯 Python 标准库，不登录、不注册、不领取，只读公开页面/API
- **展示页**：`index.html` 单文件静态页，读 `data.json` 渲染，无后端、无数据库、无登录
- **收藏状态**（先存着 / 薅到了 / 划走）只存在访客自己的浏览器 `localStorage` 里

<!-- 截图占位：部署后把你自己站点的截图放这里，例如 ![羊毛看板](screenshot.png) -->

## 功能

- 🎮 分类说人话：喜加一、AI 白嫖、学生福利、新用户福利、中转站羊毛、免费服务器、订阅优惠、开发者福利……有条目才显示分类
- 🖼️ 有封面图的条目带图（Epic / Steam / GOG），标题和按钮带 ↗，一眼知道会跳外站
- 🎁 预告卡：已知会送但还没公布的（比如 Epic 神秘游戏）单独样式，按钮变「👀 蹲一个」，开送后自动变普通卡
- 🎮 游戏详情：Steam / GOG 自动补类型、原价、是否支持中文、简介，不再是光秃秃一个游戏名
- ⏰ 截止说人话：今天截止 / 明天截止，抓紧 / 还剩 X 天 / 长期有效
- 📋 复制去问 AI：一键复制格式化信息（标题、来源、链接、截止、详情），问 AI 两个问题——真不真、怎么薅
- ⭐ 本地收藏：先存着 / 薅到了 / 划走，配合「先存着的 / 还没薅 / 快截止啦」筛选，手机版标签自动换行不藏
- ⚠️ 自带免责说明，过期/夸大信息先说好

## 数据源

| 来源 | 内容 | 说明 |
|---|---|---|
| Epic 免费游戏 | 每周限免 + 神秘游戏预告 | 官方公开接口；简介拿不到时写清限免规则 |
| Steam 限免 | 限时免费游戏 | 官方接口 + appdetails 补详情（缓存 7 天） |
| GOG 限免 | 首页 giveaway | 解析首页 + 游戏页详情 |
| OpenRouter 免费模型 | `:free` 模型 | 官方 models 接口 |
| LINUX DO 福利区 | 社区福利帖 | 机房 IP 常被 Cloudflare 挡，服务器上可能长期 FAIL，属正常 |
| VPS 圈 RSS | LowEndBox / NodeSeek / HostLoc | 只收标题带免费字样、且不带价格的 |
| Free for Dev | 开发者免费服务新增条目 | 只看近期提交的新增行 |
| 常驻福利清单 | 学生 / 新用户 / 中转站长期福利 | `patrol.py` 里人工维护的官方入口，欢迎 PR 补充 |

抓取原则：只读公开信息，不登录、不绕验证码、不自动领取。某个源挂了只标 FAIL，不影响其他源。

## 快速开始

需要 Python 3.8+，无第三方依赖。

```bash
git clone https://github.com/jiannan614/oss-backend.git
cd oss-backend/yangmao

# 1. 跑一轮巡检，生成 data.json
python3 patrol.py

# 2. 起静态服务看展示页（别直接双击 index.html，浏览器会拦 data.json）
python3 -m http.server 8000
# 打开 http://localhost:8000
```

部署到服务器同理：把 `index.html` 和生成的 `data.json` 放到任意静态托管（Nginx / Caddy / GitHub Pages / Cloudflare Pages 都行），定时跑爬虫更新 `data.json` 即可。

## 定时巡检

每 30 分钟一轮就够了，太频繁对源站不礼貌，也容易被限速。

cron 示例（路径换成你自己的）：

```cron
*/30 * * * * cd /path/to/oss-backend/yangmao && /usr/bin/python3 patrol.py >> patrol.log 2>&1
```

systemd 示例：

```ini
# /etc/systemd/system/yangmao-patrol.service
[Unit]
Description=Yangmao board patrol
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=/path/to/oss-backend/yangmao
ExecStart=/usr/bin/python3 /path/to/oss-backend/yangmao/patrol.py

# /etc/systemd/system/yangmao-patrol.timer
[Unit]
Description=Run yangmao patrol every 30 minutes

[Timer]
OnCalendar=*:0/30
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now yangmao-patrol.timer
```

## 数据格式

`patrol.py` 输出 `data.json`：

```json
{
  "generated_at": "2026-01-01T12:00:00+08:00",
  "date_beijing": "2026-01-01",
  "sources": [{"source": "Epic 免费游戏", "ok": true, "count": 2, "error": null}],
  "items": [{
    "id": "a1b2c3d4e5f6a7b8",
    "title": "某游戏",
    "source": "Epic 免费游戏",
    "category": "游戏限免",
    "url": "https://store.epicgames.com/zh-CN/p/xxx",
    "detail": "Epic 限时免费，领取后永久入库，错过恢复原价。",
    "deadline": "2026-01-08T00:00:00+08:00",
    "extra": {"原价": "¥68", "状态": "限时免费可领"},
    "image": "https://…/cover.jpg",
    "starts_at": null,
    "first_seen": "2026-01-01",
    "is_new_today": true,
    "status": "active"
  }],
  "trash": [],
  "new_today_count": 1
}
```

字段说明：`deadline` 为结束时间（`null` = 长期有效）；`starts_at` 为预告条目的开送时间；`category` 是入库分类，展示层在 `index.html` 里映射成「喜加一」这类人话；过期条目进 `trash` 保留 7 天。想接自己的后端/数据库，读这个 JSON 入库即可。

运行产生的文件（`data.json`、`state.json`、`game_cache.json`、`.patrol.lock`、`patrol.log`）都已在 `.gitignore` 里，不用提交。

## 自定义

- **加常驻福利**：改 `patrol.py` 里 `src_evergreen()` 的清单，只写可公开验证的官方入口，门槛（绑卡、地区、认证）写进详情
- **加数据源**：照着现有 `src_*` 函数写一个，返回 `item(...)` 列表，再加进 `SOURCES`
- **改分类文案/主题**：都在 `index.html` 里，`CAT_MAP` 是分类映射，CSS 变量在 `:root`

## 免责说明

信息来自公开渠道自动抓取和人工整理，仅供参考，不保证实时、准确。活动可能已经结束、改了规则，或者限地区、限量，一切以官方页面为准。有些信息可能过时、被夸大，甚至是虚假宣传。领取前请自己确认：要不要绑卡、会不会自动续费、有没有地区限制。中转站、第三方服务有跑路和隐私风险，重要数据别放。本项目只是整理信息，不参与任何交易、不收钱，也不对领取结果和第三方服务负责。

## 许可证

跟随本仓库整体许可证：[MIT](../LICENSE)（仓库根目录 LICENSE），本目录不单独放许可证文件。

个人玩具，更新随缘。拿去自己部署、改着玩都行；不保证维护节奏，issue 看到随缘回。
