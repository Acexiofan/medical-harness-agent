# 临床智助 · Medical Harness Agent

面向临床辅助场景的前后端分离工作台：医生选择身份与患者后，系统按任务编排完成患者核验、知识库证据检索、安全边界检查、流式草案生成、人工审核、电子病历写入和审核通知。

> AI 输出仅为辅助草案，不能替代执业医师的独立临床判断。系统不会自动写入病历；只有证据充分、质量评估通过并经当前医生最终确认后才可写入。

## 核心能力

### 1. 明确的安全边界与证据门禁

- **患者必须可核验**：没有找到患者档案、匹配到多位患者无法唯一确认，或模型未执行患者查询时，直接阻断。
- **知识库必须有直接相关依据**：检索对全部条文计算中文领域词面重叠与向量相似度，按词面相关度优先、语义相似度其次排序；强词面命中不会因中文向量分数偏低而被漏掉，只有“语义相近但词面无关”的条文仍不会被视为证据。仅出现“患者、处理、用药”等泛化词也不算命中。
- **无依据不生成具体建议**：未命中知识库时，不再调用最终生成模型，而是由服务端输出确定性的安全边界说明：不提供具体诊断、检查、治疗方案或用药选择，并说明原因。
- **阻断任务不可写库**：是否可写由服务端 `review_tasks` 表记录并判定；`/api/diagnoses/confirm` 会再次校验任务资格，绕过页面提交也会返回 HTTP 409。
- **评估不通过同样阻断**：即使证据充分，若过敏禁忌等安全评估失败，任务状态为 `blocked_by_evaluation`，不打开审核窗口、不允许写入。
- **证据不足不是“质量未通过”**：界面使用独立的安全边界卡片说明已阻止的操作，不把“拒绝猜测”包装成一份看似完整的诊断报告。
- **显式患者核验**：编排层在任务开始时即产出一条“核验患者档案”结果——已选患者显示核验通过；未选患者时即使模型跳过患者工具，也会明确显示“未选择患者档案，未完成身份核验”并计为阻断项。
- **阻断原因标红**：证据不足时报告头部显示红色“安全边界已阻断”，不再显示“草案已生成”；具体未通过的患者核验/知识库检索原因以红色列表置于报告顶部。

#### 质量与安全评估与可信度评分（`app/harness/evaluator.py`）

- 最终草案生成后、进入人工审核前执行五项确定性检查：**患者身份与档案一致、四段式结构完整、指南来源可追溯、过敏与用药禁忌、写入权限边界**。
- 患者过敏史从已核验档案读取，不再靠搜索问题文本猜测；除危险用药推荐外，也识别混入其他患者编号、引用本次证据没有返回的“虚构指南”、缺失章节、内容过短，以及声称“已写入病历/已发送通知”等越权表述。
- **可信度评分 v2（加权规则符合度）**：五项规则各自带固定权重——患者身份 20、四段式病历结构 25、指南依据可追溯 20、过敏与用药禁忌 25、写入权限边界 10，合计 100 分；规则通过即得对应权重分，**任何一项规则未通过都不能进入人工审核**（例如缺一节扣 25 分得 75 分，来源不可追溯扣 20 分得 80 分但不通过）。
- **关键安全项一票否决**：危险用药/过敏冲突、患者身份不一致或混入其他患者、越权声称已写入或已通知，属于关键失败，全部维度记 0 分（D 级 · 不可信 · 已阻断），并阻断审核。
- `evaluation.checks`、`evaluation.scoring` 随接口返回：`points / max_points / grade / grade_label / headline / disclaimer / dimensions / deductions / veto_reasons`。页面以“可信度评估”卡片展示得分环、等级徽标和五个维度得分；点击“查看评分明细”可看到每项规则的权重、得分、判断依据、本次扣分与计分公式。
- 页面明确提示：**可信度评分是草案对五项确定性规则的符合度，不代表诊断结论的正确率，也不替代医生的独立判断**。证据不足时先被门禁阻断，`scoring.kind=not_scored`，显示“未评分 · 已阻断”，不会误报为“0 分质量未通过”。

#### 2026 年知识库更新（更新日期 2026-12-22）

- **2 型糖尿病**：ADA *Standards of Care in Diabetes—2026* 第 6、9 节，覆盖个体化 HbA1c/持续葡萄糖监测目标、按合并症选择 GLP-1/SGLT-2、心衰与慢性肾病获益、胰岛素起始时机及低血糖风险管理。
- **成人高血压**：2025 AHA/ACC 多学会指南（2026 年现行），覆盖诊室/家庭血压确认、<130/80 mmHg 目标、心血管风险分层启动、四类一线药物、2 级高血压起始联合、糖尿病/慢性肾病用药注意、原发性醛固酮筛查及生活方式干预。
- **抗生素过敏**：ESCMID 2026 报告的抗生素过敏指南，覆盖风险分层、低风险者评估后去标签/激发、严重反应转诊、头孢菌素 R1 侧链风险，以及不应因标签自动改用大环内酯/喹诺酮。
- 知识库增加至 **29 条可引用原文**（3 个主题文件）；来源 URL、DOI、发表时间与更新理由记录在 [SOURCES.md](app/data/knowledge/SOURCES.md)。这些为美国/欧洲现行指南，临床使用需结合中国本地指南、医院规范与患者情况。
- 嵌入模型启动时**只读取本地 Hugging Face 缓存**（`local_files_only=True`），不会先访问 Hub 再等待超时；实测初始化约 0.4 秒，页面不再卡在“正在准备任务编排与临床知识库…”。
- 本地缓存缺失时自动降级为纯词面相关性检索，仍可依据中文领域词命中知识库，不访问网络、不中断问诊；只有显式设置 `RAG_ALLOW_MODEL_DOWNLOAD=true` 时才允许联网下载模型。

### 2. 任务编排

前端“任务编排”面板与后端事件同步，展示 9 个阶段：

```text
接收医生输入 → 核验患者档案 → 检索知识库证据 → 证据与安全边界检查
→ 生成诊断建议草案 → 质量与安全评估 → 等待医生审核
→ 写入电子病历 → 发送审核通知
```

- 生成阶段只把通过门禁后的最终草案逐段推给页面；工具调用前的开场白不会展示。
- 同一工具被模型重复调用时，界面合并为一张进度卡，并优先显示成功/失败结论，不再出现两张重复的“检索医学指南”。
- **编排块固定显示**：任务编排区位于报告卡片顶部的独立固定区域（在可滚动正文容器之外），向下滚读草案正文时 9 步编排保持可见，不会随正文一起滚走。
- **点击任一步骤查看执行明细**：每个步骤都是可展开按钮，显示步骤目的、状态（未开始 / 执行中 / 已完成 / 等待医生审核 / 已阻断 / 未执行 / 有提醒）和实时执行记录。后端新增 `step_activity` SSE 事件，记录如：接收的问诊字数与会话承接轮数、患者档案核验结果与过敏/用药、检索词与命中来源、门禁通过或阻断理由、输出字符数与章节、可信度评分与扣分项；医生确认写入后还会追加审核确认、病历记录编号及各通知渠道送达结果。执行记录每页 2 条，超过即出现明细内分页。
- 证据门禁或评估阻断后，后续步骤状态会标为 `skipped`（未生成 / 未评估 / 未进入审核 / 未写入 / 未通知），点击可看到“本次流程未执行该步骤”的说明，不会永远停留在“未开始”。
- 每项任务落库到 `review_tasks`，记录医生、患者、问题、草案、证据摘要、评估结果和状态。
- 写入时使用原子状态流转 `awaiting_review → writing → written`，重复提交返回 409，不会生成重复病历记录。
- “仅生成参考草案”模式会跳过审核、写库与通知，并在界面明确标记。

### 3. 同患者多轮会话记忆

- 每次问诊响应都会返回 `thread_id`；同一医生、同一患者继续追问时由前端自动携带该编号，后端**只把最近 6 轮已通过证据门禁与安全评估的记录**（历史问题与草案）放入模型上下文。
- **被阻断的轮次不进入记忆**：如“高血压怎么处理”未命中知识库时不会污染已通过的上文，后续“好的治疗方案”仍只承接此前通过的对话，不会显示或引用失败问题。
- 短追问如“其他的治疗方案”“好的治疗方案”“还有呢”缺少疾病/药物关键词。若本轮模型检索未命中，编排会在确认它只是通用承接后，将最近**已通过**上文与追问合并重新检索，再走同一套证据门禁；像“高血压怎么处理”这样带有全新领域词的问题不会借用旧病种证据，仍会被阻断。
- 会话编号按“医生 + 患者”保存在浏览器本地；页面显示“当前患者会话已有 N 轮对话记忆 · 上一问 …”，并提供“开启新会话”按钮清除上下文。
- 服务端校验线程归属：换医生、换患者或新会话后不会沿用旧线程，避免患者信息串线。
- 医生确认写入时，线程中该轮回答会更新为最终审核稿，后续追问承接的是医生定稿。

### 4. 医生身份与审核询问

- 页面顶部选择“当前医生”，显示科室、职称和是否登记邮箱；切换医生会重置未完成的患者任务上下文。
- 当前医生未选择时，点击患者会先提示补充医生身份。
- 选择当前医生与患者后，系统**自动弹出审核意图询问**：“是否由您审核该患者的诊断建议并写入电子病历？”
  - **是，进入审核并写入病历流程**：生成草案，通过门禁与评估后自动打开医生审核窗口。
  - **仅生成参考草案，不入病历**：只查阅草案，不进入人工审核、不写库、不发通知。

> 当前医生目录为演示身份，不构成登录认证。生产环境应接入院内统一身份认证，并以真实医生账号替换演示邮箱。

### 5. 人工审核与通知

- **审核窗口自动打开**：仅当证据充分、评估通过且任务目标为“审核入病历”时，草案生成后自动进入最终人工审核。
- **审核信息可读**：患者、医生、过敏史、证据来源均由服务端核验后只读展示，不再出现空患者 ID 或“未绑定档案（将按患者 ID 写入）”；涉及审核、写入病历的提示统一使用“科室-姓名（住院号）”格式，例如 `内分泌科-张三（ZY20260001）`。
- **审核内容美化**：
  - 第一步“核对与编辑”默认展示**排版后的诊断建议**（章节编号、表格、引用、加粗等），可切换“编辑内容”修改 Markdown 原文，再切回“排版预览”查看效果；
  - 第二步的“审核信息通知”使用独立摘要卡片完整展示所选邮箱、站内消息，不会在较小窗口中与下方审核稿重叠；
  - 第二步以“电子病历审核稿”样式预览：档案抬头、待确认印章、统一编号章节、表格、引用、页脚签审信息；
  - 站内消息与邮件也按同一套医学排版呈现。
- **通知由医生主动选择**：
  - 当前医生有邮箱时，显示“发送到医生邮箱：具体地址”的可选开关；
  - 同时显示“发送到系统内消息通知”的可选开关；
  - 没有邮箱时，邮件选项禁用并明确说明“未登记邮箱 / 不可用”，站内消息仍可用；
  - 两项默认不勾选，避免替医生做额外决定。
- **送达状态如实展示**：
  - `sent`：SMTP 服务器已接受邮件 / 站内消息已入库；
  - `not_configured`：未配置 SMTP，邮件未发送（不会假装成功）；
  - `unavailable`：医生无邮箱，邮件未发送；
  - `failed`：SMTP 投递失败，但病历已保存，可稍后重试或联系管理员；
  - 任务完成卡片逐一展示渠道状态；
  - 顶部“站内消息”按钮持续显示消息**总数**，有未查阅消息时铃铛显示未读数量角标；收件箱提供**全部 / 未查阅 / 已查阅**三个筛选及各自数量，支持“标为已查阅”“全部标为已查阅”，打开收件箱不会偷偷清空未读状态。

### 6. 流式输出与界面

- 后端 SSE 逐段推送 `workflow / thread / status / delta / reset / tool_start / tool_end / evaluation / done / error`。
- 患者档案工具内部名改为 `verify_patient_record`，医生界面与工具卡只显示“核验患者档案”；旧名 `query_patient_info` 仍可由服务端兼容映射。最终草案在流式输出前会跨分片清洗内部工具名，分别替换为“核验患者档案”“检索医学指南”，并禁止模型正文出现英文函数名。
- 前端 Vue 3 + TypeScript + Vite 使用 `fetch ReadableStream` 解析 SSE，支持停止生成、重新生成、复制全文。
- Markdown 由 `markdown-it` 渲染并用 `DOMPurify` 净化；模型若将第一节写成一级标题，会统一规范为同样的章节样式。
- 必填校验覆盖患者关键词、记录关键词、问诊问题和审核意见；空值/纯空白显示字段下方错误、`aria-invalid` 并聚焦首个错误字段。
- 医疗青绿 + 暖纸色视觉体系，适配桌面与移动端；弹窗在移动端内部滚动，不截断操作。

## 项目结构

```text
.
├── app/
│   ├── main.py                      # FastAPI 入口、CORS、前端静态托管、启动建表
│   ├── config.py                    # 路径与环境变量
│   ├── api/
│   │   ├── patients.py              # 患者检索、患者诊断记录
│   │   ├── diagnoses.py             # 记录检索、基于审核任务的人工确认写入
│   │   ├── consultations.py         # 普通与 SSE 流式问诊
│   │   ├── doctors.py               # 医生目录、站内消息、已读
│   │   ├── legacy.py                # 旧路径别名
│   │   ├── schemas.py               # Pydantic 请求/响应模型
│   │   └── dependencies.py          # 必填关键词校验
│   ├── services/
│   │   ├── consultation_service.py  # 编排状态机、工具调用、证据门禁、SSE 事件
│   │   ├── evidence_gate.py         # 患者核验、知识库证据判定、安全边界文案
│   │   ├── diagnosis_service.py     # 任务认领、病历写入、通知闭环
│   │   ├── notification_service.py  # SMTP 邮件、HTML 审核邮件、站内通知审计
│   │   ├── workflow_repository.py   # doctors / review_tasks / notifications 表
│   │   └── medical_repository.py    # 患者、病历记录查询
│   ├── plugins/
│   │   ├── medical_rag.py           # 带上下文标题、词面+语义双重过滤的知识检索
│   │   ├── patient_db.py             # verify_patient_record：核验患者档案
│   │   └── diagnosis_writer.py
│   ├── harness/evaluator.py         # 质量与安全评估
│   └── data/                        # 示例数据库、knowledge 三主题原文与 SOURCES.md
├── frontend/
│   ├── src/
│   │   ├── App.vue                  # 医生身份、审核意图、任务上下文
│   │   ├── components/
│   │   │   ├── DoctorBar.vue
│   │   │   ├── EhrIntentModal.vue
│   │   │   ├── ConsultationPanel.vue
│   │   │   ├── ReportPanel.vue
│   │   │   ├── EvaluationCard.vue    # 可信度评分、维度得分明细
│   │   │   ├── TaskHistory.vue       # 审核任务台账（服务端分页）
│   │   │   ├── PaginationBar.vue     # 通用分页条
│   │   │   ├── SafetyBoundaryCard.vue
│   │   │   ├── ConfirmDiagnosisModal.vue
│   │   │   ├── TaskCompletionCard.vue
│   │   │   └── NotificationCenterModal.vue
│   │   ├── api/client.ts
│   │   ├── utils/markdown.ts
│   │   └── styles/main.css
│   ├── dist/                        # 已构建产物，由 FastAPI 托管
│   └── vite.config.ts               # 开发代理 /api -> 127.0.0.1:8000
└── tests/test_api.py                # 45 项安全边界、编排、可信度评分、知识库、多轮会话、分页、通知测试
```

## 快速启动

项目根目录已包含 `.env`、`.venv` 和构建好的 `frontend/dist`，可直接启动：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 打开 http://127.0.0.1:8000/
```

修改前端后重新构建：

```powershell
cd frontend
npm install
npm run build
```

独立开发模式：

```powershell
# 终端 A
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 终端 B
cd frontend
npm run dev
# http://127.0.0.1:5173/ 的 /api 请求会代理到 8000
```

全新环境安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env  # 填写真实 DEEPSEEK_API_KEY 与可选 SMTP 配置
```

### 演示医生目录

首次建表会自动写入三名演示医生（均不构成真实身份认证）：

| 医生 ID | 姓名 | 职称 / 科室 | 邮箱 |
| --- | --- | --- | --- |
| `D001` | 李医生 | 主治医师 / 内分泌科 | `li.doctor@hospital.example` |
| `D002` | 张主任 | 主任医师 / 心内科 | `zhang.director@hospital.example` |
| `D003` | 王医生 | 住院医师 / 呼吸内科 | 无（用于验证无邮箱时的界面） |

`.example` 是保留示例域名，不能真正收信。如需用真实邮箱测试邮件，可直接更新本地数据库：

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('app/data/patients.db'); c.execute(\"UPDATE doctors SET email=? WHERE id='D001'\", ('your-address@example.com',)); c.commit(); c.close()"
```

## 邮件通知配置

在 `.env` 中配置真实 SMTP 服务后，邮件选项才可能返回 `sent`。未配置时，医生仍可勾选邮件，但结果会明确显示“SMTP 邮件服务尚未配置，审核信息未发送到邮箱”，同时病历写入与站内消息不受影响。

```dotenv
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=notifications@example.com
SMTP_PASSWORD=your-smtp-password-or-app-password
SMTP_FROM=notifications@example.com
SMTP_STARTTLS=true
SMTP_USE_SSL=false
# SMTP_TIMEOUT_SECONDS=10
```

- 支持 STARTTLS（常用 587）或 SSL（常用 465）。
- 邮件包含文本与美化后的 HTML 两个版本；内容含患者信息、确认医生、审核任务、病历记录编号和完整审核稿。
- 邮件发送失败不会回滚已写入的病历；失败信息会写入通知审计表并在任务完成卡片展示，不泄露 SMTP 密码或底层堆栈。
- 站内消息始终持久化到 `notifications` 表，存在于当前医生的“站内消息”收件箱。

## 接口一览

交互式文档：`http://127.0.0.1:8000/api/docs`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 服务健康检查 |
| GET | `/api/doctors` | 医生目录及邮箱信息 |
| GET | `/api/doctors/{doctor_id}/notifications` | 站内消息分页；支持 `status=all/unread/read`、`page`、`page_size`，返回总数与各状态数量 |
| POST | `/api/doctors/{doctor_id}/notifications/read` | 全部标为已查阅，返回最新统计 |
| POST | `/api/doctors/{doctor_id}/notifications/{notification_id}/read` | 单条标为已查阅，返回最新统计 |
| GET | `/api/patients/search?keyword=P1001&page=1&page_size=10` | 按患者 ID、住院号、姓名或科室分页检索 |
| GET | `/api/patients/{patient_id}/diagnoses?page=1&page_size=10` | 分页查询某患者已确认的诊断记录 |
| GET | `/api/diagnoses/search?keyword=张三&page=1&page_size=10` | 按患者信息分页查询已确认记录 |
| GET | `/api/diagnoses/tasks?doctor_id=D001&status=all&page=1&page_size=5` | **审核任务台账（服务端分页）**：支持 `status=all/awaiting_review/written/blocked`、`doctor_id`；返回各状态数量 `counts`、任务摘要、可信度得分/等级与写入记录号 |
| POST | `/api/consultations` | 非流式生成，返回审核任务与安全边界结果 |
| POST | `/api/consultations/stream` | SSE 流式问诊 + 任务编排 |
| POST | `/api/diagnoses/confirm` | 凭审核任务编号人工确认、写入病历并发通知 |

原路径 `/patients/search`、`/patients/diagnoses/search`、`/patients/{id}/diagnoses`、`/chat`、`/chat/stream`、`/confirm_diagnosis` 保留为隐藏别名；**人工确认写入已统一为基于审核任务的新契约**，旧的 `patient_id + reviewer` 直接写库方式不再接受。

### 分页与数据量控制

- 患者检索、已确认病历记录、站内消息、**审核任务记录**均支持服务端分页，`page` 从 1 开始，`page_size` 取值 1–50，非法参数返回 HTTP 422，越界页码自动夹取到最后一页。
- 页面默认每页展示：患者 **4** 位、病历记录 **5** 条、站内消息 **6** 条、**审核任务记录 5 条**；超过一页时显示“共 N 条 · 第 x / y 页”和上一页 / 下一页按钮，切换关键词或审批状态时自动回到第 1 页。
- 站内消息的“全部 / 未查阅 / 已查阅”筛选在服务端执行，分页总数随筛选变化；各状态总数仍显示在统计栏与标签上。
- 新增的**审核任务记录**位于问诊页下方，覆盖该医生的全部任务（包括被阻断的尝试）：`全部 / 待审核 / 已写入 / 已阻断` 四类标签各自显示数量并在服务端筛选；每行展示患者、状态、问题摘要、时间、可信度评分/等级（未评分的阻断任务明确标记）与写入记录号。每次任务完成或医生确认写入后自动刷新到第 1 页。
- **步骤执行明细**（点击任务编排步骤展开）默认每页 2 条记录，超过一页使用同一分页组件管理。
- 以下列表本身有固定上限，不需要分页：9 个编排步骤、5 项评估规则/维度、每条问诊最多 5 条知识库依据、2 个审核通知渠道。它们保持一次性完整展示，避免为小列表增加多余点击。

### 生成问诊请求

```json
{
  "question": "请结合患者 P1001 的病情……",
  "doctor_id": "D001",
  "patient_id": "P1001",
  "thread_id": "可选：上一轮 done / thread 事件返回的会话编号"
}
```

- `question`：1–4000 字符，去除首尾空白后不能为空。
- `doctor_id`、`patient_id`：可选；页面会传入，服务端仍会重新核验患者档案并写入任务归属。
- `thread_id`：可选；同医生同患者追问时传入上一轮编号。若编号不存在、归属医生或患者不一致，服务端会新建线程而不是复用旧记忆。
- `keyword` 查询参数：必填，去除空白后最多 100 个字符。

### 人工确认写入请求

```json
{
  "task_id": "审核任务返回的 32 位编号",
  "diagnosis_advice": "医生最终确认的 Markdown 审核稿",
  "confirmed": true,
  "doctor_id": "D001",
  "notify_email": true,
  "notify_in_app": true
}
```

- 必须提供未写过的 `awaiting_review` 任务；`blocked_by_evidence`、`blocked_by_evaluation` 返回 409。
- `doctor_id` 必须存在，确认医生姓名以医生目录为准，不再接受客户端任意伪造的 `reviewer` 文本。
- `diagnosis_advice`：1–20000 字符，去除空白后不能为空。
- `confirmed: false` 返回取消，不写库、不改任务状态。
- 响应包含 `writer_result`、`notifications[]`（`email` / `in_app` 的请求、状态、接收方、说明）与 `workflow`。

### 安全边界与状态码

| 情形 | 结果 |
| --- | --- |
| 知识库无直接相关命中（即使向量相似度高） | `boundary.code=insufficient_evidence`、`can_write_ehr=false`、不调用最终生成模型、任务 `blocked_by_evidence` |
| 患者未查到 / 匹配到多人无法唯一确认 / 未执行患者工具 | `insufficient_evidence`，不生成具体建议，不可写入 |
| 证据通过但评估失败（如过敏禁忌错误） | `boundary.code=evaluation_failed`，任务 `blocked_by_evaluation`，不可写入 |
| 证据通过、评估通过、选择了“审核入病历” | 任务 `awaiting_review`，自动打开人工审核窗口 |
| 对阻断任务、已写任务或正在写的任务再次确认 | HTTP 409，不会产生重复或越权记录 |
| 任务 / 医生不存在 | HTTP 404 |
| 必填字段为空或超长 | HTTP 422 |

### SSE 事件协议

`POST /api/consultations/stream` 返回 `text/event-stream`。每条事件包含 `event` 与 `data`（JSON，`type` 与事件名一致）：

| 事件 | 数据结构 | 含义 |
| --- | --- | --- |
| `workflow` | `{type, steps:[{key,label,status}]}` | 9 步任务编排的完整状态快照 |
| `thread` | `{type, thread_id, turn_count, history:[{question}]}` | 当前会话线程、承接的历史轮数与历史问题 |
| `status` | `{type, stage, message}` | 准备、分析、边界阻断、生成、评估等进度 |
| `delta` | `{type, content}` | 通过门禁后的增量内容，或服务端安全边界说明 |
| `reset` | `{type}` | 清空不可见的首轮工具规划内容，确保不把开场白混入草案 |
| `tool_start` | `{type, name, label}` | 开始患者档案或知识检索 |
| `tool_end` | `{type, name, label, status, summary}` | 检索结果摘要，不向前端发送原始患者数据 |
| `step_activity` | `{type, step, title, detail, status}` | 某个编排步骤的一条可读执行记录（`step` 为 9 个步骤 key 之一，`status` 为 `info/done/active/blocked/warning`），用于点击步骤后的执行明细 |
| `evaluation` | `{type, evaluation, need_human_confirm?}` | 安全与质量评估；`evaluation.scoring` 给出加权可信度评分、等级、五维得分、扣分项与一票否决原因；证据不足阻断时 `evaluation.blocked=true`、`scoring.kind=not_scored` |
| `done` | `{type, task_id, thread_id, context_turns, evaluation, need_human_confirm, can_write_ehr, evidence, boundary, diagnosis_advice}` | 任务完成；`boundary` 非空时不可进入审核 |
| `error` | `{type, code, message}` | 用户可读错误，不暴露密钥或堆栈 |

`evidence` 只含核验后的患者展示字段、命中条数、来源标题和问题列表，不包含原始检索片段。`done` 之后任务仍为 `awaiting_review` 或阻断状态，尚未写入病历。

## 配置项

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 无（必填） | 模型服务 Key；未配置时返回可读错误 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容地址 |
| `MODEL_NAME` | `deepseek-chat` | 模型名称 |
| `LLM_TIMEOUT_SECONDS` | `90` | 模型调用超时秒数 |
| `MEDICAL_DB_PATH` | `app/data/patients.db` | SQLite 路径；测试用此变量隔离数据库 |
| `FRONTEND_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | 允许的跨域来源，逗号分隔 |
| `RAG_MIN_SIMILARITY` | `0.25` | 向量相似度最低值（归一化嵌入） |
| `RAG_MIN_TERM_MATCHES` | `2` | 与知识库条文至少重叠的领域中文二元词数量 |
| `RAG_STRONG_TERM_MATCHES` | `4` | 强词面命中阈值：达到该词面重叠数量时可不再受向量阈值限制，避免中文向量低分漏掉指南条文 |
| `RAG_ALLOW_MODEL_DOWNLOAD` | `false` | 本地缓存缺失时是否允许联网下载嵌入模型；默认关闭并降级为纯词面检索，避免请求被网络超时阻塞 |
| `SMTP_HOST` | 空 | SMTP 服务器；为空表示邮件未配置 |
| `SMTP_PORT` | `587`（SSL 时默认 `465`） | SMTP 端口 |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | 空 | SMTP 登录凭据 |
| `SMTP_FROM` | `SMTP_USERNAME` 或 `no-reply@medical-harness.local` | 发件人 |
| `SMTP_STARTTLS` / `SMTP_USE_SSL` | `true` / `false` | 传输加密方式，二选一 |
| `SMTP_TIMEOUT_SECONDS` | `10` | SMTP 连接/发送超时 |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | 直接运行 `python app/main.py` 时的监听地址 |

## 测试与验证

```powershell
# 后端 45 项测试（临时数据库隔离写入）
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 前端类型检查 + 生产构建
cd frontend
npm run build

# 可信度规则离线评测（不调用 LLM、不联网；6 条 golden set，可加 --json 接 CI）
.\.venv\Scripts\python.exe scripts\eval_credibility.py
```

脚本说明见 [`scripts/README.md`](scripts/README.md)。

覆盖内容：页面与 API 分离、静态资源 MIME、患者检索及通配符转义、患者/病历/站内消息/**审核任务记录**服务端分页与状态筛选、知识库词面+语义过滤与强词面兜底、嵌入模型本地缓存优先/缺失时纯词面降级、知识库来源年份/DOI 校验、无依据阻断且不调用最终生成、未选患者时仍产出显式核验失败项、模型重复调用 RAG 的编排事件、未知患者阻断、评估失败阻断、五类 evaluator 检查（患者身份、结构、来源、过敏、写入边界）、**可信度评分 v2**（权重合计 100、缺章节扣 25 分得 75、虚构引用扣 20 分得 80 但不通过、关键项一票否决归零、维度/扣分/等级/免责声明透明可读）、虚构指南/越权写入/混入其他患者编号的阻断、条件句不误判、工具旧别名兼容与流式原文名清洗、**步骤执行明细事件**（成功、证据阻断、评估否决三条路径的 `step_activity`、阻断原因与下游 `skipped` 状态）、任务创建与状态流转、同患者追问携带历史问题与草案、**被阻断轮次不进入线程历史**、通用追问仅用已通过上文补全检索并通过门禁、新主题追问不借用旧病种证据、跨患者/跨医生线程隔离、审核定稿写回线程、绕过写库 409、重复提交 409、医生与站点消息、单条/全部已查阅及总数/未读数/已读数、医生隔离、无邮箱处理、SMTP 成功/失败/未配置的如实状态、邮件 HTML 与文本内容及患者标签格式、非流式与旧路径别名、必填校验、SSE 事件顺序与任务编排状态。

真实环境实测：

- **真实 DeepSeek + 2026 知识库 / 新 evaluator**：隔离数据库中，患者 P1001 首轮命中 5 条知识库原文，评估器 score=1.0、五项检查全部通过；追问“其他的治疗方案”再次通过，答案及任务记录中均无 `verify_patient_record / search_medical_knowledge` 等内部工具名。患者 P1002 的“高血压怎么处理、氨氯地平如何用药与随访”命中 5 条 2025 AHA/ACC（2026 现行）条文，评估 1.0，安全边界不再因旧知识库缺少高血压内容而误阻断。
- **浏览器端到端**：Edge 无头浏览器完成桌面与移动端的主流程、通知收件箱、仅草案模式、无依据阻断、无邮箱禁用邮件选项，控制台与页面错误均为 0。
- **本轮审核与消息细化**：浏览器验证审核第一步默认渲染 4 个美化章节与表格、可切回编辑并再次预览；在 `1057×780` 窗口下，“审核信息通知”摘要卡片完整显示且不与审核稿重叠；收件箱从 `全部 1 / 未查阅 1 / 已查阅 0` 标记单条后更新为 `全部 1 / 未查阅 0 / 已查阅 1`，顶部总数保持 1、未读角标消失。
- **未选患者 / 模型重复调用 RAG（测试桩知识库）**：浏览器输入“高血压怎么治疗”且不选择患者，模型连续两次调用医学指南检索；页面只显示两张工具卡——“核验患者档案（未选择患者档案，未完成身份核验）”与合并后的“检索医学指南（未命中相关知识库依据）”，报告状态为红色“安全边界已阻断”，具体两个未通过项以红色逐条列出，无写入入口。
- **同患者多轮与仅通过记忆（隔离测试桩）**：在未包含高血压条目的测试桩场景中，P1001 依次提问“首轮病情评估 → 其他的治疗方案 → 高血压怎么处理 → 好的治疗方案”，结果为 **通过 / 通过 / 阻断 / 通过**；阻断轮次不进入线程历史，后续通用追问仍沿用已通过上下文通过。页面记忆数为 **1 → 2 →（阻断后仍为 2）→ 3**；患者检索 6 条分 2 页、病历 7 条分 2 页、站内消息 7 条分 2 页并完成筛选与单条已读，控制台无错误。
- **本轮：可信度评分 / 固定编排 / 步骤明细 / 新增分页（真实 DeepSeek + Edge 无头浏览器，1440×1100）**：P1001 真实问诊返回 `100 / 100 分 · A 级 高可信`，评分构成 20+25+20+25+10 与展开明细一致；`.workflow-dock` 不在 `.report-body` 内，正文 `scrollTop` 从 0 滚到 1050 时编排区视口位置保持 104px 不变；点击“质量与安全评估”可看到规则校验与评分两条执行记录，“核验患者档案”的 3 条记录按每页 2 条分页并可翻到第 2 页看到模型工具调用参数；审核第一步勾选站内消息并确认后，9/9 步完成，明细追加“医生已确认审核稿 / 电子病历写入成功（记录 #8）/ 审核通知 · 站内消息 · 已送达”，审核任务记录从 31 条自动刷新且首条变为“已写入病历 · 可信度 100 分 · A 级 高可信 · 病历记录 #8”；`待审核 9 → 第 2 页 4 条`、`已阻断 17 → 第 1/4 页`等服务端筛选分页正常。另用受控 SSE 回放一票否决场景：页面显示 `0 / 100 分 · D 级 · 不可信 · 已阻断`、过敏禁忌红色维度、扣分/一票否决说明，下游步骤变为“未进入病历审核 / 未写入电子病历 / 未发送通知”，不出现写入按钮；390px 窄屏无横向溢出。全程页面错误与控制台错误均为 0。

## 界面预览

![患者检索结果与当前医生栏](docs/screenshots/patient-search.png)

![任务编排固定在报告顶部，与流式草案正文独立滚动](docs/screenshots/workflow-draft.png)

![点击“质量与安全评估”步骤查看执行明细](docs/screenshots/workflow-step-detail.png)

![同一患者多轮追问：显示已承接的对话记忆与上下文补全后的证据](docs/screenshots/conversation-memory.png)

![可信度评估：加权评分、等级、五个维度得分与展开后的评分明细](docs/screenshots/evaluation-checks.png)

![审核任务记录：全部/待审核/已写入/已阻断筛选、可信度评分与服务端分页](docs/screenshots/task-history.png)

![患者检索服务端分页：共 6 位患者，每页 4 位](docs/screenshots/pagination.png)

![审核第一步：默认以排版预览展示诊断建议，可切换编辑](docs/screenshots/review-preview.png)

![电子病历审核稿：医生最终确认前的美化排版](docs/screenshots/review-paper.png)

![知识库未命中时的安全边界卡片](docs/screenshots/safety-boundary.png)

![站内消息收件箱：全部、未查阅、已查阅统计与单条标记](docs/screenshots/inbox-status.png)
