# 050 独立后端交叉检查

初始冻结 e99bb37。读取 044 基线和两作者记录后独立编写脚本，未导入或重跑作者测试。执行 `.venv/Scripts/python.exe work/audit050-independent-backend.py`；临时 SQLite、合成进程、MockTransport，禁 socket/DNS 与真实子进程。无服务操作、主库、真实模型或来源。

第一轮 15 项：12 通过、3 失败，exit 1，network_attempts=[]。失败证据保留 `audit050-independent-backend.before.json`。

- P1：首次取消进入未知进程清理后再次取消，CancelledError 穿过 except Exception，停止信号被删除且没有 worker_cleanup_pending；实际 NativeProjects.continue_task 允许继续。此时假进程 returncode 仍 None。已交后端作者，待独立复验。
- P2：相邻合法 Markdown `[a](https://example.org/A_(B_(C)))[b](https://example.net/e)` 首 URL 错误包含 `)[b`，将导致保存来源不匹配。已交引擎作者。
- P2 候选确认：显式未知 finish_reason 被 NativeAPI 接受且发 model_completed。仅 stop 可明确证明正常完成；None 是既有兼容性情况，独立记录接受行为，不借此强制破坏网关。显式未知状态已交作者和 root。

通过的独立边界：取消未执行任务后 16 个并发重复确认均返回同一个 cancelled task，0 spawn；左右章节并发交错，branch_id/正文归属正确，经真实 NativeResearch/SQLite 持久化和重新打开库后仍一致；最终失败保留片段、不冒充最终 report。model_started/usage/completed 三事件仅计一次调用，usage保持原始事件而非账单。stop正常，length/content_filter/tool_calls/function_call 均失败粘性、无第二次请求。平衡嵌套括号、伪造后缀精确保留通过。

初稿把 None 和裸 URL 句末英文句号列为保守期望失败，复核后已明确二者语义不确定：None 当前保持兼容；`.` 可以属于 URL，不能全局无条件剥离。正式 before JSON 不把这两项计为产品失败。

限界：片段测试使用真实 ReportBranches 的并发作用域及真实 NativeResearch 持久化，但 Writer 为自建合成类；不声称新一轮真实 GPTR 语义、完整 fragment 引用校验或真实模型成功。本次只测各项边界，不提升 UI、真实渠道或全项目验收。

## f01107d 独立复验

后端修复冻结后校对工作树无 diff，并重新执行独立脚本。追加“取消请求调用方断线”场景：清理等待中取消 HTTP 等价调用方协程，后台未知退出仍保留停止信号和持久阻断。该项和双取消均通过，P1 仅在此隔离边界关闭。此时 16 项中 14 通过、2 引擎项待修，脚本 exit 1；network_attempts=[]。最新 JSON 记录五个关键源码 SHA256，native_research.py 为 ff3e5d0a95935a758055f60b0bdd7f8d6bc7d9df27f2128859a61594af0585b5。

## fd2bd97 最终针对性复验

执行 `.venv/Scripts/python.exe work/audit050-independent-backend.py --focused`：8/8、exit 0，network_attempts=[]。HEAD 已有其他前端提交，但本次五个关键源码相对 fd2bd97 无差异；JSON 逐文件保存 SHA256。未重复此前已过的并发章节、库重开或确认幂等项；其证据保留在 `audit050-independent-backend.pre-final.json`（f01107d 的 14/16 记录）。

两待修项在此次边界内关闭：未知显式 finish_reason 返回 api_unknown_finish_reason，诊断为 other，无 completed、无正文泄漏，第二次调用不派发；stop 与 None 兼容仍通过。相邻 Markdown 的两条完整 URL 正确分离，嵌套平衡括号完整保留、伪造后缀不被截成可信原 URL。双取消及请求断线两项继续保持 pending=true、继续阻断、停止信号保留。

这是原问题修复后的独立限定关闭，不声称所有 API 网关兼容、真实 Windows 进程树退出、真实 GPTR 内容/引用语义、UI 或平台验收。None 是明确保留的兼容规则，不升级为可证明服务端正常结束的证据。失败前记录及语义不确定项均保留。
