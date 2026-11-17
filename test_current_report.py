"""生成测试通报图片验证24小时新增任务高亮"""
import sys
sys.path.insert(0, r"C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf")

from bot.report_image import build_report_image

image_bytes, filename = build_report_image("report")
output_path = r"C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf\test_current_report.png"
with open(output_path, "wb") as f:
    f.write(image_bytes)
print(f"Image saved: {output_path}")
print(f"Size: {len(image_bytes)} bytes")
