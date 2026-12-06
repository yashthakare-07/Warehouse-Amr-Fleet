#!/usr/bin/env bash
# Run from a sourced workspace with no other warehouse launch active.
set -eo pipefail
mode=${1:-baseline}
case "$mode" in
  baseline) args=() ;;
  contention) args=(reservations:=true) ;;
  timeout) args=(goal_timeout:=0.8) ;;
  *) echo 'Usage: run_check.sh baseline|contention|timeout' >&2; exit 2 ;;
esac
workspace=$(cd "$(dirname "$0")/.." && pwd)
out=$(mktemp -d "$workspace/evidence/${mode}-XXXXXXXX")
printf 'Evidence directory %s\n' "$out"
# A separate session lets launch receive SIGINT even in a background shell.
setsid env --default-signal=INT --default-signal=TERM ros2 launch warehouse_fleet warehouse.launch.py "output_dir:=$out" "${args[@]}" >"$out/launch.log" 2>&1 &
launch_pid=$!
python3 "$workspace/src/warehouse_fleet/scripts/trace.py" "$out/poses.csv" &
trace_pid=$!
cleanup() {
  kill "$trace_pid" 2>/dev/null || true
  kill -INT "$launch_pid" 2>/dev/null || true
  wait "$launch_pid" || true
}
trap cleanup EXIT
status=0
ros2 run warehouse_fleet demo.py >"$out/demo.log" 2>&1 || status=$?
cat "$out/demo.log"
# Include one pose sample after the final fleet tick.
sleep 1
case "$mode" in
  baseline)
    test "$status" -eq 0
    python3 "$workspace/tools/check_run.py" "$out" | tee "$out/check.txt" ;;
  contention|timeout)
    python3 "$workspace/tools/check_scenario.py" "$mode" "$out" | tee "$out/check.txt" ;;
esac
