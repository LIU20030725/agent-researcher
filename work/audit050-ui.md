# audit050 UI — 第一轮

范围：044/045/049 基线；真实 React/JSDOM、受控请求与已保存报告。未启动服务、操纵浏览器、写主库、调用来源/模型、实际下载或构建；当前049产物未覆盖。保留既有米黄色样式。

修复：DraftConversation、ProjectScreen 树/详情轮询在慢响应时能重叠读取。修前隔离脚本 exit1：对话连续周期产生2个GET（应1），项目树/详情产生4个（应2）；同effect旧响应存在覆盖新快照的风险。每入口加入在途读取标记，finally释放；刷新/取消的原有effect清理继续隔离旧结果。未声称复现真实网络或浏览器状态回退。

验证（第一轮源码冻结后，均exit0）：

- `node work/audit050-ui-check.cjs`：5组真实组件。对话取消后延迟响应、串行poll；人工选项与poll交错、保存期间新编辑、409保留选择、显式重载、确认结果unknown复用精确原请求；树/详情poll；root-child单击/双击/Enter/折叠/会话视图恢复；最近/分类/搜索子路径与旧响应隔离。所有request均stub，不派发模型。
- `node work/check-canvas-049.cjs`：既有未保存刷新/Next链接保护及章节窄栏状态回归。
- `node tests/testing_native_project_navigation.cjs`：旧可读版本优先、在途fallback、精确研究身份。
- `node tests/testing_native_report_map.cjs`：同名章节、折叠祖先、确认提纲/实际分支ID及phase。
- `node tests/testing_native_report.cjs`：实际排版/清洗、引用别名、防伪引用、受控图表及HTML导出生成，不实际下载。
- `node tests/testing_native_report_008.cjs`：保存008的4章/16引用，007b的6表滚动容器，不读取数据库。
- `npm run typecheck`（frontend）：本轮唯一类型检查通过；无生产构建。

未验：新freeze真实浏览器长响应状态、项目库交互、章节滚动/拖动/窄屏视觉、PDF/HTML实际下载，以及真实模型或来源链路。root独占CUA；待后续轮次和最终独立复验，不作全功能通过结论。
