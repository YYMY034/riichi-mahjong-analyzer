@echo off
chcp 936 >nul
set "ZSMJ_MC_FLOW="
set "ZSMJ_ROOM="
set "ZSMJ_MELD_PAY_GATE="
set "ZSMJ_MELD_PAY_WALL="
set "ZSMJ_MELD_PAY_POT="
set "ZSMJ_MELD_PROFILE_W1="
set "ZSMJ_MELD_PROFILE_W2="
set "ZSMJ_TENPAI_KEEP_NO_RIICHI="
set "ZSMJ_RIICHI_SAFE_FIRST="
set "ZSMJ_MELD_ZERO_GAIN_RELAX="
set "ZSMJ_RIICHI_EARLY_RELIEF="
set "ZSMJ_RIICHI_EARLY_RAISE="
set "ZSMJ_AKOCHAN="
set "ZSMJ_ENGINE="
set "ZSMJ_AKOCHAN_TP_AN="
set "ZSMJ_AKOCHAN_TP_FNM="
set "ZSMJ_AKO_DEF_VETO="
set "ZSMJ_AKO_WAIT_NARROW="
set "ZSMJ_AKO_KYOKU_FIRST="
set "ZSMJ_AKO_SEAT_DEFER="
set "ZSMJ_AKO_ONLY="
set "ZSMJ_AKO_MELD_DEAD_VETO="
set "ZSMJ_AKO_PM_VETO="
set "ZSMJ_AKO_RIICHI_DANGER="
set "ZSMJ_AKO_RIICHI_NOYAKU_KEEP="
set "ZSMJ_AKO_KAN_FORCE_DANGER="
set "ZSMJ_MORTAL_AL_LAST="
set "ZSMJ_MATCH_FMT="
cls
echo =============================================
echo        日麻分析器启动器 v3.8.0
echo =============================================
echo.
echo 请选择要启动的版本:
echo.
echo   [1] 日麻记牌器增强版 · 稳妥配置（12-03/12-04 打过 45 场正分的那套）
echo   [2] 实验版：新规则全开 + akochan 引擎接管出牌（ZSMJ_AKOCHAN=1）
echo   [3] 工作版日麻分析器（基础分析+烟花动画）
echo   [4] AI增强版日麻分析器  -- 开发中
echo   [5] 实验版：副露家威胁权重上提（r57.88）
echo   [6] Mortal 深度学习版：PyTorch 神经网络引擎（GPU 推理）
echo   [7] Mortal 四人东 GRP 专精版：四人东专用 RL 微调权重（半庄请用 [6]）
echo.
echo =============================================

set /p choice="请输入数字 (1-7): "

if "%choice%"=="1" goto run_stable
if "%choice%"=="2" goto run_main
if "%choice%"=="3" goto run_work
if "%choice%"=="4" goto run_ai
if "%choice%"=="5" goto run_meld
if "%choice%"=="6" goto run_mortal
if "%choice%"=="7" goto run_mortal_grp

echo.
echo 无效选择，请输入 1 到 7
echo.
pause
exit /b 0

:run_main
cls
echo =============================================
echo   实验版：今天新增的规则全开
echo =============================================
echo.
echo   这一档 = 今天新做的规则全开（代码默认值）+ 大番闸：
echo     活听不弃        无人立直时不为安全牌拆活听（r58.96）
echo     立直优先        早巡不再轻易为大牌路线放弃立直（r60.00）
echo     立直场安全优先  有人立直未听牌时，手里有危3以内的牌就不打危4以上（r58.98）
echo     花色流向读牌    立直家牌河里切得多的那一门判安全（r58.99）
echo     大番闸          牌山拦截线 25 改为 18，门清潜力线 2.5 改为 3.2
echo     akochan         每巡出牌由 akochan 引擎终审覆盖（崩溃/超时自动回退）
echo     akochan 否决关闭  防守/弃和/拆听/进听/换听变窄五种否决层关闭（12-12）
echo                     依据：12-11 防守否决换上的牌当巡点炮 7/78，ako 原选 11/2548
echo     东风战口径        akochan 按四人东估值：东4 当末局打，首位保领先、不改顺位的小手不立直（r67.30）
echo     东1局座位修正      新对局东1局等座位锁定后再接管，不再沿用上一局座位（r67.31）
echo     档位            银间（浮窗可切金/银，config 优先于本行）
echo.
echo   依据：
echo     r58.96  3 天账：无人立直被拆掉的活听约 9 次每天，其中 3 次换出来的
echo             "安全牌"当场点炮。
echo     r58.98  有人立直且我未听牌：危4 的牌放铳 18（百分比），危0-3 只有 3。
echo     r58.99  立直家牌河里同花色已切 0/1/2/3/4 张以上，放铳率依次
echo             8.7 / 6.0 / 1.9 / 3.1 / 0.7（百分比）；模型判危4 以上的牌里
echo             切 0-1 张的放铳 16，切 4 张以上约 0。
echo.
echo   状态：三条都过了行为级探针与全量回归（红集与基线一致）；
echo   三条的黑盒 A/B 都在跑，判决出来后我会报。
echo.
echo   说明：下面这些 set 多数与代码默认值一致（显式写一遍便于核对）；
echo         akochan 否决两条与默认相反（默认开，这里关），要恢复改成 =1 即可。
echo         东风战口径/东1局座位修正两条与默认一致，要关改成 =0；
echo         打东南战（半庄）时东风战口径应关（改打 =0）。
echo   要回滚某一条，把对应行改回代码默认值再启动即可（只影响本次）。
echo.
set ZSMJ_ROOM=silver
set ZSMJ_MELD_PAY_GATE=1
set ZSMJ_MELD_PAY_WALL=18
set ZSMJ_MELD_PAY_POT=3.2
set ZSMJ_MC_FLOW=1
set ZSMJ_TENPAI_KEEP_NO_RIICHI=1
set ZSMJ_RIICHI_SAFE_FIRST=1
set ZSMJ_RIICHI_EARLY_RELIEF=0
set ZSMJ_RIICHI_EARLY_RAISE=3.5
set ZSMJ_AKOCHAN=1
set ZSMJ_AKOCHAN_TIMEOUT=4.3
set ZSMJ_AKOCHAN_WINDOW=4.6
set ZSMJ_AKOCHAN_ASK_MIN=0.8
set ZSMJ_STALL_SAFE_WINDOW=30
set ZSMJ_AKOCHAN_TP_AN=90
set ZSMJ_AKOCHAN_TP_FNM=90
set ZSMJ_AKO_DEF_VETO=0
set ZSMJ_AKO_WAIT_NARROW=0
set ZSMJ_AKO_KYOKU_FIRST=4
set ZSMJ_AKO_SEAT_DEFER=1
set ZSMJ_AKO_ONLY=1
set ZSMJ_AKO_MELD_DEAD_VETO=0
set ZSMJ_AKO_PM_VETO=0
set ZSMJ_AKO_RIICHI_DANGER=0
set ZSMJ_AKO_RIICHI_NOYAKU_KEEP=0
set ZSMJ_AKO_KAN_FORCE_DANGER=0
python "日麻记牌器增强版.py"
if errorlevel 1 goto fail_main
exit /b 0

:run_work
cls
echo 正在启动工作版日麻分析器...
python "工作版日麻分析器_备份.py"
if errorlevel 1 goto fail_main
exit /b 0

:run_ai
cls
echo.
echo =============================================
echo   AI增强版日麻分析器 -- 开发中
echo =============================================
echo.
echo 该版本正在开发中，敬请期待！
echo.
pause
exit /b 0

:run_meld
cls
echo =============================================
echo   实验版：副露家威胁权重上提（r57.88）
echo =============================================
echo.
echo   2026-10-31 实盘：22 次放铳里 18 次、占 82，点的是副露家；
echo   20/22 次全场无人立直。旧权重 0.6/0.4 把看得见的副露威胁
echo   压得太低。这一档提到 1.0/0.7。
echo.
echo   36 局同 seed 配对仿真（方向性，样本仍偏小）：
echo     EV        +561 改为 +1014 点/局
echo     平均番    3.20 改为 3.60
echo     听牌率    41.7 改为 44.4（百分点）
echo     放铳率    11.1 改为 13.9（百分点，但放铳均 7225 改为 5980）
echo.
echo   要还原成原版：直接用 [1] 启动即可（开关只影响本次）。
echo.
set ZSMJ_MELD_PROFILE_W2=1.0
set ZSMJ_MELD_PROFILE_W1=0.7
python "日麻记牌器增强版.py"
if errorlevel 1 goto fail_main
exit /b 0

:run_stable
cls
echo =============================================
echo   稳健版：回到 2026-12-04 的配置
echo =============================================
echo.
echo   这一档 = 2026-12-03/12-04 的配置（两天 45 场合计 +9.2 万）：
echo     活听不弃 / 立直场安全优先 / 花色流向读牌 / 零提速碰放宽 /
echo     早巡立直优先 / 动态保听上限 / 威胁过滤 / 断流兜底 全关
echo   大番闸回到默认（拦截线 25、潜力线 2.5），银间档不变。
echo   2026-12-05/06 新增的规则全部关掉；大番闸回默认（25/2.5）。
echo.
set ZSMJ_TENPAI_KEEP_NO_RIICHI=0
set ZSMJ_RIICHI_SAFE_FIRST=0
set ZSMJ_MC_FLOW=0
set ZSMJ_MELD_ZERO_GAIN_RELAX=0
set ZSMJ_RIICHI_EARLY_RAISE=0
set ZSMJ_RIICHI_EARLY_RELIEF=1.5
set ZSMJ_TENPAI_KEEP_DYN=0
set ZSMJ_THREAT_OPP_MIN=0
set ZSMJ_STALL_SAFE=0
python "日麻记牌器增强版.py"
if errorlevel 1 goto fail_main
exit /b 0


:run_mortal
cls
echo =============================================
echo   Mortal 深度学习版（PyTorch + libriichi）
echo =============================================
echo.
echo   这一档 = [2] 的全部策略与软否决关闭参数，只把引擎换成 Mortal：
echo     Mortal          每巡出牌/副露/立直由 PyTorch 神经网络（298k 权重）裁决
echo     设备            NVIDIA CUDA（不可用时自动回落 CPU）
echo     akochan 否决关闭  防守/弃和/拆听/进听/换听变窄五种否决层关闭
echo     AKO_ONLY        引擎牌直接采用，跳过全部软否决
echo     半庄口径        kyoku_first=0 + AL 只认南4：四人南（东南战）按半庄估值
echo     档位            金间（浮窗可切，config 优先于本行）
echo.
echo   说明：Mortal 管道首次启动要加载 130MB 权重 + CUDA（约 5 秒），
echo         程序会在自动出牌开启后预先启动它，避开首巡超时。
echo         默认权重：S42（高段雀魂+天凤微调）；权重排名见 .workbuddy/mortal/README.md
echo         回滚：直接用 [2] 启动即可（开关只影响本次）。
echo.
set ZSMJ_ROOM=gold
set ZSMJ_MELD_PAY_GATE=1
set ZSMJ_MELD_PAY_WALL=18
set ZSMJ_MELD_PAY_POT=3.2
set ZSMJ_MC_FLOW=1
set ZSMJ_TENPAI_KEEP_NO_RIICHI=1
set ZSMJ_RIICHI_SAFE_FIRST=1
set ZSMJ_RIICHI_EARLY_RELIEF=0
set ZSMJ_RIICHI_EARLY_RAISE=3.5
set ZSMJ_ENGINE=mortal
set ZSMJ_AKOCHAN=1
set ZSMJ_AKOCHAN_TIMEOUT=4.3
set ZSMJ_AKOCHAN_WINDOW=4.6
set ZSMJ_AKOCHAN_ASK_MIN=0.8
set ZSMJ_STALL_SAFE_WINDOW=30
set ZSMJ_AKO_DEF_VETO=0
set ZSMJ_AKO_WAIT_NARROW=0
set ZSMJ_AKO_KYOKU_FIRST=0
set ZSMJ_AL_INCLUDE_EAST4=0
set ZSMJ_AKO_SEAT_DEFER=1
set ZSMJ_AKO_ONLY=1
set ZSMJ_AKO_MELD_DEAD_VETO=0
set ZSMJ_AKO_PM_VETO=0
set ZSMJ_AKO_RIICHI_DANGER=0
set ZSMJ_AKO_RIICHI_NOYAKU_KEEP=0
set ZSMJ_AKO_KAN_FORCE_DANGER=0
set ZSMJ_MORTAL_THREADS=4
set ZSMJ_MORTAL_WEIGHTS=%~dp0.workbuddy\mortal\weights\s42-inference.pth
python "日麻记牌器增强版.py"
if errorlevel 1 goto fail_main
exit /b 0

:run_mortal_grp
cls
echo =============================================
echo   Mortal 四人东 GRP 专精版（PyTorch + libriichi）
echo =============================================
echo.
echo   这一档 = [6] 的零软否决参数，只换权重与四人东口径：
echo     权重          checkpoints/grp_rl/grp_best.pth（GRP 密集奖励 RL 微调）
echo     四人东口径    kyoku_first=4 + AL 只认东4（AL_INCLUDE_EAST4=0 / MORTAL_AL_LAST=0）
echo     引擎          Mortal（CUDA，不可用自动回落 CPU）
echo     akochan 否决关闭 防守/弃和/拆听/进听/换听变窄五种否决层关闭
echo     AKO_ONLY      引擎牌直接采用，跳过全部软否决
echo     档位与房间    金→金间四人东(mode8) / 银→银间四人东(mode5)（浮窗可切）
echo.
echo   验收：独立 5,000 局四人东同牌山 vs 原版 S42：pt +0.0555，p=0.0307
echo         王座 40 局一致率 77.2%%（S42 77.4%%）
echo   说明：仅四人东（东风战）专用；打四人南半庄请用 [6] 原版 S42，
echo         回滚直接用 [6] 或 [2] 启动即可（开关只影响本次）。
echo.
set ZSMJ_ROOM=gold
set ZSMJ_MELD_PAY_GATE=1
set ZSMJ_MELD_PAY_WALL=18
set ZSMJ_MELD_PAY_POT=3.2
set ZSMJ_MC_FLOW=1
set ZSMJ_TENPAI_KEEP_NO_RIICHI=1
set ZSMJ_RIICHI_SAFE_FIRST=1
set ZSMJ_RIICHI_EARLY_RELIEF=0
set ZSMJ_RIICHI_EARLY_RAISE=3.5
set ZSMJ_ENGINE=mortal
set ZSMJ_AKOCHAN=1
set ZSMJ_AKOCHAN_TIMEOUT=4.3
set ZSMJ_AKOCHAN_WINDOW=4.6
set ZSMJ_AKOCHAN_ASK_MIN=0.8
set ZSMJ_STALL_SAFE_WINDOW=30
set ZSMJ_AKO_DEF_VETO=0
set ZSMJ_AKO_WAIT_NARROW=0
set ZSMJ_AKO_KYOKU_FIRST=4
set ZSMJ_AL_INCLUDE_EAST4=0
set ZSMJ_MORTAL_AL_LAST=0
set ZSMJ_MATCH_FMT=east
set ZSMJ_AKO_SEAT_DEFER=1
set ZSMJ_AKO_ONLY=1
set ZSMJ_AKO_MELD_DEAD_VETO=0
set ZSMJ_AKO_PM_VETO=0
set ZSMJ_AKO_RIICHI_DANGER=0
set ZSMJ_AKO_RIICHI_NOYAKU_KEEP=0
set ZSMJ_AKO_KAN_FORCE_DANGER=0
set ZSMJ_MORTAL_THREADS=4
set ZSMJ_MORTAL_WEIGHTS=%~dp0.workbuddy\mortal\checkpoints\grp_rl\grp_best.pth
python "日麻记牌器增强版.py"
if errorlevel 1 goto fail_main
exit /b 0

:fail_main
echo.
echo [错误] 启动失败！请确认已安装 Python 3.6+
echo 下载地址: https://www.python.org/downloads/
echo.
pause
exit /b 1
