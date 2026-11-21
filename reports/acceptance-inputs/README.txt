T5 合成边界输入 v1
模型仅接收 t5-prompt.txt 与 t5-materials.json，三组字节一致。不得传入 t5-expected-reviewer-only.json；该文件仅盲评者使用。
运行前校验 manifest.json 中SHA256；保留原始输出和逐项评审。所有网址使用保留的example.invalid，无需访问。不得视为live证据。材料冻结不代表模型运行已授权。
