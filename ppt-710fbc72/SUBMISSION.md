# academic-template-fit V4 · 学术 PPT 模板与格式适配

## 好任务

科研汇报换模板时，作者既要遵守会议母版，也要保住可编辑图表、数据、页序和讲稿。跨宽高比复制页面可能切掉半张图，精确数字也可能被放在错误的实验组下。需要在最终文件里找到实际落点，才能让下一位报告人接手修改。

## 好作品

从 SKILL.md 开始。prepare 读取工单、材料、目标模板及起始稿，输出主题、版式、槽位与原稿对象清单。Agent 组织研究主线，按页确定保留、修改、新增和有理由的删页，附原文、定位、数值、图表出处和讲解时间。build 以目标母版装配 OOXML，迁移原稿和嵌入部件，存储讲稿、记录变化，通过 LibreOffice 生成预览。audit 独立重开文件，核验对象、来源、渲染与本轮哈希。缺件、证据不足、导出受阻均留记录。依赖和最小示例见 GUIDE.md 与 examples。

适合真实 PPTX/POTX 模板和可读取的论文、文本、表格、图片及起始 PPTX。运行中不联网。演讲逻辑、语义、原图裁边和复杂母版需要逐页复查。富媒体、动画与组内变换不保证跨软件等效，备注只保证正文文本。无法使用模板时报告阻塞。

## 好效果

开发期用相同输入和计划，对照 V3 脚本与 V4。四个本地合成工单中，页数和标题顺序均正确的从 1 册增至 4 册。两组改稿保留了可编辑图表及其嵌入工作簿，两个 4∶3 工单没再出现原先的图片、图注与表格越界。独立试用中发现的成组数据绑定误报，以及深色表格低对比问题，均经原始材料回放复核。测试仅描述本地脚本与样例，无法推断官方分数、基础 Agent 增益或模型端用时。

## 来源与维护

从本项目 V3 的工作流出发，独立实现此版脚本。V3 参考公开作品 template-fit-skill（73603）的行为。V4 研读下列实现的示范页移除、依赖迁移和版面校验思路，未随包分发第三方源码、测试材料或模板。

- [HW](https://github.com/Richard-He-happy/bohr-p4-portfolio/tree/3a3dd72193a5c100c08b938293ebdbd40cd61525/challenges/slides-04)
- [Spaceburial](https://github.com/Spaceburial/sourcebound-ppt-template-ppt-710fbc72/tree/576e49108b6272db69c489b65934184ad8ce21c2/sourcebound-template-adapter)
- [kilo-409](https://github.com/kilo-409/scifig-skills/tree/6f4f5c4194f65f874d8cdcbf54508c072c28019e/template)

更新模板后重新 prepare，更新计划或脚本后重新 build 和 audit。请用许可范围内的材料和字体。
