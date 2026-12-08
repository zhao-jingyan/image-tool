# 轻图工坊 AWS 负载均衡与动态扩缩实验

> 实验环境已于 2026-12-09 删除以停止计费。本文记录删除前的实际配置、运行数据和截图。

| 项目 | 配置 |
| --- | --- |
| 实验时间 | 2026-12-08 23:20 至 2026-12-09 00:05（Asia/Shanghai） |
| AWS Region | `ap-southeast-2` |
| 访问地址 | <https://image.lonelycat.me> |
| 负载均衡器 | Application Load Balancer |
| 目标组 | `light-image-tool-tg` |
| ECS 服务 | `light-image-tool-service` |
| 实验镜像 | `light-image-tool-web:20261208-lb-v1` |
| 镜像 Digest | `sha256:90f5f8325a3f6e0648352084e72e14d0527a7ebfd33001f5467184005be65a65` |
| 单任务规格 | Fargate，`0.25 vCPU / 1 GB` |
| 基准任务数 | 4 |
| 动态范围 | 4～8 个任务 |
| 扩缩指标 | `ECSServiceAverageCPUUtilization` |
| CPU 目标 | 45% |
| 扩容冷却 | 60 秒 |
| 缩容冷却 | 300 秒 |

## 1. 实验目标

本次实验验证四件事：

1. ALB 能否把请求分配到多个 ECS Fargate 任务。
2. 四个任务是否都能通过目标组健康检查。
3. CPU 超过目标值后，Application Auto Scaling 是否会自动扩容。
4. 压力结束后，服务能否自动缩回四个任务的基准容量。

## 2. 部署配置

ECS 服务改为 4 个任务，并增加 Application Auto Scaling：

```yaml
DesiredCount: 4
MinCapacity: 4
MaxCapacity: 8
CpuTargetUtilization: 45
```

扩缩策略：

```yaml
PolicyType: TargetTrackingScaling
PredefinedMetricType: ECSServiceAverageCPUUtilization
TargetValue: 45
ScaleOutCooldown: 60
ScaleInCooldown: 300
```

应用响应新增以下头部，用于识别实际处理请求的容器：

```text
X-Service-Instance: ip-10-0-xx-xx.ap-southeast-2.compute.internal
```

更新命令：

```sh
aws cloudformation update-stack \
  --region ap-southeast-2 \
  --stack-name light-image-tool-app \
  --template-body file://infra/aws-app.yaml \
  --capabilities CAPABILITY_IAM
```

实际更新后，Task Definition 为 `light-image-tool-task:4`。

## 3. 四任务基线

部署完成后，ECS 服务稳定在：

```text
Desired: 4
Running: 4
Pending: 0
```

四个任务通过 ALB Target Group 暴露在同一个 HTTP 8080 目标组中，两个可用区都有健康实例。

![ECS 四任务基线](./screenshots/12-ecs-autoscaling-baseline-4.png)

![自动扩缩策略](./screenshots/13-ecs-autoscaling-policy.png)

## 4. 请求分发实验

向 `/health` 连续发送 40 次请求，读取响应中的 `X-Service-Instance`：

```sh
.venv/bin/python tests/load_balance_probe.py \
  --base-url https://image.lonelycat.me \
  --requests 40
```

结果：

| 实例 | 请求数 |
| --- | ---: |
| `ip-10-0-11-23...` | 11 |
| `ip-10-0-11-110...` | 10 |
| `ip-10-0-10-171...` | 10 |
| `ip-10-0-10-71...` | 9 |

40 次请求全部命中四个不同实例，各实例承担 `22.5%～27.5%`，说明 ALB 的基本轮询分发工作正常。

## 5. 动态扩容实验

使用 64 个并发 worker 持续处理 PNG 图片 240 秒：

```sh
.venv/bin/python tests/load_test_concurrent.py \
  --base-url https://image.lonelycat.me \
  --duration 240 \
  --workers 64
```

CPU 从空闲状态逐步升高：

| 时间 | 平均 CPU |
| --- | ---: |
| 23:21 | 4.78% |
| 23:22 | 27.92% |
| 23:23 | 33.13% |
| 23:24 | 49.98% |
| 23:25 | 67.86% |
| 23:26 | 99.28% |
| 23:27 | 68.27% |
| 23:28 | 91.38% |

23:29 时，连续三个数据点超过 45%，高水位告警进入 `ALARM`，Application Auto Scaling 自动把任务数从 4 调到 8：

```text
Successfully set desired count to 8.
```

扩容完成后：

```text
Desired: 8
Running: 8
Pending: 0
```

![ECS 自动扩容到 8 个任务](./screenshots/14-ecs-scaleout-to-8.png)

目标组最终有 8 个 `Healthy` 目标，分布在 `ap-southeast-2a` 和 `ap-southeast-2b`：

![目标组八个健康目标](./screenshots/15-target-group-8-healthy.png)

ECS 任务分布为：

```text
ap-southeast-2a: 4 个 HEALTHY 任务
ap-southeast-2b: 4 个 HEALTHY 任务
```

扩容完成后再次发送 24 次请求，八个实例全部收到了流量：

| 实例 | 请求数 |
| --- | ---: |
| `ip-10-0-10-201...` | 4 |
| `ip-10-0-11-154...` | 4 |
| `ip-10-0-11-201...` | 3 |
| `ip-10-0-11-66...` | 3 |
| `ip-10-0-10-192...` | 3 |
| `ip-10-0-10-189...` | 3 |
| `ip-10-0-10-171...` | 2 |
| `ip-10-0-11-110...` | 2 |

压力测试期间共完成：

```text
success=4751
errors=1
instances=7
```

成功率约为 `99.98%`。第 8 个实例是在测试窗口后半段才完成注册，因此请求统计中看到 7 个实例；压力结束后目标组已有 8 个健康实例。

极端压力期间，ECS 曾自动替换 3 个健康检查抖动任务；ALB 和网站仍然可用。这说明当前健康检查超时对于 64 并发的高压测试偏紧，展示环境不影响，但生产环境应结合真实流量调整健康检查超时和任务规格。

ECS 服务页同时展示了扩容前后的 CPU 曲线：

![ECS CPU 利用率曲线](./screenshots/16-ecs-cpu-metrics.png)

负载结束后再次执行完整 HTTP 冒烟测试，六组图片转换、页面、静态资源和非法图片校验全部通过。

## 6. 自动缩容

压力停止后，CPU 在 23:30 回落到约 `7.67%`，随后稳定在约 `5%`。低水位告警需要连续 15 个一分钟数据点低于 `40.5%`，因此在 23:46 进入 `ALARM`，Application Auto Scaling 开始按 300 秒冷却时间逐步缩容：

| 时间 | 自动调整结果 |
| --- | --- |
| 23:29 | 扩容到 8 个任务 |
| 23:46 | 缩容到 7 个任务 |
| 23:52 | 缩容到 6 个任务 |
| 23:58 | 缩容到 5 个任务 |
| 00:04 | 缩容到 4 个任务 |

所有扩缩活动均返回 `Successful`。最终状态：

```text
Desired: 4
Running: 4
Pending: 0
```

四个任务继续均匀分布在两个可用区：

```text
ap-southeast-2a: 10.0.10.189、10.0.10.192
ap-southeast-2b: 10.0.11.201、10.0.11.66
```

最终再发送 12 次请求，四个实例全部收到流量：

```text
ip-10-0-11-66...   4
ip-10-0-10-192...  3
ip-10-0-11-201...  3
ip-10-0-10-189...  2
instances=4 requests=12
```

## 7. 实验结论

1. ALB 能把请求分散到多个 ECS 任务，基线 40 次请求覆盖全部 4 个实例。
2. 四个 Fargate 任务均能被目标组正常注册并通过健康检查。
3. CPU 连续超过 45% 后，目标跟踪策略自动将 Desired Count 从 4 扩到 8。
4. 并发图片处理期间共完成 4,751 次成功转换，仅出现 1 次短暂连接错误。
5. 压力结束后经过 15 分钟低水位确认，系统按 5 分钟冷却时间从 8 自动回落到 4。
6. 当前配置实现了“最低 4 个、峰值最多 8 个”的动态容量范围，符合展示环境的成本和可用性要求。
