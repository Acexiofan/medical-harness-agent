# Leapcell 免费档部署说明

这套配置用于在不加载 PyTorch/Chroma 的 Lite 模式下部署到 Leapcell Hobby（免费）。

## Leapcell 服务配置

| 配置项 | 值 |
|---|---|
| Runtime | Python |
| Build Command | `pip install -r requirements-lite.txt` |
| Start Command | `uvicorn app.main:app --host 0.0.0.0 --port 8080` |
| Port | `8080` |
| 实例 | Serverless，单实例即可 |

## 环境变量

```env
MEDICAL_DB_PATH=/tmp/medical/patients.db
MEDICAL_SEED_DEMO=true
RAG_MODE=lexical
RAG_ALLOW_MODEL_DOWNLOAD=false
DEEPSEEK_API_KEY=你的密钥
FRONTEND_ORIGINS=https://你的Leapcell域名
```

- `MEDICAL_SEED_DEMO=true`：`/tmp` 中数据库不存在时自动创建脱敏演示库（3 位演示患者）。
- `RAG_MODE=lexical`：只加载 `app/data/knowledge/*.txt` 做中文词面相关性检索，不加载嵌入模型和 Chroma。
- `MEDICAL_DB_PATH` 必须在 `/tmp` 下：Leapcell Serverless 只有 `/tmp` 可写，其它目录只读。
- `DEEPSEEK_API_KEY` 在 Leapcell 控制台的 Environment/Secrets 中设置，不要写进仓库或本文件。

## 数据持久性

Leapcell Hobby 的 `/tmp` 是非持久存储：服务休眠、重启或重新部署后会重新创建演示数据库，之前的审核任务、已写病历和站内消息会丢失。这个免费部署适合演示和界面体验；要长期保存真实病历，需要迁移到带持久卷/数据库的方案。

## 本地验证 Lite 模式

```powershell
$env:RAG_MODE='lexical'
$env:MEDICAL_DB_PATH=(Join-Path $env:TEMP 'medical-lite\patients.db')
$env:MEDICAL_SEED_DEMO='true'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
