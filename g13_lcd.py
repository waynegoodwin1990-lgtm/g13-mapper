"""Draws text on the G13's 160x43 screen. Needs:  py -m pip install pillow"""
from PIL import Image, ImageDraw, ImageFont


def frame(lines):
    image = Image.new("1", (160, 48), 0)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    for row, text in enumerate(lines[:4]):
        draw.text((1, row * 10), text, font=font, fill=1)
    # The screen takes 960 bytes: each byte is a column of 8 pixels
    data = bytearray(960)
    for y in range(43):
        for x in range(160):
            if image.getpixel((x, y)):
                data[x + (y // 8) * 160] |= 1 << (y % 8)
    return bytes([0x03]) + bytes(31) + bytes(data)


def show_profile(device, mode, profile):
    items = []
    for key, action in profile["keys"].items():
        items.append(f"{key} {'macro' if isinstance(action, list) else action}")
    lines = [f"Profile {mode}"]
    lines += ["   ".join(items[i:i + 2]) for i in range(0, 6, 2)]
    device.write(frame(lines))


if __name__ == "__main__":
    import time
    from g13_test import VENDOR_ID, PRODUCT_ID, hid

    device = hid.device()
    device.open(VENDOR_ID, PRODUCT_ID)
    text = frame(["SCREEN TEST", "Line two", "Line three", "Line four"])
    full = text[:32] + b"\xff" * 960  # every pixel on
    for attempt in range(1, 7):
        image, name = (full, "all pixels on") if attempt % 2 else (text, "text")
        print(attempt, name, "- bytes sent:", device.write(image))
        time.sleep(3)
    device.close()
