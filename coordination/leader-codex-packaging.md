# Codex 插件交付路径核查

本机只读核查：codex-cli 0.153.4 支持 `plugin add`、`plugin marketplace add` 以及 `mcp add`。尚未执行任何安装或修改用户全局配置。

`codex plugin marketplace add` 接受本地路径；`codex plugin add NAME@MARKETPLACE --json` 安装插件。`codex mcp add NAME -- COMMAND...` 仅配置 MCP，不能替代用户要求的完整插件交付。两种验收需分开。

官方当前文档同时支持兼容布局 `.codex-plugin/plugin.json` + `.mcp.json`，以及 portable 布局根 `plugin.json` + `mcp.json`。当前项目优先采用已安装客户端支持的兼容布局，后续如选 portable 应按其单独 schema 验证，不能只改文件名。

来源：[Package your plugin](https://developers.openai.com/plugins/build/plugins)。可用仓库级目录 `.agents/plugins/marketplace.json`；相对插件路径以 marketplace root 解析。安装后运行缓存副本，更新源码不证明缓存同步。不要将当前宿主 stdio 列出工具的测试当成插件安装成功。

主编码需要交付：插件manifest、MCP wiring、仓库级本地marketplace、可复现安装/卸载及刷新说明；launcher从正确项目环境启动，不能依赖调用者cwd或暴露secret。建议先在隔离的临时Codex配置目录验证安装和发现，再做真实宿主安装验收；不能把隔离通过称为当前聊天可用。当前root只核查文档与help，未安装插件。
