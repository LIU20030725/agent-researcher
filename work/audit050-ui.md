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

## 第二轮

root实际049发现已有报告节点被待确认草稿默认遮盖；React先复现失败。ProjectScreen首次载入有latest_readable的节点改为摘要/阅读，草稿沿原按钮显式进入；无报告节点仍默认方案，后续poll不重置显式选择。未改库、研究状态或草稿内容。

与engine确认04dce23事件合同：research_branch_fragment携带markdown/question/branch_id、validation=pending_final_report、final_report=false；通用持久层填sequence/time。UI历史改为“阶段内容 · 待最终报告核对”；拒绝事件显示“阶段内容未保存：引用未核对”。仅pre纯文本，不写报告正文。新增api_content_filtered/api_unexpected_tool_call中文，同时覆盖研究错误与方案对话失败。

同一脚本扩至7组，通过阶段标签/安全文本/固定历史/中文错误、报告默认优先及显式草稿选中保持；新增两组修前分别失败，修后全部通过。049保护回归与本轮唯一typecheck均exit0。无构建、服务操作或浏览器验收。

后续root明确授权一次构建和启动脚本变更：44f1af5加入独立.next-canvas050，默认050/8774，保留049。`RESEARCH_UI_DIST_DIR=.next-canvas050 npm run build` session98124最终exit0，BUILD_ID `Y_23sDHm_EypYoBQcr-bV`，日志`work/audit050-ui-build.log`；Next自动补tsconfig的050类型目录。没有覆盖049（BUILD_ID仍r5twq5ByXuir5lOezCBlr）。

两个实际`-CheckOnly`都因3100监听PID5884正常exit1：默认050 manifest未匹配且拒绝启动/切换；显式049精确manifest匹配当前服务且拒绝重复启动。只读本机GET，无服务动作。实际HTML/PDF下载和引用弹窗由root另验，非本agent执行。

## 第三轮（独立复验反馈）

独立UI的NativeSourceImages真实组件延迟响应复现：cached先返回、旧running后返回导致图片消失；本人以内存禁用其JSON写入复跑exit1确认，再最小串行化库存轮询。独立方随后重跑3组exit0（其文件/结论归独立方）。

root实际049发现native共享旧设置。作者React先复现5旧页签失败，修为native及子路由仅“模型连接/后端”，legacy页保持原面板；API配置位置来自native_api.py真实RESEARCH_MODEL_CONFIG/default路径，不读密钥、不新增配置保存端点。codex状态路径仅initialize/account(read refreshToken=false)/model(list)，无thread/turn派发。模型状态错误可刷新；不让旧预算/文档/Tavily等控件误导native研究。

补真实source_excluded/分项状态/检索路径中文，以及engine新api_unknown_finish_reason中文。脚本扩至10组exit0，包含路由双向切换、状态失败恢复与零POST、平台清单失败/恢复保留手选。第三轮typecheck通过；随后engine追加错误码后再typecheck一次通过。051独立构建目录与脚本默认已准备，050/049不覆盖。最终独立设置复验及051浏览器验收另记，不预先宣告通过。

第三轮收尾：独立UI已4/4 exit0，包含真实SettingsDialog/NativeModelSettings及路由边界、迟到响应/单接口失败/刷新/后端check（证据归独立方）。源码freeze64af3e3，051 build session47462 exit0，BUILD_ID `zYX-fPzKmgl2ZsxSWgQQL`；日志`work/audit050-ui-build051.log` SHA256 `557237CFE60B442E6C698AB068877E99D11A75BF4D7864C3FD73A66B961EEC13`。Next自动补051类型目录。实际CheckOnly因PID5884仍监听3100而exit1，拒绝启动/切换，未匹配051。050/049 BUILD_ID均不变，051 CUA仍待root。

## 第四轮（root动态CUA反馈）

root后续已部署051并验设置/报告入口/桌面和390阅读；这些归root。隔离动态任务发现最终HTML到达卸载分支历史。`node work/audit050-ui-history.cjs`实际NativeReport+NativeActivity修前exit1，修后确认第5步及当时0来源在新来源/最终报告到达后保持；只有点击“阅读报告”才切最终章节/正文。未选分支仍默认展示报告。

项目摘要泄露research-diagram JSON/Markdown表格也在真实ProjectScreen先复现exit1。新增本地纯文字摘要提取，跳过围栏代码、图块、表格与标题，保留普通段落；不额外调用模型。10组主脚本、history脚本、049回归及本轮typecheck均exit0。仅两应用文件相关修改，未构建/启停服务，待独立复验及root决定部署。

同轮动态反馈：当前图未完成分支随任务显示暂停/正在暂停/停止/失败/中断；任务完成但分支无完成事件显示“已结束”，不冒充分支completed，保留已completed/failed分支及历史events。修前取消任务仍writing断言失败，修后纯转换及真实图六状态/恢复通过。

独立UI复现对话GET错误恢复后旧alert残留，本人确认exit1；分离syncError，成功poll仅清读取错误，发送/应用error不动。独立方已确认读错恢复及发送409仍保留。项目图接backend新latest_task/pending_draft合同；有可读报告维持报告优先，无报告时后端确认的新pending优先于旧失败任务。字段缺失/未知状态只显示待确认，不猜未开始。作者主脚本现11组、typecheck通过；后端字段及最终独立复验冻结后再构建052，不触碰8775。

最终独立专项2/2通过（同实例task.status变化+真实ResearchMap优先级，六文件hash归独立方），backend4d7e4cc合同已合入。root授权后以HEAD `e0a293a364c0a682b95a2ccb386db9894e85ad20`（应用tracked干净，含48da415）构建052，session77643 exit0，BUILD_ID `iyC9T_YIHy-dY3lv9cpNN`。日志`work/audit050-ui-build052.log` SHA256 `25765CFD17BAFD1787A4C18D64459724126EEB799CF7D7518FD78FAC59C4FEBA`；Next自动补052类型目录。051仍`zYX-fPzKmgl2ZsxSWgQQL`，无服务动作，部署/CUA由root执行。

052实际CUA后新增短尾导航边界：用户点第二个同名章节，滚动封顶后底部观察规则抢选末节。作者history脚本扩测先exit1（last≠two），修复用明确导航target保选，直到wheel/滚动键/触摸移动/滚动条交互释放；不更改20px目标。作者短尾/长文/手动滚动及typecheck通过。独立真实NativeReport+Map专项也先红后绿，含重复同id、异步scroll、移动隐藏pane和新task重置，归独立方。root批准独立053，保留052，不动服务/backend/plugin。

053收尾：应用freeze4976b90；独立最终touch专项pass，正文轻点不释放、touchmove恢复跟随（NativeReport hash `5f1ad4a99218fd14b7de05337eab938d70c57cbea3a0d81a569db3131e13b06f`）。build session11412 exit0，BUILD_ID `GlQ-IQeuDbH4IBkRnqZfM`，日志`work/audit050-ui-build053.log` SHA256 `164E512E156B34B7B1DD5BEEF05AD0AC914A2BB2CA2C07C09FDECC2AA9BAD6F8`。052仍`iyC9T_YIHy-dY3lv9cpNN`；未操作服务，root负责最终实际边界复验。
