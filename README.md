# 轻图工坊

本地在线图片处理工具。单个 Flask 服务提供中文网页和 Pillow 图片处理接口，无数据库、无前端构建过程、无 CDN。支持原生 Python、Linux Docker 容器和 AWS 展示环境运行。

## 环境与安装

需要 Python 3.10 或更新版本（本项目在 Python 3.13 上验证）。以下命令均从本目录执行。

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
$env:PORT = "18080"
.\.venv\Scripts\python.exe app.py
```

macOS / Linux：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt
.venv/bin/python app.py
```

直接使用虚拟环境里的解释器，无需激活或修改 PowerShell 执行策略。[requirements.txt](./requirements.txt) 固定直接依赖，[requirements.lock.txt](./requirements.lock.txt) 进一步固定传递依赖；Gunicorn 仅在非 Windows 平台安装。

Windows 按上面的命令启动后，浏览器打开 **http://127.0.0.1:18080**；macOS / Linux 按上面的默认命令启动后，打开 **http://127.0.0.1:8080**。代码默认绑定 `127.0.0.1:8080`，Windows 示例额外设置了 `PORT=18080`。调试器默认禁用；在启动终端中按 **Ctrl+C** 停止服务。

修改监听地址与端口（PowerShell）：

```powershell
$env:HOST = "127.0.0.1"
$env:PORT = "8081"
.\.venv\Scripts\python.exe app.py
```

Linux / macOS 可用 `HOST=127.0.0.1 PORT=8081 .venv/bin/python app.py`。绑定 `0.0.0.0` 后可通过本机局域网 IP 访问；浏览器中应输入实际 IP，不输入 `0.0.0.0`。

如果 Windows 启动提示“以一种访问权限不允许的方式做了一个访问套接字的尝试”，可用 `netsh interface ipv4 show excludedportrange protocol=tcp` 检查系统保留端口。本次开发机器的 8080 位于保留区间，因此 Windows 安装示例已设置 **18080**；若在新终端重新启动，需要再次设置：

```powershell
$env:PORT = "18080"
.\.venv\Scripts\python.exe app.py
```

此时访问 **http://127.0.0.1:18080**。本 README 下方的 PowerShell 接口命令均使用 18080；macOS / Linux 默认使用 8080。其他机器若未保留 8080，也可以不设置 `PORT` 而直接使用默认端口。

## 使用

1. 点击或拖入一张 JPG / PNG，查看文件名、真实预览尺寸和文件大小。
2. 设置最大宽高（1～4096）、输出格式及 JPEG/WebP 质量（10～95）。PNG 为无损输出。
3. 点击“开始处理”，查看真实前后尺寸与大小。文件体积可能增大，页面会如实提示。
4. 点击“下载图片”。修改设置后原结果失效，再次处理即可生成新结果；换图也会清除旧结果。

## 验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Linux / macOS 将解释器替换为 `.venv/bin/python`。测试直接生成内存图片，覆盖健康检查、输入内容识别、三种格式、宽高边界、不放大、EXIF 朝向、透明合成/保留、灰度/调色板/CMYK、缺失和非法参数、损坏文件、10 MiB 边界、超大像素、内存上传及统一错误结构。

健康检查（Windows 使用 `curl.exe`，Linux / macOS 使用 `curl`）：

```powershell
curl.exe http://127.0.0.1:18080/health
```

成功时返回 HTTP 200 和 `{"status":"ok"}`。该接口不依赖图片。macOS / Linux 默认端口为 8080，运行相同命令时使用 `curl` 并将地址端口改为 8080。

启动服务后，还可运行真实 HTTP 冒烟测试（内存生成测试图片，实际上传并重新解码三种格式响应）：

```powershell
.\.venv\Scripts\python.exe tests/smoke_http.py --base-url http://127.0.0.1:18080
```

该测试验证首页、静态资源、健康检查、两种输入到三种输出、尺寸、下载头、透明背景和错误响应；macOS / Linux 默认运行时请将地址端口改为 8080。该测试不替代浏览器的人工交互与手机布局验证。

## API

`GET /` 返回操作页面；`GET /health` 返回健康检查 JSON。

`POST /api/process` 使用 `multipart/form-data`：

| 字段 | 规则 |
| --- | --- |
| image | 必填，文件真实内容为 JPEG 或 PNG，最多 10 MiB |
| max_width / max_height | 必填，各为 1～4096 的整数 |
| format | 必填：`jpeg`、`png`、`webp` |
| quality | JPEG/WebP 必填，整数 10～95；PNG 忽略 |

```powershell
curl.exe -X POST http://127.0.0.1:18080/api/process -F "image=@example.png" -F "max_width=800" -F "max_height=600" -F "format=webp" -F "quality=80" --output processed.webp
```

将 `example.png` 替换为已有图片。成功响应直接返回图片二进制，携带正确的 `Content-Type`、`Content-Disposition: attachment; filename=processed.*`、`X-Image-Width` 和 `X-Image-Height`，并设置 `Cache-Control: no-store`。

错误统一返回 `{"error":{"code":"INVALID_IMAGE","message":"中文说明"}}`。参数、缺失文件和损坏内容返回 400；不正确的请求类型返回 415；文件/像素/请求大小超限返回 413；意外错误返回不暴露内部细节的 500。404/405 也返回统一 JSON。

## 限制与处理规则

- 仅单张 JPEG / PNG 输入，最多 10 MiB、2000 万像素。请求整体上限为 10 MiB + 64 KiB（为 multipart 边界预留空间）；表单最多 16 部分，非文件字段有大小限制。
- Pillow 按真实内容校验、完整解码；先纠正 EXIF 朝向，再等比例缩小，不放大。像素取整会有最多约一个像素的比例误差。
- JPEG 的透明区域合成白底；PNG/WebP 保留透明度。输出不携带原图 EXIF；未实现 ICC 色彩管理，专业印刷色彩可能变化。
- 动态 PNG 仅处理第一帧，输出静态图片。无批量、裁剪、账户或历史记录。
- 图片上传和处理均在内存中，覆盖 Werkzeug 默认磁盘暂存行为，不写服务器图片文件；浏览器对象 URL 在换图、参数改变和页面退出时释放。
- 浏览器预览受浏览器解码支持影响；客户端先做基本校验，服务端校验为最终准则。PNG 无损编码及格式转换不保证文件更小。
- 本地 Flask 启动器用于开发/演示，不作为正式公网生产服务器。接口没有并发限流，大规模访问需要限制 worker 数量、并发和请求频率。

## 文件说明

- [app.py](./app.py)：Flask 路由、内存上传、输入校验和 Pillow 处理。
- [templates/index.html](./templates/index.html)：中文操作页面及可访问的表单。
- [static/style.css](./static/style.css)：桌面与手机布局、预览和状态样式。
- [static/app.js](./static/app.js)：文件选择/拖放、预览、请求、结果及下载。
- [tests/test_app.py](./tests/test_app.py)：后端行为与边界测试。
- [tests/smoke_http.py](./tests/smoke_http.py)：对运行中的服务执行真实 HTTP 流程验证。
- [.gitignore](./.gitignore)：忽略虚拟环境、缓存、上传目录及本地产物。

## Docker 本地运行

需要安装并启动 Docker Desktop，使用 **Linux 容器模式**。以下命令都在本项目目录执行，不需要激活宿主机虚拟环境即可构建和启动容器。

### 构建

```powershell
docker desktop start
docker version
docker info --format '{{.OSType}}'
docker build --progress=plain -t light-image-tool:local .
docker image ls light-image-tool
```

`OSType` 应为 `linux`。首次构建会下载 Python 基础镜像和依赖，需要网络。[Dockerfile](./Dockerfile) 使用 `python:3.13-slim`，同时复制两份依赖文件（锁文件通过 `-r requirements.txt` 引用直接依赖），在 Linux 下安装 Gunicorn，并检查 JPEG/PNG/WebP 编码支持。只复制应用、模板和静态资源；[.dockerignore](./.dockerignore) 使用允许清单，虚拟环境、测试、上传图片、Git、文档和本地产物均不进入构建上下文。

运行时使用 UID/GID **10001:10001**，Gunicorn 直接作为主进程运行，绑定 **0.0.0.0:8080**，一个 worker、一个线程、请求超时 60 秒，日志输出到标准输出/标准错误。worker 心跳临时文件使用 `/dev/shm`；不创建图片持久卷。并发设置保守，以控制图片解码的内存开销，仍需按实际负载评估资源。

### 启动与访问

先停止占用 18080 的原生 Flask 服务（在其终端按 Ctrl+C）。已有同名容器时先确认其用途，不要覆盖或删除其他任务的容器。

```powershell
docker run -d --name light-image-tool --publish 127.0.0.1:18080:8080 --memory 1g light-image-tool:local
docker ps --filter 'name=light-image-tool'
docker logs light-image-tool
```

浏览器访问 **http://127.0.0.1:18080**。`127.0.0.1:18080:8080` 的左侧是宿主机端口，右侧是容器端口：

| 运行方式 | 监听/映射 | 浏览器访问 |
| --- | --- | --- |
| Windows 原生 Python | `PORT=18080`、`HOST=127.0.0.1` | `http://127.0.0.1:18080` |
| Linux/macOS 原生 Python 默认 | `127.0.0.1:8080` | `http://127.0.0.1:8080` |
| Docker Linux 容器 | 容器 `0.0.0.0:8080` → 宿主机 `127.0.0.1:18080` | `http://127.0.0.1:18080` |

容器端口固定为 8080，不受宿主机 PowerShell 的 `PORT` 环境变量影响；Gunicorn 不读取应用脚本的 `HOST`/`PORT`。如需更换宿主机端口，只修改映射左侧，例如 `127.0.0.1:18081:8080`，同步修改访问和测试 URL。绑定宿主机回环地址仅供本机访问。

### 健康检查与功能验证

```powershell
curl.exe --fail-with-body http://127.0.0.1:18080/health
docker exec light-image-tool id
docker inspect --format '{{.State.Health.Status}}' light-image-tool
.\.venv\Scripts\python.exe tests/smoke_http.py --base-url http://127.0.0.1:18080
```

预期健康接口为 HTTP 200 / `{"status":"ok"}`，进程 UID 为 `10001`，健康状态最终为 `healthy`。镜像每 30 秒用 Python 标准库访问容器内的 `/health`，单次探测超时 3 秒，启动宽限 15 秒，连续失败 3 次后为 `unhealthy`。首次检查可能仍为 `starting`，稍后重试即可。旧版 curl 不支持 `--fail-with-body` 时可用 `-f`；Linux/macOS 使用 `curl`。

HTTP 冒烟测试在宿主机虚拟环境运行，生成真实内存图片并上传到容器，验证首页/资源、JPEG/PNG 两种输入到三种输出、响应尺寸、文件格式、透明度、下载头和非法输入。宿主机尚无虚拟环境时按前文安装；不要将虚拟环境复制进镜像。

用已有真实图片手动验证下载（将路径替换为实际文件）：

```powershell
curl.exe --fail-with-body -X POST http://127.0.0.1:18080/api/process -F 'image=@example.png' -F 'max_width=300' -F 'max_height=450' -F 'format=webp' -F 'quality=80' --output processed.webp
```

浏览器还应分别选择 JPEG、PNG 和 WebP，检查预览、尺寸、体积变化、下载及错误提示，并在手机宽度检查操作。HTTP 测试不能替代这些人工界面验证。

### 日志、资源与清理

```powershell
docker logs --tail 100 light-image-tool
docker stats light-image-tool --no-stream
docker image inspect light-image-tool:local --format '{{.Size}}'
docker stop light-image-tool
docker rm light-image-tool
docker ps -a --filter 'name=light-image-tool'
```

保留镜像 **`light-image-tool:local`** 用于下一阶段。只在不再需要时手动运行 `docker image rm light-image-tool:local`；不要使用全局 prune 清理其他项目。实际验证证据见[容器化验证记录](./docs/container-verification.md)。

### 常见问题

| 问题 | 处理 |
| --- | --- |
| Docker 无法连接服务端 | 启动 Docker Desktop，确认 Linux 容器模式后重试；非 Desktop 环境启动自己的 Docker Engine |
| 基础镜像或依赖下载失败 | 检查 Docker Desktop 网络/代理及镜像仓库连接，然后重新构建；不删除锁定依赖 |
| 18080 被占用 | 先停止原生应用，或更换映射左侧端口并更新访问 URL |
| 容器名已经存在 | 用 `docker ps -a` 确认用途；只停止和删除当前项目的测试容器 |
| `gunicorn: not found` / 模块导入失败 | 确认从本项目根目录构建，并同时复制两份依赖文件；依赖按 Linux 标记安装 |
| 页面/样式缺失 | 检查模板与静态资源复制规则和构建上下文允许清单 |
| `unhealthy` / 上传失败 | 查看容器日志与健康检查详情；确认监听 8080，检查内存限制和 `OOMKilled` 状态 |

`--memory 1g` 是容器总内存上限，`docker stats` 是采样快照，并非峰值内存或性能压测。当前未实现请求限流。对大图片或高并发负载，需进一步测量和调整 worker、超时及内存。

## AWS 云部署（当前已暂停）

应用已完成 AWS 展示环境部署，并在 2026-12-09 停止运行时资源以避免继续计费：

- 当前状态：已暂停，ECS、ALB、NAT Gateway、VPC、Route 53、ACM 和 ECR 已清理
- Region：`ap-southeast-2`
- 镜像：`linux/amd64`，Docker Hub 镜像仍保留
- 运行：ECS Fargate，最低 4 个任务，最高自动扩到 8 个
- 入口：Application Load Balancer + Route 53
- 历史域名：`image.lonelycat.me`，域名注册仍有效
- HTTPS：ACM 证书已签发，HTTP 自动跳转 HTTPS
- 健康检查：`/health`
- 历史公网地址：<https://image.lonelycat.me>

需要恢复时，可按文档重新创建 CloudFormation 栈、ACM 证书和 Route 53 托管区。完整的目标任务、CLI 部署命令、资源状态、运行验收和截图见
[AWS 部署交付文档](./docs/aws-demo-delivery.md)。

四个实例的请求分发、CPU 扩容和自动缩容实验见
[AWS 负载均衡与动态扩缩实验](./docs/aws-load-balancing-experiment.md)。
