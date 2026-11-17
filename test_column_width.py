"""测试列宽限制功能"""
import sys
sys.path.insert(0, r"C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf")

from bot.report_image import build_report_image

image_bytes, filename = build_report_image("report")

output_path = r"C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf\test_column_width_limits.png"
with open(output_path, "wb") as f:
    f.write(image_bytes)

print(f"Report image saved: {output_path}")
print(f"Image size: {len(image_bytes)} bytes")
