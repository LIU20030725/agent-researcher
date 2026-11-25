# 050 后端生命周期专项

范围：NativeResearch / drafts / projects / planning chat / report chat。仅临时 SQLite、ASGI、假 provider / worker 事件；socket/DNS 禁止。没有读写生产库、启停现有服务、真实模型或来源调用。长开预览探针另由 root 运行归因，不是执行稳定性证据。

## 第一轮复现与修复

`work/check_audit050_backend.py` 首跑 exit 1：空白 report 被 completed；对象类型 report 被保存并 completed；failed 后迟到 report 把状态反转 completed；重复 report 覆盖第一份正文（4 fail / 1 valid pass）。正常 native_worker 已检查空报告，这些是父执行器协议边界缺陷，未声称正常平台会输出这些序列。父执行器现验证非空字符串；终态后的 report 只记 worker_event_ignored，不覆盖内容/状态。报告后的真实 branch/accounting 事件仍可记录。

追加立即取消报告问答回归首跑 exit 1，cancelled 协程还残留 workers=1：未开始执行的协程不会运行 finally。取消时同步 pop 引用，和 planning chat 一致；未触碰模型。

最终脚本 8/8 exit 0、network_attempts=[]，额外覆盖过期 pause ack 不反转后来的 resume、取消在途保留已保存来源并清理 worker/control。复现命令：`.venv/Scripts/python.exe work/check_audit050_backend.py`。

## 功能覆盖与证据层级

| 功能 | 本轮验证 |
|---|---|
| 新建 root/child、分类、收藏、旧报告保留、redo、summary 固定来源与版本 | testing_native_library.py：7 组，ASGI/临时库、合成报告 |
| CAS、多窗口冲突、人工锁、确认幂等、冻结方案、重启不派发 | testing_native_drafts.py：9 组，ASGI/临时库、held execution |
| 中断后显式继续、同 key 返回同草稿、新任务不改旧版本 | testing_native_continue.py：3 组，ASGI/临时库、held execution |
| 坏模型 JSON/schema、在途用户修改、迟到取消、条件移除明确确认、恢复不重放 | testing_native_chat.py：9 组，ASGI/临时库、fake API |
| 问答引用/输出约束、不可变报告快照、迟到取消、恢复 | testing_native_report_chat.py：exit 0，临时库/fake API |
| 暂停期间不新派发、在途结果保留、排队暂停、同 worker 恢复、重启 interrupted | testing_native_pause.py：exit 0，MockTransport/fake process；外包 deny_external_network |

所有上述相关脚本 exit 0，未重跑全部历史测试。drafts 脚本出现既有 Pydantic forward-reference warning，不影响测试断言，未据此扩展修改。

## 后续边界

独立交叉复核仍由 root 安排。同步/异步超时的 provider 分类、更多异常矩阵留第2轮；现有正常路径通过不当成全部生命周期证明。无 CUA、真实来源或真实模型语义结论，未提升全项目验收。仅本简报和可重复脚本，无每轮 HTML 堆叠。

`work/audit050-soak.py` 已编译检查，未由作者运行：root 可在 repo 根执行 `.venv/Scripts/python.exe work/audit050-soak.py`。仅指定 loopback GET，默认北京时间 04:00 截止；30 秒间隔、5 秒请求超时、禁代理重定向。epoch 按 health build_hash / 049 manifest 可用性变化划分；manifest 可用不能单独证明当前服务正在运行该 build。统计、草稿 version/hash/launch 记录 JSONL，首末/5分钟汇总，失败可读输出，不自动修复服务。
