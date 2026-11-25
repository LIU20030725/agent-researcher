# 050 草稿 / 项目追加审查与修复

初始独立检查：实际 ASGI + 临时 SQLite、MCP Python wrapper 捕获路由并送入相同 ASGI、合成规划模型与 held worker；不是 MCP stdio、真实模型或来源。9 项中 7 通过，2 个同源约束缺陷失败（before JSON）。汇总创建过滤父任务 manual_fields 时漏了 hard_conditions/exclusions，导致 MCP 创建汇总时可删除约束，正常汇总草稿后续 Agent 更新也可删除。旧草稿、子任务和继续任务的手选来源保护正常；规划模型不能改来源、提纲更新另建版本、确认后原任务及汇总输入保持固定均通过。

root 随后授权本 Agent 修复，所以修复后验证标为作者验证：summary 继承上述两类明确手选约束，创建 patch 和后续 Agent update 均需保留；用户 preview 明确修改仍允许。

同批按 root / frontend 契约补充项目摘要字段：

- latest_task：node version 顺序最后一个实际存在 task 的版本，保留真实 task_id/status/version/has_report；新增 task_created_at 为该 task 原始创建时间。仅 reserved plan 没有 task 时不冒充任务。
- pending_draft：未被真实 task 消费、且 updated_at 晚于 latest_task.task_created_at 的最新草稿版本，包含 draft_id/version/created_at/updated_at；无 task 时显示最新未消费草稿，无符合项为 null。任务创建时间缺失时不推断其先后。此先后关系由后端判定，前端不自行比较时间。
- latest_readable 与 inflight 保留；失败/取消的新任务不覆盖旧可读报告。直接查询本地最新草稿记录，不调用 drafts.get 造成 summary/navigation 递归，也不新增前端请求。

最终 `.venv/Scripts/python.exe work/audit050-independent-backend.flow.py`：15/15 exit 0，5 个合成 held 任务，network_attempts=[]。新增覆盖未运行草稿、后续未消费草稿、失败新任务及旧可读报告、较旧未消费草稿不掩盖较新取消任务、仅预留版本不冒充任务、用户明确修改约束。五个源码 SHA256 在 JSON。两次脚本夹具修正（已结束worker引用及continue应201）不列产品缺陷。

没有主库写入、服务启停、真实模型/来源或浏览器验收。await 原作者独立复核，本文不把作者修后测试当独立通过。
