"""轻图工坊：仅在内存中处理图片的 Flask 应用。"""

import os
import re
import socket
import warnings
from io import BytesIO

from flask import Flask, Request, jsonify, render_template, request, send_file
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 20_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
SERVICE_INSTANCE_ID = socket.gethostname()


class MemoryRequest(Request):
    """禁止 Werkzeug 将较大的上传文件暂存到磁盘。"""

    def _get_file_stream(self, total_content_length, content_type, filename=None,
                         content_length=None):
        return BytesIO()


app = Flask(__name__)
app.request_class = MemoryRequest
app.config.update(
    MAX_CONTENT_LENGTH=MAX_FILE_BYTES + 64 * 1024,
    MAX_FORM_MEMORY_SIZE=128 * 1024,
    MAX_FORM_PARTS=16,
)


class InputError(Exception):
    def __init__(self, code, message, status=400):
        self.code, self.message, self.status = code, message, status


@app.errorhandler(InputError)
def input_error(error):
    return jsonify(error={"code": error.code, "message": error.message}), error.status


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(error):
    return jsonify(error={"code": "UPLOAD_TOO_LARGE",
                          "message": "上传超过限制：图片不得大于 10 MiB，请减少文件或表单大小。"}), 413


@app.errorhandler(Exception)
def unexpected_error(error):
    if isinstance(error, HTTPException):
        return jsonify(error={"code": error.name.upper().replace(" ", "_"),
                              "message": "请求无法完成，请检查访问地址和请求方法。"}), error.code
    app.logger.error("Image request failed (%s)", type(error).__name__)
    return jsonify(error={"code": "INTERNAL_ERROR",
                          "message": "处理暂时失败，请稍后重试。"}), 500


@app.after_request
def response_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Service-Instance"] = SERVICE_INSTANCE_ID
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' blob:; style-src 'self'; "
        "script-src 'self'; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/health")
def health():
    return jsonify(status="ok")


def integer_field(name, label, lower, upper):
    value = request.form.get(name, "")
    if not re.fullmatch(r"[0-9]{1,4}", value):
        raise InputError("INVALID_PARAMETER", f"{label}必须是 {lower}～{upper} 的整数。")
    number = int(value)
    if not lower <= number <= upper:
        raise InputError("INVALID_PARAMETER", f"{label}必须是 {lower}～{upper} 的整数。")
    return number


def decode_image(data):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                if source.format not in {"JPEG", "PNG"}:
                    raise InputError("INVALID_IMAGE", "仅支持真实内容为 JPG 或 PNG 的图片。")
                if source.width * source.height > MAX_PIXELS:
                    raise InputError("IMAGE_TOO_LARGE", "图片像素总数不能超过 2000 万。", 413)
                source.verify()
            with Image.open(BytesIO(data)) as source:
                source.load()
                return ImageOps.exif_transpose(source)
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise InputError("IMAGE_TOO_LARGE", "图片像素总数不能超过 2000 万。", 413) from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise InputError("INVALID_IMAGE", "无法读取图片，请选择完整、有效的 JPG 或 PNG 文件。") from None


@app.post("/api/process")
def process():
    if request.mimetype != "multipart/form-data":
        raise InputError("INVALID_REQUEST", "请使用 multipart/form-data 上传图片。", 415)
    upload = request.files.get("image")
    if upload is None:
        raise InputError("MISSING_IMAGE", "请选择要处理的 JPG 或 PNG 图片。")
    data = upload.stream.read(MAX_FILE_BYTES + 1)
    if not data:
        raise InputError("EMPTY_IMAGE", "图片文件为空，请重新选择。")
    if len(data) > MAX_FILE_BYTES:
        raise InputError("UPLOAD_TOO_LARGE", "图片不得大于 10 MiB。", 413)

    width = integer_field("max_width", "最大宽度", 1, 4096)
    height = integer_field("max_height", "最大高度", 1, 4096)
    output_format = request.form.get("format")
    if output_format not in {"jpeg", "png", "webp"}:
        raise InputError("INVALID_FORMAT", "请选择 JPEG、PNG 或 WebP 输出格式。")
    quality = integer_field("quality", "质量", 10, 95) if output_format != "png" else None

    with decode_image(data) as decoded:
        # RGBA 同时支持调色板透明、灰度透明和常见 RGB/CMYK 输入。
        image = decoded.convert("RGBA")
        image.info.clear()
    try:
        image.thumbnail((width, height), Image.Resampling.LANCZOS)
        output = BytesIO()
        if output_format == "jpeg":
            with Image.new("RGB", image.size, "white") as canvas:
                canvas.paste(image, mask=image.getchannel("A"))
                canvas.save(output, "JPEG", quality=quality, optimize=True)
        elif output_format == "png":
            image.save(output, "PNG", optimize=True)
        else:
            image.save(output, "WEBP", quality=quality, method=4)
        actual_width, actual_height = image.size
    finally:
        image.close()

    output.seek(0)
    extension = "jpg" if output_format == "jpeg" else output_format
    response = send_file(output, mimetype=f"image/{output_format}", as_attachment=True,
                         download_name=f"processed.{extension}", max_age=0)
    response.headers["X-Image-Width"] = str(actual_width)
    response.headers["X-Image-Height"] = str(actual_height)
    return response


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", "8080")), debug=False)
