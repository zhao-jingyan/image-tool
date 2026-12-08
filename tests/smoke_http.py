"""对已经启动的服务执行真实 HTTP 验证，不向服务端持久化图片。"""

import argparse
import json
import uuid
from io import BytesIO
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw


def sample_image(format):
    """生成含渐变、线条与透明区域的真实可解码图片。"""
    with Image.new("RGBA", (960, 640), (0, 0, 0, 0)) as image:
        draw = ImageDraw.Draw(image)
        for y in range(80, 560):
            draw.line((80, y, 880, y), fill=(95, 80 + y // 5, 210, 230))
        draw.ellipse((520, 120, 800, 400), fill=(255, 214, 128, 255))
        draw.polygon(((80, 560), (350, 220), (620, 560)), fill=(45, 70, 110, 255))
        draw.polygon(((400, 560), (660, 300), (880, 560)), fill=(90, 110, 160, 255))
        buffer = BytesIO()
        if format == "JPEG":
            with image.convert("RGB") as rgb:
                rgb.save(buffer, format)
        else:
            image.save(buffer, format)
        return buffer.getvalue()


def multipart(image, fields):
    boundary = "image-tool-" + uuid.uuid4().hex
    body = BytesIO()
    for name, value in fields.items():
        body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="sample.png"\r\nContent-Type: image/png\r\n\r\n'.encode())
    body.write(image)
    body.write(f"\r\n--{boundary}--\r\n".encode())
    return boundary, body.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    with urlopen(base + "/health", timeout=10) as response:
        assert response.status == 200
        assert json.load(response) == {"status": "ok"}
    for path, content_type in (("/", "text/html"), ("/static/style.css", "text/css"),
                               ("/static/app.js", "text/javascript")):
        with urlopen(base + path, timeout=10) as response:
            assert response.status == 200
            assert response.headers.get_content_type() == content_type
            assert response.read()
    count = 0
    for source in ("PNG", "JPEG"):
        image = sample_image(source)
        for target in ("jpeg", "png", "webp"):
            boundary, body = multipart(image, dict(max_width=320, max_height=200,
                                                   format=target, quality=80))
            request = Request(base + "/api/process", data=body,
                              headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
            with urlopen(request, timeout=30) as response:
                data = response.read()
                assert response.status == 200
                assert response.headers.get_content_type() == f"image/{target}"
                assert response.headers["X-Image-Width"] == "300"
                assert response.headers["X-Image-Height"] == "200"
                extension = "jpg" if target == "jpeg" else target
                assert f"processed.{extension}" in response.headers["Content-Disposition"]
                with Image.open(BytesIO(data)) as result:
                    result.load()
                    assert result.size == (300, 200)
                    assert result.format == target.upper()
                    if source == "PNG" and target == "jpeg":
                        assert min(result.getpixel((0, 0))) >= 250
                    if source == "PNG" and target in {"png", "webp"}:
                        assert result.convert("RGBA").getpixel((0, 0))[3] == 0
                count += 1
                change = (len(data) - len(image)) / len(image) * 100
                print(f"PASS {source} -> {target.upper()} | 960x640 -> 300x200 | {len(image)} -> {len(data)} bytes ({change:+.1f}%)")
    boundary, body = multipart(b"not an image", dict(max_width=320, max_height=200,
                                                   format="jpeg", quality=80))
    try:
        urlopen(Request(base + "/api/process", data=body,
                        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}), timeout=10)
        raise AssertionError("Invalid image was accepted")
    except HTTPError as error:
        assert error.code == 400
        assert json.load(error)["error"]["code"] == "INVALID_IMAGE"
    print(f"PASS health, page, assets, {count} real HTTP conversions, invalid image")


if __name__ == "__main__":
    main()
