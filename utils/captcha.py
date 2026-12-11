"""图片验证码：Pillow 绘制，答案存 Session，5 分钟有效。"""
import io
import random
import time

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 120, 40
CHARS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
SESSION_KEY = "captcha"
TTL = 300           # 秒


def _font(size: int):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def generate_code(length: int = 4) -> str:
    return "".join(random.choice(CHARS) for _ in range(length))


def render(code: str) -> bytes:
    """把验证码文本渲染成 PNG 字节流。"""
    image = Image.new("RGB", (WIDTH, HEIGHT), (247, 249, 252))
    draw = ImageDraw.Draw(image)
    font = _font(26)

    # 背景干扰线
    for _ in range(6):
        start = (random.randint(0, WIDTH), random.randint(0, HEIGHT))
        end = (random.randint(0, WIDTH), random.randint(0, HEIGHT))
        draw.line([start, end], fill=(random.randint(160, 210),
                                     random.randint(160, 210),
                                     random.randint(160, 210)), width=1)

    for index, char in enumerate(code):
        color = (random.randint(20, 90), random.randint(40, 110), random.randint(90, 160))
        x = 12 + index * 26
        y = random.randint(2, 8)
        draw.text((x, y), char, font=font, fill=color)

    # 噪点
    for _ in range(120):
        draw.point((random.randint(0, WIDTH), random.randint(0, HEIGHT)),
                   fill=(random.randint(120, 220),) * 3)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def save_to_session(request, code: str):
    request.session[SESSION_KEY] = {"code": code.upper(), "ts": time.time()}


def verify(request, user_input: str) -> bool:
    """校验并一次性作废（无论成功失败都清除）。"""
    payload = request.session.pop(SESSION_KEY, None)
    if not payload or not user_input:
        return False
    if time.time() - payload.get("ts", 0) > TTL:
        return False
    return payload.get("code", "") == str(user_input).strip().upper()