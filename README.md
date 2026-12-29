# Brand Intake V3 · 品牌资料问答

本机网页先填写名称、行业、地址，经营介绍选填。模型结合行业和回答，自主安排主营产品、品牌特点、特点详情、客单价、客户类型和品牌定位六项问题，每题可点选、自填或跳过。预览页展示九项资料，进入「编辑全部资料」后可修改、删除和补齐空白项。

## 启动

在当前项目目录双击 启动网页版.cmd，默认 http://127.0.0.1:8765/ 。亦可执行：

```powershell
.\.venv\Scripts\python.exe -m brand_intake.web --open
.\.venv\Scripts\python.exe -m brand_intake.web --model api --open
.\.venv\Scripts\python.exe -m brand_intake.web --model manual --open
```

auto 优先当前项目的 .local-model，可用 --model-dir 指向已有本机模型目录。模型启动失败时 auto 进入手动模式，明确指定 local 或 api 失败时提示错误。云模型使用本项目 .env 中 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL。详情见旧版 [README-v2.md](README-v2.md)。

资料保存在 data/web。选择和自定义回答直接保存为已确认资料，多个选项保留独立记录并在预览中合并显示。跳过的项目可在编辑页补填。模型返回重复题或格式有误时自动重新生成。全部回答或跳过后直接展示预览。

## 测试与验收

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --check brand_intake/static/app.js
.\.venv\Scripts\python.exe -m tests.browser_v3_smoke
.\.venv\Scripts\python.exe -m brand_intake.local cards --live --holdout --output outputs/v3-run-new
```

检查 [V3交付报告.md](V3交付报告.md) 和 outputs/v3-delivery。模型评测是虚构商家模拟，保留真实原始响应。未验证真人填写效率与 GEO 写作质量。旧版方案和报告仍保留。

高德门店搜索使用 AMAP_WEB_SERVICE_KEY。网页交互地图另外使用 AMAP_JS_KEY 和 AMAP_JS_SECURITY_CODE，安全密钥仅在本机后端代理中使用。
