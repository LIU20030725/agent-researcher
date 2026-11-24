# 第一阶段独立会话验收交接（执行中，尚未验收）

更新：已创建用户要求的新会话“GPT Researcher 第一阶段独立验收”，thread 01a20e9e-3a7c-7042-872c-c5d5d6fc8806，host local。仅独立核对固定证据与离线测试，不自行新调模型或改应用。

第二次任务已completed，110事件、11次模型启动记录、1份已读取网页（arXiv摘要页面），真实报告如实说明电容式来源不足。闭环局部成立，但覆盖不足，不是第一阶段整体通过。root正在协调改进候选读取及arXiv查询过窄；新旧冻结证据必须分开。GET轮询曾断线，server仍活；root按原task_id续读，未重新启动研究。续读证据leader-native-phase1-live-002-resume.json/HTML。

用户要求：功能实现后新开会话验证，阶段验收后再执行下一阶段。当前主线为 GPT Researcher 接入现有 Codex 授权的真实调研闭环，禁止新增付费服务。以 development-baseline-044.md 为整体要求，未实现部分必须明列，不能把标准 web/arxiv 子集说成全平台全模式完成。

当前实现提交：7061d4d（核心），1468959（Windows 导入取消死锁修复），6639346（前端）。upstream 是独立仓库，add18cd 降低指定 Provider 重试。开发期独立测试见 testing-phase1-summary.html，追加进程证据0555d90；这些不替代真实验收。

运行证据：
- leader-native-phase1-transport.json/HTML：真实 Codex 搜索，实际 webSearch 原始结果；不能单独证明研究完整性。
- leader-native-phase1-live.json/HTML：首次完整任务导入停滞后取消，模型/来源调用0；保留失败历史。
- leader-native-phase1-live-002.json/HTML：第二次真实任务828bbdbe0c4c42d4bf5f9cc363872765，正在运行；不得在终态前认定成功。

环境：主后端8765不改；新隔离后端8774使用state/phase1-044-isolated.sqlite3。当前重启后PID19184/session45022；轮询session92747。只读验收优先，不创建重复任务。前端.next-native BUILD_ID 5HRcoEsyCu3X7KABbneCz已构建；root启动前端被审批blocked by policy拒绝，已请求用户手动运行，不通过换端口/命令绕过。

后续验收必须核对：真实GPTR原生生命周期；原始搜索结果与保存来源关联；读取层级与报告表述一致；引用存在且支持相邻陈述；固定方案/进度/报告回读；页面实际显示；取消清理；既有API路径保留。新路径仅标准模式、web/arxiv，独立API新路径、详细/深入等仍缺少证明。不得用模型编造摘要、搜索snippet或离线fixture代替读取成功。

测试中如需真实模型调用，先协调root，避免重复消耗；使用既有ChatGPT授权，不调用付费API/代理/搜索。发现缺陷交root分派子Agent修改，不同时改应用。验收报告区分通过、失败、未测，并关联代码hash和实际构建。

## 第三轮实际证据（追加，旧记录保留）

003 task `ffcb86eba72c459ebe4a284097ffdd1e` 已 completed，180 事件、11 次模型启动、25 次来源操作、14 条来源记录（不是 14 份独立有效证据）。运行冻结 afb9634，worker hash 286621f3458509ae9df362c6cad7010d2704b19ab1bad6ba31846935be247552。报告已引用 MIT 与电容式 PMC 来源，两对象覆盖改善；引用 URL 均在读取记录中。

root 发现验证码页误记正文、arXiv 同论文重复及截断文本被报告称全文。均已分派核心 Agent 修复、测试 Agent 离线验证，未重写003证据，不将该轮作为第一阶段整体通过。明细见 leader-native-phase1-live-003-review.json；原始运行见 leader-native-phase1-live-003.json/HTML。

独立会话首轮已结束：25项离线协议测试通过，002报告证据不足，第一阶段未通过。003不属于其首次验收，不自动沿用旧结论。当前3100仍未监听，手动启动待用户。API统一路径已分派补齐，仍无真实验证。
