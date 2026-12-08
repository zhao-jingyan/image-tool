# 轻图工坊：第二阶段容器化验证记录

验证日期：2026-12-02（Asia/Shanghai）。容器化实现、构建及接口验证已完成；浏览器人工交互与手机布局未验证，不据此声称全部人工验收通过。

## 实现与环境

- 新增 [Dockerfile](../Dockerfile)：基础镜像 `python:3.13-slim`，实际构建时为 Python **3.13.18**、`linux/amd64`。本次基础镜像解析摘要为 `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`；标签未来可能更新，摘要记录用于追溯本次构建。
- 新增 [.dockerignore](../.dockerignore)：仅允许构建指令、两份依赖文件、应用、模板和静态资源进入上下文。构建输出显示应用上下文约 **34.18 kB**；虚拟环境、Git、测试、文档及本地图片不进入应用镜像。
- 原锁文件引用 `requirements.txt`，因此 Dockerfile 同时复制两份依赖清单。依赖版本未修改，Linux 条件依赖 Gunicorn **23.0.0** 正常安装。`pip check` 和 JPEG/PNG/WebP 编码支持检查均通过。
- Gunicorn 使用一个 worker、一个线程、60 秒超时，监听 **0.0.0.0:8080**，UID/GID 为 **10001:10001**。日志进入标准输出/标准错误，worker 心跳位于 `/dev/shm`，图片不落盘。
- 内置 Python 标准库健康探测，每 30 秒检查 `/health`，检查 HTTP 状态和 JSON 内容；超时、启动宽限、失败次数分别为 5 秒、15 秒、3 次。
- Docker Desktop **4.55.0**，Docker Engine/CLI **29.1.3**，`desktop-linux` context，服务端 `OSType=linux`。开始时 Docker Desktop 未运行，已用 `docker desktop start` 启动。
- 宿主机 18080 启动前无监听者，容器映射为 **127.0.0.1:18080:8080**，内存限制 **1 GiB**。未修改应用核心代码、现有依赖或任务书。

## 实际执行结果

| 操作 | 实际命令或检查 | 结果 |
| --- | --- | --- |
| 启动 Docker | `docker desktop start` | 成功 |
| 引擎检查 | `docker version`、`docker info --format '{{.OSType}}'` | Linux 服务端正常连接 |
| 构建 | `docker build --progress=plain -t light-image-tool:local .` | 退出码 0，成功导出并命名镜像 |
| 启动容器 | `docker run -d --name light-image-tool --publish 127.0.0.1:18080:8080 --memory 1g light-image-tool:local` | 成功，容器 ID 前缀 `1c9e39c46fa3` |
| 宿主机自动测试 | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | **21 项通过** |
| Linux 容器自动测试 | 使用同一镜像，额外只读挂载本项目 `tests` 到 `/app/tests`，设置 `--network none`，运行 `python -m unittest discover -s tests -v` | **21 项通过**；临时测试容器通过 `--rm` 自动删除 |
| 依赖检查 | 宿主机及容器内 `python -m pip check` | `No broken requirements found.` |
| HTTP 测试 | `.\.venv\Scripts\python.exe tests/smoke_http.py --base-url http://127.0.0.1:18080` | 健康接口、首页、静态资源、6 次转换及非法图片均通过 |
| 运行身份 | `docker exec light-image-tool id` | `uid=10001 gid=10001 groups=10001` |
| 健康状态 | `docker inspect --format '{{.State.Health.Status}}' light-image-tool` | **healthy**，失败计数 0，已记录探测退出码 0 |
| 内存与 OOM | `docker stats light-image-tool --no-stream`、检查 `.State.OOMKilled` | 见下方快照，`OOMKilled=false` |
| 文件系统 | `docker exec light-image-tool ls -la /app`、`docker diff light-image-tool` | 应用目录仅含运行文件；`docker diff` 无输出 |
| 真实下载文件查看 | 从容器 API 获取并保存 JPEG、PNG、WebP，再使用图片读取工具逐一打开 | 三种均正常显示；JPEG 为白底，PNG/WebP 保留透明度 |
| 浏览器上传/点击/下载及手机布局 | 查询浏览器工具的可用环境 | **未验证**：返回 `apps=[]`、`browsers=[]`，没有可连接的浏览器；未保存或伪造浏览器截图 |

容器测试的可复现命令（PowerShell，从项目目录运行）：

```powershell
$testDirectory = Join-Path (Get-Location) 'tests'
docker run --rm --name light-image-tool-unit --network none --mount "type=bind,source=$testDirectory,target=/app/tests,readonly" light-image-tool:local python -m unittest discover -s tests -v
```

测试目录只挂载到临时测试容器，没有复制进最终镜像。

## 构建和镜像证据

保留镜像名：**`light-image-tool:local`**。

镜像 ID：`sha256:ca139e1c4c98229d960427529316d4bf8853972a6b90b0496efd64004b5d2364`。

`docker image ls light-image-tool` 的实际输出：

```text
IMAGE                    ID             DISK USAGE   CONTENT SIZE   EXTRA
light-image-tool:local   ca139e1c4c98        214MB         52.6MB   U
```

上表采集于容器仍在运行时，`U` 表示使用中；清理后镜像仍保留。`docker image inspect ... --format '{{.Size}}'` 返回 **52,575,549 字节**。这里分别保留 Docker 29 显示的磁盘占用和内容大小，不将两者混为同一统计口径；压缩内容/解包占用的说明可参见 [Docker 官方文档](https://docs.docker.com/learn/content/shrink-your-image-with-multi-stage-builds/)。

构建成功输出摘录：

```text
#8 No broken requirements found.
#12 naming to docker.io/library/light-image-tool:local done
#12 unpacking to docker.io/library/light-image-tool:local 0.5s done
```

完整构建输出保留于 [docker-build.txt](./docker-build.txt)。PowerShell 将 Docker 在 stderr 输出的构建进度标记成 `NativeCommandError` 展示信息；实际构建退出码为 **0**，成功导出镜像并完成了后续运行验证。

## 三种格式真实 HTTP 验证

测试生成 960 × 640 的真实 PNG/JPEG 图片，通过宿主机映射端口提交到容器，要求最大 320 × 200，返回图片均为 **300 × 200**，保持比例且满足两个尺寸上限。测试重新解码结果并检查真实格式、响应尺寸、MIME、下载文件名、透明度及中文错误结构。

| 输入 → 输出 | 输入字节 | 输出字节 | 大小变化 |
| --- | ---: | ---: | ---: |
| PNG → JPEG | 8,627 | 4,886 | -43.4% |
| PNG → PNG | 8,627 | 9,826 | +13.9% |
| PNG → WebP | 8,627 | 3,548 | -58.9% |
| JPEG → JPEG | 20,618 | 5,069 | -75.4% |
| JPEG → PNG | 20,618 | 15,033 | -27.1% |
| JPEG → WebP | 20,618 | 2,066 | -90.0% |

PNG 输出增大时按真实大小记录，不声称一定压缩成功。非法图片得到 HTTP **400** / `INVALID_IMAGE`，服务继续正常响应。完整输出见 [docker-http-smoke.txt](./docker-http-smoke.txt)。额外下载的三种格式样本位于项目的 `.local/container-downloads/`，仅为宿主机测试产物，已由 Git 和 Docker 忽略。

## 资源观察

一次真实输出：

```text
CONTAINER ID   NAME               CPU %     MEM USAGE / LIMIT   MEM %     NET I/O        BLOCK I/O   PIDS
1c9e39c46fa3   light-image-tool   0.01%     44.21MiB / 1GiB     4.32%     101kB / 79kB   0B / 0B     2
```

随后保存在 [docker-inspection.json](./docker-inspection.json) 的快照为 **44.15 MiB / 1 GiB**，CPU **0.02%**、2 个进程、`OOMKilled=false`。这是小图测试后的采样快照，**不是峰值内存、吞吐量或高并发压测结论**；不能据此推断任意图片负载都只占用约 44 MiB。

Gunicorn 启动与 API 日志见 [docker-runtime.txt](./docker-runtime.txt)，包括监听 `0.0.0.0:8080`、成功转换的 200 响应和非法输入的 400 响应。

## 清理结果与后续工作

实际执行：

```powershell
docker stop light-image-tool
docker inspect --format 'Status={{.State.Status}} ExitCode={{.State.ExitCode}} OOMKilled={{.State.OOMKilled}}' light-image-tool
docker rm light-image-tool
docker ps -a --filter 'name=light-image-tool'
docker image ls light-image-tool
```

停止状态为 **exited / ExitCode=0 / OOMKilled=false**。删除容器后查询只返回表头，无本项目测试容器残留；**`light-image-tool:local` 镜像仍保留**。完整结果见 [docker-cleanup.txt](./docker-cleanup.txt)。未删除其他项目资源，未进行 Docker Hub 登录、镜像推送或 AWS 操作。

后续仍需在有浏览器的环境完成页面人工验收；发布前按部署目标验证对应 CPU 架构并进行负载测试。本次实际构建和运行的架构为 **linux/amd64**，未验证 ARM64。之后可将保留镜像打标签为 Docker Hub/ECR 的目标仓库名再推送；ECS 任务定义需单独配置健康检查，负载均衡器路径使用 `/health`。
