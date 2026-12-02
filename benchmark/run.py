import argparse
import csv
import json
import os
import random
import sys
import threading
import time
import urllib.request
from typing import Callable, List, Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

import core
import collect
import diagnose as dg
import memory

ALL_FAULTS = [
    "pool_exhaustion",
    "slow_query",
    "bad_deploy",
    "memory_leak",
    "downstream_timeout",
    "cache_disabled",
]

DEFAULT_SEEDS = [1, 2, 3, 4, 5]


def ensure_demo_server():
    """Ensure demo_app is running on port 8000, start in thread if not."""
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8000/metrics", timeout=1)
        if r.status == 200:
            return
    except Exception:
        pass

    import uvicorn
    from demo_app.main import app as demo_app
    config = uvicorn.Config(demo_app, host="127.0.0.1", port=8000, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(40):
        try:
            r = urllib.request.urlopen("http://127.0.0.1:8000/metrics", timeout=1)
            if r.status == 200:
                break
        except Exception:
            time.sleep(0.1)


def _summarize_arm(items: List[dict]) -> dict:
    n = len(items) or 1
    return {
        "first_try_success_rate": round(sum(1 for i in items if i["first_try_success"]) / n, 3),
        "avg_wrong_attempts": round(sum(i["wrong_attempts"] for i in items) / n, 2),
        "avg_seconds_to_recovery": round(sum(i["seconds_to_resolve"] for i in items) / n, 2),
        "total_incidents": len(items),
    }


def _run_single_seed(
    rounds: int,
    seed: int,
    fault_orders: Optional[dict],
    progress_callback: Optional[Callable[[dict], None]],
    completed_offset: int,
    total_tasks: int,
) -> tuple[List[dict], dict]:
    data_dir = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))
    os.makedirs(data_dir, exist_ok=True)
    memory_off_path = os.path.join(data_dir, "benchmark_memory_off.json")
    memory_on_path = os.path.join(data_dir, "benchmark_memory_on.json")
    memory.clear(path=memory_off_path)
    memory.clear(path=memory_on_path)

    rng = random.Random(seed)
    schedule = []
    for round_idx in range(1, rounds + 1):
        round_faults = list(ALL_FAULTS)
        rng.shuffle(round_faults)
        for f in round_faults:
            schedule.append({"round": round_idx, "fault": f})

    arms = [
        {"name": "memory_off", "use_memory": False, "mem_path": memory_off_path},
        {"name": "memory_on", "use_memory": True, "mem_path": memory_on_path},
    ]

    seed_incidents: List[dict] = []
    completed = completed_offset

    for arm in arms:
        arm_name = arm["name"]
        use_mem = arm["use_memory"]
        mem_path = arm["mem_path"]

        for item in schedule:
            round_idx = item["round"]
            fault = item["fault"]

            if progress_callback:
                progress_callback({
                    "running": True,
                    "seed": seed,
                    "arm": arm_name,
                    "round": round_idx,
                    "fault": fault,
                    "completed": completed,
                    "total": total_tasks,
                    "percent": round((completed / max(1, total_tasks)) * 100, 1),
                })

            core.reset()
            time.sleep(0.04)

            t0 = time.time()
            core.break_service(fault)

            tried_actions = []
            recovered = False
            attempts = 0

            for _ in range(1, 4):
                attempts += 1
                ev, d = dg.diagnose(
                    use_memory=use_mem,
                    tried_actions=tried_actions,
                    memory_path=mem_path,
                    fault_orders=fault_orders,
                )
                action = d.get("action")
                tried_actions.append(action)

                fix_res = core.apply_fix(action, d, ev, use_memory=use_mem, memory_path=mem_path)
                if fix_res.get("recovered"):
                    recovered = True
                    break
                time.sleep(0.03)

            secs = round(time.time() - t0, 2)
            wrong_attempts = (attempts - 1) if recovered else attempts
            first_try_success = bool(attempts == 1 and recovered)

            seed_incidents.append({
                "seed": seed,
                "arm": arm_name,
                "round": round_idx,
                "fault": fault,
                "recovered": recovered,
                "attempts": attempts,
                "first_try_success": first_try_success,
                "wrong_attempts": wrong_attempts,
                "seconds_to_resolve": secs,
                "tried_actions": tried_actions,
            })
            completed += 1

    seed_per_round = []
    for r in range(1, rounds + 1):
        r_entry = {"round": r}
        for arm_name in ["memory_off", "memory_on"]:
            r_items = [i for i in seed_incidents if i["arm"] == arm_name and i["round"] == r]
            rn = len(r_items) or 1
            r_entry[arm_name] = {
                "first_try_success_rate": round(sum(1 for i in r_items if i["first_try_success"]) / rn, 3),
                "avg_wrong_attempts": round(sum(i["wrong_attempts"] for i in r_items) / rn, 2),
                "avg_seconds": round(sum(i["seconds_to_resolve"] for i in r_items) / rn, 2),
                "incidents": len(r_items),
            }
        seed_per_round.append(r_entry)

    seed_summary = {
        "seed": seed,
        "memory_off": _summarize_arm([i for i in seed_incidents if i["arm"] == "memory_off"]),
        "memory_on": _summarize_arm([i for i in seed_incidents if i["arm"] == "memory_on"]),
        "per_round": seed_per_round,
    }
    return seed_incidents, seed_summary


def run_benchmark(
    rounds: int = 3,
    seed: int = 42,
    seeds: Optional[List[int]] = None,
    shuffle_baseline: Optional[bool] = None,
    fast: bool = True,
    output_json: str = "benchmark/results.json",
    output_csv: str = "benchmark/results.csv",
    progress_callback: Optional[Callable[[dict], None]] = None,
) -> dict:
    ensure_demo_server()

    if fast:
        core.set_fast_mode(True)

    active_seeds = list(seeds) if seeds is not None else [seed]
    is_multi_seed = seeds is not None and len(seeds) > 1
    do_shuffle = shuffle_baseline if shuffle_baseline is not None else is_multi_seed

    total_tasks = len(active_seeds) * rounds * len(ALL_FAULTS) * 2
    all_incidents: List[dict] = []
    per_seed: List[dict] = []

    try:
        for idx, s in enumerate(active_seeds):
            orders = dg.shuffled_fault_orders(s) if do_shuffle else None
            seed_incs, seed_sum = _run_single_seed(
                rounds=rounds,
                seed=s,
                fault_orders=orders,
                progress_callback=progress_callback,
                completed_offset=idx * rounds * len(ALL_FAULTS) * 2,
                total_tasks=total_tasks,
            )
            all_incidents.extend(seed_incs)
            per_seed.append(seed_sum)
    finally:
        if fast:
            core.set_fast_mode(False)
        core.reset()

    # Aggregate mean, min, max across seeds for each arm
    summary: dict = {}
    for arm_name in ["memory_off", "memory_on"]:
        arm_seed_stats = [ps[arm_name] for ps in per_seed]
        n_seeds = len(arm_seed_stats) or 1
        ft_vals = [x["first_try_success_rate"] for x in arm_seed_stats]
        wrong_vals = [x["avg_wrong_attempts"] for x in arm_seed_stats]
        sec_vals = [x["avg_seconds_to_recovery"] for x in arm_seed_stats]

        summary[arm_name] = {
            "first_try_success_rate": round(sum(ft_vals) / n_seeds, 3),
            "first_try_success_rate_min": round(min(ft_vals), 3),
            "first_try_success_rate_max": round(max(ft_vals), 3),
            "avg_wrong_attempts": round(sum(wrong_vals) / n_seeds, 2),
            "avg_wrong_attempts_min": round(min(wrong_vals), 2),
            "avg_wrong_attempts_max": round(max(wrong_vals), 2),
            "avg_seconds_to_recovery": round(sum(sec_vals) / n_seeds, 2),
            "avg_seconds_to_recovery_min": round(min(sec_vals), 2),
            "avg_seconds_to_recovery_max": round(max(sec_vals), 2),
            "total_incidents": sum(x["total_incidents"] for x in arm_seed_stats),
        }

    # Aggregate per-round across seeds
    per_round = []
    for r in range(1, rounds + 1):
        r_entry = {"round": r}
        for arm_name in ["memory_off", "memory_on"]:
            r_items = [i for i in all_incidents if i["arm"] == arm_name and i["round"] == r]
            rn = len(r_items) or 1
            r_entry[arm_name] = {
                "first_try_success_rate": round(sum(1 for i in r_items if i["first_try_success"]) / rn, 3),
                "avg_wrong_attempts": round(sum(i["wrong_attempts"] for i in r_items) / rn, 2),
                "avg_seconds": round(sum(i["seconds_to_resolve"] for i in r_items) / rn, 2),
                "incidents": len(r_items),
            }
        per_round.append(r_entry)

    off_w = summary["memory_off"]["avg_wrong_attempts"]
    on_w = summary["memory_on"]["avg_wrong_attempts"]
    off_t = summary["memory_off"]["avg_seconds_to_recovery"]
    on_t = summary["memory_on"]["avg_seconds_to_recovery"]

    wrong_cut = round(((off_w - on_w) / off_w) * 100) if off_w > 0 else 0
    time_cut = round(((off_t - on_t) / off_t) * 100) if off_t > 0 else 0

    if len(active_seeds) > 1:
        headline = f"Memory cut wrong attempts by {wrong_cut}% and time-to-fix by {time_cut}% (mean across {len(active_seeds)} seeds)"
    else:
        headline = f"Memory cut wrong attempts by {wrong_cut}% and time-to-fix by {time_cut}%"
    summary["headline"] = headline

    results_data = {
        "timestamp": time.time(),
        "rounds": rounds,
        "seed": active_seeds[0] if len(active_seeds) == 1 else f"{active_seeds[0]}-{active_seeds[-1]}",
        "seeds": active_seeds,
        "shuffled_baseline": do_shuffle,
        "summary": summary,
        "per_seed": per_seed,
        "per_round": per_round,
        "incidents": all_incidents,
    }

    out_json_path = os.path.join(ROOT_DIR, output_json) if not os.path.isabs(output_json) else output_json
    os.makedirs(os.path.dirname(os.path.abspath(out_json_path)), exist_ok=True)
    with open(out_json_path, "w", encoding="utf-8") as f:
        json.dump(results_data, f, indent=2)

    out_csv_path = os.path.join(ROOT_DIR, output_csv) if not os.path.isabs(output_csv) else output_csv
    with open(out_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "seed",
            "arm",
            "round",
            "fault",
            "recovered",
            "attempts",
            "first_try_success",
            "wrong_attempts",
            "seconds_to_resolve",
            "tried_actions",
        ])
        for inc in all_incidents:
            writer.writerow([
                inc["seed"],
                inc["arm"],
                inc["round"],
                inc["fault"],
                inc["recovered"],
                inc["attempts"],
                inc["first_try_success"],
                inc["wrong_attempts"],
                inc["seconds_to_resolve"],
                ";".join(inc["tried_actions"]),
            ])

    if progress_callback:
        progress_callback({
            "running": False,
            "completed": total_tasks,
            "total": total_tasks,
            "percent": 100.0,
            "results": results_data,
        })

    return results_data


def print_summary_table(res: dict):
    s = res["summary"]
    off = s["memory_off"]
    on = s["memory_on"]

    print("\n" + "=" * 78)
    print("                ON-CALL AGENT BENCHMARK RESULTS")
    print("=" * 78)
    print(f" Headline: {s.get('headline', '')}")
    print(f" Config:   {res['rounds']} rounds x 6 faults, seeds={res.get('seeds', [res['seed']])}, shuffled_baseline={res.get('shuffled_baseline')}")
    print("-" * 78)
    print(f"{'Metric':<28} | {'Memory OFF (range)':<22} | {'Memory ON (range)':<22}")
    print("-" * 78)
    print(
        f"{'First-try success rate':<28} | "
        f"{off['first_try_success_rate']*100:>5.1f}% ({off['first_try_success_rate_min']*100:.1f}-{off['first_try_success_rate_max']*100:.1f}%) | "
        f"{on['first_try_success_rate']*100:>5.1f}% ({on['first_try_success_rate_min']*100:.1f}-{on['first_try_success_rate_max']*100:.1f}%)"
    )
    print(
        f"{'Average wrong attempts':<28} | "
        f"{off['avg_wrong_attempts']:>5.2f} ({off['avg_wrong_attempts_min']:.2f}-{off['avg_wrong_attempts_max']:.2f})   | "
        f"{on['avg_wrong_attempts']:>5.2f} ({on['avg_wrong_attempts_min']:.2f}-{on['avg_wrong_attempts_max']:.2f})"
    )
    print(
        f"{'Average recovery time':<28} | "
        f"{off['avg_seconds_to_recovery']:>5.2f}s ({off['avg_seconds_to_recovery_min']:.2f}-{off['avg_seconds_to_recovery_max']:.2f}s)| "
        f"{on['avg_seconds_to_recovery']:>5.2f}s ({on['avg_seconds_to_recovery_min']:.2f}-{on['avg_seconds_to_recovery_max']:.2f}s)"
    )
    print("-" * 78)

    if res.get("per_seed"):
        print("\nPer-Seed Breakdown:")
        print(f"{'Seed':<6} | {'OFF 1st%':<9} | {'ON 1st%':<9} | {'OFF wrong':<9} | {'ON wrong':<9} | {'OFF s':<7} | {'ON s':<7}")
        print("-" * 78)
        for ps in res["per_seed"]:
            po, pn = ps["memory_off"], ps["memory_on"]
            print(
                f"{ps['seed']:<6} | {po['first_try_success_rate']*100:>7.1f}% | {pn['first_try_success_rate']*100:>7.1f}% | "
                f"{po['avg_wrong_attempts']:>9.2f} | {pn['avg_wrong_attempts']:>9.2f} | "
                f"{po['avg_seconds_to_recovery']:>6.2f}s | {pn['avg_seconds_to_recovery']:>6.2f}s"
            )
    print("=" * 78 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Benchmark agent WITH vs WITHOUT memory.")
    parser.add_argument("--rounds", type=int, default=3, help="Number of rounds (default: 3)")
    parser.add_argument("--seed", type=int, default=None, help="Single random seed (e.g. 42) for single-seed run")
    parser.add_argument("--seeds", type=int, nargs="+", default=None, help="Multiple seeds (default: 1 2 3 4 5)")
    parser.add_argument("--shuffle", action="store_true", help="Shuffle baseline action order per seed")
    parser.add_argument("--slow", action="store_true", help="Run with standard delays instead of fast mode")
    parser.add_argument("--output-json", default="benchmark/results.json", help="Path for results.json")
    parser.add_argument("--output-csv", default="benchmark/results.csv", help="Path for results.csv")

    args = parser.parse_args()
    if args.seeds is not None:
        run_seeds = args.seeds
        single_seed = run_seeds[0]
        shuffle_flag = True if args.shuffle or len(run_seeds) > 1 else False
    elif args.seed is not None:
        run_seeds = None
        single_seed = args.seed
        shuffle_flag = args.shuffle
    else:
        run_seeds = list(DEFAULT_SEEDS)
        single_seed = run_seeds[0]
        shuffle_flag = True

    results = run_benchmark(
        rounds=args.rounds,
        seed=single_seed,
        seeds=run_seeds,
        shuffle_baseline=shuffle_flag,
        fast=not args.slow,
        output_json=args.output_json,
        output_csv=args.output_csv,
    )
    print_summary_table(results)
