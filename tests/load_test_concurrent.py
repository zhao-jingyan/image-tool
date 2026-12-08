"""并发请求图片处理接口，用于观察 ALB 分发和 ECS 动态扩容。"""

import argparse
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from smoke_http import multipart, sample_image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="https://image.lonelycat.me")
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--workers", type=int, default=24)
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    image = sample_image("PNG")
    instances = Counter()
    successes = 0
    errors = 0
    deadline = time.monotonic() + args.duration

    def request_once():
        boundary, body = multipart(
            image,
            {"max_width": "1200", "max_height": "800", "format": "png"},
        )
        request = Request(
            base + "/api/process",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with urlopen(request, timeout=30) as response:
            response.read()
            return response.headers["X-Service-Instance"]

    def work():
        local_successes = 0
        local_errors = 0
        local_instances = Counter()
        while time.monotonic() < deadline:
            try:
                local_instances[request_once()] += 1
                local_successes += 1
            except (HTTPError, OSError):
                local_errors += 1
        return local_instances, local_successes, local_errors

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(work) for _ in range(args.workers)]
        for future in as_completed(futures):
            local_instances, local_successes, local_errors = future.result()
            instances.update(local_instances)
            successes += local_successes
            errors += local_errors

    for instance, count in instances.most_common():
        print(f"{instance} {count}")
    print(f"success={successes} errors={errors} instances={len(instances)}")


if __name__ == "__main__":
    main()
