#!/usr/bin/env python3
"""羊毛看板巡检爬虫（Python 标准库，零第三方依赖）。

抓公开页面/API，只读：不登录、不注册、不领取、不绑卡、不付款。
输出 data.json（供 index.html 静态展示页读取）；
state.json 记录首次发现与回收站，game_cache.json 缓存游戏详情。
用法：python3 patrol.py
许可证：MIT，跟随仓库根目录 LICENSE（个人玩具，更新随缘）
"""
import hashlib, html, json, re, sys, time, urllib.request, urllib.error
try:
    import fcntl
except ImportError:  # Windows 没有 fcntl，跳过文件锁
    fcntl = None
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
SH = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
      "Accept": "application/json,text/html,application/xml,*/*"}

def now_sh():
    return datetime.now(SH)

def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def fetch_json(url):
    return json.loads(fetch(url).decode("utf-8", "replace"))

def item(title, source, category, url, detail="", deadline=None, extra=None,
         image="", starts_at=None):
    # image：卡片配图 URL（有图才显示）；starts_at：预告条目的开送时间
    # （还没开送、已知会送的，比如 E 宝神秘游戏），deadline 仍是结束时间。
    return {"id": hashlib.sha1((source + "|" + url).encode()).hexdigest()[:16],
            "title": (title or "").strip(), "source": source, "category": category,
            "url": url, "detail": re.sub(r"<[^>]+>", " ", detail or "").strip()[:2000],
            "deadline": deadline, "extra": extra or {},
            "image": image or "", "starts_at": starts_at}

# ---------- 游戏详情缓存 ----------
# Steam/GOG 详情变化慢，缓存 7 天，避免每 30 分钟重复请求；
# 抓取失败缓存 1 天（detail 为空），下轮不反复撞接口。
GAME_CACHE = BASE / "game_cache.json"

def load_game_cache():
    try:
        return json.loads(GAME_CACHE.read_text("utf-8"))
    except Exception:
        return {}

def save_game_cache(cache):
    try:
        GAME_CACHE.write_text(json.dumps(cache, ensure_ascii=False), "utf-8")
    except Exception:
        pass

def cached_detail(cache, key, fetch_fn):
    """返回 (detail, price_str)；命中未过期缓存直接用，否则 fetch_fn() 现抓。"""
    ent = cache.get(key)
    if ent:
        ttl = 7 * 86400 if ent.get("detail") else 86400
        if time.time() - ent.get("ts", 0) < ttl:
            return ent.get("detail", ""), ent.get("price", "")
    try:
        detail, price = fetch_fn()
    except Exception:
        detail, price = "", ""
    cache[key] = {"ts": time.time(), "detail": detail, "price": price}
    return detail, price

def clip_text(s, n):
    s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()
    return s[:n] + "…" if len(s) > n else s

def steam_detail(appid):
    d = fetch_json(f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=cn&l=schinese")
    v = d.get(str(appid)) or {}
    if not v.get("success"):
        return "", ""
    x = v.get("data") or {}
    bits = []
    if x.get("type") and x["type"] != "game":
        bits.append({"dlc": "DLC 内容包", "demo": "试玩版"}.get(x["type"], x["type"]))
    genres = [g.get("description", "") for g in x.get("genres") or [] if g.get("description")]
    if genres:
        bits.append("/".join(genres[:3]))
    price = ""
    po = x.get("price_overview") or {}
    if po.get("initial_formatted"):
        price = po["initial_formatted"].replace(" ", "").replace(".00", "")
        bits.append(f"原价 {price}")
    langs = x.get("supported_languages") or ""
    if langs:
        bits.append("支持中文" if "简体中文" in langs else "不支持中文")
    mc = (x.get("metacritic") or {}).get("score")
    if mc:
        bits.append(f"Metacritic {mc} 分")
    rec = (x.get("recommendations") or {}).get("total")
    if rec:
        bits.append(f"{rec/10000:.1f} 万条推荐" if rec >= 10000 else f"{rec} 条推荐")
    head = "🎮 " + " · ".join(bits) if bits else ""
    desc = clip_text(x.get("short_description", ""), 80)
    detail = (head + "。" + desc).strip("。") if head and desc else (head or desc)
    return detail, price

def gog_detail(slug, url):
    h = fetch(url).decode("utf-8", "replace")
    bits = []
    m = re.search(r'"genres":\[([^\]]{0,300})\]', h)
    if m:
        names = re.findall(r'"name":"([^"]+)"', m.group(1))
        if names:
            bits.append("/".join(names[:3]))
    if '"code":"cn","name":"Chinese Simplified"' in h:
        bits.append("支持中文")
    m = re.search(r'aggregateRating":\{[^}]*"ratingCount":(\d+)[^}]*"ratingValue":([\d.]+)', h)
    if m:
        bits.append(f"评分 {float(m.group(2)):.1f}/5（{m.group(1)} 人评）")
    desc = ""
    m = re.search(r'property="og:description" content="([^"]+)"', h)
    if m:
        desc = clip_text(html.unescape(m.group(1)), 100)
    head = "🎮 " + " · ".join(bits) if bits else ""
    detail = (head + "。" + desc).strip("。") if head and desc else (head or desc)
    if detail:
        detail += "（GOG 限时免费领取，入库永久保留）"
    return detail, ""

# ---------- 各源 ----------
def src_epic():
    d = fetch_json("https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"
                   "?locale=zh-CN&country=CN&allowCountries=CN")
    out = []
    for el in d["data"]["Catalog"]["searchStore"]["elements"]:
        promos = (el.get("promotions") or {}).get("promotionalOffers") or []
        upcoming = (el.get("promotions") or {}).get("upcomingPromotionalOffers") or []
        offers = [o for p in promos for o in p.get("promotionalOffers", [])]
        up = [o for p in upcoming for o in p.get("promotionalOffers", [])]
        free_now = [o for o in offers if o.get("discountSetting", {}).get("discountPercentage") == 0]
        free_up = [o for o in up if o.get("discountSetting", {}).get("discountPercentage") == 0]
        slug = (el.get("catalogNs", {}).get("mappings") or [{}])[0].get("pageSlug") or el.get("productSlug") or ""
        if slug in ("[]", "null"):
            slug = ""   # 神秘游戏没公开时 slug 是 "[]"，拼出来是死链，改指免费游戏页
        url = f"https://store.epicgames.com/zh-CN/p/{slug}" if slug else "https://store.epicgames.com/zh-CN/free-games"
        price = (el.get("price", {}).get("totalPrice", {}).get("fmtPrice", {}) or {}).get("originalPrice", "")
        # 配图：优先横版大图，神秘游戏的 teaser 图也算（就是那个问号海报）
        imgs = {k.get("type"): k.get("url") for k in el.get("keyImages") or [] if k.get("url")}
        image = (imgs.get("OfferImageWide") or imgs.get("DieselStoreFrontWide")
                 or imgs.get("Thumbnail") or next(iter(imgs.values()), ""))
        # Epic 接口的 description 基本等于标题、原价恒为 0，商店页又被 CF 挡，
        # 拿不到简介/类型/原价；描述没信息量时写清限免规则，不假装有详情。
        desc = (el.get("description") or "").strip()
        if not desc or desc == el["title"].strip():
            desc = "Epic 限时免费，领取后永久入库，错过恢复原价。"
        else:
            desc = clip_text(desc, 100)
        if free_now:
            out.append(item(el["title"], "Epic 免费游戏", "游戏限免", url, desc,
                            free_now[0].get("endDate"), {"原价": price, "状态": "限时免费可领"},
                            image=image))
        elif free_up:
            out.append(item(el["title"], "Epic 免费游戏", "游戏限免", url, desc,
                            free_up[0].get("endDate"), {"原价": price, "状态": f"即将免费（{free_up[0].get('startDate','')} 开始）"},
                            image=image, starts_at=free_up[0].get("startDate")))
    return out

def src_openrouter():
    d = fetch_json("https://openrouter.ai/api/v1/models")
    out = []
    for m in d.get("data", []):
        p = m.get("pricing") or {}
        try:
            free = float(p.get("prompt", 1)) == 0 and float(p.get("completion", 1)) == 0
        except (TypeError, ValueError):
            free = False
        if free or m["id"].endswith(":free"):
            out.append(item(m.get("name", m["id"]), "OpenRouter 免费模型", "AI 模型与额度",
                            f"https://openrouter.ai/{m['id']}", m.get("description", ""), None,
                            {"模型ID": m["id"], "上下文": m.get("context_length")}))
    return out

def src_steam():
    d = fetch_json("https://store.steampowered.com/api/featuredcategories?cc=cn&l=schinese")
    out = []
    for key in ("specials", "top_sellers", "new_releases"):
        for g in (d.get(key) or {}).get("items", []):
            if g.get("final_price") == 0 and (g.get("original_price") or 0) > 0:
                out.append(item(g.get("name", ""), "Steam 限免", "游戏限免",
                                f"https://store.steampowered.com/app/{g['id']}/", "", None,
                                {"原价(分)": g.get("original_price"), "折扣": f"-{g.get('discount_percent',0)}%"},
                                image=g.get("header_image") or g.get("large_capsule_image") or ""))
    # 搜索接口补充：specials + free
    try:
        d2 = fetch_json("https://store.steampowered.com/search/results/?query&start=0&count=50"
                        "&specials=1&maxprice=free&json=1&cc=cn&l=schinese")
        for g in d2.get("items", []):
            m = re.search(r"/apps?/(\d+)/", g.get("logo", "") + g.get("name", ""))
            name = re.sub(r"<[^>]+>", "", g.get("name", "")).strip()
            # name 字段可能含 HTML；用 logo 里的 appid 拼链接
            appid = m.group(1) if m else None
            if appid and name:
                out.append(item(name, "Steam 限免", "游戏限免",
                                f"https://store.steampowered.com/app/{appid}/", "", None, {},
                                image=g.get("logo", "")))
    except Exception:
        pass
    # 去重
    seen, uniq = set(), []
    for i in out:
        if i["url"] not in seen:
            seen.add(i["url"]); uniq.append(i)
    # 补游戏详情：简介/类型/原价/中文/推荐数（appdetails 公开接口，缓存 7 天）
    cache = load_game_cache()
    for i in uniq:
        m = re.search(r"/app/(\d+)/", i["url"])
        if not m:
            continue
        appid = m.group(1)
        fresh = f"steam:{appid}" not in cache
        detail, price = cached_detail(cache, f"steam:{appid}", lambda a=appid: steam_detail(a))
        if fresh:
            time.sleep(0.5)  # 未缓存的逐个请求加间隔，别撞限速
        if detail:
            i["detail"] = detail
        if price:
            i["extra"]["原价"] = price
    save_game_cache(cache)
    return uniq

def src_gog():
    # GOG 首页 giveaway 区块（限时免费领取）；目录接口对限免返回为空，故解析首页
    h = fetch("https://www.gog.com/en").decode("utf-8", "replace")
    m = re.search(r'class="giveaway".{0,500}?href="(https://www\.gog\.com/(?:en/)?game/([a-z0-9_]+))"', h, re.S)
    if not m:
        return []
    slug = m.group(2)
    title = slug.replace("_", " ").title()
    # 配图在 giveaway__image 区块的 srcset 里，优先 943x418 横版
    image = ""
    # 注意：页面头部 CSS 里也有 giveaway__image，要找带图片地址的那个区块
    urls = []
    for block in re.finditer(r'giveaway__image.{0,3000}', h, re.S):
        urls = re.findall(r"https://images\.gog-statics\.com/[^\s,\"']+", block.group(0))
        if urls:
            break
    if urls:
        image = next((u for u in urls if "_giveaway_943x418.jpg" in u),
                     next((u for u in urls if "_giveaway_" in u), ""))
    # 补游戏详情：游戏页 og 简介（英文）/类型/评分/中文，缓存 7 天
    cache = load_game_cache()
    detail, _ = cached_detail(cache, f"gog:{slug}", lambda: gog_detail(slug, m.group(1)))
    save_game_cache(cache)
    return [item(title, "GOG 限免", "游戏限免", m.group(1),
                 detail or "GOG 首页限时免费领取（giveaway），入库永久保留。", None,
                 {"备注": "截止时间见 GOG 首页倒计时"}, image=image)]

def src_linuxdo():
    # 注意：机房 IP 常被 Cloudflare 挡（403 Just a moment），此源在服务器上
    # 可能长期 FAIL，属正常现象；保留单次请求，失败如实标 FAIL，
    # 不登录、不绕验证。IP 未被挡时此接口可直接工作。
    d = fetch_json("https://linux.do/c/welfare/36.json")
    out = []
    bad = re.compile(r"绑卡|付费|充值|代充|出售|拼车|合租|收费")
    for t in d.get("topic_list", {}).get("topics", []):
        if t.get("pinned"):
            continue
        title = t.get("title", "")
        if bad.search(title):
            continue
        cat = "AI 模型与额度"
        if re.search(r"域名|domain", title, re.I): cat = "域名"
        elif re.search(r"服务器|vps|云|主机", title, re.I): cat = "VPS 与云服务"
        elif re.search(r"游戏|steam|epic", title, re.I): cat = "游戏限免"
        elif re.search(r"会员|订阅|软件", title): cat = "软件会员"
        out.append(item(title, "LINUX DO 福利区", cat,
                        f"https://linux.do/t/topic/{t['id']}", "", None,
                        {"回复数": t.get("posts_count"), "浏览": t.get("views"),
                         "备注": "绑卡条件以原帖为准，领取前自行核实"}))
    return out[:30]

def rss_items(url):
    root = ET.fromstring(fetch(url))
    out = []
    for it in root.iter("item"):
        g = lambda tag: (it.findtext(tag) or "").strip()
        out.append((g("title"), g("link"), g("description"), g("pubDate")))
    return out

def src_vps():
    out, errors = [], []
    feeds = [("LowEndBox", "https://lowendbox.com/feed/"),
             ("NodeSeek", "https://www.nodeseek.com/feed"),
             ("HostLoc", "https://hostloc.com/forum.php?mod=rss&fid=45")]
    free_re = re.compile(r"free|免费|0元|白嫖|公益", re.I)
    paid_re = re.compile(r"\$\d|/mo|/month|year|年付|月付|特价|优惠码|promo", re.I)
    for name, url in feeds:
        try:
            for title, link, desc, pub in rss_items(url):
                if free_re.search(title) and not paid_re.search(title):
                    out.append(item(title, f"VPS 圈·{name}", "VPS 与云服务", link, desc, None,
                                    {"发布": pub, "备注": "绑卡条件以原帖为准"}))
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__} {e}")
    if errors and not out:
        raise RuntimeError("; ".join(errors))
    for i in out:
        i["extra"]["子源错误"] = errors or None
    return out

def src_freefordev():
    # 只看近期提交里新增的条目行，避免把整个清单搬过来
    commits = fetch_json("https://api.github.com/repos/ripienaar/free-for-dev/commits?per_page=8")
    out = []
    for c in commits:
        try:
            detail = fetch_json(c["url"])
        except Exception:
            continue
        for f in detail.get("files", []):
            for line in (f.get("patch") or "").splitlines():
                if not line.startswith("+") or line.startswith("+++"):
                    continue
                m = re.search(r"\[([^\]]+)\]\((https?://[^)]+)\)\s*[-—:]?\s*(.*)", line[1:])
                if m:
                    out.append(item(m.group(1), "Free for Dev", "开发工具", m.group(2),
                                    m.group(3), None, {"提交日期": c["commit"]["author"]["date"]}))
        if len(out) >= 40:
            break
    seen, uniq = set(), []
    for i in out:
        if i["url"] not in seen:
            seen.add(i["url"]); uniq.append(i)
    return uniq[:40]

def src_evergreen():
    # 常驻福利：学生 / 新用户 / 中转站这类变化慢、没有统一公开接口的，
    # 人工维护官方入口。只写可公开验证的长期项目；门槛写进 detail，
    # 展示层 verdict 仍是 pending（待确认），不冒充人工核实结论。
    rows = [
        # 学生福利
        ("GitHub Student Developer Pack 学生包", "学生福利", "https://education.github.com/pack",
         "在读学生免费 GitHub Pro 与合作伙伴工具包。需学校邮箱或在读证明认证；部分伙伴权益另有年龄/绑卡条件，以官方页为准。", "学生免费"),
        ("JetBrains 学生包（全家桶 IDE）", "学生福利", "https://www.jetbrains.com/community/education/",
         "在读期间免费使用 JetBrains 专业版 IDE，可按年在读续期。需学校邮箱、ISIC/ITIC 或 GitHub 学生包认证。", "学生免费"),
        ("Notion 教育版 Plus", "学生福利", "https://www.notion.com/product/notion-for-education",
         "高校学生/教师个人工作区免费 Plus。只认学校邮箱认证，需定期重新验证；团队工作区不在此免费范围。", "学生免费"),
        ("Figma 教育版 Professional", "学生福利", "https://www.figma.com/education/",
         "学生和教育工作者免费 Professional 功能。需学校邮箱/学生身份验证，资格与团队范围以官方页为准。", "学生免费"),
        ("Azure for Students 学生云额度", "学生福利", "https://azure.microsoft.com/free/students",
         "高校学生每年 100 美元 Azure 额度（12 个月有效）及部分免费服务，无需信用卡。需学校邮箱等学生认证。", "$100/年"),
        ("Google AI 学生方案（免费 1 年）", "学生福利", "https://one.google.com/ai-student",
         "支持地区高校学生经 SheerID 认证可免费 1 年：美国为 AI Pro、多数其他市场为 AI Plus。需个人 Google 账号和付款方式，到期自动续费记得取消；中国大陆/香港不适用。2026-12-31 前兑换。", "免费1年"),
        # 新用户福利
        ("Google Cloud 新用户 $300 试用额度", "新用户福利", "https://cloud.google.com/free",
         "新用户 300 美元额度、90 天内使用，另有 Free Tier。需绑卡/付款方式验证；试用结束不手动升级不会自动扣费，额度有适用范围限制。", "$300/90天"),
        ("AWS 新用户最高 $200 额度", "新用户福利", "https://aws.amazon.com/free/",
         "新账号先得 100 美元、完成指定探索任务再得最高 100 美元，Free plan 最长 6 个月。多数新用户无需付款方式，部分账号可能被要求验证；额度用完或到期账号关闭，不升级不扣费。", "最高$200"),
        ("Azure 新用户 $200 试用额度", "新用户福利", "https://azure.microsoft.com/free/",
         "新用户 200 美元额度、30 天内使用，部分服务另有 12 个月免费量。需绑信用卡或非预付借记卡验证，超额/升级后才扣费，注意关停资源。", "$200/30天"),
        ("Oracle Cloud Always Free + $300 试用", "新用户福利", "https://www.oracle.com/cloud/free/",
         "新用户 300 美元试用额度（30 天，地区有限）+ Always Free 资源。需实体信用卡或类信用卡借记卡验证，虚拟/预付卡不行；闲置资源可能被回收。", "$300试用"),
        ("Google AI Studio Gemini API 免费层", "新用户福利", "https://aistudio.google.com/",
         "注册即可用 Gemini API 免费层（限速/限量），通常无需绑卡。免费层内容可能用于改进产品，敏感数据别喂；额度以控制台为准。", "免费API"),
        ("GroqCloud 免费 API 层", "新用户福利", "https://console.groq.com/",
         "注册可用开源模型免费 API 层，按组织限速/限量，通常无需绑卡。具体模型与额度以控制台为准。", "免费API"),
        # 中转站羊毛：只放公开可验证的大型聚合平台；小中转站人工核实后另行上架
        ("OpenRouter 免费模型（:free）", "中转站", "https://openrouter.ai/models?max_price=0",
         "聚合平台的 :free 模型免费调用，有每日次数/速率限制。只选带 :free 的模型，别混入付费回退；中转站条目人工核实后上架，谨防跑路/套皮。", "免费模型"),
        ("硅基流动 SiliconFlow 免费模型", "中转站", "https://siliconflow.cn/",
         "国内模型聚合平台，部分小模型长期免费，实名认证后可用全部免费模型；新用户赠送额度以官网活动为准。中转站条目人工核实后上架，谨防跑路/套皮。", "免费模型"),
    ]
    out=[]
    for title, cat, url, detail, value in rows:
        deadline = "2026-12-31T23:59:59+08:00" if title.startswith("Google AI 学生") else None
        out.append(item(title, "常驻福利清单", cat, url, detail, deadline,
                        {"原价": value, "备注": "人工维护官方入口，领取前以官方页为准"}))
    return out


SOURCES = [("Epic 免费游戏", src_epic), ("OpenRouter 免费模型", src_openrouter),
           ("Steam 限免", src_steam), ("GOG 限免", src_gog),
           ("LINUX DO 福利区", src_linuxdo), ("VPS 圈", src_vps),
           ("Free for Dev", src_freefordev),
           ("常驻福利清单", src_evergreen)]

# ---------- 状态：首次发现 / 回收站 ----------
def load_state():
    p = BASE / "state.json"
    if p.exists():
        try: return json.loads(p.read_text("utf-8"))
        except Exception: pass
    return {"first_seen": {}, "trash": []}

def parse_dt(s):
    if not s: return None
    try: return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception: return None

def main():
    # 防重入：已有实例在跑就直接退出（30 分钟一轮不并发）
    lock = open(BASE / ".patrol.lock", "w")
    if fcntl is not None:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("已有巡检实例在运行，本轮跳过")
            return 0
    today = now_sh().date().isoformat()
    state = load_state()
    report, all_items = [], []
    for name, fn in SOURCES:
        try:
            items = fn()
            report.append({"source": name, "ok": True, "count": len(items), "error": None})
            all_items += items
        except Exception as e:
            report.append({"source": name, "ok": False, "count": 0,
                           "error": f"{type(e).__name__}: {e}"[:300]})
    # 去重（同 id）
    uniq = {i["id"]: i for i in all_items}
    active, newly = [], []
    for i in uniq.values():
        if i["id"] not in state["first_seen"]:
            state["first_seen"][i["id"]] = today
            newly.append(i["id"])
        i["first_seen"] = state["first_seen"][i["id"]]
        i["is_new_today"] = i["first_seen"] == today
        dl = parse_dt(i.get("deadline"))
        i["status"] = "expired" if (dl and dl < now_sh()) else "active"
        if i["status"] == "expired":
            if not any(t["id"] == i["id"] for t in state["trash"]):
                i["expired_at"] = today
                state["trash"].append(i)
        else:
            active.append(i)
    # 回收站保留 7 天
    cutoff = (now_sh().date() - timedelta(days=7)).isoformat()
    state["trash"] = [t for t in state["trash"] if t.get("expired_at", today) >= cutoff]
    # 清理 first_seen 中已不在任何列表且超过 30 天的记录
    keep = {i["id"] for i in active} | {t["id"] for t in state["trash"]}
    old = (now_sh().date() - timedelta(days=30)).isoformat()
    state["first_seen"] = {k: v for k, v in state["first_seen"].items() if k in keep or v >= old}

    active.sort(key=lambda i: (not i["is_new_today"], i.get("deadline") or "9999", i["source"]))
    data = {"generated_at": now_sh().isoformat(timespec="seconds"), "date_beijing": today,
            "sources": report, "items": active, "trash": state["trash"],
            "new_today_count": sum(1 for i in active if i["is_new_today"])}
    (BASE / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    (BASE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
    print(f"[{data['generated_at']}] 巡检完成：活跃 {len(active)} 条，本轮新发现 {len(newly)} 条，今日新增 {data['new_today_count']} 条，回收站 {len(state['trash'])} 条")
    for r in report:
        print(f"  {'OK ' if r['ok'] else 'FAIL'} {r['source']}: {r['count']} 条" + (f"  ({r['error']})" if r["error"] else ""))
    return 0

if __name__ == "__main__":
    sys.exit(main())
