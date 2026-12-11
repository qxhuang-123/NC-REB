NC-REB 四城四方法精确求解对照（2026-11-30）

主问题：20%名义需求增长、基准接入、原址与新址联合永久工程。
深圳/北京/上海/重庆分别使用525/527/526/525个设计时段，全部空间网络。

方法显示名与原始ID：
Gurobi-MIP = extensive，显式流MILP，允许标准独立投资块分解。
Benders = benders，原图多割分解，Gurobi整数主问题。
Benders+ = component_benders，分量认证、完全重复需求删除、相同局部工程复用。
CICA = native，有限菜单资源块DP与精确空间认证，不调用Gurobi或HiGHS。
CICA是新专用实现的显示名；不能把旧CR-BBC批次记录直接重命名为本轮结果。

运行安排：
1. 四城四方法各一次，共16项，为统一首轮主表。
2. CICA与Benders+各城再补两次，共16项，为成功方法复测。
3. 总计32个独立冷进程。方法历史合同池从空开始，不读已知最优工程热启动。
4. 所有运行构建搜索预算120秒；独立原图复核另外计时并计入总时间。
5. 峰值RSS为0.2秒采样；6GiB守卫针对private bytes，二者含义不同。

主要文件：
四城四方法统一首轮表.txt / algorithm_table_first_pass.tex：四方法均取r1，不混入均值。
成功方法冷启动复测.txt：CICA与Benders+的均值、样本标准差和时间比。
四城精确算法补跑报告.txt：全部运行、时间定义、停止状态与解释限制。
summary.json：完整机器可读汇总，包括原图验收和资源数据。
verification_audit.json：保存工程哈希、菜单、资本、接入及原图验收记录的最终核对。
protocol.json / certification_source_manifest.json：配置、环境、源文件指纹。
source_snapshot：本次使用的项目代码与空间认证模块快照。
{city}_{method}_r{replica}：单次run.log、started.json、result.json、plan.npy、resource.json。
上海Gurobi-MIP被内存守卫结束，没有result.json与算法总时间；以resource.json记录停止。

在本项目根目录运行：
python code/exact_fourcity_inputs.py
python -u code/exact_fourcity_suite.py --repetitions 1 --seconds 120
python -u code/exact_fourcity_suite.py --methods native component_benders --repetitions 3 --seconds 120
python results/exact_fourcity_20261130/build_report.py
python results/exact_fourcity_20261130/audit_records.py

队列会保留已有resource.json的已终止运行。上面命令用于查看或续接，不覆盖首轮与复测结果。
源程序或协议变更需要独立目录与相应计时记录。本目录的算法协议和原始运行记录保持冻结。

资本与接入是观测空间网络上的标准化情景参数，不等同真实人民币工程造价和物理配电网校准。
TL/ML均不构成不可行证明。本轮为固定合同求解对照，不是完整最大增长边界任务。
三次冷启动复测用于观察计时波动；没有为未完成基线估计不存在的完整求解时间或Gap。
