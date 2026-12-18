# QuantDash DataHub

<!-- profile-summary: 批量下载行情到 SQLite，导出 CSV 或 Parquet -->
<!-- 项目功能变更时，同步核对并更新上方的主页简介。 -->

在自己的设备上建立 SQLite 行情库。Python 3.11+，运行前安装依赖。无需注册即可验证保存、重复运行和 CSV、Parquet 导出。

```sh
python -m pip install -r requirements.txt
python hub.py --demo
python -m unittest
```

outputs/demo 为 3 个虚构代码各 30 行日线，日期只是演示工作日。真实数据只写到被 Git 忽略的 outputs/live，严禁提交数据库和密钥。

[注册](https://quantdash.net/auth/register/?utm_source=github&utm_campaign=datahub) 后在本地安全配置 QUANTDASH_API_KEY。先查单只，再按[实际权限](https://quantdash.net/pricing/)选批量或标的池。默认不复权。

```sh
python hub.py --symbols 600519.SH --days 10
python hub.py --symbols 00700.HK 00005.HK --days 20
python hub.py --symbols AAPL.US --days 10
python hub.py --symbols 600519.SH --period 5m --days 1
python hub.py --pool CN_ETF --days 7
python hub.py --pool CN_Stock --days 30 --batch 50 --pause 3
```

默认到市场昨天，可加 --end YYYY-MM-DD 固定截止日。限最近 365 个自然日，实际回溯以账户为准。美股分开运行。按当前池下载，无法还原历史成分。分钟历史只开放内地选项。先小规模估算额度。

按标的和时间段提交，失败后重跑相同命令跳过已完成分片。SDK 最多重试两次。每日更新可用系统定时器执行 --days 1；跨休市补数用 --days 7。复权调整或修订需 --refresh 重取所需窗口。空窗包括休市，缺代码、空表或异常写入 unresolved.csv，退出 2 表示需要核对。校验 OHLC 与时间范围，不保证交易日完整。导出覆盖同目录的全库快照，请勿并发写同一目录。只在授权范围内保存，不再分发。
