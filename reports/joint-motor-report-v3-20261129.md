# 一、行业概览与关键结论

## 1.1 调研范围与产品分类

本报告围绕机器人关节执行器的技术路线、商用型号和工程选型展开，区分三类对象：可采购的执行器产品、驱控参考方案、研究原型。比较范围限于所提供资料，不据此推算市场规模、份额或国内外整体技术排名。

研究时间窗口为2021年11月29日至2026年11月29日。国民技术新闻明确发表于2026年9月23日；arXiv:2202.12395提交于2022年2月24日。其余多数产品页未给出发布日期，不能因页脚年份、附件更新时间或资料保存时间就认定产品在该时间窗口内发布。[国民技术](https://www.nationstech.com/about/news/product/7885.html)；[论文页面](https://arxiv.org/abs/2202.12395)

## 1.2 商用关节电机行业现状

### 1.2.1 主要厂商与产品布局


![HEBI T 系列执行器外观](joint-motor-report-v3-assets/visual-a31ac67bf5314357a3ed4fba3a8b5e99.png)

**HEBI T 系列执行器外观**

厂商原图，图示 T5\-4、T8\-3\+ 与 T25。

[来源1](https://docs.hebi.us/hardware.html)


所提供资料展示了从标准关节模组、精密伺服执行器到驱控参考平台的不同产品层次：

| 厂商或方案方 | 已有资料支持的产品布局 | 证据边界 |
|---|---|---|
| CubeMars | AK系列集成电机、行星减速器、驱动器与编码器；页面还列出AKE准直驱系列及AKH中空行星系列。[产品页](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 主体比较采用AK80-9 V3.0 KV100、AK70-10 KV100，不将其他型号参数混用 |
| Unitree | GO-M8010-6官方商店页面提供单电机及通信转换器、线缆等选项，定位包含科研、教育与机器人竞赛。[商店页](https://shop.unitree.com/products/go1-motor) | 保存正文缺少机械性能数值，且供货提示相互冲突 |
| MyActuator | X8-25、X10-40、X10-100页面提供行星减速比、通信及制动选项的命名说明。[X8-25](https://www.myactuator.com/x8-25-details)；[X10-40](https://www.myactuator.com/x10-40-details)；[X10-100](https://www.myactuator.com/x10-100-details) | 技术参数主要未进入已保存文本，不能补读图片中的数据 |
| Harmonic Drive LLC | FHA-C Mini组合精密减速机构、扁平无刷伺服电机与编码器，并有集成驱动选项；该网站面向北美客户。[产品页](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 价格需询价，不代表其他地区的交付与报价 |
| HEBI Robotics | T/R系列为串联弹性执行器，H系列采用应变波减速器；旧X系列已由T系列替代。[产品页](https://www.hebirobotics.com/actuators)；[硬件文档](https://docs.hebi.us/hardware.html) | T、R、H及旧X不能合并成一个性能口径 |
| 国民技术及深圳先进院合作方案 | 发布基于N32H785的关节驱控一体化参考平台，含样机实测数据。[新闻正文](https://www.nationstech.com/about/news/product/7885.html) | 不等同于具有公开SKU、售价和交期的标准商用关节 |

这些资料能够支持代表方案比较，但不足以完成国内外市场全景统计。厂商注册地、制造地、销售区域和实际供货地也应分别核实，不能只凭中文或英文页面判断。

### 1.2.2 主流技术路线与应用场景

资料覆盖的路线包括低减速比行星一体化、明确标称的准直驱、精密减速伺服与串联弹性执行器。CubeMars将AK产品用于腿式机器人、外骨骼等场景；FHA-Mini强调定位精度和零回差；HEBI将T系列定位于室内机器人，R系列定位于潮湿、脏污及户外环境。这些是各厂商的应用定位，并非同工况下的性能优劣排名。[CubeMars](https://www.cubemars.com/goods-1031-AK7010.html)；[FHA-Mini](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini)；[HEBI](https://www.hebirobotics.com/actuators)

## 1.3 商用产品价格与核心性能总览

以下为保存页面中的价格与规格，不是2026年11月29日重新确认的有效报价。额定、峰值及最大值保持原文口径；各行数值均由同行链接支持。

| 产品及路线 | 保存页面价格 | 核心性能摘要 | 主要限制 |
|---|---|---|---|
| AK80-9 V3.0 KV100，行星一体化 | USD 479.90；驱动选项对应关系待核 | 额定9 N·m、390 rpm；峰值22 N·m；490 g。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 峰值对应转速、持续时间未查到 |
| AK70-10 KV100，行星一体化 | USD 398.90；驱动选项对应关系待核 | 额定8.3 N·m；24/48 V对应148/310 rpm；峰值24.8 N·m；621 g。[来源](https://www.cubemars.com/goods-1031-AK7010.html) | 页面扭矩密度与峰值/质量计算不一致 |
| GO-M8010-6，集成关节电机 | 单电机选项显示USD 369.00 | 永磁同步电机、内置FOC、温度传感器及绝对值编码器。[来源](https://shop.unitree.com/products/go1-motor) | 所提供正文未查到扭矩、转速、质量数值 |
| FHA-14C，100:1，增量编码器配置 | 未公开；询价 | 最大扭矩28 N·m；最大转速60 rpm；质量1.2 kg；定位精度90 arc-sec。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 最大扭矩与最大转速不能拼成同时工作点 |
| HEBI T/R系列，串联弹性 | 所提供文本未公开 | 24–48 V；弹簧、编码器和控制电子集成；R系列有IP67设计及装配要求。[产品页](https://www.hebirobotics.com/actuators)；[文档](https://docs.hebi.us/hardware.html) | 具体型号的完整扭矩—转速图未取得数值读数 |



![三款产品的官网页面标价](joint-motor-report-v3-assets/visual-c07c88a9c000461b9cb93afb9a34902c.png)

**三款产品的官网页面标价**

按官网展示价整理。

按页面展示的美元符号标价；驱动选项、税运及库存状态未统一，不代表成交价或性能排名。

[来源1](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[来源2](https://www.cubemars.com/goods-1031-AK7010.html)；[来源3](https://shop.unitree.com/products/go1-motor)

## 1.4 关键结论

- **商用候选应按任务和配置比较。** AK两款产品已有较完整数值，FHA-Mini提供精度及编码器配置，HEBI提供弹性力矩感知和系统集成资料；现有证据不足以排出统一“最好”型号。[AK80-9](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[FHA-Mini](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini)；[HEBI文档](https://docs.hebi.us/hardware.html)
- **串联弹性已有明确商用实例。** HEBI硬件文档直接将T/R系列定义为串联弹性执行器，并说明用弹簧偏转与标定刚度生成力矩反馈；不能写成“未查到商用实例”。[来源](https://docs.hebi.us/hardware.html)
- **价格比较仍有配置风险。** CubeMars页面同时出现驱动板YES/NO选项；Unitree的“From USD 10”出现在包含附件的商品入口，不能作为整台电机售价。[CubeMars](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[Unitree](https://shop.unitree.com/products/go1-motor)
- **研究原型成本与商用价格必须分开。** arXiv:2202.12395报告的每台低于USD 200是原型制作成本；摘要还报告耐久及热性能结果，均为作者报告，未经本报告独立复现。[来源](https://arxiv.org/abs/2202.12395)

# 二、技术路线与系统构成

## 2.1 直驱、准直驱、减速一体化与串联弹性方案比较

这些名称并非完全互斥：HEBI T/R既集成减速机构，也采用串联弹性结构。因此，选型宜分别记录传动形式、减速比、弹性元件、传感方式及驱动集成程度。[HEBI文档](https://docs.hebi.us/hardware.html)

| 路线 | 所提供证据 | 可以形成的判断 | 尚未建立的比较 |
|---|---|---|---|
| 直驱 | 未提供可核查的具体直驱关节型号参数 | 本报告不形成直驱产品推荐 | 效率、质量、带宽、成本及与其他路线的优劣 |
| 准直驱 | CubeMars对照表明确标注AKE系列为准直驱；AKE80-8 KV30列8:1、额定12 N·m、峰值30 N·m、570 g、无驱动板。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 可纳入独立驱动集成候选，但不能套用AK的驱动和价格 | 缺该型号价格、完整热曲线及对照实验 |
| 行星减速一体化 | AK80-9集成BLDC、9:1行星减速器、驱动和编码器。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 已有具体集成接口和性能数值可做初筛 | 不足以证明该路线普遍效率最高或冲击寿命最长 |
| 精密减速伺服 | FHA-Mini组合Harmonic Drive减速组件和无刷伺服电机，提供零回差声明与型号定位精度。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 可针对定位精度要求筛选具体配置 | 缺与行星、SEA同工况下的效率、寿命及成本对照 |
| 串联弹性 | HEBI T/R含电机、齿轮传动、弹簧、编码器和控制电子；文档明确机械柔顺性限制快速跟踪，响应取决于型号、指令及增益。[来源](https://docs.hebi.us/hardware.html) | 有力矩反馈机制和定性动态约束证据 | 未读到图中数值，不能给出统一带宽或宣称一定优于其他路线 |

HEBI还记录了产品代际的定性改善：T系列相对旧X系列提高连续扭矩、功率和运行寿命；T+/R+相对旧T8/R8提升速度、扭矩及齿轮寿命。这些改善有厂商文字依据，但没有可用于统一比较的提升百分比。[产品页](https://www.hebirobotics.com/actuators)

## 2.2 电机、减速器、驱动、编码器与热管理


![N32H785 双核任务分工架构](joint-motor-report-v3-assets/visual-6059a15b614841ef82d5c9cf79c8931f.png)

**N32H785 双核任务分工架构**

国民技术参考方案原图：M7 实时控制、M4 通信与共享内存。

[来源1](https://www.nationstech.com/about/news/product/7885.html)


**驱控架构。** 国民技术2026年9月23日发布的方案以N32H785为核心，M7最高600 MHz，承担FOC、三环控制、双编码器处理与保护；M4F最高300 MHz，承担CAN FD、EtherCAT和串口通信，两核通过片上SRAM及硬件信号量协作。其外围还包括无框力矩电机、双绝对值编码器与减速器。以上为厂商正文披露，不是独立实时性测试结论。[来源](https://www.nationstech.com/about/news/product/7885.html)

**反馈配置。** AK80-9为单个16-bit磁编码器，AK70-10为单个14-bit磁编码器；FHA-Mini可选增量、单绝对值或双绝对值编码器，双绝对值配置为电机侧14-bit和输出侧14-bit。编码器分辨率不应替代整机关节定位精度，后者应单独采用明确规格或实测结果。[AK80-9](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[AK70-10](https://www.cubemars.com/goods-1031-AK7010.html)；[FHA-Mini](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini)

**热管理。** AK两款产品列有NTC温度传感器和过温保护，但正文未给出完整散热结构或热阻。HEBI区分实测的电机附近温度、电子板温度与模型估计的绕组温度，并利用绕组温度模型限制PWM；其性能曲线条件为正常室温、无额外冷却。具有温度传感器不能直接证明连续输出能力相同。[AK70-10](https://www.cubemars.com/goods-1031-AK7010.html)；[HEBI文档](https://docs.hebi.us/hardware.html)

# 三、国内外商用产品详细对比

## 3.1 厂商、型号与供货情况


![CubeMars AK80\-9 V3\.0 产品外观](joint-motor-report-v3-assets/visual-703b87ccb99d411bb72913cdf53de7a5.png)

**CubeMars AK80\-9 V3\.0 产品外观**

厂商产品页原图，标示 AK80\-9 V3\.0 KV100。

[来源1](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)


| 用途与路线分组 | 厂商、型号 | 商用及供货证据 |
|---|---|---|
| 动态机器人候选；行星一体化 | CubeMars AK80-9 V3.0 KV100、AK70-10 KV100 | 有商品价格、购物车及配件选项；保存正文没有明确库存数量或交期。[AK80-9](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[AK70-10](https://www.cubemars.com/goods-1031-AK7010.html) |
| 科研教育；集成关节电机 | Unitree GO-M8010-6 | 有单电机购买项，但同时显示“Ready to ship”和单电机缺货待补提示；交期未确认。[来源](https://shop.unitree.com/products/go1-motor) |
| 行星模组；具体任务待匹配 | MyActuator RMD-X8-P9-25、RMD-X10-P7-40、RMD-X10-P35-100 | 有官方型号页；页面列C/R通信和B/N制动命名选项，展示的具体示例为无制动N版本；库存、报价未查到。[X8](https://www.myactuator.com/x8-25-details)；[X10-40](https://www.myactuator.com/x10-40-details)；[X10-100](https://www.myactuator.com/x10-100-details) |
| 精密定位；精密减速伺服 | Harmonic Drive FHA-8C、FHA-11C、FHA-14C | 有订货代码、配置表和询价入口；未给出确定交期。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) |
| 室内/野外机器人；串联弹性 | HEBI T5/T8/T25及R8/R25 | 产品页披露T+/R+和部分旧型号库存过渡；旧X已被T替代，不应默认新项目仍采购X。[来源](https://www.hebirobotics.com/actuators) |
| 较大扭矩及精密任务；应变波减速 | HEBI H25-45、H25-90、H25-140及-B版本 | 产品页及文档列有型号与制动相关行为；价格和交期未查到。[产品页](https://www.hebirobotics.com/actuators)；[文档](https://docs.hebi.us/hardware.html) |

## 3.2 价格与配置对比

所有价格的正式报价日期、有效期和批量折扣均未查到；也未取得含税正式报价。以下保留原币种，不换算人民币。

| 产品 | 页面金额与数量口径 | 驱动及附件配置 | 税费、运输与日期 |
|---|---|---|---|
| AK80-9 V3.0 KV100 | USD 479.90；商品显示价，非批量报价 | 产品描述为集成驱动；存在YES/NO选项，保存文本未明确价格绑定的选项；包装列电源/CAN线及串口线。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 税费、报价日期未查到；页面称消费满USD 200可国际快递免运费，偏远地区及特殊商品除外。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) |
| AK70-10 KV100 | USD 398.90；商品显示价，非批量报价 | 驱动选项同样需核实；包装列电源线、串口线及CAN线。[来源](https://www.cubemars.com/goods-1031-AK7010.html) | 税费、报价日期未查到；页面同列满USD 200免运费条件。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| GO-M8010-6 | USD 369.00；“Motor ×1”选项 | UART/RS-485、USB四通道485、CAN/RS-485及线缆另列为选项，不能默认全部包含。[来源](https://shop.unitree.com/products/go1-motor) | 页面称Free Shipping；适用地区、税费和正式报价日期未查到。[来源](https://shop.unitree.com/products/go1-motor) |
| FHA-Mini | 未公开；按配置询价 | 驱动外置或集成、编码器及供电配置不同，需完整订货代码。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 单件/批量、币种、税费、运费及日期均待报价 |
| HEBI T/R/H | 所提供文本未公开 | T/R连接工具箱单独销售；完整系统需确认媒体转换器等附件。[产品页](https://www.hebirobotics.com/actuators)；[文档](https://docs.hebi.us/hardware.html) | 单件/批量、币种、税费、运费及日期均待报价 |
| MyActuator三个型号 | 所提供文本未查到 | 需锁定C或R通信、B或N制动配置。[X8](https://www.myactuator.com/x8-25-details)；[X10-40](https://www.myactuator.com/x10-40-details)；[X10-100](https://www.myactuator.com/x10-100-details) | 全部商务条款待核 |



![Unitree GO\-M8010\-6 商品页配图](joint-motor-report-v3-assets/visual-869f875c783b48aeaf9a03d4c4bd0e67.png)

**Unitree GO\-M8010\-6 商品页配图**

原商品页的外观示意，配置与供货状态以原页面为准。

[来源1](https://shop.unitree.com/products/go1-motor)

## 3.3 性能与结构参数对比


![两款 CubeMars 执行器的额定与峰值扭矩](joint-motor-report-v3-assets/visual-3ba9a50e5f4148ae89558724810ca89f.png)

**两款 CubeMars 执行器的额定与峰值扭矩**

额定和峰值分别分组展示。

厂商标称值；峰值持续时间和统一测试工况未取得，额定与峰值不可当作相同工况。

[来源1](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[来源2](https://www.cubemars.com/goods-1031-AK7010.html)


下表“未查到”指所提供文本没有可核查数值，不等于厂商从未公开。产品页发布日期均未知；附件更新时间不作为参数发布日期。为便于核查，每个数值单元格均链接实际产品页。

| 指标 | AK80-9 V3.0 KV100 | AK70-10 KV100 |
|---|---|---|
| 额定扭矩及转速 | 9 N·m，390 rpm。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 8.3 N·m；24/48 V对应148/310 rpm。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 峰值扭矩 | 22 N·m；对应转速、持续时间未查到。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 24.8 N·m；对应转速、持续时间未查到。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 空载转速 | 570 rpm。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 24/48 V对应240/480 rpm。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 页面额定功率 | 368 W。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 230 W；未说明对应哪一电压工况。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 电压；额定/峰值电流 | 48 V；12/28 A，原表标ADC。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 24/48 V；7.2/23.2 A，原表标ADC。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 减速比 | 9:1。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 10:1。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 质量；外形尺寸 | 490 g；Φ98×38.5 mm。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 621 g；Φ89×50.25 mm。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 页面最大扭矩密度 | 44.9 N·m/kg。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 47.6 N·m/kg，与峰值及质量不一致，见下文。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 回差；反驱扭矩 | 15 arcmin；0.51 N·m。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 0.2°；0.48 N·m。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 效率 | 页面称效率提升9%，未给基准及绝对效率。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 绝对效率未查到 |
| 定位精度 | 未查到；不以16-bit分辨率替代 | 未查到；不以14-bit分辨率替代 |
| 温度与散热 | 环境−20～50℃；NTC及过温保护；散热结构未查到。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 环境−20～50℃；NTC及过温保护；散热结构未查到。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |

**计算核校，非新增实测：** AK80-9的22÷0.490≈44.9 N·m/kg，与页面一致；AK70-10的24.8÷0.621≈39.9 N·m/kg，与页面47.6不一致。另按机械功率公式P=τω计算，AK70-10在8.3 N·m、310 rpm下约为269 W，在148 rpm下约为129 W，均不能直接解释页面230 W。应要求厂商确认规格版本、测量侧及工况，不能静默改写原规格。[AK80-9](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[AK70-10](https://www.cubemars.com/goods-1031-AK7010.html)

FHA-Mini选取**100:1、增量编码器配置**比较；以下参数均来自同一产品页，不能移用于单绝对值编码器或集成驱动配置。

| 型号 | 最大扭矩；最大转速 | 质量 | 定位精度 | 增量版本图纸尺寸字段 |
|---|---|---|---|---|
| FHA-8C，100:1 | 4.8 N·m；60 rpm。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 0.40 kg。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 120 arc-sec。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | øB=66 mm，F=48.5 mm。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) |
| FHA-11C，100:1 | 11 N·m；60 rpm。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 0.62 kg。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 90 arc-sec。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | øB=80 mm，F=56 mm。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) |
| FHA-14C，100:1 | 28 N·m；60 rpm。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 1.2 kg。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 90 arc-sec。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | øB=100 mm，F=66 mm。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) |

该系列页面声明零回差，列100/200 VAC及24 VDC供电选项；额定连续扭矩、额定功率、额定/峰值电流、效率和散热方式在提供文本中未查到。尺寸保留原图字段，不在未核对图形时改称完整外包络。上述最大扭矩、最大转速不是已证明可同时达到的工作点。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini)

其他型号的可核查结构参数与缺口如下：

| 产品 | 已建立的参数或结构证据 | 仍缺的关键数据 |
|---|---|---|
| MyActuator X8-25 / X10-40 / X10-100 | 分别标P9/P7/P35行星减速比；命名说明将25/40/100称为峰值扭矩字段，但保存文本未提供单位和测试条件，故不转写为已验证N·m规格。[X8](https://www.myactuator.com/x8-25-details)；[X10-40](https://www.myactuator.com/x10-40-details)；[X10-100](https://www.myactuator.com/x10-100-details) | 额定与峰值完整规格、转速、功率、电压电流、质量尺寸、效率回差、精度及散热 |
| HEBI T8-9 / R8-9及对应+版本 | 减速比762.222:1；非线性弹簧刚度约70～700 N·m/rad。[文档](https://docs.hebi.us/hardware.html) | 完整额定/峰值工作点、质量尺寸、扭矩密度、效率回差及定位精度数值 |
| HEBI T25-20 / R25-20 | 减速比638.682:1；T25/R25机械表列弹簧刚度约100～5000 N·m/rad。[文档](https://docs.hebi.us/hardware.html) | 同上，不能用型号数字代替输出规格 |
| HEBI H25-45 / H25-90 / H25-140 | 减速比分别51:1、101:1、161:1；H系列为无框BLDC加应变波减速器。[文档](https://docs.hebi.us/hardware.html) | 型号级完整输出曲线、质量尺寸、电流、效率与精度 |
| Unitree GO-M8010-6 | 集成电机、减速匹配、FOC及传感器。[产品页](https://shop.unitree.com/products/go1-motor) | 本节要求的机械、电气数值多数未进入正文，不从型号名推导减速比 |

HEBI产品页给出H系列“最高140 N·m连续扭矩”和零回差声明；硬件文档说明其固件将机械输出功率限制在约500 W。前者为系列上限，后者为固件限制，均不能作为所有H25型号的额定工作点。T/R额定曲线基于24 V，虽允许最高48 V母线，但性能按等效36 V限制；R8-9的9 N·m和30 rpm也被文档明确说明不能同时持续实现。[产品页](https://www.hebirobotics.com/actuators)；[文档](https://docs.hebi.us/hardware.html)

## 3.4 控制、反馈与集成能力对比

| 产品 | 控制与反馈 | 通信、集成边界 |
|---|---|---|
| AK80-9 V3.0 | FOC；位置、速度、力矩及MIT混合模式；单16-bit磁编码器。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 页面明确支持CAN FD，列串口接口；不据此推定总线周期或多轴同步精度。[来源](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) |
| AK70-10 | FOC及多环/MIT模式；单14-bit磁编码器。[来源](https://www.cubemars.com/goods-1031-AK7010.html) | 列CAN与UART接口；不能套用AK80-9的CAN FD声明。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| GO-M8010-6 | FOC、温度传感器、绝对值编码器。[来源](https://shop.unitree.com/products/go1-motor) | 商品列RS-485相关附件；完整协议、速率及控制周期未查到。[来源](https://shop.unitree.com/products/go1-motor) |
| MyActuator三个型号 | 编码器与控制模式未查到 | 命名定义C为CAN BUS、R为RS-485，B为带制动、N为无制动。[X8](https://www.myactuator.com/x8-25-details)；[X10-40](https://www.myactuator.com/x10-40-details)；[X10-100](https://www.myactuator.com/x10-100-details) |
| FHA-Mini | 增量2000 pulse/rev；单绝对值为电机单圈17-bit、多圈16-bit；双绝对值为输入/输出各14-bit。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 双绝对值编码器为BiSS-C；系统通信取决于驱动，页面分别列CANopen、EtherCAT等，不是所有配置同时支持。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) |
| HEBI T/R | 同时控制位置、速度和力矩；弹簧偏转用于力矩反馈；输出绝对位置启动识别范围±4圈，上电后可连续报告。[文档](https://docs.hebi.us/hardware.html) | POF承载以太网，连接RJ45网络需媒体转换器；反馈请求最高1 kHz，不等于机械力矩带宽1 kHz。[文档](https://docs.hebi.us/hardware.html) |

HEBI R系列IP67能力有实际装配条件，包括后盖、密封圈与电缆压紧件；媒体转换器及电源不具同样密封能力。T系列文档同时出现“Designed to IP65”和线封约IP64的描述，应按最终装配状态确认，不能只引用最高等级。[硬件文档](https://docs.hebi.us/hardware.html)

## 3.5 不同场景下的选型差异

以下为基于已列观察的**选型推断**，并非通过实机对比得出的推荐排名。

| 场景 | 建议进入下一轮的候选 | 支持观察与必须补核的内容 |
|---|---|---|
| 腿式机器人、外骨骼实验 | AK80-9、AK70-10 | 厂商明确列这些用途，且有扭矩、转速和质量；下一步核对实际轨迹、热稳态及冲击载荷。[AK80-9](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[AK70-10](https://www.cubemars.com/goods-1031-AK7010.html) |
| 精密定位关节 | FHA-Mini具体编码器/驱动配置 | 有型号级定位精度和零回差声明；仍需核对连续工作点、整机安装误差及驱动报价。[来源](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) |
| 力控、柔顺交互研究 | HEBI T/R | 明确具有弹性力矩感知；需验证任务频率范围内的跟踪能力及负载影响。[文档](https://docs.hebi.us/hardware.html) |
| 潮湿、脏污环境 | HEBI R；H系列按环境要求另审 | R有IP67设计和密封说明，H列IP65；需核验整套连接与外围设备防护。[产品页](https://www.hebirobotics.com/actuators)；[文档](https://docs.hebi.us/hardware.html) |
| 自研关节控制板 | 国民技术N32H785参考方案 | 有三环、双编码器和多协议架构及样机数据；需取得完整原理图、固件与接口资料。[来源](https://www.nationstech.com/about/news/product/7885.html) |



![HEBI T/R 执行器性能范围](joint-motor-report-v3-assets/visual-b465233c467940f7ad312922c45874a4.png)

**HEBI T/R 执行器性能范围**

厂商原图。横轴最大转速、纵轴堵转扭矩；范围上限不代表同一可持续工作点，不据图估读比较表中的数值。

[来源1](https://docs.hebi.us/hardware.html)

# 四、论文、专利与开源方案

## 4.1 主要研究方向与可复用实现

**低成本、可定制准直驱原型。** Karthik Urs、Challen Enninful Adu、Elliott J. Rouse和Talia Y. Moore的《Design and Characterization of 3D Printed, Open-Source Actuators for Legged Locomotion》于2022年2月24日提交。提供的是arXiv摘要页正文，不是论文全文。[来源](https://arxiv.org/abs/2202.12395)

| 摘要中的作者报告 | 准确解释 |
|---|---|
| 两款准直驱执行器，适用于8–15 kg机器人 | 属于研究设计的适用规模，不代表商用品额定负载。[来源](https://arxiv.org/abs/2202.12395) |
| 采用现成零件与3D打印部件，每台低于USD 200 | 原型制作成本；不能作为商用售价，也不能假定含研发、税费、运费及售后。[来源](https://arxiv.org/abs/2202.12395) |
| 经420k strides步态数据测试，效率下降2%，回差增长26 mrad | 为作者报告的耐久结果；摘要未明确2%的相对/百分点口径，也未提供完整试验方法。[来源](https://arxiv.org/abs/2202.12395) |
| 热解决方案使塑料执行器受热限制的扭矩上限接近翻倍 | 有热性能改善证据，但摘要未给出结构、基准扭矩及完整温度边界。[来源](https://arxiv.org/abs/2202.12395) |

上述结果未经本报告独立复现。论文声明设计开源，但当前材料未提供已读取的代码仓库、许可证、CAD或BOM，不能宣称已完成复现准备。[来源](https://arxiv.org/abs/2202.12395)

**关节电机热状态预测。** 《Deep Learning for Model-Free Prediction of Thermal States of Robot Joint Motors》的保存摘要描述了多层LSTM与前馈网络，用感知关节扭矩预测七关节冗余机器人的电机热行为。摘要称结果有前景，但未给出误差、数据规模、基线或跨任务验证指标；保存题录记录的作者为Trung Kien La、Eric Guiffo Kaigom，首次提交日期为2025年9月16日。[来源](https://arxiv.org/abs/2509.12739)

**驱控系统实现。** 国民技术新闻有完整驱控正文，报告额定20 N·m、峰值60 N·m、20 kHz电流环；0～100 rpm阶跃平均响应106 ms、最大超调4.43%、转速波动≤±5%；位置跟踪最大误差0.01 rad、平均误差0.54°。这是厂商样机报告，不能等同于任意成品关节的保证规格；文中“全工况”没有足够试验明细可供独立复核。[来源](https://www.nationstech.com/about/news/product/7885.html)

## 4.2 相关专利与技术限制

所提供来源没有可分析的专利公开号、权利要求、专利族或法律状态正文。因此，本报告不判断任何路线“无专利障碍”，也不将论文自称开源解释为完整商用授权。

进一步开展设计复用时，建议分别核验CAD、固件、BOM的许可证及依赖条款；拟量产结构还需围绕目标销售地区审查有效权利要求。这是后续工作建议，不是对现有方案侵权风险的事实认定。

# 五、工程选型与验证建议

## 5.1 性能、可靠性、集成难度和成本权衡

建议先定义关节轨迹、负载、持续时间和环境，再建立候选清单。不要先按峰值扭矩/价格排序：HEBI文档已经明确展示最大转速和最大扭矩不能同时持续实现；AK产品也缺少峰值持续时间，FHA-Mini当前资料缺连续额定扭矩。[HEBI](https://docs.hebi.us/hardware.html)；[AK80-9](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[FHA-Mini](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini)

建议按以下顺序做工程判断：

1. **工作点匹配：** 用任务扭矩—转速轨迹和占空比检查连续区、间歇区与温升，不将空载转速当带载转速。
2. **结构与反馈匹配：** 分开评估定位精度、回差、刚度、编码器分辨率和力矩反馈，避免单个指标替代其他指标。
3. **系统集成：** 按具体总线、驱动、制动、接线和安全停机方式验证整机兼容性。
4. **总成本：** 将执行器、驱动、转换器、线缆、安装件、税运、备件及调试工时列成同一BOM后比较。

尤其应将HEBI连接工具箱及媒体转换器、FHA的驱动配置、CubeMars驱动选项和Unitree独立附件纳入成本核对。以上建议依据这些产品已披露的配置差异，不意味着已计算出系统总成本。[HEBI](https://www.hebirobotics.com/actuators)；[HEBI文档](https://docs.hebi.us/hardware.html)；[FHA](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini)；[CubeMars](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html)；[Unitree](https://shop.unitree.com/products/go1-motor)

## 5.2 验证项目与资料缺口

| 优先事项 | 建议验证项目 | 对应资料缺口 |
|---|---|---|
| 连续与瞬态输出 | 在指定电压、温度、安装散热和占空比下测试扭矩—转速及温升；记录峰值持续时间和恢复时间 | AK峰值持续时间、FHA连续输出、HEBI具体曲线读数 |
| 规格一致性 | 核对铭牌、固件、驱动版本、质量范围与正式规格书 | AK70-10扭矩密度及功率口径矛盾。[来源](https://www.cubemars.com/goods-1031-AK7010.html) |
| 运动精度 | 分别测空载/带载定位误差、重复定位、换向回差及温漂 | 多数候选缺统一精度定义和工况 |
| 力控动态 | 固定输出与实际负载两种条件下测幅频、相位、稳态误差和增益敏感性 | HEBI已说明频响受型号、指令和增益影响，但图中量值未读出。[来源](https://docs.hebi.us/hardware.html) |
| 通信与安全停机 | 测多轴延迟、抖动、掉线、掉电及制动行为 | HEBI T/R支持Motor Hold策略，H系列不支持该策略，制动配置另有区别，不能通用处理。[来源](https://docs.hebi.us/hardware.html) |
| 环境可靠性 | 按最终接线和安装状态验证密封、振动及温度循环 | R系列密封依赖装配，外围转换器不密封。[来源](https://docs.hebi.us/hardware.html) |
| 寿命与经济性 | 使用目标任务载荷谱，定期记录效率、回差及故障；取得正式BOM报价 | 论文420k strides结果不能直接迁移为商用关节寿命承诺。[来源](https://arxiv.org/abs/2202.12395) |

# 六、参考资料与来源覆盖

## 6.1 真实来源、访问情况与尚未核实的信息

本报告使用提供的12项保存来源。厂商页面支持其公开规格和声明，不能替代独立实测；论文摘要支持摘要中明确写出的结论，不能证明已阅读全文。

| 来源 | 已有内容与日期状态 | 使用范围及限制 |
|---|---|---|
| [国民技术驱控方案新闻](https://www.nationstech.com/about/news/product/7885.html) | 页面文本；源内容未标截断；明确日期2026-09-23 | 有驱控架构及样机实测正文；不是只有标题或无正文 |
| [arXiv:2202.12395](https://arxiv.org/abs/2202.12395) | 摘要页文本及作者元数据；2022-02-24提交；源内容未标截断 | 已引用原型成本、420k strides、效率、回差及热改善；未读取论文全文 |
| [arXiv:2509.12739](https://arxiv.org/abs/2509.12739) | 保存摘要；源内容未标截断；题录首次提交日期2025-09-16 | 支持热预测方法和七关节案例；不支持定量精度排名 |
| [AK80-9 V3.0](https://www.cubemars.com/product/ak80-9-v3-0-robotic-actuator.html) | 产品页文本；源内容未标截断；发布日期未知 | 价格、规格和接口；页面列手册更新2026-10-09，但不代表已读取该手册 |
| [AK70-10](https://www.cubemars.com/goods-1031-AK7010.html) | 产品页文本；源内容未标截断；发布日期未知 | 价格、规格及存在的数值矛盾；附件更新日期不代替报价日期 |
| [GO-M8010-6](https://shop.unitree.com/products/go1-motor) | 商店页文本；源内容未标截断；发布日期未知 | 单电机价格与附件区分；库存提示冲突尚未解决 |
| [MyActuator X8-25](https://www.myactuator.com/x8-25-details) | 产品页文本；源内容未标截断；发布日期未知 | 命名、减速比和接口选项；参数图片未读取 |
| [MyActuator X10-40](https://www.myactuator.com/x10-40-details) | 同上 | 不由型号数字补造完整性能表 |
| [MyActuator X10-100](https://www.myactuator.com/x10-100-details) | 同上；页面面包屑出现X4-3，与标题不一致 | 型号标题、完整型号串与正式资料需交叉核验 |
| [FHA-Mini](https://www.harmonicdrive.net/products/miniature-products/miniature-actuators/fha-mini) | 产品页文本；源内容未标截断；发布日期未知 | 配置、参数、尺寸字段及询价方式；附件图纸、目录未据此宣称已读 |
| [HEBI产品页](https://www.hebirobotics.com/actuators) | 页面文本；源内容未标截断；发布日期未知 | 产品定位、T/R/H区别、旧X替代关系及代际定性改善 |
| [HEBI硬件文档](https://docs.hebi.us/hardware.html) | 保存文本30,000字符；明确source_content_truncated=true；发布日期未知 | 已保存部分充分支持T/R串联弹性、结构表、通信、反馈与热保护；文档后续内容不作已读声明 |

需要保留四种区别：**未引用**不代表资料没有该事实；**未选入上下文**不代表原文未获取；**源正文截断**需要明确截断标记，本库存只有HEBI硬件文档标记为真；**原文或附件未获取**则包括未提供的论文全文、参数图片和下载文件。其他页面文本未标截断，也不意味着网页图片、动态图表和所有附件都已被读取。

现有来源没有提供专利权利要求正文、采购成交记录、独立第三方统一台架报告或可分析的视频内容。这限制了专利判断、成交价比较和跨厂商性能排名，但不否定已保存正文中的商用串联弹性实例、驱控样机指标、产品代际定性改善及论文原型实验结果。

文献元数据校注：已根据本次保存题录补齐arXiv:2509.12739的作者与首次提交日期。
