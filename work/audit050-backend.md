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

## 第二轮异常矩阵

新增真实协议风险已先失败复现：fake transport 吞掉 CancelledError 后返回 report，`cancel()` 原实现得到 completed 且保存迟到正文。修改仅 NativeResearch：在 yield 前持久化 cancelled 并写取消信号；迟到报告、failed、非法 JSON 和不完整退出不能反转取消状态；已保存来源仍保留。取消完成任务不破坏其报告。

同一回归脚本扩至 16/16 exit 0、network_attempts=[]。新增：12 个并发 ASGI 确认请求仅一 task/一次 held dispatch；换 key 确认固定版本返回409；取消后同 key 仍返回原 cancelled task，不重放；DELETE node=405、POST archive=404，任务/节点版本关联原样（功能不存在，不冒称已实现归档删除）；同步 TimeoutError 和异步 ReadTimeout 均保存失败/结果未知、不修改草稿、不重试，同 key 返回原 turn。后两项直接 fake client 注入，所以 `planning_failed` 是当前安全降级码，不声称真实 HTTP 超时已细分。Provider 真实 timeout 映射归 engine 范围。

验证脚本建设过程中另外两次失败是测试夹具问题：比较 create 的原始 draft 与 get 的含 launch 字段视图；fake process 缺 terminate。已修夹具并复跑，不列为产品缺陷。暂停针对性回归仍 exit 0。未重复整套第一轮历史脚本；无服务操作/真实平台调用。

## 第二轮数据完整性追加

root提出finally风险后，先复现fake wait/terminate抛OSError导致workers=1、controls=1且异常逃逸。现嵌套finally释放内存登记；停止失败写脱敏worker_cleanup_failed和worker_cleanup_pending，保留临时目录的cancel信号，不声称OS进程已退出。继续入口对活worker或cleanup_pending拒绝，不能静默并发重启；重启不会清除该标志。正常退出仍清理临时目录。保留目录是明确故障证据与停止信号，不是正常清理成功；需要外部确认进程退出后处理，未新增自动解锁/重启。

同脚本25项exit0、零socket/DNS：增加实际NativeAPI+MockTransport的HTTP错误正文/credential echo/transport异常合成密钥检查，所有持久事件和SQLite dump无假密钥；仅测试合成字符串，不读取真实凭据。重新打开临时库running/paused变interrupted，completed不改，事件/正文不改、无worker重放。当前原生任务是全快照GET轮询，无SSE游标接口；3次轮询事件sequence连续、内容相同。跨源Origin写入403且原草稿不变。子报告v2保存后失败仍可latest_readable，既有汇总继续固定v1正文/task/context，旧v1不改。

与engine04dce23对齐：research_branch_fragment走通用事件持久化，不触发report终态过滤；独立执行其`work/audit050-engine-check.py --fragments` exit0，实际GPTR+fake模型/来源完成章节后结论失败，NativeResearch/临时SQLite保片段但无最终report。日志的$0.0是合成GPTR测试输出，不是账户收费核验；MCPRetriever缺包warning不扩大为真实连接通过。

## 独立复核发现后的双取消修复

独立Agent在e99bb37发现P1，作者复现同样失败：第一次cancel进入finally等待进程，第二次worker.cancel打断等待，CancelledError绕过Exception，导致pending为空、停止标记删除、continue可用。保留该失败事实；25项作者检查没有覆盖此交错，不能替代独立测试。

修复：已有cancelling计数的worker不再次cancel；调用者用shield等待，HTTP调用者取消不传播到worker；首次取消立即持久pending，确认正常清理才清除；finally同时处理CancelledError，终止/等待各限5秒，未确认则保留pending/停止标记。作者运行独立Agent调整后的可释放CleanupRace得到pending=true、继续阻断、信号保留，且25项作者回归exit0。未改独立脚本或覆盖其JSON；独立最终结论由测试Agent给出。

## 对新修复作者的独立复核（角色切换）

本Agent不再修改应用，独立复核independent_backend_050编写的7ddc92b控制文件修复与4d7e4cc汇总锁/项目状态。新脚本`work/audit050-peer-controls.py`不导入作者测试；6项exit0、network_attempts=[]：注入3次Win32共享冲突后只发布一个pause；持续replace失败resume保留原DB状态/控制文件字节/事件序列，随后正常resume序号正确；write失败保留running；启动初始化写失败不spawn且目录/登记清理；summary创建及agent更新不可删除父人工hard_conditions/exclusions，user明确修改可用；最新未消费草稿revision排序正确，确认新汇总后不会复活更旧redo，旧报告不变。

固定源码SHA256：native_research.py=`bbb77ebe3f6c30accde55065ca9351b2a2b8e93364e372b0d98e4ba92f738263`，native_projects.py=`dc21d4e58ef6d54228fdedd45344832e8e369b86a9b8531f25db9020344fafde`。这是临时SQLite/注入文件故障独立证据，不替代root真实Windows多轮与长暂停，未重跑25项。另9151c71仅适配合成fixture到生产read_control并修正soak成功/清理分开记账；未运行服务或长测，旧失败JSONL不改。
