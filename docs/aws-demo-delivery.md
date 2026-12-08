# 轻图工坊 AWS 部署

> 当前状态：2026-12-09 已删除运行时资源以停止持续计费。ECS、ALB、NAT Gateway、VPC、Route 53、ACM 和 ECR 均已清理；Namecheap 域名注册和 Docker Hub 镜像保留。下文记录原展示环境的部署过程、验收结果和恢复方法。

| 项目 | 结果 |
| --- | --- |
| 当前运行状态 | 已暂停并清理 |
| 部署日期 | 2026-12-08 |
| AWS 账号 | `726016642391` |
| AWS Region | `ap-southeast-2`（悉尼） |
| 应用 | Flask + Pillow + Gunicorn 图片处理服务 |
| 公开地址 | <https://image.lonelycat.me> |
| 域名 | `lonelycat.me`，Namecheap 学生计划免费域名 |
| DNS | Route 53，Hosted Zone `Z041070621VQDXHK9I6CC` |
| HTTPS | ACM 证书已签发并绑定 ALB |
| 容器运行方式 | ECS Fargate，动态 `4～8` 个任务，单任务 `0.25 vCPU / 1 GB` |
| 镜像架构 | `linux/amd64` |
| 镜像仓库 | Amazon ECR 和 Docker Hub |

## 1. 目标任务

本次工作是把轻图工坊从本地 Docker 应用部署到 AWS，并跑通一条可以通过 CLI 重复执行的展示环境链路。目标与实际结果如下：

| 任务 | 状态 | 实际结果 |
| --- | --- | --- |
| 创建 Dockerfile 并构建镜像 | 完成 | 已构建 `linux/amd64` 镜像，并完成本地容器测试 |
| 推送 Docker Hub | 完成 | `zhaojingyan/image-tool-web:latest`、`amd64-lb-v1` |
| 创建 ECR 并推送镜像 | 完成 | `light-image-tool-web:20261208-lb-v1` |
| 自定义 VPC | 完成 | 两个公共子网、两个私有子网、IGW、NAT、路由表和安全组 |
| ECS 集群与服务 | 完成 | Fargate 服务 `ACTIVE`，实验后回落至基准 4 个任务 |
| 应用负载均衡器 | 完成 | ALB 跨两个可用区，Target 状态为 `healthy` |
| Route 53 自定义 DNS | 完成 | `image.lonelycat.me` 指向 ALB |
| ACM HTTPS | 完成 | 证书 `ISSUED`，HTTP 自动跳转 HTTPS |
| 图片处理验收 | 完成 | 六组真实 HTTP 格式转换全部通过 |

### 网络与访问链路

```text
公网用户
  |
  | image.lonelycat.me
  v
Route 53
  |
  v
Application Load Balancer
  |- HTTP 80  -> 301 重定向到 HTTPS
  |- HTTPS 443 -> Target Group: light-image-tool-tg
  |
  v
ECS Fargate（私有子网，容器端口 8080）
  |
  v
ECR: light-image-tool-web:20261208-lb-v1

私有子网访问互联网
  |
  v
NAT Gateway（公共子网） -> Internet Gateway
```

关键资源：

| 资源 | 标识或地址 |
| --- | --- |
| CloudFormation Foundation 栈 | `light-image-tool-foundation` |
| CloudFormation App 栈 | `light-image-tool-app` |
| VPC | `vpc-06211b9eff95a0e06`，`10.0.0.0/16` |
| 公共子网 | `subnet-0dd1b864270435d66`、`subnet-0241f329909ba7a81` |
| 私有子网 | `subnet-0b8d00203039c812e`、`subnet-01ef567dc22e09bd2` |
| ECS Cluster | `light-image-tool-cluster` |
| ECS Service | `light-image-tool-service` |
| Task Definition | `light-image-tool-task:4` |
| ALB | `light-image-tool-alb` |
| Target Group | `light-image-tool-tg` |
| ALB DNS | `light-image-tool-alb-374443306.ap-southeast-2.elb.amazonaws.com` |
| Route 53 Hosted Zone | `Z041070621VQDXHK9I6CC` |
| ACM Certificate | `arn:aws:acm:ap-southeast-2:726016642391:certificate/957416eb-00f1-4341-84fa-8d95c5958957` |

## 2. 部署方法（CLI 命令）

基础设施使用 CloudFormation 描述，实际创建、查询、更新和清理全部通过 AWS CLI 完成。

模板位置：

- [aws-foundation.yaml](../infra/aws-foundation.yaml)
- [aws-app.yaml](../infra/aws-app.yaml)

### 2.1 登录并校验环境

```sh
aws --version
aws login --region ap-southeast-2 --no-cli-pager
aws sts get-caller-identity
```

```sh
aws cloudformation validate-template \
  --region ap-southeast-2 \
  --template-body file://infra/aws-foundation.yaml

aws cloudformation validate-template \
  --region ap-southeast-2 \
  --template-body file://infra/aws-app.yaml
```

### 2.2 创建 VPC、网络和 ECR

```sh
aws cloudformation create-stack \
  --region ap-southeast-2 \
  --stack-name light-image-tool-foundation \
  --template-body file://infra/aws-foundation.yaml \
  --parameters \
    ParameterKey=ProjectName,ParameterValue=light-image-tool \
  --tags \
    Key=Project,Value=light-image-tool \
    Key=Purpose,Value=demo \
  --on-failure ROLLBACK

aws cloudformation wait stack-create-complete \
  --region ap-southeast-2 \
  --stack-name light-image-tool-foundation
```

读取 VPC、子网、安全组和 ECR 地址：

```sh
aws cloudformation describe-stacks \
  --region ap-southeast-2 \
  --stack-name light-image-tool-foundation \
  --query 'Stacks[0].Outputs' \
  --output table
```

### 2.3 构建镜像并推送 Docker Hub、ECR

```sh
docker pull --platform linux/amd64 python:3.13-slim

docker buildx build \
  --platform linux/amd64 \
  --progress=plain \
  --load \
  -t zhaojingyan/image-tool-web:amd64-lb-v1 \
  -t light-image-tool:amd64-lb-v1 \
  .
```

启动本地容器并执行完整冒烟测试：

```sh
docker run -d \
  --platform linux/amd64 \
  --name light-image-tool-lb-v1 \
  --publish 127.0.0.1:18081:8080 \
  --memory 1g \
  zhaojingyan/image-tool-web:amd64-lb-v1

.venv/bin/python tests/smoke_http.py \
  --base-url http://127.0.0.1:18081

docker stop light-image-tool-lb-v1
docker rm light-image-tool-lb-v1
```

推送到 ECR 和 Docker Hub：

```sh
aws ecr get-login-password --region ap-southeast-2 |
  docker login \
    --username AWS \
    --password-stdin \
    726016642391.dkr.ecr.ap-southeast-2.amazonaws.com

docker tag \
  zhaojingyan/image-tool-web:amd64-lb-v1 \
  726016642391.dkr.ecr.ap-southeast-2.amazonaws.com/light-image-tool-web:20261208-lb-v1

docker push \
  726016642391.dkr.ecr.ap-southeast-2.amazonaws.com/light-image-tool-web:20261208-lb-v1

docker tag zhaojingyan/image-tool-web:amd64-lb-v1 zhaojingyan/image-tool-web:latest
docker push zhaojingyan/image-tool-web:latest
docker push zhaojingyan/image-tool-web:amd64-lb-v1
```

ECR 镜像 digest：

```text
sha256:90f5f8325a3f6e0648352084e72e14d0527a7ebfd33001f5467184005be65a65
```

### 2.4 创建 Route 53 Hosted Zone 并切换 Nameserver

```sh
aws route53 create-hosted-zone \
  --name lonelycat.me \
  --caller-reference "light-image-tool-20261208" \
  --query '{HostedZoneId:HostedZone.Id,NameServers:DelegationSet.NameServers}' \
  --output json
```

本次生成的 Hosted Zone 为 `Z041070621VQDXHK9I6CC`，Namecheap 中填入的四个 Nameserver 为：

```text
ns-583.awsdns-08.net
ns-1475.awsdns-56.org
ns-257.awsdns-32.com
ns-1760.awsdns-28.co.uk
```

在 Namecheap 的 `Domain -> NAMESERVERS` 中选择 `Custom DNS`，填入以上四项并保存。域名最终解析由 Route 53 接管。

### 2.5 申请 ACM 证书并完成 DNS 验证

ALB 位于 `ap-southeast-2`，因此证书也必须在同一 Region 申请：

```sh
CERT_ARN=$(aws acm request-certificate \
  --region ap-southeast-2 \
  --domain-name image.lonelycat.me \
  --validation-method DNS \
  --key-algorithm RSA_2048 \
  --tags \
    Key=Project,Value=light-image-tool \
    Key=Purpose,Value=demo \
  --query CertificateArn \
  --output text)

aws acm describe-certificate \
  --region ap-southeast-2 \
  --certificate-arn "$CERT_ARN" \
  --query 'Certificate.DomainValidationOptions[0].ResourceRecord' \
  --output json
```

将返回的验证 CNAME 写入 Route 53。本次使用的值是：

```text
Name:  _3b1ddd00df6cec5e6f1a78feb2e4744e.image.lonelycat.me.
Type:  CNAME
Value: _0deeb29d4dae8954a00d0ac59cfcdeda.wzccmgtwzk.acm-validations.aws.
```

```sh
aws route53 change-resource-record-sets \
  --hosted-zone-id Z041070621VQDXHK9I6CC \
  --change-batch '{
    "Comment": "ACM DNS validation for image.lonelycat.me",
    "Changes": [{
      "Action": "UPSERT",
      "ResourceRecordSet": {
        "Name": "_3b1ddd00df6cec5e6f1a78feb2e4744e.image.lonelycat.me.",
        "Type": "CNAME",
        "TTL": 300,
        "ResourceRecords": [{
          "Value": "_0deeb29d4dae8954a00d0ac59cfcdeda.wzccmgtwzk.acm-validations.aws."
        }]
      }
    }]
  }'

aws acm wait certificate-validated \
  --region ap-southeast-2 \
  --certificate-arn "$CERT_ARN"
```

### 2.6 创建 ECS、ALB、HTTPS 和 Route 53 A 记录

子网 ID 是列表，传给 CloudFormation 时使用 JSON 数组：

```sh
aws cloudformation create-stack \
  --region ap-southeast-2 \
  --stack-name light-image-tool-app \
  --template-body file://infra/aws-app.yaml \
  --capabilities CAPABILITY_IAM \
  --parameters '[
    {"ParameterKey":"ProjectName","ParameterValue":"light-image-tool"},
    {"ParameterKey":"ImageUri","ParameterValue":"726016642391.dkr.ecr.ap-southeast-2.amazonaws.com/light-image-tool-web:20261208-lb-v1"},
    {"ParameterKey":"VpcId","ParameterValue":"vpc-06211b9eff95a0e06"},
    {"ParameterKey":"PublicSubnetIds","ParameterValue":"subnet-0dd1b864270435d66,subnet-0241f329909ba7a81"},
    {"ParameterKey":"PrivateSubnetIds","ParameterValue":"subnet-0b8d00203039c812e,subnet-01ef567dc22e09bd2"},
    {"ParameterKey":"AlbSecurityGroupId","ParameterValue":"sg-04309a3083978c96d"},
    {"ParameterKey":"EcsSecurityGroupId","ParameterValue":"sg-09eac5e477072a6a5"},
    {"ParameterKey":"DomainName","ParameterValue":"image.lonelycat.me"},
    {"ParameterKey":"HostedZoneId","ParameterValue":"Z041070621VQDXHK9I6CC"},
    {"ParameterKey":"CertificateArn","ParameterValue":"arn:aws:acm:ap-southeast-2:726016642391:certificate/957416eb-00f1-4341-84fa-8d95c5958957"},
    {"ParameterKey":"DesiredCount","ParameterValue":"4"},
    {"ParameterKey":"MinCapacity","ParameterValue":"4"},
    {"ParameterKey":"MaxCapacity","ParameterValue":"8"},
    {"ParameterKey":"CpuTargetUtilization","ParameterValue":"45"}
  ]' \
  --tags \
    Key=Project,Value=light-image-tool \
    Key=Purpose,Value=demo \
  --on-failure ROLLBACK

aws cloudformation wait stack-create-complete \
  --region ap-southeast-2 \
  --stack-name light-image-tool-app
```

如果应用栈已经存在，则用同一组参数执行 `update-stack`。本次实际就是先创建 HTTP 版本，再通过 CloudFormation 变更集增加 HTTPS、重定向和 A 记录。

### 2.7 验证运行状态

```sh
aws ecs describe-services \
  --region ap-southeast-2 \
  --cluster light-image-tool-cluster \
  --services light-image-tool-service

aws elbv2 describe-target-health \
  --region ap-southeast-2 \
  --target-group-arn \
  arn:aws:elasticloadbalancing:ap-southeast-2:726016642391:targetgroup/light-image-tool-tg/8ad85fa8779a9b67

curl -I http://image.lonelycat.me
curl --fail-with-body https://image.lonelycat.me/health

.venv/bin/python tests/smoke_http.py \
  --base-url https://image.lonelycat.me
```

### 2.8 清理资源

先删应用栈，再处理 ACM、Route 53 和基础栈：

```sh
aws cloudformation delete-stack \
  --region ap-southeast-2 \
  --stack-name light-image-tool-app

aws cloudformation wait stack-delete-complete \
  --region ap-southeast-2 \
  --stack-name light-image-tool-app

aws acm delete-certificate \
  --region ap-southeast-2 \
  --certificate-arn \
  arn:aws:acm:ap-southeast-2:726016642391:certificate/957416eb-00f1-4341-84fa-8d95c5958957

aws cloudformation delete-stack \
  --region ap-southeast-2 \
  --stack-name light-image-tool-foundation

aws cloudformation wait stack-delete-complete \
  --region ap-southeast-2 \
  --stack-name light-image-tool-foundation
```

ECR 仓库和 Route 53 Hosted Zone 不随基础栈一起删除，确认不再需要后单独清理：

```sh
aws ecr delete-repository \
  --region ap-southeast-2 \
  --repository-name light-image-tool-web \
  --force

aws route53 delete-hosted-zone \
  --id Z041070621VQDXHK9I6CC
```

删除 Route 53 Hosted Zone 前，需要先删除 ACM 验证 CNAME 等非默认记录。

## 3. 部署情况（截图）

### 3.1 CloudFormation

| 栈 | 状态 | 主要内容 |
| --- | --- | --- |
| `light-image-tool-foundation` | `CREATE_COMPLETE` | ECR、VPC、子网、NAT、路由和安全组 |
| `light-image-tool-app` | `UPDATE_COMPLETE` | ECS、ALB、HTTPS Listener、Route 53 A 记录、IAM 和日志 |

![CloudFormation 栈状态](./screenshots/01-cloudformation-stacks.png)

### 3.2 网络资源

VPC 使用 `10.0.0.0/16`；`ap-southeast-2a` 和 `ap-southeast-2b` 各有一个公共子网和一个私有子网。

![VPC 资源地图](./screenshots/06-vpc-resource-map.png)

![网络资源清单](./screenshots/02-network-resources.png)

### 3.3 ECS 与 ALB

应用栈创建了 ECS Cluster、Service、Task Definition、ALB、Target Group、CloudWatch Log Group 和任务 IAM 角色。

![应用部署资源清单](./screenshots/03-application-resources.png)

ALB 在 80 端口执行 301 跳转，在 443 端口使用 ACM 证书并转发到 `light-image-tool-tg`：

![ALB HTTPS 侦听器](./screenshots/11-alb-https-listeners.png)

### 3.4 Route 53

Namecheap 中的 Nameserver 已切换到四个 AWS 地址：

![Namecheap 自定义 Nameserver](./screenshots/07-namecheap-route53-nameservers.png)

Route 53 中存在 `image.lonelycat.me` 的 A 别名记录和 ACM 验证 CNAME：

![Route 53 记录](./screenshots/09-route53-records.png)

托管区域列表：

![Route 53 Hosted Zone](./screenshots/07-route53-hosted-zone.png)

### 3.5 ACM

证书状态为 `ISSUED`，域名 `image.lonelycat.me`，验证方式为 DNS，并已关联 ALB：

![ACM 已签发证书](./screenshots/08-acm-issued.png)

## 4. 运行情况

### 4.1 服务状态

| 检查项 | 结果 |
| --- | --- |
| ECS Service | `ACTIVE` |
| 期望任务数 | 4 |
| 运行任务数 | 4 |
| 待处理任务数 | 0 |
| Task Definition | `light-image-tool-task:4` |
| Task CPU 架构 | `X86_64` |
| ALB Target | 当前 4 个任务全部 `healthy` |
| HTTP 访问 | HTTP 301，跳转到 HTTPS |
| HTTPS `/health` | HTTP 200，`{"status":"ok"}` |

![ECS 四任务与目标健康状态](./screenshots/12-ecs-autoscaling-baseline-4.png)

### 4.2 功能验收

使用 `tests/smoke_http.py` 对最终 HTTPS 地址完成真实上传和下载测试：

```text
PASS PNG -> JPEG
PASS PNG -> PNG
PASS PNG -> WEBP
PASS JPEG -> JPEG
PASS JPEG -> PNG
PASS JPEG -> WEBP
PASS health, page, assets, 6 real HTTP conversions, invalid image
```

### 4.3 最终页面

![HTTPS 最终网站首页](./screenshots/10-final-site-https.png)

### 4.4 展示环境注意事项

- ECS 基准为 4 个任务，Application Auto Scaling 的范围是 4～8，按平均 CPU 45% 动态调整。
- 请求分发和动态扩缩实验结果见 [负载均衡与动态扩缩实验](./aws-load-balancing-experiment.md)。
- NAT Gateway 和 ALB 按小时计费，即使 ECS 任务停止也不会停止这两项费用。
- 展示结束后应按“清理资源”顺序删除应用栈、基础栈、ECR、ACM 证书和 Route 53 Hosted Zone。
- 域名来自 GitHub Student Developer Pack 的 Namecheap 免费域名，有效期一年；Namecheap 自动续费已关闭。

截图原文件位于 [screenshots](./screenshots)，基础设施模板位于 [infra](../infra)。
