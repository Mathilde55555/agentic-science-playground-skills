请按 workorder.md 与数据字典清洗 aggregate_table.csv：
1. 修复存储/编码故障，并保留可逆映射；
2. 区分 missing / not_detected / censored / invalid，不得填补，不得把未检出记为 0；
3. 按 sample_id 去重并记录保留依据；
4. 单位统一到 qc_rules 的规范单位，记录换算因子；
5. 输出字段级质量报告，且报告数字与清洗表一致。
