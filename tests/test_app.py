import struct
import unittest
import zlib
from io import BytesIO
from unittest.mock import patch

from PIL import Image
from werkzeug.datastructures import FileStorage
from werkzeug.test import encode_multipart

from app import MAX_FILE_BYTES, app


def picture(mode="RGB", size=(120, 80), color=None, format="PNG", **options):
    stream = BytesIO()
    with Image.new(mode, size, color or ("#6d5ce7" if mode == "RGB" else 0)) as image:
        image.save(stream, format=format, **options)
    return stream.getvalue()


class ImageToolTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def process(self, image=None, omit=(), **fields):
        data = dict(max_width="60", max_height="60", format="jpeg", quality="80")
        data.update(fields)
        data["image"] = FileStorage(BytesIO(picture() if image is None else image),
                                    "../../unsafe.png", content_type="image/png")
        for name in omit:
            data.pop(name, None)
        # Werkzeug 测试构造器默认将大请求写临时文件，这里也显式使用内存。
        boundary, body = encode_multipart(data)
        return self.client.post("/api/process", data=body,
                                content_type=f"multipart/form-data; boundary={boundary}")

    def assert_error(self, response, status=400, code=None):
        self.assertEqual(response.status_code, status, response.data[:250])
        error = response.get_json()["error"]
        self.assertTrue(error["message"])
        if code:
            self.assertEqual(error["code"], code)

    def test_health_and_page(self):
        health = self.client.get("/health")
        self.assertEqual(health.get_json(), {"status": "ok"})
        self.assertTrue(health.headers["X-Service-Instance"])
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("轻图工坊", page.get_data(as_text=True))

    def test_conversion_formats_dimensions_headers(self):
        for source_format in ("PNG", "JPEG"):
            for target in ("jpeg", "png", "webp"):
                with self.subTest(source=source_format, target=target):
                    response = self.process(picture(format=source_format), format=target)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.mimetype, f"image/{target}")
                    extension = "jpg" if target == "jpeg" else target
                    self.assertIn(f"processed.{extension}", response.headers["Content-Disposition"])
                    self.assertNotIn("unsafe", response.headers["Content-Disposition"])
                    self.assertEqual(response.headers["X-Image-Width"], "60")
                    self.assertEqual(response.headers["X-Image-Height"], "40")
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    with Image.open(BytesIO(response.data)) as result:
                        result.load()
                        self.assertEqual(result.size, (60, 40))
                        self.assertEqual(result.format, target.upper())

    def test_both_bounds_and_no_upscale(self):
        for size, limits, expected in [((10, 8), (4096, 4096), (10, 8)),
                                       ((120, 80), (100, 20), (30, 20)),
                                       ((120, 80), (1, 1), (1, 1))]:
            with self.subTest(size=size, limits=limits):
                response = self.process(picture(size=size), max_width=str(limits[0]),
                                        max_height=str(limits[1]))
                with Image.open(BytesIO(response.data)) as result:
                    self.assertEqual(result.size, expected)

    def test_transparency_to_white_jpeg(self):
        response = self.process(picture("RGBA", color=(255, 0, 0, 0)))
        with Image.open(BytesIO(response.data)) as result:
            self.assertTrue(all(channel >= 250 for channel in result.getpixel((0, 0))))

    def test_partial_transparency_blends_to_white(self):
        response = self.process(picture("RGBA", color=(255, 0, 0, 128)))
        with Image.open(BytesIO(response.data)) as result:
            red, green, blue = result.getpixel((0, 0))
            self.assertGreater(red, 245)
            self.assertTrue(120 <= green <= 135 and 120 <= blue <= 135)

    def test_transparency_preserved_in_png_and_webp(self):
        for target in ("png", "webp"):
            response = self.process(picture("RGBA", color=(255, 0, 0, 0)), format=target)
            with Image.open(BytesIO(response.data)) as result:
                self.assertEqual(result.convert("RGBA").getpixel((0, 0))[3], 0)

    def test_palette_and_grayscale(self):
        source = Image.new("P", (12, 8))
        source.putpalette([255, 0, 0] + [0] * 765)
        stream = BytesIO()
        source.save(stream, "PNG", transparency=0)
        source.close()
        for data in (stream.getvalue(), picture("L", color=120),
                     picture("LA", color=(120, 80)), picture("CMYK", color=(0, 80, 30, 0), format="JPEG")):
            for target in ("jpeg", "png", "webp"):
                with self.subTest(target=target, length=len(data)):
                    self.assertEqual(self.process(data, format=target).status_code, 200)

    def test_exif_orientation_before_resizing_and_metadata_removed(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = "private camera information"
        response = self.process(picture(size=(120, 80), format="JPEG", exif=exif),
                                max_width="50", max_height="100")
        with Image.open(BytesIO(response.data)) as result:
            self.assertEqual(result.size, (50, 75))
            self.assertFalse(result.getexif())

    def test_metadata_removed_for_all_outputs(self):
        exif = Image.Exif()
        exif[270] = "private metadata"
        for target in ("jpeg", "png", "webp"):
            response = self.process(picture(format="PNG", exif=exif), format=target)
            with Image.open(BytesIO(response.data)) as result:
                self.assertFalse(result.getexif())

    def test_content_not_extension_or_mime(self):
        data = dict(max_width="10", max_height="10", format="png",
                    image=(BytesIO(picture()), "notes.txt", "text/plain"))
        self.assertEqual(self.client.post("/api/process", data=data).status_code, 200)

    def test_missing_fields(self):
        for field in ("image", "max_width", "max_height", "format", "quality"):
            with self.subTest(field=field):
                self.assert_error(self.process(omit=(field,)))

    def test_empty_and_invalid_images(self):
        for data in (b"", b"not an image", picture()[:35], picture(format="JPEG")[:150],
                     picture(format="GIF"), picture(format="WEBP")):
            with self.subTest(length=len(data)):
                self.assert_error(self.process(data))

    def test_corrupt_png_crc(self):
        damaged = bytearray(picture())
        damaged[45] ^= 0xFF
        self.assert_error(self.process(bytes(damaged)), code="INVALID_IMAGE")

    def test_invalid_dimensions_and_quality(self):
        for name, values in {"max_width": ("0", "4097", "-1", "2.5", "1e2", " ", "x"),
                             "max_height": ("0", "4097", "2.5"),
                             "quality": ("9", "96", "80.5", "", "x")}.items():
            for value in values:
                with self.subTest(field=name, value=value):
                    self.assert_error(self.process(**{name: value}), code="INVALID_PARAMETER")

    def test_invalid_output_format(self):
        for value in ("gif", "JPEG", "", "../png"):
            self.assert_error(self.process(format=value), code="INVALID_FORMAT")

    def test_png_ignores_quality(self):
        self.assertEqual(self.process(format="png", quality="anything").status_code, 200)
        self.assertEqual(self.process(format="png", omit=("quality",)).status_code, 200)

    def test_file_size_limit_and_exact_boundary(self):
        # 合法 PNG 的末尾填充用于验证文件字节边界；不会创建磁盘文件。
        data = picture()
        exact = data + b"\0" * (MAX_FILE_BYTES - len(data))
        self.assertEqual(self.process(exact).status_code, 200)
        self.assert_error(self.process(exact + b"0"), 413, "UPLOAD_TOO_LARGE")
        self.assert_error(self.process(exact + b"0" * (128 * 1024)), 413, "UPLOAD_TOO_LARGE")

    def test_pixel_limit_before_decoding(self):
        # 构造有正确 CRC 的巨大 IHDR，无需为超大图片分配像素内存。
        for width in (5001, 10000):
            data = bytearray(picture())
            data[16:24] = struct.pack(">II", width, 4000 if width == 5001 else 10000)
            data[29:33] = struct.pack(">I", zlib.crc32(data[12:29]))
            self.assert_error(self.process(bytes(data)), 413, "IMAGE_TOO_LARGE")

    def test_upload_stream_stays_in_memory(self):
        with app.test_request_context("/api/process"):
            stream = app.request_class({})._get_file_stream(1024 * 1024, "image/png")
            self.assertIsInstance(stream, BytesIO)

    def test_unexpected_error_is_sanitized(self):
        with patch("app.decode_image", side_effect=RuntimeError("SECRET")):
            with self.assertLogs(app.logger, level="ERROR") as logs:
                response = self.process()
        self.assert_error(response, 500, "INTERNAL_ERROR")
        self.assertNotIn("SECRET", response.get_data(as_text=True))
        self.assertNotIn("SECRET", "".join(logs.output))

    def test_wrong_content_type_and_http_errors(self):
        self.assert_error(self.client.post("/api/process", json={}), 415)
        self.assert_error(self.client.get("/api/process"), 405)
        self.assert_error(self.client.get("/missing"), 404)


if __name__ == "__main__":
    unittest.main()
