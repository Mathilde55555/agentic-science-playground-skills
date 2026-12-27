# 案例给出的样式要求（写进 style.json，不写进单张图）

- 系列名：journal-clean；画布留白 28 px，外框 1 px 浅灰圆角。
- 配色只用命名角色：water / stage / material / energy / product / data / warning / neutral。
  同一类对象在所有图里用同一个角色，不允许某张图临时换色。
- 字体一个栈（Noto Sans CJK SC → DejaVu Sans → Arial），字号只允许阶梯里的值：
  title 20 / panel 15 / label 12 / annotation 10.5 / legend 11。节点标签放不下时按 0.5 递减，不低于 9。
- 节点几何统一：168×96 px，圆角 12，栅格间距 56×40，图标框 40 px。
- 线宽只有 1.0 / 1.4 /1.6 三档（框 1.0、节点 1.4、连接 1.6），虚线统一 5 4。
- 图注（evidence/编号）写在节点标签里，不另起装饰。
