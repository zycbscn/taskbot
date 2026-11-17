import os
import tempfile

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.gettempdir(), "taskbot_test.db")
if os.path.exists(os.path.join(tempfile.gettempdir(), "taskbot_test.db")):
    os.remove(os.path.join(tempfile.gettempdir(), "taskbot_test.db"))

from datetime import date

from database import init_db
from bot import parse, handle_command, build_report_text, build_overdue_reminder

init_db()

today = date.today()


def run(msg):
    return handle_command(parse(msg, today))


checks = []

r = run("添加 写周报 截止周五")
checks.append(("create with due", r.startswith("已记录任务 #1")))

r = run("添加：给老板汇报 明天")
checks.append(("create with prefix", "#2" in r and "明天" not in r or "截止" in r))

r = run("进展 1 已经完成初稿")
checks.append(("progress", "已记录任务 #1" in r))

r = run("详情 1")
checks.append(("detail shows progress", "已经完成初稿" in r))

r = run("列表")
checks.append(("list shows pending", "#1" in r and "#2" in r))

r = run("完成 1")
checks.append(("complete", "已完成" in r))

r = run("列表")
checks.append(("completed removed from list", "#1" in r and "#2" not in r))

r = run("取消 1")
checks.append(("cancel", "已关闭" in r))

r = run("报告")
checks.append(("report", "任务状态图表" in r or "任务完成情况通报" in r))

r = run("帮助")
checks.append(("help", "使用说明" in r))

r = run("完成 999")
checks.append(("missing task", "未找到" in r))

r = run("任务来源：部门周会\n任务内容：准备评审材料\n完成时限：明天")
checks.append(("structured add complete", "已登记任务 #1" in r and "字段填报完整" in r))

r = run("任务来源：单行来源 任务内容：单行登记任务 完成时限：后天")
checks.append(("structured single line", "已登记任务 #2" in r))

r = run("任务来源：领导交办\n任务内容：撰写总结")
checks.append(("structured add incomplete", "填报不完整" in r and "补充 3 完成时限" in r))

r = run("补充 3 完成时限 后天")
checks.append(("supplement due", "已补全" in r))

r = run("补充 3 任务来源 集团督查")
checks.append(("supplement source", "已补全" in r))

r = run("报告")
checks.append(("report table header", "任务来源" in r and "完成情况" in r))

from database import SessionLocal
from models import Task, STATUS_PENDING
from datetime import timedelta
from sqlalchemy import func, select
from bot.service import _generate_task_code

with SessionLocal() as s:
    max_no = s.execute(
        select(func.max(Task.display_no)).where(Task.status == STATUS_PENDING)
    ).scalar() or 0
    code = _generate_task_code(s)
    t = Task(title="逾期任务", due_date=today - timedelta(days=2), display_no=max_no + 1, task_code=code)
    s.add(t)
    s.commit()
    overdue_no = t.display_no

r = build_overdue_reminder()
checks.append(("overdue reminder", r is not None and f"#{overdue_no}" in r))

r = build_report_text()
checks.append(("report shows overdue", "逾期" in r))

from bot.custom_fields import field_value
with SessionLocal() as s:
    task = s.scalars(select(Task).where(Task.title == "写周报")).first()
    checks.append(("task_code generated", task is not None and len(task.task_code) >= 12))
    checks.append(("field_value task_code", field_value(task, "task_code") == task.task_code))

failed = [name for name, ok in checks if not ok]
for name, ok in checks:
    print(f"{'PASS' if ok else 'FAIL'}  {name}")

print()
if failed:
    print(f"{len(failed)} FAILED")
    raise SystemExit(1)
print(f"ALL {len(checks)} PASSED")
