<div align="center">
  <img src="icon-256.png" width="96" height="96" alt="chaoxing-kit 图标">
</div>

# 学习通（超星）自动刷课工具箱

**纯 Python 标准库**实现的学习通协议客户端 + 刷课引擎。不装 `requests` / `bs4` / `pycryptodome`，
`python run.py study` 直接就能跑。

[!注意]

本项目完全由deepseek编写代码，大概率是大便，可能出现bug.

> [!WARNING]
> **项目性质与使用须知**
>
> 本项目是一个非官方的个人技术研究项目，与超星（学习通）及其关联公司没有任何隶属、合作、授权或背书关系。
>
> 项目起源于对网页端 HTTP 接口、AES/MD5 签名、HTML 解析、Cookie 会话管理、Python 标准库编程与本地 mock 测试的学习和实验。代码、协议笔记与测试用例用于展示通用网络编程方法，以及受控环境中的自动化实验；开源与文档分享本身不代表对任何具体用途的认可。
>
> **使用边界**
>
> 使用者应自行了解并遵守所在地区的法律法规、所在学校的学术规范与纪律要求，以及相关平台的最新用户协议。不得将本项目或其衍生版本用于：代刷服务、代考替考、伪造学习记录、批量账号操作、账号买卖、商业代刷、网络攻击、数据窃取，或其他侵犯他人权益、扰乱教学秩序和平台正常运营的用途。
>
> **风险提示**
>
> 此类自动化操作可能与平台规则相冲突，并触发平台风控：学习进度可能被清零，账号可能被限制或封禁，课程成绩可能被认定无效，使用者还可能面临学校纪律处理等后果。使用者应自行评估并承担使用本项目带来的全部风险、后果与责任。作者及贡献者不鼓励任何针对真实平台的非正当使用行为。
>
> **按现状提供**
>
> 本项目按“现状”提供，不附带任何明示或默示的担保，包括可用性、准确性、持续性维护及适用于特定目的的担保。平台接口与规则随时可能变化，部分功能可能滞后、失效或造成不可预期的影响。接触真实账号前，请先使用离线自检和本地 mock 测试。作者及贡献者不对因使用或依赖本项目产生的任何直接或间接损失承担责任。
>
> **数据与凭据**
>
> 仓库已移除真实配置、Cookie、学习记录与日志，也不包含任何真实账号凭据。使用者应妥善保存本地生成的 `config.json`、`cookies.json`、`state.json`、`logs/` 等文件，避免通过提交、截图、Issue 或压缩包泄露。若凭据已经外泄，请立即修改密码并使旧登录会话失效。
>
> **第三方权利**
>
> 项目名称、接口名称与商标归各自权利人所有；文档中引用的开源项目与文章仅用于致谢、对照学习和技术说明。如相关平台、学校或权利人认为内容需要调整，可通过仓库 Issue 联系，作者将视情况修改、归档或移除相关部分。

## 下载

| 方式 | 获取地址 | 适用场景 |
|---|---|---|
| **Releases 便携包（推荐）** | [Releases 页面](https://github.com/yyccjjrr/chaoxing-kit/releases/latest) → `chaoxing-kit-v1.0.0-portable.zip` | 解压后双击 `启动.bat` 即可使用，适合只想直接运行的用户 |
| 源码仓库 | 本页 `Code` → `Download ZIP`，或 `git clone` | 想阅读源码、自行修改或参与开发 |

- 当前版本：**v1.0.0 · 单入口便携版（2026-12-21）**，版本记录见 [CHANGELOG.md](CHANGELOG.md)。
- 便携包校验文件：`chaoxing-kit-v1.0.0-portable.zip.sha256`，下载后可核对 SHA-256。
- 便携包不包含 `.git`、真实配置、Cookie、学习记录或日志；首次启动会自动生成 `config.json`。

## 功能特点

- **零第三方依赖**：AES-128-CBC 登录加密、视频进度 `enc` 签名、HTML DOM 解析、HTTP 会话全部用 Python 标准库实现。
- **任务点覆盖**：视频、文档、阅读、章节测验、签到可分别开关；`--only-video` 一键只刷视频。
- **断点续跑**：已完成任务点与视频播放进度写入本地状态，中断后自动接续，不会重复提交。
- **后台常驻**：无窗口守护进程由菜单直接启动和停止，无需额外程序或安装脚本。
- **开箱可测**：33 项离线自检 + 39 项本地 mock 端到端测试，不需要真实账号或联网。
- **踩坑记录**：协议逆向笔记、风控实测、配置表、题库接入与疑难排查全部收在本文档。

## 环境要求

| 项目 | 要求 |
|---|---|
| Python | 3.8+，仅使用标准库，无需 `pip install` |
| 操作系统 | Windows 10/11（双击 `启动.bat` 打开中文菜单）；Linux / macOS 可用命令行 |
| 网络 | 运行时需能访问学习通相关域名 |

## 仓库结构

```text
chaoxing-kit/
├── 启动.bat                   Windows 唯一入口：双击打开中文菜单
├── menu.py                    中文交互式菜单（登录 / 看课 / 只刷视频 / 后台 / 签到等）
├── cx/                        核心包（仅标准库）
│   ├── __init__.py
│   ├── crypto.py              AES-128-CBC 登录加密 + 视频 enc 签名
│   ├── http.py                urllib + cookiejar 的会话层（解压 / 重试 / 限速）
│   ├── parse.py               html.parser 自建 DOM 与全部页面解析器
│   ├── api.py                 超星接口层（可覆盖域名，方便接 mock）
│   └── engine.py              刷课引擎：遍历、视频编排、答题、状态续跑
├── run.py                     CLI 入口（login / courses / study / daemon / bg-start / bg-stop / sign / test）
├── selftest.py                33 项离线自检（AES 官方向量 / enc / 解析）
├── test_mock.py               39 项本地 mock 端到端测试（含服务端侧 enc 校验）
├── probe.py                   联网探针：真实端点连通性与解析验证（不需要账号）
├── config.example.json        配置模板
├── answers.json               本地题库示例
├── icon-256.png               README 图标
├── CHANGELOG.md               版本更新记录
├── README.md
├── LICENSE                    MITNC-1.0 License
├── .gitignore
└── .gitattributes
```

> [!IMPORTANT]
> 程序运行时还会生成 `config.json`、`cookies.json`、`state.json`、`state.json.bak`、`logs/`、`debug/`、`daemon.pid`、`.testtmp/` 与 `__pycache__/`。
> 它们可能包含账号凭据、Cookie、学习记录或原始页面，**全部已被 `.gitignore` 忽略，不要提交或公开**。
> 如果不慎把 `cookies.json` 或 `config.json` 推到公开仓库，请立即修改密码，并在浏览器中退出所有学习通登录会话使旧 Cookie 失效。

---

## 一、快速开始

推荐从 [Releases](https://github.com/yyccjjrr/chaoxing-kit/releases/latest) 下载便携包并解压到任意目录；也可以下载源码 ZIP 或 `git clone`。Windows 用户无需敲命令，直接看下一节。

### A. 一键启动（Windows，推荐）

下载便携包或克隆仓库后，直接双击根目录的 **`启动.bat`** 即可。它是唯一的启动入口，会自动打开中文菜单：

1. 首次启动会自动从 `config.example.json` 生成 `config.json`，项目自身零第三方依赖。
2. 选 `2) 登录`，按提示输入学习通账号密码；登录成功后 Cookie 保存到本地 `cookies.json`。
3. 先选 `3) 查看课程`，再选 `4) 干跑一遍` 查看计划；确认后选 `5) 只刷视频` 或 `6) 按配置刷一轮`。
4. 需要挂后台时选 `7) 后台常驻`；停止后台选 `10) 停止后台`。前后台操作都在同一个菜单里完成。

| 菜单项 | 作用 |
|---|---|
| `1) 环境自检` | 运行离线自检 + 本地 mock 测试（不需要账号） |
| `2) 登录` | 账号密码登录，或读取已有 Cookie |
| `3) 查看课程` | 列出课程、章节与未完成任务点 |
| `4) 干跑一遍` | 只扫描不提交，先确认要处理的内容 |
| `5) 只刷视频` | 只完成视频任务点 |
| `6) 按配置刷一轮` | 按 `config.json` 里的开关运行 |
| `7) 后台常驻` / `10) 停止后台` | 无窗口后台运行与停止 |
| `8) 签到` | 只做签到 |
| `9) 打开配置文件` | 用记事本编辑 `config.json` |
| `11) 清空本地进度` | 以平台记录为准重新核对 |
| `0) 退出` | 关闭菜单 |

> `启动.bat` 会先寻找 `python`，找不到时自动尝试 `py -3`，并检查版本为 Python 3.8+。
> 新电脑只需提前安装 Python（安装时勾选 “Add python.exe to PATH”），其余依赖为零，也无需生成桌面快捷方式或运行 PowerShell 安装脚本。

### B. 命令行

```powershell
cd chaoxing-kit

# 0) 先自检，确认环境没问题（不联网，不需要账号）
python run.py test

# 1) 登录（账号密码会 AES 加密后提交，登录成功后 cookie 落到 cookies.json）
python run.py login

# 2) 看看有哪些课、哪些章节没做完
python run.py courses -d

# 3) 先干跑一遍，不出手，只看计划
python run.py study --dry-run

# 4) 只刷视频（跳过文档/阅读/测验/签到）
python run.py study --only-video

# 5) 后台无窗口常驻，每 30 分钟扫一轮
python run.py bg-start --interval 30 --only-video
python run.py bg-stop
```

> 命令行方式若没有 `config.json`，程序会使用内置默认值；想固定自己的配置，请先把 `config.example.json` 复制为 `config.json`
>（Windows：`copy config.example.json config.json`；Linux/macOS：`cp config.example.json config.json`）。
> 通过 `启动.bat` / `python menu.py` 启动时会自动生成该文件。
> 账号可以写在 `config.json` 的 `account` 里，也可以在 `login` 时交互输入。
> 所有相对路径（`state.json` / `cookies.json` / `logs/` / `answers.json` / `daemon.pid`）
> 都按**配置文件所在目录**解析，所以无论从哪个目录或后台进程启动，读写的都是同一份状态。

### C. Linux / macOS 后台

```bash
mkdir -p logs
nohup python3 run.py daemon --interval 30 >> logs/daemon.log 2>&1 &
# 或者 systemd：
# [Service]
# ExecStart=/usr/bin/python3 /opt/chaoxing-kit/run.py daemon --interval 30
# WorkingDirectory=/opt/chaoxing-kit
# Restart=always
```

---

## 二、协议逆向笔记

### 1. 登录（passport2.chaoxing.com）

网页端登录并不是明文提交。前端用 **AES-128-CBC**（key = iv = `u2oh6Vu^HWe4_AES`，
PKCS7 填充，输出 base64）分别加密账号和密码：

```
POST https://passport2.chaoxing.com/fanyalogin
fid=-1
uname=<base64(AES-CBC(账号))>
password=<base64(AES-CBC(密码))>
refer=https%3A%2F%2Fi.chaoxing.com
t=true&forbidotherlogin=0&validate=&doubleFactorLogin=0&independentId=0
```

响应 `{"status": true}` 即成功，cookie 会种下 `JSESSIONID / route / _uid / _d / vc3 / fid / uf`。

> **验证方式**：开发期用无效测试账号调用过一次真实登录接口，服务端返回的是业务层的账号/密码校验提示，
> 而不是「参数错误 / 解密失败」—— 说明密文已被正确解出并进入业务校验分支。这比单测更能证明报文格式正确。

登录态校验与用户信息：

```
GET https://sso.chaoxing.com/apis/login/userLogin4Uname.do   -> {"result":1,"msg":{"puid":...}}
GET https://passport2.chaoxing.com/mooc/accountManage        -> id="messageName" value="真实姓名"
```

`fid`（学校/机构 id）从 cookie 里取，视频接口会用到，取不到时用默认 `1024`。

### 2. 课程列表 / 课程文件夹

```
POST https://mooc2-ans.chaoxing.com/mooc2-ans/visit/courselistdata
     courseType=1 & courseFolderId=0 & query= & superstarClass=0
     Referer: https://mooc2-ans.chaoxing.com/mooc2-ans/visit/interaction?moocDomain=https://mooc1-1.chaoxing.com/mooc-ans
```

返回的是 HTML，课程卡片结构：

```html
<div class="course" id="..." info="..." roleid="...">
  <input class="clazzId" value="..."> <input class="courseId" value="...">
  <a href="...cpi=77&..."><span class="course-name" title="课程名"></span></a>
  <p class="margint10" title="学期"> <p class="color3" title="教师">
</div>
```

> `cpi` 在 `<a href>` 里，必须抠出来 —— 后面视频上报 URL 路径 `/a/{cpi}/{dtoken}` 要用。
> 未开放课程带 `a.not-open-tip`，要过滤。
> **坑**：`clazzId / courseId / knowledgeJobCount / bntHoverTips` 这些是 **class 名**，
> 而且同一页面里大小写不统一，匹配必须大小写不敏感。

二级目录（文件夹）在 `GET /mooc2-ans/visit/interaction` 的 `ul.file-list > li[fileid]` 里，
每个文件夹要用它的 `fileid` 当 `courseFolderId` 再请求一次课程列表。

### 3. 章节点

```
GET https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/studentcourse?courseid=&clazzid=&cpi=&ut=s
```

`div.chapter_unit` → `li` → `div#cur<数字>`（数字就是 `knowledgeid`）：

| 内容 | 位置 | 含义 |
|---|---|---|
| 章节名 | `a.clicktitle` | |
| 任务点数 | `input.knowledgeJobCount` 的 value | |
| 已完成 | `span.bntHoverTips` 文本含「已完成」 | 可跳过 |
| 需解锁 | `span.bntHoverTips` 文本含「解锁」 | 前置没做完，通常刷不动 |

### 4. 任务点卡片（mArg）—— 最关键的一步

```
GET https://mooc1.chaoxing.com/mooc-ans/knowledge/cards
    ?clazzid=&courseid=&knowledgeid=&ut=s&cpi=&v=2025-0424-1038-3&mooc2=1&num=0
```

页面里内嵌一段 JS：`var mArg = {...};`，这是**整个章节所有任务点的元数据**：

```json
{
  "defaults": {"ktoken":"...", "cpi":"...", "knowledgeid":"...", "qnenc":"...",
               "defenc":"...", "reportTimeInterval":60, "cardid":"..."},
  "attachments": [
    {"jobid":"job-xxx","type":"video","objectId":"...","mid":"...",
     "otherInfo":"nodeId_1234-rt_d","playTime":0,
     "property":{"name":"视频名","rt":"0.9"},
     "videoFaceCaptureEnc":"", "attDuration":"", "attDurationEnc":""},
    {"jobid":"job-yyy","type":"document","otherInfo":"nodeId_1234-a","jtoken":"..."},
    {"type":"read","jobid":"job-zzz","jtoken":"...","property":{"title":"阅读","read":false}},
    {"jobid":"work-www","type":"workid","enc":"...","property":{"name":"章节测验"}}
  ]
}
```

要点：

* 解析 `mArg` **不能**用 `re.search(r"mArg=\{(.*?)\};")`——任务点名字里可能有空格、换行、
  甚至花括号。本仓库用「引号感知的括号配平」扫描。
* **`mArg` 常常不是合法 JSON，而是 JS 对象字面量**：key 不加引号、带 `//` `/* */` 注释、
  单引号字符串、尾随逗号、`undefined`。直接 `json.loads` 会抛
  `JSONDecodeError: Expecting property name enclosed in double quotes`。
  解析器因此内置了 JS 字面量规范化（`_relax_js`），并且：
  - 从 `mArg=` 之后的每个 `{`、以及 `attachments:` 锚点向前回溯的多个 `{` 都作为候选起点；
  - 每个候选同时用「引号感知」和「裸括号计数」两种扫描；
  - **只认「结果里含 `attachments` / `defaults`」的候选**，避免命中 function 体或空对象。
* `num` 参数是分页用的，同一个章节可能要 `num=0,1,2...` 逐页取再合并；翻到底的页面是正常的空结果。
* `isPassed: true` 的任务点直接跳过。
* `otherInfo` 要 `split("&")[0]` 清洗（转码失败的视频会带上 `&courseId=...`，这种任务点上报必 403/报错，直接跳过）。
* 返回 HTML 里含「章节未开放」就整章跳过。
* **故障隔离**：单个章节解析失败只跳过本章，绝不拖垮整门课（早期版本会直接
  `课程处理异常，已跳过` 干掉 34 个章节）。

### 5. 视频进度上报与 `enc` 签名

**两步走**：先查元信息拿 `dtoken`，再上报进度。

```
① GET https://mooc1.chaoxing.com/ananas/status/{objectId}?k={fid}&flag=normal
   Referer: https://mooc1.chaoxing.com/ananas/modules/video/index.html?v=2025-0725-1842
   -> {"status":"success","dtoken":"...","duration":秒数,...}

② GET https://mooc1.chaoxing.com/mooc-ans/multimedia/log/a/{cpi}/{dtoken}
     ?clazzId=..&playingTime=..&duration=..&clipTime=0_{duration}&objectId=..
     &otherInfo=..&courseId=..&jobid=..&userid=..&isdrag=3&view=pc
     &enc={签名}&dtype=Video&rt=0.9&_t={毫秒时间戳}
   -> {"isPassed": true/false}
```

`enc` 是**纯 MD5，没有密钥、没有时间戳**，明文拼接固定为：

```
[{clazzId}][{userid}][{jobid}][{objectId}][{playingTime×1000}][d_yHJ!$pdA~5][{duration×1000}][0_{duration}]
```

```python
md5("[%s][%s][%s][%s][%d][d_yHJ!$pdA~5][%d][0_%d]" % (
      clazzId, userid, jobid, objectId, playingTime*1000, duration*1000, duration))
```

> 网上有版本把 `courseId` 拼在最前面，那是错的（超星没改过算法）；
> 真伪判断标准只有一个：**服务端返回 200 且 `isPassed` 会随 `playingTime` 变化**。
> 本仓库的 mock 测试就是在服务端侧用同一算法重算 `enc`，不一致直接返回 403。

其他字段：

* `playingTime` 是**累计已播秒数**（不是增量），`duration` 是视频总秒数。
* `isdrag`：`0` 正常播放、`1` 拖动。刷课普遍用 `isdrag=3`（服务端不按拖动判作弊）。
* `clipTime` 固定 `0_{duration}`（表示只看了 0~duration 这一段）。
* `rt`：正常播放是 `1`，`otherInfo` 里带 `-rt_d` 的要用 `0.9`（这两个值都试，403 就换另一个）。
* `dtype`：`Video`；视频取不到元信息时可退化成 `Audio` 再试一次。
* `attDuration / attDurationEnc / videoFaceCaptureEnc`：人脸/防拖拽相关的可选参数，有就原样带上。

**完成判定**：只有 `playingTime >= 有效时长` 时服务端才可能给 `isPassed: true`。

#### ⚠️ 2026 版反作弊实测（重要，别再踩）

对同一门课的两个视频做过完整实测，结论如下：

| 尝试 | 服务端行为 |
|---|---|
| 单次把 `playingTime` 直接跳到 `duration`（"秒过"） | HTTP 200，但 `isPassed: false`，且**服务端记录的 `playTime` 一动不动** → 请求被静默丢弃 |
| 小步跳（+5s / +600s，间隔 1.5s） | 同上，全部无效 |
| 递增爆发（+40s / 间隔 1.8s，33 次把 playTime 推到 100%） | **当场看着成功**：服务端 `playTime` 147s → 1306s（100%） |
| 上述爆发后等 2 分钟 | **服务端硬回滚清零**：`playTime` 1306s → **0s**（另一个视频 639s → 39s） |

**所以：加速上报 = 触发反作弊 = 进度清零，比不快进还糟。**

* 服务端按**墙钟时间**给进度封顶，并会异步回算、超额的直接抹掉。
* 唯一稳妥的做法是**按真实播放节奏上报**：增量 ≈ 墙钟流逝。本仓库因此把
  `speed` 默认设为 `1.0`、`report_interval` 设为 `[30,60]`，与真实播放器一致。
* 代价要说清楚：**1306 秒（21:46）的视频就是要 22 分钟**。20 个视频 ≈ 7 小时。
  这正是「后台刷课」的真实含义——挂在后台慢慢跑，不是几秒钟能解决的。
* `speed` 调到 1.5 以上风险自负；调到 8 那种，实测就是被清零。

**注意**：频繁调用上报接口会触发验证码，返回 **403**。本仓库对上报做了独立限速
（`video_log_rate_limit`，默认 1.2s），连续 403 超过 `max_forbidden` 次就保存进度、放弃该任务点，
去浏览器过一次验证码后重跑即可（进度会从 `state.json` 续上）。

### 6. 文档 / 阅读 / 测验

```
文档：GET https://mooc1.chaoxing.com/ananas/job/document
        ?jobid=&knowledgeid={otherInfo 里 nodeId_(.*?)- 抠出来}&courseid=&clazzid=&jtoken=&_dc={毫秒}

阅读：GET https://mooc1.chaoxing.com/ananas/job/readv2
        ?jobid=&knowledgeid=&jtoken=&courseid=&clazzid=

测验：① GET  https://mooc1.chaoxing.com/mooc-ans/api/work
              ?api=1&workId={jobid 去掉 work- 前缀}&jobid=&originJobId=&needRedirect=true
              &skipHeader=true&knowledgeid=&ktoken=&cpi=&ut=s&clazzId=&enc={附件里的 enc}&mooc2=1&courseid=
      ② POST https://mooc1.chaoxing.com/mooc-ans/work/addStudentWorkNew
              表单 = 页面上 form 里除 answer* 之外的所有 input + answer{题目id} + answertype{题目id}
              pyFlag=""   表示「提交」
              pyFlag="1"  表示「仅保存」（题库覆盖率不达标时用这个，避免交白卷）
```

题目结构：`div.singleQuesId[data=题目id]` → `div.TiMu[data=题型码]` → `div.Zy_TItle` 题干 →
`ul > li[aria-label=选项]`。题型码 `0=单选 1=多选 2=填空 3=判断 4=简答`。

答案格式：单选 `B`、多选 `ABD`（按字母排序）、判断 `true`/`false`、填空简答直接原文。

> **字体加密**：部分题目用自定义 woff 字体（页面里有 `style#cxSecretStyle`）把题干/选项的字形换掉，
> 复制出来的是错字。检测到就告警（本仓库不做字体反解，需要字体映射表时另配）。

### 7. 风控相关的三个观测点

| 观测点 | 现象 | 对应处理 |
|---|---|---|
| `multimedia/log` 403 | body 里含「验证码」 | 降速 + 放弃该任务点，人工过验证码后续跑 |
| `detect.chaoxing.com/api/monitor` | JSONP 打点，浏览器每次进章节都会发 | 本仓库在访问章节时同步发送心跳，伪装真人浏览 |
| `mooc-ans/mycourse/studentstudyAjax` | 记录「章节已访问」，计入章节学习次数 | 进章节前 touch 一次 |

### 8. 签到（可选）

```
列表：GET https://mobilelearn.chaoxing.com/v2/apis/active/student/activelist
        ?fid=&courseId=&classId=&_={毫秒}
预热：GET https://mobilelearn.chaoxing.com/newsign/preSign?courseId=&classId=&activePrimaryId=&general=1&...
签到：GET https://mobilelearn.chaoxing.com/pptSign/stuSignajax
        ?activeId=&uid=&clientip=&useragent=&latitude=&longitude=&appType=15&fid=&name=
```

`signType`：`0` 普通、`2` 二维码/拍照、`3` 手势、`4` 定位（需 `address`）、`5` 签到码（需 `signCode`）。
定位/手势/二维码类本质上要人工参数，配置里没给就只能记录跳过。

---

## 三、配置说明（config.json）

复制 `config.example.json` 为 `config.json`。命令行参数优先级更高。

| 键 | 默认 | 说明 |
|---|---|---|
| `account.username / password` | 空 | 账号密码；也可以只留 `cookies` |
| `account.cookies` | 空 | 直接贴浏览器 cookie（`_uid=..; _d=..; vc3=..; fid=..; uf=..`），或留空读 `cookies.json` |
| `study.speed` | 1.0 | 视频推进倍速。**实测 >1.5 会被服务端识别并硬回滚清零**，别乱调 |
| `study.video_mode` | `auto` | 目前只有一种策略：按真实节奏递增上报 |
| `study.report_interval` | `[30,60]` | 两次上报的墙钟间隔（秒），对齐真实播放器 |
| `study.max_step` | 75 | 单次上报最多推进多少秒（防止出现被丢弃的大跳） |
| `study.tail_attempts` / `tail_interval` | 6 / 5.0 | 报满后的补报次数与间隔（服务端可能异步判定） |
| `study.verify_card` | true | 结束后回读 mArg 的 `isPassed` 作为最终判定 |
| `study.isdrag` | 3 | 上报的 isdrag 值 |
| `study.max_forbidden` | 2 | 连续 403 多少次后放弃该任务点 |
| `study.do_video/document/read/work/sign` | true/true/true/true/false | 各类任务点开关 |
| `study.do_monitor` | true | 是否发送 detect 心跳 |
| `study.touch_chapter` | true | 是否 touch 章节（刷「章节学习次数」） |
| `study.work_submit_threshold` | 60 | 题库覆盖率 ≥ 该值才提交，否则只保存 |
| `study.course_include / course_exclude` | `[]` | 课程标题正则白/黑名单 |
| `study.chapter_skip_locked` | true | 跳过「需解锁」章节 |
| `study.dry_run` | false | 干跑：只扫描不写 |
| `study.rate_limit` | 0.5 | 任务点之间的间隔基准（秒，带随机抖动） |
| `study.video_log_rate_limit` | 1.2 | 两次进度上报之间的最小间隔 |
| `study.max_jobs_per_run` | 0 | 单轮最多处理多少任务点（0 不限，适合分批） |
| `answer_source.type` | `local-json` | `local-json` / `http` / `none`（纯随机） |
| `answer_source.path` | `answers.json` | 本地题库：`{"题干": "答案"}` |
| `answer_source.url / body_template / answer_field` | — | HTTP 题库接口 |
| `network.timeout/retries/verify/proxy` | 20/3/true/— | `verify:false` 跳过 TLS 校验，`proxy` 走代理 |

`state.json` 记录已完成任务点与视频续播位置：**中断后重跑自动跳过已完成的**，不会重复提交。
想从头再来一遍就删掉 `state.json`。

---

## 四、题库接入

1. **本地 JSON**（最简单）：`answers.json`

```json
{
  "函数在某点连续的定义是什么": "B",
  "下列哪些是连续函数的性质": "AB",
  "连续函数一定可导": "false"
}
```

键按题干归一化匹配（去掉空白、标点、题号前缀、大小写）。题干里的「1.」「（单选题）」会被自动剥掉。

2. **HTTP 题库**：任何提供「题干 → 答案」的服务都能接。

```json
"answer_source": {
  "type": "http",
  "url": "http://127.0.0.1:8000/api/search",
  "method": "POST",
  "token": "",
  "body_template": "{\"question\": \"{q}\", \"options\": \"{o}\", \"type\": \"{t}\"}",
  "answer_field": "data"
}
```

返回 `{"data": "B"}` 或 `{"answer":"B"}` 均可识别；返回的答案文本会自动映射成
`B` / `ABD` / `true|false` / 填空原文（包含「与选项文本模糊匹配」这一步）。

3. **不接题库**：`type: "none"`，单选/多选/判断随机选，覆盖率算 0，配合
   `work_submit_threshold` 就会**只保存不提交**，避免交白卷把平时分打掉。

---

## 五、测试

```powershell
python run.py test          # 全部：33 项离线自检 + 39 项 mock 端到端（共 72 项）
python run.py selftest      # 只跑离线（加密/解析）
python probe.py             # 联网探针：真实端点连通性 + 真实页面解析
```

* `selftest.py`（33 项）—— AES-128 用 **FIPS-197 官方向量**校验（`69c4e0d86a7b0430d8cdb78070b4c55a`），
  覆盖登录口令加解密往返、`enc` 明文串逐字段比对、课程/章节/卡片/测验页解析、脏 `mArg` 容错与字体加密识别。
* `test_mock.py`（39 项）—— 起一个本地 HTTP 服务模拟超星全部端点，跑完整 `Engine.run()`。
  **服务端侧会用同一算法重算 `enc`**，不一致直接 403，从而证明签名真的对。
  覆盖：账号解密登录、快进/拟真视频路径、文档/阅读/测验提交与仅保存、连续 403 放弃、断点续跑、
  `ignore_state` 强制重新核对、dry-run 不发写请求且不写 state、章节未开放容错、脏 `mArg` 正常解析、截断页面只跳过本章。

> 测试产物（`.testtmp/`、临时日志、`__pycache__/`）均已被 `.gitignore` 忽略，可随时删除。

---

## 六、疑难排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `课程处理异常，已跳过：JSONDecodeError` | `mArg` 是 JS 字面量而非合法 JSON | 已修（`_relax_js` 容错解析），直接重跑 |
| `任务点数据解析失败，跳过本章` | 该章节页面被截断/结构真坏了 | 原始页面已存到 `debug/cards-*-num0-*.html`，把它发出来即可精确定位；其它章节不受影响 |
| 视频进度一直不涨、`playTime` 回到 0 | 上报节奏太快，被反作弊回滚 | 把 `speed` 调回 `1.0`、`report_interval` 调大到 `[30,60]`，让节奏贴近真实播放 |
| 视频进度已 100% 但不算完成 | 服务端异步判定，或该任务点还有别的门槛 | 引擎会继续补报 + 回读服务端卡片；隔几分钟重跑一次 |
| `state.json` 里一堆"已完成"但平台没完成 | 早期版本的 `--dry-run` 会写 state（已修） | `python run.py reset-state` 清空后重跑 |
| `进度上报被拦截(403，通常需要过验证码)` | 触发风控 | 调大 `report_interval`；去浏览器过一次验证码后重跑，进度会从服务端值续上 |
| 章节一直卡在「未解锁」 | 前置章节/测验没做完 | 先把前置的做完再跑；或把 `chapter_skip_locked` 设为 `false` 看报错 |
| 测验覆盖率永远 0% | 题库没命中，或题干被字体加密 | 看日志里的 `[题库]` 行；命中不了就往 `answers.json` 里补 |
| 全部课程都 0 任务点 | cookie 过期被重定向到登录页 | `python run.py login` 重新登录 |
| 想看某次到底发了什么 | — | 把 `network.dump_all` 设为 `true`，所有原始响应会落盘到 `debug/` |

`debug/` 里的文件只是排查用的原始 HTML，可随时整个删掉。

---

## 七、已知限制

* **人脸识别 / 直播 / 手势签到 / 二维码签到 / 定位签到**：需要摄像头或人工参数，不碰（会记进日志）。
* **字体加密题目**：只做检测告警，不做 woff 字形反解，题库匹配可能失准。
* **滑块验证码 / 登录短信验证**：登录阶段遇到会明确报错，建议改用 `cookies` 方式。
* **进度上报 403**：属服务端风控，无法绕过，只能降速 + 人工过验证码 + 续跑。
* 「课程学习次数」「讨论区活跃度」这类平台指标，`touch_chapter` 只能刷到「章节访问」层级。

---

## 八、参考实现

* <https://github.com/Samueli924/chaoxing> —— 协议实现参考（`get_enc` 算法来源之一）
* <https://github.com/tooplick/nekro_chaoxing_study> —— 异步版实现，接口字段处理参考
* <https://github.com/pang-qin/chaoxing-toolkit> —— 带题库后台与前端界面
* <https://yuuki.cool/posts/xvexitong/> —— 学习通 App 逆向笔记

以上项目仅作为协议资料与致谢列出，本仓库未打包其源代码；如需复用请遵守各项目各自的许可。

---

## 九、许可证

本项目采用 [MIT + NO CLAUDE License（MITNC-1.0）](LICENSE) 发布，许可证全文见 [LICENSE](LICENSE)。

MITNC-1.0 是基于 MIT 修改的 source-available（源码可得）许可证：除 Anthropic, PBC 及其关联方等“Excluded Party”外，其他用户仍可使用、修改、分发和销售本项目；再分发时须保留原始版权与许可声明以及第 2 条（NO CLAUDE EXCLUSION）。该许可证并非 OSI 认可的开源许可证。许可证原文与说明见 [the-shop/mitnc](https://github.com/the-shop/mitnc)。
