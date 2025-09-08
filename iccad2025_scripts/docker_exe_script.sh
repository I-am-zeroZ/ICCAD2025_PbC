#!/bin/bash
# Below is the example docker script I am using for beta submission. I want to
# emphasize that for each team, all libraries / binaries, including openRoad, should be
# installed by the setup_environment.sh script if they are intended to be used. A fresh
# docker container will be generated for each team, starting by extracting the tar ball,
# running through the setup, and then running through each testcase as shown in below
# script.


if [ $# -ne 1 ]; then
    echo "Usage: $0 <path-to-solution>"
    exit 1
fi

DOCKER_IMAGE=samuel21119/iccad2025:offical_iccad25_probc_env
SOLDIR_ABS=$1
SETUP_TIMEOUT=300

docker run --rm \
--gpus all \
--cpus 8.0 --memory 30GiB \
-e DEBIAN_FRONTEND=noninteractive \
-e PIP_DISABLE_PIP_VERSION_CHECK=1 \
-e PYTHONUNBUFFERED=1 \
-e SETUP_TIMEOUT="${SETUP_TIMEOUT}" \
-v "${SOLDIR_ABS}:/solution" \
-w /solution \
"${DOCKER_IMAGE}" \
bash -lc '
# DO NOT enable -o pipefail here (breaks yes | timeout | tee).
set -Eeuo nounset
mkdir -p logs

echo "[container] Running setup_environment.sh (timeout=${SETUP_TIMEOUT}s) ..."
set +e
yes "" | timeout "${SETUP_TIMEOUT}" stdbuf -oL -eL bash ./setup_environment.sh |& tee -ai logs/setup.log
setup_status=$?
set -e
echo "setup_pipeline_status=${setup_status}" > logs/setup_status.txt
echo "[container] Proceeding to run.sh per design...": > logs/runtime.txt
echo "design,seconds,exit_code" > logs/runtime.csv
found_any=0
# iterate testcases/<design>/ (skip ASAP7)
while IFS= read -r -d "" dpath; do
    d="$(basename "$dpath")"
    [[ "$d" == "ASAP7" ]] && continue
    found_any=1
    echo "[container] === Running design: ${d} ===" |& tee -ai "logs/${d}.log"
    start=$(date +%s)
    set +e
    stdbuf -oL -eL ./run.sh "${d}" 1.0 1.0 1.0 |& tee -ai "logs/${d}.log"
    rc=${PIPESTATUS[0]}
    set -e
    end=$(date +%s)
    dur=$((end - start))
    echo "${dur}" >> logs/runtime.txt
    echo "${d},${dur},${rc}" >> logs/runtime.csv
    echo "[container] ${d} finished in ${dur}s (rc=${rc})" |& tee -ai "logs/${d}.log"
done < <(find testcases -mindepth 1 -maxdepth 1 -type d -print0)
if [[ $found_any -eq 0 ]]; then
    echo "[container] WARNING: No testcase folders found under testcases/ (or all skipped)" |& tee -ai logs/setup.log
fi
'