"""G13 connection test: prints key presses and stick position.

Setup:  py -m pip install hidapi
Run:    py g13_test.py      (Ctrl+C to quit)
"""
import sys

try:
    import hid
except ImportError:
    sys.exit("Missing library. Run:  py -m pip install hidapi")

VENDOR_ID, PRODUCT_ID = 0x046D, 0xC21C

# Bit order in the input report, starting at byte 3 (None = not a button)
KEYS = [f"G{n}" for n in range(1, 23)] + [
    None, None, "BD", "L1", "L2", "L3", "L4", "M1", "M2", "M3", "MR",
    "THUMB_LEFT", "THUMB_DOWN", "STICK_CLICK", None, "LIGHT",
]


def decode(report):
    bits = int.from_bytes(bytes(report[3:8]), "little")
    pressed = {name for i, name in enumerate(KEYS) if name and bits >> i & 1}
    return pressed, report[1], report[2]


def main():
    device = hid.device()
    try:
        device.open(VENDOR_ID, PRODUCT_ID)
    except OSError:
        sys.exit("Couldn't open the G13. Check it's plugged in and that "
                 "Logitech Gaming Software is fully closed.")

    print("G13 connected. Press keys and move the stick. Ctrl+C to quit.")
    held, last_stick = set(), None
    try:
        while True:
            report = device.read(64, 100)  # 100 ms timeout keeps Ctrl+C working
            if len(report) < 8 or report[0] != 1:
                continue
            pressed, x, y = decode(report)
            for key in sorted(pressed - held):
                print("down", key)
            for key in sorted(held - pressed):
                print("up  ", key)
            held = pressed
            # Only print the stick when it moves noticeably
            if last_stick is None or abs(x - last_stick[0]) + abs(y - last_stick[1]) > 20:
                print(f"stick x={x} y={y}")
                last_stick = (x, y)
    except KeyboardInterrupt:
        print("\nDone.")
    except OSError:
        print("Lost connection to the G13.")
    finally:
        device.close()


if __name__ == "__main__":
    main()
