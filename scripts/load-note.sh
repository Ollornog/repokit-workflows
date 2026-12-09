#!/usr/bin/env bash
# Load note at failure: one line with runner, cores, load, pressure, free memory and job time, written to the job
# summary, as an annotation and to the log. It never fails the job further (exit 0).
#
# The reusable workflows have no checkout, so the body between the marks is copied into their read-only jobs as the
# step "Load at failure"; tests/test_workflows.py checks that every copy equals this body.
# Line format (fields separated by " · ", a field that cannot be read is left out, never guessed):
#   load-at-failure: runner=<name> host=<host> cores=<n>[ ci_cores=<n>][ cpu_quota=<n>] loadavg=<1m>/<5m>/<15m>
#   psi_cpu=<avg10>/<avg60> psi_mem=<avg10>/<avg60> psi_io=<avg10>/<avg60> mem_free=<MiB>/<MiB> job=<m>m<s>s
# >>> body
fields=()
fields+=("runner=${RUNNER_NAME:-?}" "host=$(uname -n 2>/dev/null || echo '?')")
cpus=""
if read -r cpuset 2>/dev/null < /sys/fs/cgroup/cpuset.cpus.effective && [ -n "$cpuset" ]; then
  cpus="$(awk -v s="$cpuset" 'BEGIN { n = split(s, t, ","); for (i = 1; i <= n; i++) c += (split(t[i], r, "-") == 2) ? r[2] - r[1] + 1 : 1; print c }')"
fi
[ -n "$cpus" ] || cpus="$(grep -c '^processor' /proc/cpuinfo 2>/dev/null)" || cpus='?'
cores_field="cores=$cpus"
[ -n "${CI_KERNE:-}" ] && cores_field+=" ci_cores=$CI_KERNE"
if read -r q p 2>/dev/null < /sys/fs/cgroup/cpu.max && [ "$q" != max ] && [ "${p:-0}" -gt 0 ] 2>/dev/null; then
  cores_field+=" cpu_quota=$(awk -v q="$q" -v p="$p" 'BEGIN { printf "%.1f", q / p }')"
fi
fields+=("$cores_field")
if read -r l1 l5 l15 _ 2>/dev/null < /proc/loadavg; then fields+=("loadavg=$l1/$l5/$l15"); fi
for art in cpu memory io; do
  z="$(grep -m1 '^some' "/proc/pressure/$art" 2>/dev/null)" || continue
  a10="${z#*avg10=}"; a10="${a10%% *}"; a60="${z#*avg60=}"; a60="${a60%% *}"
  fields+=("psi_${art/memory/mem}=$a10/$a60")
done
mem="$(awk '/^MemAvailable:/ { a = $2 } /^MemTotal:/ { t = $2 } END { if (a && t) printf "%d/%d", a / 1024, t / 1024 }' /proc/meminfo 2>/dev/null)"
[ -n "$mem" ] && fields+=("mem_free=${mem}MiB")
if [ -n "${GITHUB_EVENT_PATH:-}" ] && start="$(stat -c %Y "$GITHUB_EVENT_PATH" 2>/dev/null)"; then
  d=$(( $(date +%s) - start )); fields+=("job=$((d / 60))m$((d % 60))s")
fi
line="load-at-failure: $(printf '%s · ' "${fields[@]}")"; line="${line% · }"
echo "$line"
echo "::notice title=load-at-failure::$line"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ] && ! { printf -- '- %s\n' "$line" >> "$GITHUB_STEP_SUMMARY"; } 2>/dev/null; then
  echo "job summary not writable — the line is in the log and the annotation"
fi
exit 0
# <<< body
