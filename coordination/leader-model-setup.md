# 模型接入当前状态与配置交接

用户指定网关：`https://token.x2robot.com:13033`。仅无认证探测 `/v1/models` 得到 401；未证明具体模型可用、未执行生成、未产生模型请求费用。不要把 Codex 登录会话当此网关的 API Key。

待用户提供：现有密钥所在本地文件路径或环境变量名，以及指定模型（若没有指定，可在获准使用该网关密钥后只查询模型列表）。不要在聊天或报告粘贴密钥。不得从无关应用、浏览器或整个用户目录搜集凭据。

当前实现通过环境变量 `RESEARCH_MODEL_CONFIG` 指向 JSON 文件。配置只保存引用，不保存密钥文本；`api_key_env` 指定服务进程可读取的密钥环境变量。主编码负责最终启动文档与配置验证。

```json
{
  "base_url": "https://token.x2robot.com:13033/v1",
  "model": "REPLACE_WITH_VERIFIED_MODEL_ID",
  "api_key_env": "RESEARCH_GATEWAY_API_KEY",
  "max_model_calls": 3,
  "max_output_tokens": 2048,
  "max_total_input_bytes": 60000
}
```

以上是尚未启用的格式示例，`/v1` 路径、模型及具体预算需核实；不是自动运行指令。`max_total_input_bytes` 是序列化输入字节上限，不等于输入 token；不以字节数伪装实测费用。开始时使用小任务检查认证、兼容性、usage 字段与引用，再开展正式基准。扩展多轮基准前记录共同上限，不能把草案的 60,000 tokens × 多轮当已执行或自动预算。

验收证据必须区分：真实 GPTR + 离线模型替身的协议测试、真实网关最小生成、真实研究任务、三组对比。当前仅第一类已有通过证据；缺失密钥不阻止来源适配、任务管理和界面开发。
