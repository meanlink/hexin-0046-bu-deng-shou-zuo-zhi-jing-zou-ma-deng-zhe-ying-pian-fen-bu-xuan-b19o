# 步灯 · 手作纸景走马灯遮影片分布选配

江栈文化馆纸景班用十二格投影演示环排一段运河剪影。以前两片纸重叠才发现卡不进去，遮光数据靠手记，合灯后亮窗偶尔一起变暗。本服务按遮片序列号维护实测衰减、环槽占用、纸景亮度目标和亮窗复读。样本为低压演示台的合成数据。

| 模块 | 操作 |
|---|---|
| 遮片架 | 从指定转环的库存选带衰减曲线的纸片。 |
| 展景目标 | 为十二格登记无纸基线、预期亮度及保留的亮窗。 |
| 排片和模型 | 从锚格沿转动方向分配槽位，超过末格后绕回。重叠或遮亮窗的方案直接拒绝。 |
| 实测挂卡 | 通过工作进程取预估值，由另一账号分段复读。每段选一处保留亮窗在首尾各测一次灯源，按测量时刻内插灯漂并用无纸基线校正段内读数；亮窗仍按原读数验。断线重试凭收段键幂等，不重复收段也不盖掉重测；重测取代同格旧段。签配与重测同时提交时以先入账者为准：重测先入账则旧段签不了，先签配则各段封存。十二格不重不漏且过原门槛才装片。 |

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

HTTP 网关 `http://127.0.0.1:18475`，FastAPI `19475`，数据库 `17975`，OpenAPI `GET /openapi.json`。`POST /auth/login` 请求用户名和密码，返回 JWT。viewer、operator、admin 的演示密码为 `viewer-hexin-demo`、`operator-hexin-demo`、`admin-hexin-demo`。角色权限为只读、登记纸景及排片、独立采光及签配。 admin 还能查阅审计。

## 剧本

1. 08:40 领取 `LANTERN-12`，在 `canal-stars-12cells.csv` 录入全格 100 的基线。
2. 08:55 指定第 3、8 格保留亮度，安排遮片 A 从第 11 格起覆盖 11、0、1。
3. 09:00 遮片 B 拟从第 0 格安装，命中 A 的绕环范围而被拒。
4. 09:10 B 改用第 5 格，任务拟合增益 A=0.5、B=0.8。
5. 09:30 主管复读第 3 格仅 91，低于 92；即使全盘 RMSE 合格也需调位。
6. 09:45 复读回到目标，控制卡签收，原有两张遮片转为已安装。

## 模型与 API

在 12×m 的投影矩阵中，每列放该纸片的实测衰减，并随锚格循环移位。SciPy NNLS 拟合无纸基线减去目标亮度，求加权系数非负时的最小残差。总 RMSE 不超过 4、各增益在 0.05–1 内且预测亮度非负的方案为可复读。人工读回按段提交：复读员选定一处保留亮窗，在每段首尾各测一次灯源，段内每格读数按测量时刻内插的灯源强度折算到无纸基线。签配时全盘校正值的 RMSE 上限为 6，每个保护窗口按原读数独立保留至少 92%。相同输入和库版本产出相同拟合。

`GET /rotors` 查灯，`GET /rotors/{id}/shade-stock` 查遮片，`POST /rotors/{id}/scenes` 建展景，`POST /scenes/{id}/arrangements` 请求估算，`GET /arrangements/{id}` 获取增益、见证、收段记录及签配采用的各段和原读数，`POST /arrangements/{id}/readback/segments` 收段（凭收段键幂等，可声明取代旧段重测），`POST /arrangements/{id}/readback/sign` 签配，`POST /arrangements/{id}/return` 退未装件。

角色定义见 `migrations/001_core.sql`、`core/access.py`、`scripts/seed_demo.py` 和路由。库存、组装及复读状态见 `migrations/010_paper_assets.sql` 至 `050_segmented_readback.sql` 以及 `domain/plans.py`、`domain/readback.py`。领域代码在 `backend/domain/`，模型在 `arc_fit.py`。五个服务为 Nginx API 网关、FastAPI、Python/SciPy worker、PostgreSQL 和 Redis。开发配置见 `.env.example`，机外部署使用独立凭据。运行 `docker compose down -v --remove-orphans` 可重置本机演示数据。MIT License。
