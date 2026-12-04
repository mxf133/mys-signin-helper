# -*- coding: utf-8 -*-
"""米游社签到助手 —— 命令行入口

用法:
    python cli.py login              打开 Edge 登录米游社，凭据加密保存（只需一次）
    python cli.py sign               签到（按界面里勾选的游戏；默认全部）
    python cli.py sign --game zzz     只签某一个游戏
    python cli.py sign --game genshin --game zzz   同时签指定的几个游戏
    python cli.py status             查询签到状态，不重复签到
    python cli.py task               注册计划任务（按 settings.json 里的时间自动签到）
    python cli.py untask             删除计划任务
    python cli.py doctor             环境自检（排查问题时跑这个）

--game 可用值：genshin（原神）、starrail（崩坏：星穹铁道）、zzz（绝区零）、
all（默认，表示按界面上勾选的游戏）。可重复传入以指定多个。
图形界面请直接运行 app.pyw。

便携版（打包成 exe）用法相同，把 `python cli.py` 换成 exe 本身即可，
例如 `米游社签到助手.exe sign`。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
FROZEN = bool(getattr(sys, "frozen", False))


def _in_project_venv() -> bool:
    """当前解释器是否已经在项目的 .venv 里。

    不能比较可执行文件名：`.venv\\Scripts` 下 python.exe 与 pythonw.exe 并存，
    计划任务用 pythonw.exe 调本脚本（core.task_command），手动调试用
    python.exe，一比文件名就会永远判定"环境不对"，于是每次定时签到都多起
    一个进程在外面干等，任务也永远不会真正结束。

    打包成 exe 后解释器和依赖都已内置，没有再切换环境的余地。
    """
    if FROZEN:
        return True
    try:
        if os.path.normcase(str(Path(sys.prefix).resolve())) == \
           os.path.normcase(str((BASE / ".venv").resolve())):
            return True
    except Exception:
        pass
    try:
        return os.path.normcase(str(Path(sys.executable).resolve().parent)) == \
               os.path.normcase(str((BASE / ".venv" / "Scripts").resolve()))
    except Exception:
        return False


def _ensure_venv():
    if _in_project_venv():
        return
    exe = BASE / ".venv" / "Scripts" / "python.exe"
    if not exe.exists():
        return
    try:
        sys.exit(subprocess.call([str(exe), str(Path(__file__).resolve())] + sys.argv[1:]))
    except Exception:
        pass


_ensure_venv()
sys.path.insert(0, str(BASE))

import core  # noqa: E402


def _find_edge():
    """返回 msedge.exe 路径，找不到返回 None。"""
    try:
        import winreg
        for hive, sub in (
            (winreg.HKEY_LOCAL_MACHINE,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"),
            (winreg.HKEY_CURRENT_USER,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"),
        ):
            try:
                with winreg.OpenKey(hive, sub) as k:
                    p = winreg.QueryValueEx(k, None)[0]
                    if p and Path(p).exists():
                        return p
            except Exception:
                continue
    except Exception:
        pass
    for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if Path(p).exists():
            return p
    return None


def _check_playwright():
    """返回 (是否可用, 说明)。会真的用无头 Edge 起一次，验证驱动能跑。"""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        return False, "导入失败：%r" % (e,)

    try:
        from playwright._impl._driver import compute_driver_executable
        drv = compute_driver_executable()
        if not isinstance(drv, (list, tuple)):
            drv = (drv,)
        missing = [str(p) for p in drv if not Path(str(p)).exists()]
        if missing:
            return False, "驱动文件缺失：%s" % missing
    except Exception as e:
        return False, "驱动定位失败：%r" % (e,)

    import tempfile
    import shutil
    # 和登录一样，先把 TMP/TEMP 指到程序自带的临时目录：
    # Node（Playwright 驱动）在 %TEMP% 建不了目录时会直接 EPERM，
    # 不这样处理自检会误报"无头 Edge 启动失败"。
    env_backup = core._playwright_env()
    tmp = None
    try:
        tmp = tempfile.mkdtemp(prefix="doctor_", dir=str(core.PW_TMP_DIR))
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=tmp, channel="msedge", headless=True,
                args=["--no-first-run", "--no-default-browser-check"])
            ctx.close()
        return True, "无头 Edge 启动正常"
    except Exception as e:
        return False, "启动无头 Edge 失败：%r" % (e,)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        core._restore_env(env_backup)


def doctor():
    """环境自检：出问题时最需要看的东西一次打全，并存成「自检报告.txt」。"""
    L = []
    L.append("米游社签到助手 · 环境自检")
    L.append("=" * 52)
    L.append("版本          : v%s" % core.VERSION)
    L.append("运行模式      : %s" % ("便携版 exe" if core.is_frozen() else "源码 / Python"))
    L.append("权限级别      : %s" % core.admin_label())
    L.append("Python 版本   : %s" % sys.version.split()[0])
    L.append("程序目录      : %s" % core.BASE)

    try:
        probe = core.BASE / ".write_probe"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        L.append("目录可写      : OK")
    except Exception as e:
        L.append("目录可写      : 失败 %r" % (e,))
        L.append("                ↑ 凭据和日志会存不下来，别把程序放在")
        L.append("                  C:\\Program Files 这类受保护目录里")

    edge = _find_edge()
    L.append("Edge 浏览器   : %s" % (edge if edge else "未找到（登录功能不可用）"))

    try:
        import genshin
        L.append("genshin.py    : OK")
    except Exception as e:
        L.append("genshin.py    : 导入失败 %r" % (e,))

    ok, msg = _check_playwright()
    L.append("playwright    : %s" % msg)

    st = core.load_state()
    L.append("凭据 cookie.enc: %s" % ("已保存" if core.CRED_FILE.exists() else "不存在"))
    L.append("凭据有效标记  : %s" % st.get("cred_ok"))
    L.append("上次登录时间  : %s" % st.get("login_time"))

    try:
        d = core.task_detail()
    except Exception as e:
        d = {"exists": False, "err": repr(e)}
    if d.get("exists"):
        if d.get("mode") in ("runkey", "startup"):
            L.append("自动签到      : %s（仅登录时补签，无法每天定时）"
                     % ("注册表启动项" if d.get("mode") == "runkey" else "启动文件夹"))
        else:
            L.append("计划任务      : 已创建（%s，下次 %s）"
                     % (d.get("time"), d.get("next_run")))
        if d.get("last_result_text"):
            L.append("上次运行结果  : %s" % d["last_result_text"])
        hint = core.task_failure_hint(d)
        if hint:
            L.append("                ↑ %s" % hint)
    else:
        L.append("计划任务      : 未创建%s"
                 % ("（查询失败 %s）" % d["err"] if d.get("err") else ""))

    L.append("计划任务命令  : %s" % core.task_command())
    L.append("-" * 52)
    L.append("最近日志：")
    L.append(core.read_log_tail(8) or "（空）")

    text = "\n".join(L)

    report = core.BASE / "自检报告.txt"
    try:
        report.write_text(text, encoding="utf-8")
        tail_hint = "\n\n（本报告已保存到 %s）" % report
    except Exception:
        tail_hint = ""

    print(text)
    if not tail_hint:
        print("\n（报告文件写入失败，程序目录可能不可写）")
    else:
        print(tail_hint)
    return report


def open_report(report: Path):
    """用系统默认程序打开自检报告（便携版没有控制台，靠这个给用户看）。"""
    try:
        os.startfile(str(report))  # noqa: S606 - Windows 专用
    except Exception:
        pass


def main():
    core.ensure_std_streams()
    ap = argparse.ArgumentParser(
        description="米游社每日签到（原神 / 崩坏：星穹铁道 / 绝区零）")
    # 新增动作时记得同步 app.pyw 顶部的 CLI_ACTIONS（便携版靠它决定走命令行还是开界面）
    ap.add_argument("action",
                    choices=["login", "sign", "status", "task", "untask", "doctor",
                             "notify-setup", "update"],
                    help="login=登录一次  sign=签到  status=查看状态  "
                         "task=注册定时任务  untask=删除定时任务  doctor=环境自检  "
                         "update=检查新版本")
    ap.add_argument("--game", action="append", default=None,
                    choices=["all"] + list(core.GAME_KEYS),
                    help="指定游戏，可重复传入（如 --game genshin --game zzz）；"
                         "不传或传 all 表示按界面里勾选的游戏")
    ap.add_argument("--show", action="store_true",
                    help="仅用于 doctor：自检完自动打开报告文件")
    ap.add_argument("--notify", action="store_true",
                    help="仅用于 doctor：自检完再弹一条系统通知，用来确认通知功能可用")
    ap.add_argument("--time", default=None,
                    help="仅用于 task：自动签到时间 HH:MM（默认用设置里的值）")
    ap.add_argument("--run-level", default=None,
                    choices=["HighestAvailable", "LeastPrivilege"],
                    help="仅用于 task：计划任务的权限级别。不提通常规探测"
                         "（exe 是否被设为以管理员运行 / 凭据是否仅管理员可读），"
                         "由界面在提权前把结论传进来，避免管理员进程误判")
    args = ap.parse_args()

    if not args.game or "all" in args.game:
        keys = None                      # None = 跟随界面勾选（默认全部）
    else:
        seen, keys = set(), []
        for k in args.game:              # 去重且保持传入顺序
            if k not in seen:
                seen.add(k)
                keys.append(k)

    if args.action == "login":
        res = core.login()
        sys.exit(0 if res.get("ok") else 1)
    elif args.action == "sign":
        # 任务有两个触发器（每天定时 + 每次登录后的补跑），所以一天可能进来
        # 好几次；两个入口也可能同一秒同时开火（登录瞬间 + 定时点重合、
        # 或者历史上残留了两个同名任务）。所以这里做两道闸门：
        #   ① 先看本地记录，今天签过就只查状态；
        #   ② 真正签到前抢跨进程锁（core.sign_once 的 gate=True），锁内再判一次。
        # 这样同一天绝不会有两个进程同时调签到接口，也不会重复弹"已签到"通知。
        already = core.all_signed_today(keys)
        if already:
            core.write_log("今天已经签过了（登录补跑触发），只查询状态")
        res = core.sign_once(keys, already, gate=True)
        core.write_log("结果：" + core.summarize(res))
        # 计划任务在后台跑（没有窗口），每次签完都弹 Windows 系统通知：
        # 成功让用户知道今天签上了；失败则让用户下次开电脑立刻发现
        # （cookie 过期、需要重新登录等）。纯查询由 core 内部过滤，不弹。
        core.notify_sign_result(res, source="每日自动签到")
        sys.exit(0 if res.get("ok") else 1)
    elif args.action == "status":
        res = core.sign_once(keys, True)
        sys.exit(0 if res.get("ok") else 1)
    elif args.action == "task":
        res = core.create_task(args.time or core.load_settings().get("task_time", core.DEFAULT_TASK_TIME),
                               run_level=args.run_level or "")
        # 提权运行时（父进程拿不到返回值）把结论落盘给父进程读
        core.write_task_result(res)
        sys.exit(0 if res.get("ok") else 1)
    elif args.action == "untask":
        res = core.delete_task()
        core.write_task_result(res)
        sys.exit(0 if res.get("ok") else 1)
    elif args.action == "notify-setup":
        # 一键启用真正的系统通知（注册通知助手；需要一次管理员权限）
        res = core.setup_toast(lambda m: print(m))
        sys.exit(0 if res.get("ok") else 1)
    elif args.action == "update":
        print("正在检查更新（当前 v%s）..." % core.VERSION)
        res = core.check_update()
        print(res.get("message") or "")
        if res.get("ok") and res.get("has_update"):
            print("发布页　　：%s" % res.get("url"))
            if res.get("asset_url"):
                print("便携版直链：%s" % res.get("asset_url"))
            if res.get("notes"):
                print("\n更新说明：\n%s" % res["notes"][:1500])
        sys.exit(0 if res.get("ok") else 1)
    elif args.action == "doctor":
        report = doctor()
        if args.show:
            open_report(report)
        if args.notify:
            print("\n正在发送测试通知……")
            ok = core.notify("米游社签到助手 · 通知测试",
                             "能在右下角看到这条，就说明签到失败提醒可用。")
            print("通知测试：%s" % ("已发送" if ok else "没能弹出（详见日志/自检报告）"))
        sys.exit(0)


if __name__ == "__main__":
    main()
