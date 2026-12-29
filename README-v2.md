# Brand Intake 2.0 · 品牌资料填写网页

填好名称、行业和地址，就能从第一个问题开始。业务介绍可以留给问答整理。查看[本轮实测报告](V2实测报告.md)、[逐轮对照](outputs/v2/walkthrough.md)和[填写方案](PLAN.md)。

独立的本机网页，不依赖 GEO、数据库或登录。保留[上一版试用报告](试用报告.md)、[第一版网页记录](网页体验报告.md)和[早期命令行验收报告](验收报告.md)。

## 在这台电脑上开始

双击 **启动网页版.cmd**，等待浏览器打开 [本机网页](http://127.0.0.1:8765/)。再次双击可打开正在运行的网页。双击 **停止网页版.cmd** 可以停止服务和它启动的本机模型。关闭浏览器标签页会保留后台服务。

1. 填公司或品牌名称、所属行业、公司地址，联系方式选填。行业能展开两级分类，也可以直接输入自己的叫法。地址手填即可。有未填项时可点「稍后再填」。如果打开的是以前的档案，点「我的档案 → 新建品牌」体验新流程。
2. 点「下一步」。首问只使用行业，选项默认不选。可点选、加一句、完全自填或跳过。一次回答里可以提到多个项目。助手根据已有资料决定要不要再问。点「先看整理结果」可以直接结束或稍后返回问答。
3. 核对页按业务分组。点开具体资料可查看原话、修改归属、记录条件或移除。点具体业务的「补充」可直接输入，也能请助手围绕这项业务提问。基础信息可单独修改。
4. 「确认保存」默认不增加写作许可。普通候选可能预选，请取消不合适的条目。转述、修订等需单独勾选，待澄清内容先改正再确认。勾选写作许可后，按钮会变成「确认并用于写作」，范围包括品牌名称、行业、勾选的条目及相关业务名。已保存的内容可在「逐条核对」另行授权。详细地址、联系方式需在「编辑基本信息」单独授权。
5. 「预览与导出」可以下载 JSON。给单篇文章准备资料时，优先选择具体业务和品牌通用信息。内部完整档案包含原话、私密信息和历史，只供内部保管。

访谈规则由[问题调度与校验](brand_intake/interview.py)、[行业首问](brand_intake/prompts/opening.md)、[两项业务](brand_intake/prompts/detail.md)、[类型归属](brand_intake/prompts/variant.md)和[其他追问](brand_intake/prompts/interview.md)共同执行。[资料提取](brand_intake/prompts/intake_rows.md)和[原话与归属检查](brand_intake/guards.py)单独处理。商家明确点选、上下文唯一时，程序可直接关联原话。模型输出校验失败最多修复一次，仍不可靠时保留原话或结束提问。

如需门店搜索，在项目根目录的 `.env` 设置 `AMAP_WEB_SERVICE_KEY` 为高德 Web 服务 Key，随后重启。主动搜索时关键词发给高德，选定候选会保存门店及坐标等内部信息。手动改动地址会解除原门店绑定。地址和联系方式请填在专门的基础信息栏，避免夹在将发给模型的业务描述中。

网页运行命令如下。换模式前先关闭原服务。新电脑请先按[从源码安装](#从源码安装)准备依赖。

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.web --open
.\.venv\Scripts\python.exe -m brand_intake.web --stop
~~~

- 默认 auto 优先使用项目内的 .local-model，其次使用[项目配置的模型服务](#自行配置模型服务)。没有可用配置则显示手动模式。明确指定 local 或 api 后若配置不完整会报错。本机模式加载失败不会切换到外部服务。
- 使用外部服务时，在本项目 .env 填写 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL，建议先试 LLM_PROTOCOL=rows。运行下方第一条命令。商家发送的原话、模型提问和必要上下文会发给配置的服务。不要在经营描述中写入敏感信息。单独填写的联系方式会从模型上下文剔除。
- 第二条命令可在没有模型的机器上使用手动编辑。第三条使用本机模型。默认由 llama.cpp 选择 GPU 层数，显存紧张时可设置环境变量 BRAND_GPU_LAYERS，例如 14。

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.web --model api --open
.\.venv\Scripts\python.exe -m brand_intake.web --model manual --open
.\.venv\Scripts\python.exe -m brand_intake.web --model local --open
~~~

网页默认只监听 127.0.0.1。使用 --port 和 --data-dir 可指定其他端口和目录，停止命令也需指定相同参数。网页档案单独保存在 data/web/sessions，草稿和上次问题保存在当前浏览器。均为本机明文。删除资料会使它退出当前档案和写作导出，内部历史仍可追溯。不要在多人共用的设备上保存敏感内容。此版本不用于公网服务。

## 仍可使用命令行

在 brand-intake 文件夹中双击 **启动本机版.cmd**，或打开 PowerShell 运行下面一行。

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.local
~~~

可以试着描述两项业务、各自的条件，再纠正其中一项。看到候选时对照屏幕上的原话。**直接输入条目前的数字**打开操作菜单，或输入 /help 查看命令。按回车可以取消菜单操作。澄清可以跳过，任何时候都可以保存退出。

- 先确认业务，再确认该业务的资料。确认属实后仍然是未授权。只有再次选择允许公开，这项资料和它的业务名称才会进入公开资料包。
- 想暂时停下时输入 /quit。返回后用下面第一条命令查看会话，把第二条中的 s_示例 换成实际会话 ID。
- 本机模式临时启动只监听本机回环地址的 llama.cpp。每次生成新访问口令，正常退出后关闭推理进程。启动失败会报错，不会切换到云端。

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.local --list
.\.venv\Scripts\python.exe -m brand_intake.local --session s_示例
~~~

## 从源码安装

使用 Python 3.11 或更高版本。以下命令都在含 pyproject.toml 的项目根目录中运行，不需要激活脚本。若电脑只有 python 命令，可用 python 替换首行的 py。

~~~powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pip check
~~~

源码压缩包不包含运行库、模型、虚拟环境和私人会话。可选择下列任一用法。

### 直接编辑

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.cli
~~~

无须密钥。以下为一次全新空会话的手动示范。最后只会公开第一项业务的费用，第二项仍为内部资料。

~~~text
/business 清洗
/business 加固
/add 1 费用 每次 50 元
/add 2 费用 按材料核价
/confirm all
/public 3
/private 4
/export 1
/quit
~~~

### 本机自然语言整理

Windows 验收环境使用 [llama.cpp b13717 的 Windows Vulkan x64 包](https://github.com/ggml-org/llama.cpp/releases/tag/b13717) 和 [Qwen3.5-4B 的 Q5_K_M 权重](https://modelscope.cn/models/unsloth/Qwen3.5-4B-GGUF/files)。在项目根目录新建 .local-model，将运行包解压到其中，保证 llama-server.exe、配套 DLL 和唯一一个 .gguf 文件直接位于该目录。需要兼容的 Microsoft Visual C++ x64 运行库及可用的内存或显存。已在本机准备好的版本不需要再下载。

执行第一节的 brand_intake.local 命令。模型文件名去掉 .gguf 后作为模型名。启动参数和超时见 [local.py](brand_intake/local.py)。其他权重或推理引擎版本需要重新验证兼容性和整理质量。

### 自行配置模型服务

将 .env.example 复制为当前项目的 .env，只在自己的电脑上填写。使用支持 Chat Completions 及 JSON 对象响应的接口。外部地址要求 HTTPS，本机回环地址可用 HTTP。请先了解服务提供方的数据处理方式。

| 配置项 | 用途 |
| --- | --- |
| LLM_BASE_URL | 服务基地址，按服务商说明保留所需版本路径，例如 https://example.invalid/v1 |
| LLM_API_KEY | 访问密钥，请勿发到聊天或提交到仓库 |
| LLM_MODEL | 服务方提供的模型名称 |
| LLM_TIMEOUT | 单次请求超时秒数，默认 90 |
| LLM_PROTOCOL | delta 使用完整增量格式，rows 按事实逐条提取后由程序转换成相同的增量。已测试的本机启动器固定使用 rows |

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.cli
~~~

配置只来自当前目录的 .env 和当前进程的显式环境变量，环境变量优先。自然语言原文和整理所需的上下文会发送给所选服务，已标为内部的事实会从后续档案摘要中过滤。**对外写作许可不等同于同意把原话发送给服务商**。涉及敏感材料时请用本机模型或手动操作。缺少配置时自然语言输入保留原文并提示失败，仍可执行手动命令。

## 核对、修改和导出

序号在当前窗口内有效，也可以使用稳定 ID。多条操作用空格分隔。命令中的 brand 表示品牌通用。

| 目的 | 输入示例与效果 |
| --- | --- |
| 查看 | /show 刷新档案，/why 3 查看原话和版本，/history 查看内部原文及操作 |
| 讲述 | 直接输入原话。/for 1 原话 限定业务。纯数字或以斜杠开头时用 /say 原话 |
| 品牌 | /brand 名称，/brand-public 允许公开品牌名，/brand-private 撤回 |
| 业务 | /business 名称，/rename 1 新名称。改名后需重新授权该业务下的资料 |
| 确认 | /confirm 1 2 逐项确认，/confirm all 跳过有歧义、修订和需单独核对的候选 |
| 增补 | /add brand 接待方式 预约到店，/add 1 费用 另议 |
| 修订 | /edit 3 每次60元，/move 3 2 改归属，/label 3 工费，/kind 3 通常做法 |
| 条件 | /qual 3 {"条件":"到店办理"} 替换全部限定，空对象清空 |
| 拒绝及删除 | /reject 3 拒绝候选，/delete 3 从当前资料移除，内部历史仍保留 |
| 使用许可 | /public 3 4 允许公开，/private 3 仅内部，/unknown 3 撤回公开决定 |
| 导出 | /export 仅品牌通用，/export 1 按业务及品牌通用，/export 1 2 多选，/export * 全部已授权内容 |
| 内部档案 | /export internal 包含全部输入、私密资料、候选和历史，请勿交给公开写作流程 |
| 暂停及恢复 | /skip 跳过，/quit 保存并退出，/retry u_实际输入ID 重试失败输入 |

- 有歧义的候选请补充原话，或直接指定正确归属、内容和条件。涉及修订时，以新生成的条目号继续操作。旧值在修订期间暂停导出。拒绝修订后也不会自动恢复旧值的公开许可。
- 每次自然语言处理最多发出一次正常请求和一次修复重试。无效结果整轮放弃，保留原文和失败原因。连续重复同一范围的已处理原话会跳过模型。不同措辞是否同义仍要核对。
- 默认会话在 data/sessions，导出在 data/exports，可用 --data-dir 指定其他根目录。恢复时使用同一根目录。文件是本机明文 JSON，请保管好。撤回仅影响此后的导出，已保存的旧资料包不会自动失效。

## 运行验证

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m tests.test_scenarios
.\.venv\Scripts\python.exe -m brand_intake.schema_export
~~~

以上三项分别运行离线测试、回放虚构的预制响应、从 Python 类生成 [结构契约](schemas)。它们都不会调用真实模型。

下列两行分别使用本机权重和自行配置的接口，只需选用一种。使用外部服务可能产生费用。每次使用新的输出目录，避免覆盖历史记录。

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.local eval --live --max-calls 24 --output outputs/recheck-local
.\.venv\Scripts\python.exe -m brand_intake.eval --live --max-calls 24 --output outputs/recheck-api
~~~

可增加 --cases B,C 只复测两组。默认四个案例共 12 轮，输入和核对标准见 [cases.json](tests/fixtures/cases.json)。另有一组 [加测案例](tests/fixtures/extra.json)。模型接收本轮原话、带编号的原文、当前档案和通用整理指引，不接收评分标准或离线回复。验收脚本只为虚构数据模拟确认及授权。查看原始回复、修订前后快照和分业务导出，对照每个检查项评估真实含义。completed 仅说明脚本执行完毕。

复现交付时的五组验收，或仅检查保存的原始记录，请分别执行下列命令。第二行不调用模型。

~~~powershell
.\.venv\Scripts\python.exe -m brand_intake.local eval --live --cases A,B,C,D,E --max-calls 32 --output outputs/new-run
.\.venv\Scripts\python.exe -m tests.audit_live outputs/acceptance/run17
~~~

本机使用[逐条提取提示词](brand_intake/prompts/rows.md)。若澄清问题含内部编号，最多使用同一轮的第二次调用[重新表述问题](brand_intake/prompts/clarify.md)。这次调用不能改动候选事实。

## 供开发者使用

以下示例直接调用 [Engine](brand_intake/engine.py)，不需要模型。

~~~python
from brand_intake.engine import Engine

engine = Engine("data")
p = engine.create_session()
p = engine.add_business(p.id, "清洗")
scope = p.businesses[-1].id
p = engine.add_fact(p.id, scope, "费用", "每次 50 元")
key = p.facts[-1].id
p = engine.review(p.id, [{"action": "confirm", "id": key}], expected=p)
p = engine.review(p.id, [{"action": "public", "id": key}], expected=p)
pack = engine.export_profile(p.id, scope=scope)
~~~

自然语言入口为 ingest，读取与恢复分别使用 get_profile 和 resume。完整内部档案使用 export_profile(p.id, purpose="internal")。公开资料以 scope、事实 ID、kind、qualifiers 和 source_ids 表示归属、性质、限定和引用。顾客实际提问存放在 questions，模型建议不会导出。后续接入方应保留业务范围及条件，避免按同名标签覆盖。

[网页入口](brand_intake/web.py)、[网页操作](brand_intake/workspace.py)、[引导逻辑](brand_intake/interview.py)、[数据模型](brand_intake/schemas.py)、[确认规则](brand_intake/review.py)、[导出规则](brand_intake/export.py)、[命令行测试入口](brand_intake/eval.py) 和 [原执行稿](PLAN-v1.md) 均独立保存。本期不含文件导入或 GEO 接入。
