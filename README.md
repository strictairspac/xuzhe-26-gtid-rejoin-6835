# 叠印邮资·副本重入演练

基础设施 / 数据库 · MySQL GTID 集合对账与副本重入判定 · 小型纯后端服务

叠印邮资的 9 人运维组维护三条邮资标签打印线的计费流水。夜班维修结束后，上游交付原主库、待恢复副本及档案实例的 GTID 抄件。人工对照时容易把不连续区间算成连续、把已经离开源日志的事务当作可补齐，或漏报副本额外写入。值班组据复核单选择恢复路径，账簿岗与备份岗分别接收异常流水和重建交接。

## 模块

1. 标签计费 GTID 抄件
2. 主副本事务对账
3. 日志供体筛选
4. 恢复路径交接

## 核心机制

按事务原始实例 UUID 归并重叠相邻区间。Python 差集区分待补、源日志可提供、源日志已清理和副本额外事务，再筛可覆盖所有待补事务且无额外历史的供体。MySQL 8.0 原生 GTID_SUBTRACT 和 GTID_SUBSET 交叉核对主副本结果。

输入为同一停写交班窗口的 MySQL 8.0 单通道 GTID 抄件。仅依据已应用事务和日志清理集合判定，处于 relay log 尚未应用的事务、复制过滤、活动实例与实际复制配置须由运维另行核对。本服务操作沙箱 MySQL 并只出建议，不连接生产或变更复制配置。

## 启动

```bash
cp .env.example .env
docker compose up --build -d --wait
docker compose exec -T backend python -m scripts.seed_demo
```

API 网关 `http://127.0.0.1:18265`。直接后端端口为 `19265`，数据库端口为 `17765`。
查看 `/health`、`/api/profile` 和 `/openapi.json`。各端口默认仅监听本地回环地址。

| 服务 | 职责 |
|---|---|
| gateway | NGINX API 反向代理 |
| backend | Python 3.11、FastAPI、Pydantic、SQLAlchemy |
| worker | SQL 持久队列、业务执行和运行证据 |
| db | MySQL 8.0 / 输入、任务、证据和审计 |
| redis | Worker 心跳与依赖健康 |

## 演示权限

三个账户共用本地演示密码 `Xuzhe-lab-2026`。关闭 `SEED_DEMO` 后启动时跳过演示种子。
如需接入其他客户端，使用实际配置覆盖示例签名密钥及数据库口令。

| 账户 | 能力 |
|---|---|
| `viewer@demo.local` | 读取输入、任务和下载已完成证据 |
| `operator@demo.local` | 读取并提交输入和执行任务 |
| `admin@demo.local` | 以上权限及读取审计记录 |

## 业务交班剧本

1. 访问 `http://127.0.0.1:18265/health`，确认数据库与 worker 就绪。
2. POST `/api/auth/login` 取得操作员 JWT。随后的鉴权请求使用 `Authorization: Bearer <access_token>`。
3. GET `/api/batches` 获取交班样本 ID，再 GET `/api/batches/{id}` 读取输入和校验和。
4. POST `/api/batches` 保存这次交班快照，请求示例如下。
5. POST `/api/runs` 携带 `{"input_id":"<新批次 ID>"}` 创建后台执行。
6. GET `/api/runs/{id}` 直到状态为 `succeeded`。核对 LABEL-REPLICA-3，主库已执行至 500 并清除至 220。结果列出缺的 411–430 与 481–500，值班员审批可用供体。
7. GET `/api/runs/{id}/export` 下载 JSON。管理员可以从 `/api/audit` 查到创建、排队和完成记录。

```json
{
  "label": "交班验证",
  "data": {
    "handoff": "LABEL-LEDGER-1129",
    "source": {
      "node": "LABEL-PRIMARY",
      "executed": "919E99C1-6CED-4C22-BD12-0B4D88547EF6:41-160:159-500,1eeecc87-38fc-4ae0-bfda-a7cec30c8303:1-16,919e99c1-6ced-4c22-bd12-0b4d88547ef6:1-40",
      "purged": "919e99c1-6ced-4c22-bd12-0b4d88547ef6:1-220,1eeecc87-38fc-4ae0-bfda-a7cec30c8303:1-16"
    },
    "replica": {
      "node": "LABEL-REPLICA-3",
      "executed": "919e99c1-6ced-4c22-bd12-0b4d88547ef6:1-410:431-480,1eeecc87-38fc-4ae0-bfda-a7cec30c8303:1-16"
    },
    "donors": [
      {
        "node": "LABEL-ARCHIVE",
        "executed": "919e99c1-6ced-4c22-bd12-0b4d88547ef6:1-500,1eeecc87-38fc-4ae0-bfda-a7cec30c8303:1-16",
        "purged": "919e99c1-6ced-4c22-bd12-0b4d88547ef6:1-100"
      }
    ]
  }
}
```

## 备份岗还原演练验收

备份岗按演练单号验收还原结果，把「备份时的主库抄件」(`kind=primary`) 与「恢复实例的事务抄件」
(`kind=restored`) 配成一对。两份抄件哪份先到都收，缺一份保持 `collecting`（待对账），
两份齐了才验收；同一单号同类抄件内容不同返回 409 冲突、置 `conflicted` 并保留首次收下的原件，
被拒抄件留在冲突记录里。收单与出结论均幂等：同内容重传不重记、验收中断后重试不重复出结论，
已收下的抄件无需重传。同一实例续开多个演练单时按单号隔离，可在抄件上带 `instance` 校验，
实例不符直接拒收以防串单。

1. `POST /api/restore-drills` 登记演练单 `{"drill_no","instance","label"}`，单号唯一。
2. `POST /api/restore-drills/{drill_no}/copies` 投递抄件
   `{"kind":"primary|restored","content":"<GTID 集合>","instance":"<可选，校验用>"}`。
   内容按 GTID 规范化后比对，等价写法（大小写、区间顺序、重叠相邻）不算冲突。
3. 验收中断或先到一份时，可 `POST /api/restore-drills/{drill_no}/verify` 补验；已出结论则回
   `already_concluded=true`，不重复审计。
4. `GET /api/restore-drills/{drill_no}` 看演练单、已收抄件与冲突留痕；
   `GET /api/restore-drills?instance=<实例>` 按实例列出本实例的演练单，避免串单。

结论 `verdict` 写明 `passed` 与两份集合的事务数，并分别列出
`missing_transactions`（主库有、恢复实例缺的事务）和 `extra_transactions`（恢复实例多出来的事务）。
演示种子预置 `RESTORE-DRILL-1129-01`（实例 `LABEL-REPLICA-3`），已收主库抄件，投递恢复件即可走完整流程。

## 目录与配置

- `backend/src/domain/` 包含业务规格、输入、样本和机制实现。
- `backend/src/routes/`、`services/`、`repositories/` 对应接口、执行和存取。
- `backend/src/models.py` 定义用户、批次、任务、运行证据与审计表。
- `backend/src/constants.py` 和 OpenAPI 定义角色与运行状态。任务状态依次为 queued、running、succeeded 或 failed。
- `.env.example` 包含回环端口、数据库驱动、Redis 地址、JWT 与 seed 配置。
- 开发时可以用 `docker compose up -d --build backend worker` 单独迭代 Python 服务。BI 或其他下游可读取导出的 JSON。
- 停止并清除本次演示数据使用 `docker compose down -v --remove-orphans`。

## 许可证

本批项目使用 MIT License，见 LICENSE。
