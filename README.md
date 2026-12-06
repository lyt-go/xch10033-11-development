# 土壤污染详查数据系统

环境工程师、采样员和数据分析师共同管理农用地和建设用地土壤污染详查，记录样品检测结果和风险分级，核验修复效果后按地块编制污染管控方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 地块登记 | `plot_register` | 地块档案 | 地块编号、地块位置、地块类型 |
| 采样布点 | `sample_point` | 采样点位 | 关联地块、点位编号、经纬度 |
| 样品流转 | `sample_dispatch` | 流转档案 | 采样点位、样品编号、样品类型 |
| 检测结果 | `detect_result` | 检测报告 | 样品编号、检测项目、分析方法 |
| 风险分级 | `risk_grade` | 分级结果 | 关联地块、污染物种类、污染程度 |
| 修复方案 | `remedy_plan` | 方案文档 | 关联地块、修复目标、修复技术 |
| 修复进展 | `remedy_progress` | 实施记录 | 关联方案、施工阶段、完成进度 |
| 效果评估 | `effect_assess` | 评估报告 | 关联方案、评估指标、修复前值 |
| 管控措施 | `control_measure` | 管控档案 | 关联地块、管控类型、管控范围 |
| 监测井管理 | `monitor_well` | 监测井档案 | 井位编号、关联地块、井深 |
| 地下水检测 | `groundwater_test` | 地下水数据 | 关联监测井、检测项目、检出值 |
| 农用地安全 | `agriculture_safe` | 安全利用 | 关联地块、农作物、超标元素 |
| 技术评审 | `tech_review` | 评审档案 | 评审项目、评审专家、评审意见 |
| 企业监管 | `enterprise_super` | 监管档案 | 企业名称、所属行业、监管地块 |
| 信息公开 | `public_disclose` | 公开档案 | 公开事项、公开内容、公开渠道 |
| 数据汇总 | `data_summary` | 汇总报表 | 汇总范围、时间周期、详查地块 |
| 质量控制 | `quality_control` | 质控记录 | 质控项目、质控措施、平行样 |
| 技术培训 | `training_record` | 培训记录 | 培训主题、培训对象、培训讲师 |

## 事实核准联与公开答复工作流

针对“企业现场检查 → 可公开事实核准 → 信息公开答复”增加了独立领域工作流：
`backend/app/disclosure/`（存储、种子场景、领域服务）与 `backend/app/routers/disclosure.py`（HTTP 适配）。
前端新增“核准联答复演练”页面，路由为 `/disclosure-workflow`。

标准交接场景固定为反馈号 `FB-2026-1206-001`：

- 本案地块为 `PLOT-002`；检查负责人 `inspection-leader-he`（何永强）已形成核准联
  `AP-20261201-01`（旧检查事实）和 `AP-20261205-02`（乙区交接后的新增复核事实）。
- 甲稿 `R-FB20261206-01-JIA` 依据旧核准联进入公众投递队列 `D-FB20261206-01-JIA`。
- 乙稿 `R-FB20261206-02-YI` 同时包含新旧核准事实，状态为可用待提交。
- 协办人 `coorganizer-zhou`（周敏）只被授权核查 `PLOT-002`；`PLOT-004` 的内部检查笔录
  `EV-PLOT004-TRANSCRIPT-20260920` 和群众联系方式 `EV-PLOT004-CONTACT-20260910`
  既不能被该协办人读取，也不能进入核准联或公开答复。

### 权限与状态不变量

- 只有 `inspection_leader`（检查负责人）可以创建/核准事实核准联；核准联只接受反馈地块内、
  `public_eligible=true` 的证据片段，服务端保存摘录、核准人和核准时间快照。
- `coorganizer` 调用证据查询时按 `assigned_plot_numbers` 过滤；请求未分配地块返回 `403`。
- 公开送达在同一事务内校验并核销答复引用的全部核准联，避免“已发送但未核销”。
- 每个反馈号至多有一份已被公众接收的 `kind=first` 首次答复。
- 队列中的旧投递可由公众入口撤销，返回 `revocation` 与下一步办理动作；已生成公众接收记录的
  投递不可撤销，返回 `DELIVERY_ALREADY_RECEIVED` 和补正路径。
- 甲稿先送达时，甲稿是唯一首次答复；乙的新事实通过
  `POST /api/disclosure/feedback-cases/{feedback_number}/corrections` 按原反馈号形成补正，
  再提交、投递。调案只更新案件当前承办人/区域，不回写旧答复的作者、正文、核准摘录和核准人。
- `continue`、`revoke`、`submit`、`deliver`、`corrections` 的成功/失败响应都携带
  `continuation` 或 `details.next_action`，使乙可以按原反馈号继续办理。

### 主要 HTTP 接口

所有接口前缀为 `/api/disclosure`；办理主体可放在 JSON 的 `actor_id`、`actor`、
查询参数 `actor_id`，或请求头 `X-Actor-Id`。也接受 `jia`/`甲`、`yi`/`乙`、
`zhou`/`协办人`、`leader`/`检查负责人`、`gateway`/`公众入口` 等别名。

| 方法与路径 | 作用 |
| --- | --- |
| `POST /scenario/reset` | 重置为上述标准交接场景 |
| `GET /actors` | 查询办理主体及地块授权 |
| `GET /evidence?actor_id=...&plot_number=...` | 按角色和地块核查证据字段 |
| `GET /approval-slips?feedback_number=...` | 查询事实核准联及快照 |
| `POST /approval-slips` | 检查负责人选择证据片段创建核准联 |
| `GET /feedback-cases/{fb}` | 按原反馈号查询案件、稿件、投递、撤销、收件和时间线 |
| `POST /feedback-cases/{fb}/continue` | 乙按原反馈号提交继续办理/调案接手 |
| `POST /feedback-cases/{fb}/corrections` | 为已送达首次答复登记同号补正 |
| `POST /replies/{reply_id}/submit` | 稿件进入待投递队列 |
| `POST /deliveries/{delivery_id}/deliver` | 公众入口接收投递并核销核准联 |
| `POST /deliveries/{delivery_id}/revoke` | 公众入口拒收未送达旧投递并回传撤销结果 |
| `GET /public-inbox?feedback_number=...` | 查询公众实际接收的首次答复和补正 |
| `GET /invariants` | 核对唯一首次答复、敏感材料隔离和快照完整性 |

### 自动核对两条时序

```bash
cd backend
.venv/bin/python -m unittest tests.test_disclosure_workflow -v

# 启动一个使用临时数据库的后端
WORKBENCH_DB=/tmp/dw-verify.sqlite3 .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8011

# 另一个终端运行真实 HTTP 双分支核对（脚本会先 reset）
VERIFY_BASE_URL=http://127.0.0.1:8011 .venv/bin/python scripts/verify_http_workflow.py
```

HTTP 核对会分别验证：先撤销甲稿时，乙稿携带新旧事实成为唯一首次答复；先送达甲稿时，
撤销被拒绝，乙的新增事实以同一反馈号补正送达；两种时序下公众都只接到一次首次答复，
且 `PLOT-004` 的内部笔录和联系方式均不出现。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
