# 智慧停车管理系统

面向校园 / 园区停车场的 Web 管理系统：入口摄像头抓拍 → 车牌识别 → 自动判定进出场 →
按规则计费 → 生成可追溯台账，并提供车辆档案、月卡、车位、计费规则、异常与统计看板。

- 技术栈：Python 3.9+ / Django 4.2 / MySQL 8.0 / Bootstrap 5 / 原生 JS（Fetch + Ajax）/ ECharts 5 / openpyxl
- 车牌识别：hyperlpr3（ONNX 预训练模型，CPU 推理），未安装时自动降级为人工确认，业务不中断
- 完全离线：Bootstrap、ECharts、图标全部本地化，断网也能正常显示
- 摄像头：浏览器 `getUserMedia`，必须通过 `http://127.0.0.1:8000` 访问

## 一、快速启动

### 1. 建库（MySQL 8.0）

```sql
CREATE DATABASE parking DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
```

数据库连接参数在 `config/settings.py`，也可用环境变量覆盖：
`DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT`。
默认账号 `root / Root@123456`，请改成你本机的密码。

### 2. 安装依赖

```powershell
cd E:\sjk\停车管理
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

如需真实车牌识别（可选，约 200MB 依赖）：

```powershell
pip install hyperlpr3
```

### 3. 初始化数据并启动

```powershell
python manage.py migrate
python manage.py seed_demo        # 演示数据（车场、60 个车位、车辆、81 条历史记录、异常样本）
python manage.py runserver 127.0.0.1:8000
```

浏览器打开 <http://127.0.0.1:8000>。

| 账号 | 密码 | 角色 |
| --- | --- | --- |
| admin | admin123 | 管理员（全部功能） |
| cashier | user123 | 收费员（进出场、记录查看） |

> 首次登录需要输入图片验证码，点击验证码图片可刷新。

没有 MySQL 时可用 SQLite 快速验证：

```powershell
$env:PARKING_DB="sqlite"; python manage.py migrate; python manage.py seed_demo; python manage.py runserver
```

## 二、目录结构

```
停车管理/
├─ manage.py
├─ requirements.txt
├─ config/                 # 项目配置（settings / urls / wsgi）
├─ accounts/               # 登录、验证码、角色（管理员 / 收费员）
├─ parking/
│  ├─ models.py            # 车辆、月卡、停车记录、计费规则、车场、车位、异常、操作日志
│  ├─ forms.py             # ModelForm 校验（车牌格式、手机号、月卡日期）
│  ├─ services.py          # 进场 / 出场 / 异常生成等业务编排
│  ├─ views/               # 按模块拆分的视图（vehicle / card / gate / record / dashboard ...）
│  ├─ management/commands/seed_demo.py
│  └─ tests/               # 计费单测 + 接口流程测试
├─ utils/
│  ├─ billing.py           # 计费纯函数（免费时长、首段、后续单价、15 分钟进位、日封顶、跨天）
│  ├─ plate.py             # 车牌识别封装（hyperlpr3 / 降级 / 抓拍图落盘）
│  ├─ captcha.py           # 图片验证码
│  ├─ excel.py             # 月卡模板、导入解析、台账导出
│  └─ response.py          # 统一 {"status": ...} 返回
├─ templates/              # 母版 + 子页面继承
├─ static/                 # 本地 Bootstrap / ECharts / CSS / JS
└─ media/                  # 抓拍图（运行后生成）
```

## 三、功能与实现位置

| 模块 | 说明 | 主要位置 |
| --- | --- | --- |
| 用户认证 | 用户名 + 密码 + 图片验证码、Session、注销、全局登录拦截 | `accounts/`、`parking/middleware.py` |
| 车辆档案 | ModelForm 校验、弹窗 Ajax 增改、删除二次确认、搜索分页 | `views/vehicle.py`、`static/js/vehicle.js` |
| 月卡管理 | 关联车辆、日期校验、Excel 批量导入（重复跳过统计）、有效期内免单 | `views/card.py`、`utils/excel.py` |
| 车辆入场 | 摄像头抓拍、识别、60 秒幂等、重复入场 / 车位已满异常 | `views/gate.py`、`services.entry` |
| 车辆出场 | 自动配对计时、月卡免单、无入场记录补录、低置信标记人工 | `services.exit_vehicle` |
| 停车记录 | 车牌 / 状态 / 日期筛选、分页、详情、Excel 导出、批量作废 | `views/record.py` |
| 数据统计 | 6 个指标卡 + 收入折线 / 车型饼图 / 24 小时柱状图、点击查看当日流水 | `views/dashboard.py`、`static/js/dashboard.js` |
| 异常台账 | 5 类异常、超时自动扫描、标记处理人与时间 | `views/anomaly.py`、`services.scan_overtime` |
| 车位图 | 车位编号、占用状态、维修切换 | `views/space.py` |
| 计费规则 | 规则可视化维护，启用即全局生效 | `views/rules.py` |
| 操作日志 | 补录、作废、导入、规则变更等留痕 | `models.OperationLog` |

## 四、计费规则

默认规则（可在「系统设置 → 计费规则」中修改，落库于 `BillingRule`）：

1. 免费 15 分钟；
2. 首小时 5 元；
3. 之后 2 元/小时，按 15 分钟向上取整（即 0.5 元/15 分钟）；
4. 单日封顶 30 元；
5. 跨天按自然日分别计算并各自封顶；
6. 同一车牌同一自然日多次进出：每次单独计费，但当天累计金额不超过日封顶（台账见 `RecordDayFee`）。

示例：08:00 入场、17:35 出场（576 分钟，单日）

```
首 60 分钟 5.00 元 + 超出 516 分钟按 15 分钟计 35 个单位 × 0.50 元 = 22.50 元
```

计费逻辑全部在 `utils/billing.py`，是纯函数，可直接单测：

```powershell
python manage.py test parking.tests.test_billing -v 2
```

## 五、接口约定

- 所有 Ajax 接口返回 `{"status": true/false, "data": ..., "error": "", "errors": {}}`
- 业务错误统一 HTTP 200 + `status=false`，并带 `code`（如 `NO_ENTRY`、`LOT_FULL`、`DUPLICATE_ENTRY`）
- 表单校验失败返回字段级 `errors`，前端在对应输入框下方展示
- 新增 / 编辑使用弹窗 + Ajax，成功后局部刷新列表，不整页跳转

主要接口：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/vehicles/` `/api/vehicles/save/` | GET/POST | 车辆列表 / 保存 |
| `/api/cards/` `/api/cards/import/` | GET/POST | 月卡列表 / Excel 导入 |
| `/api/gate/recognize/` | POST | 抓拍图识别（base64 或文件） |
| `/api/gate/entry/` `/api/gate/exit/` | POST | 进场 / 出场结算 |
| `/api/records/` `/records/export/` | GET | 台账查询 / 导出 |
| `/api/stats/` `/api/stats/day/` | GET | 看板指标 / 某日流水 |
| `/api/anomalies/<id>/handle/` | POST | 处理异常 |

## 六、车牌识别说明

- 本机已完成 `pip install hyperlpr3`（含 onnxruntime、opencv-python），`PLATE_MODE=auto` 时自动启用 ONNX 模型 CPU 推理；
- 首次识别会下载约 12MB 权重到 `C:\Users\<用户名>\.hyperlpr3`，之后完全离线推理；已用真实车牌照片验证：`川A58888`，置信度 0.9669，单次约 0.9 秒；
- 未安装模型时返回识别失败提示，前端自动引导人工输入车牌，记录标记为「人工录入」，业务不中断；
- 演示 / 答辩时可用 `PLATE_MODE=mock`（环境变量）返回模拟车牌，避免现场光线影响；
- 抓拍图与识别结果一并入库，可在记录详情中查看入口 / 出口照片与置信度；
- 置信度低于 `PLATE_MIN_CONFIDENCE`（默认 0.70）时自动生成「识别低置信」异常。

## 七、测试

```powershell
python manage.py test parking -v 2
```

覆盖：计费边界（免费 / 首小时 / 进位 / 封顶 / 跨天）、登录拦截、车辆校验与重复、
月卡日期与免单、进场幂等、重复入场、车位已满、无入场记录补录、记录筛选、Excel 导出、看板统计、异常处理，
以及安全回归（开放重定向、媒体鉴权）、异常合并、补录时间上限、月卡时长口径、超时扫描幂等、列表 N+1。

## 八、安全与稳定性（已加固）

1. **登录跳转**：`next` 参数只允许站内地址，`//evil.com` 这类协议相对地址会被拦回看板；
2. **抓拍图鉴权**：`/media/` 不再免登录，所有照片经 `utils/media.serve_media` 校验登录与路径，生产环境可换成 Nginx `auth_request`；
3. **并发进场**：同车牌用 MySQL `GET_LOCK` 串行化，车场行锁判容量，车位用 `SELECT ... FOR UPDATE SKIP LOCKED` 领取，避免重复建单和抢同一车位；
4. **登录限流**：同 IP+账号 10 分钟内失败 5 次后锁定，成功登录自动清零；
5. **异常合并**：同车牌同类型未处理异常 10 分钟内只保留一条并累计 `repeat_count`，台账不再刷屏；
6. **补录上限**：出场补录的入场时间不得早于 7 天前，防止天价账单；
7. **导出合计**：只累计「已收费」记录，作废/异常记录不再计入；
8. **车位自检**：`python manage.py check_spaces [--fix]` 检查并修复车位状态与在场记录的漂移。

生产部署必须设置 `DJANGO_DEBUG=0`、`DJANGO_SECRET_KEY`、`DJANGO_ALLOWED_HOSTS`，并用 Nginx/gunicorn 托管静态与媒体目录。

## 八、常见问题

1. **摄像头打不开**：必须用 `127.0.0.1` 或 `localhost` 访问（Chrome 只在这两种地址下允许摄像头），并允许权限。
2. **MySQL 连接失败**：确认服务已启动、`config/settings.py` 中密码正确、`parking` 库已创建（utf8mb4）。
3. **中文乱码**：确认数据库为 `utf8mb4`，`OPTIONS.charset` 已设置，页面 `<meta charset="UTF-8">`。
4. **验证码不显示**：确认已安装 Pillow，且 `media/`、`static/` 目录存在写权限。
5. **端口占用**：`python manage.py runserver 127.0.0.1:8001`。