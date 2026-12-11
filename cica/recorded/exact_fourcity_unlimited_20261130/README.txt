NC-REB 精确基线无限时单次补跑
用户于2026年11月30日要求取消120秒构建搜索限制，四城重跑Gurobi-MIP与Benders，上海Gurobi-MIP跳过，每项一次。

正式队列共7项：
1 深圳Benders
2 北京Benders
3 上海Benders
4 重庆Benders
5 深圳Gurobi-MIP
6 北京Gurobi-MIP
7 重庆Gurobi-MIP

算法截止时间为Infinity；Gurobi TimeLimit为Infinity；外层没有墙钟停止条件。
保留原6GiB私有内存、1.5GiB系统可用内存守卫，显式流模型保留原5GiB Gurobi SoftMemLimit。
菜单、接入、20%增长、设计时段、模型构建和优化流程均复用上一轮冻结实现。
仍使用单线程、seed=0、MIPGap=0、空历史池，每个配置只跑一次。
只增加Gurobi原生日志和终止状态记录，不注入已知工程、历史割或启发式解。

运行文件：
run_unlimited.py：监督进程、工作进程和简易汇总；源文件指纹见protocol.json。
queue.stdout.log / queue.stderr.log：整个队列的启动、结束与错误记录。
queue_state.json：当前配置与监督/工作进程PID。
summary.json / 无限时补跑汇总.txt：每完成一项更新。
source_snapshot：本轮冻结的项目代码和运行脚本。
smoke/validation.json：100网格、525时段小规模复核，Benders与显式流MILP均认证资本98。

单项目录中：
started.json：输入哈希、时段、模型和冷启动配置。
progress.json：Benders最后一次完成的主问题与分离轮次及有效下界。
optimizer_state.json：当前或最后一个Gurobi模型的信息。
optimizer_XXXXX.log：每个主问题或独立投资块的原生求解日志。
optimizer_models.jsonl：每个已结束模型的状态、界、Gap及实际无限时设置。
live_resources.json：每10秒更新墙钟、CPU时间、RSS、private bytes等。
worker_record.json：原冻结工作程序的输出。
result.json：补充无限时标记、原生日志诊断和准确停止原因后的终止记录。
plan.npy：得到完整工程时保存，随后独立检查原图全部设计时段。
resource.json：进程结束后保存的时间、峰值内存与守卫原因。

注意：单个Gurobi主问题或投资块的可行解不等于全城共同工程。
未完全认证时不能把主问题候选值报告为全城可行资本；内存结束也不等于不可行。
本轮与上一轮120秒实验分别存档；时间不拼接为同一重复统计。

在本项目根目录运行：
python -u results/exact_fourcity_unlimited_20261130/run_unlimited.py
python results/exact_fourcity_unlimited_20261130/run_unlimited.py --summarize

监督程序存在活动PID时阻止重复启动。已保存resource.json的终止项会保留，不重复运行。
这是无限时队列，不恢复先前已停止的A0实验。
