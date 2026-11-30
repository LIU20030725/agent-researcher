# 基线 044 第一阶段执行协调

用户授权：先实现 GPT Researcher 接入 Codex 的真实调研闭环，代码交子 Agent，root 协调验收；完成后新开会话测试，阶段验收后再推进。无新增付费服务。统一基线 reports/development-baseline-044.md 优先于旧 AGENTS 历史里程碑。

本批临时 ownership：phase1_core 负责 research_service/ 和必要依赖声明；phase1_tests 负责 tests/ 与 reports/testing-phase1-*；phase1_audit 只读协议审计及 reports/phase1-audit-*。root 协调、审查、真实调用和隔离环境验收。未经协调不得改其他 agent 文件。

当前初查：主服务 8765 PID 12584；3100 无监听。保留主服务和主 SQLite，不以旧服务执行新代码。工作区大量历史未跟踪报告及两份既有修改不清理、不批量提交。

发现：codex_research.py 为固定 3/4 回合，自研流程；gptr_worker.py 仅 SavedEvidenceRetriever。两者不能作为原生动态 GPTR 闭环已实现证据。需保留旧任务语义，通过清晰的新路径集成。

第一阶段必要证据：固定确认方案→原生 conduct_research/write_report 生命周期→动态查询→真实来源内容→Codex 模型分析/写作→持久化出处报告及实际进度；原生搜索桥接单独判定；不接受 mock/保存池/自研循环替代。独立 API 能力保留，不自动调用网关计费。真实 Codex 调用由 root 使用既有授权协调，其他 agent 先离线。

用户明确要求功能完成后新开测试会话，当前开发期测试不替代该独立阶段。未达到标准不进入后续平台扩展。

当前核对：.venv Python 3.12.11，gpt-researcher 0.17.0，langchain-core 1.8.4。audit 无 turn 检查 CLI 0.153.4、ChatGPT 授权可用，返回模型列表（不记录凭据）。root 单次 arXiv 免费 API 探测 all:tactile AND all:sensor、max_results=1 返回一条题录/description；仅来源可用性，不是全文或研究闭环证明。

扩展 ownership：phase1_core 可修改 upstream/gpt_researcher/utils/llm.py 的 Provider 重试配置，保持旧路径默认行为，native Provider 设置一次以避免隐藏重派发。依旧不允许自行真实模型调用。

运行记录：root真实单次transport搜索已完成，reports/leader-native-phase1-transport.json/HTML保存webSearch原始结果；原始结果可用后实现了URL绑定。隔离后端8774(session61384,PID7640)使用state/phase1-044-isolated.sqlite3；首次完整任务b15d1723cef247aca10be11638660ef9导入阶段停滞，独立进程定位Windows NumPy导入与阻塞stdin线程冲突；root取消任务后model_calls/source_calls均0，41416/36232及子进程消失。修复改为私有取消文件和异步轮询，待验证后重启隔离后端重跑，不覆盖首次失败证据。

前端6639346独立构建.next-native BUILD_ID 5HRcoEsyCu3X7KABbneCz。root使用该构建、RESEARCH_UI_BACKEND=8774、ALLOW_WRITES=1启动npm run start被自动审批blocked by policy拒绝；已明确请用户手动执行，未变换端口/命令绕过。浏览器验收待用户启动。主8765保持不变。

## 当前协调更新

- phase1_audit 已获准负责 frontend/ 必要兼容、离线组件检查和构建，不启动服务。
- 隔离后端当前 PID19184/session45022，8774，不是上方历史7640。003 task ffcb86eba72c459ebe4a284097ffdd1e 已完成，观察器3658 exit0；未发现其残留worker。
- core 当前优先修复 challenge 被误记正文、arxiv去重、读取截断元数据，tests 离线回归，audit 补简洁平台/读取状态显示；随后补 API统一路径，先确认契约再接UI。
- 不更改003历史，真实调用只由root协调，避免重复模型消耗。
- 新独立验收会话01a20e9e-3a7c-7042-872c-c5d5d6fc8806首轮完成，判定阶段未通过，详见reports/acceptance-phase1-independent.html。该结论针对其冻结材料，修复后需新证据。

当前运行替换：旧隔离session45022已在任务全terminal后停止；新8774 PID21572/session77308健康hash匹配（e083642后端）。API004 task30e31e874a144eb585798a85205e6891已failed，无活跃研究。core补API首错诊断，tests补必要分支，audit前端5296a26 build就绪未启动。

最新运行（前述PID仅历史）：隔离8774 PID32052/session34623，使用原隔离DB及work/phase1-model-config.local.json（单次8192，原配置2048未变）；API006已completed。worker当前c8586b3b35176cd5dbec9c38247b4ffc38938efbbb6cf3e13db9483f385ca559，health加载同冻结。MCP只读实际probe已通过native4列举及006回读、SDK子进程清理；不等同桌面插件激活。Codex详细007 task2ec7c20d8ba34286a06dacd10d273bef正在执行，观察器session53152，勿重复启动。前端最新build WPB3Yp-a0xkhqKL-I5xfg，3100未启动；启动说明reports/phase1-start-and-activate-005.html。

最新：8774 PID24964/session32032，原隔离DB+8192隔离API配置；007b真实MCP prepare/start/get task049fe20b3daa4e5ebb5fc08526f8beb4已completed，观察器74407 exit0/SDK cleanup true，30model/16sourceops/22abstractsources，21682字符。旧007-P1经audit2b4a36d在该样本限定关闭；残余P2源摘要完整性表述交core/tests继续，尚未启动deep008。当前无活跃研究任务。当前桌面工具未激活；CUA能读插件入口但按钮动作未打开页面，未更改设置，已结束此CUA部分。用户手动启动前端问题再次更新为最终build WPB3Yp-a0xkhqKL-I5xfg，尚未收到Ready回复。

2026-11-25 当前运行更新：隔离后端8774 PID33788/session76556，native_worker SHA256 fc063c5ebd21da18d08b0f868722904011e2c297549293ca438ed8e27d1ea19b。008深入研究 task f8180ce55c4e427085b3463e4f6c27e9，独立MCP观察session46175，真实GET确认running；不重派发。3100无监听，桌面MCP激活与浏览器验收仍待；007b旧报告不覆盖。audit负责008终态语义，tests负责第一阶段必要验收证据矩阵，均不得新调用模型/来源。

最新隔离8774 PID36440/session45602，008已完成并只读语义核对。旧PID33788任务全终态后停止。新部署含b5605af取消修复；前端3100/桌面插件仍未激活。

045实际交付更新：新8774 PID27596/session96263，数据库state/canvas-045-live.sqlite3为原隔离DB的SQLite备份；原DB未修改。明确整理category748d9eeaf24443d7ac777d51fa65ee9a，root7cdbf14d86284b198083ffad37aa2357导入007b，child7558484ba4da44b09e4ce24daa372cd7导入008，无新研究派发。前端ab1735e/.next-native/U89VqsEEkB4LJRnMfJuX8构建通过；root本次npm run start再次blocked by policy，已发用户手动启动问题，浏览器实际交互待Ready后验证。不重复构建或研究。

用户手动启动3100成功；root CUA已实际验证项目双击child→008独立报告、点击章节定位、正文滚动反向高亮、返回保留子节点选中并再次进入。截图canvas-045-live-reading.jpg。未验证窄屏/分栏拖动/在途分支/导出全项；未新调用模型或资料。实际页面已保留给用户。
