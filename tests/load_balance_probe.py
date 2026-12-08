"""重复请求服务，统计 ALB 实际转发到的实例。"""

import argparse
import json
from collections import Counter
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="https://image.lonelycat.me")
    parser.add_argument("--requests", type=int, default=40)
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    instances = Counter()
    for _ in range(args.requests):
        with urlopen(base + "/health", timeout=10) as response:
            assert response.status == 200
            assert json.load(response) == {"status": "ok"}
            instances[response.headers["X-Service-Instance"]] += 1

    for instance, count in instances.most_common():
        print(f"{instance} {count}")
    print(f"instances={len(instances)} requests={args.requests}")


if __name__ == "__main__":
    main()
