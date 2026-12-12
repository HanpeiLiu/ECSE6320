#!/usr/bin/env bash
set -euo pipefail

study_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
deployment=${1:-"$study_dir/../.llmservingsim"}
mkdir -p "$deployment"
deployment=$(cd "$deployment" && pwd)
upstream="$deployment/upstream"
astra="$upstream/astra-sim"
native="$deployment/native"
source_revision=d6f3a690a763fe5eaa01948f2b9bd72fa5db14e5

if [[ ! -x "$deployment/bootstrap/bin/uv" ]]; then
    python3 -m venv "$deployment/bootstrap-env"
    "$deployment/bootstrap-env/bin/python" -m pip install --target "$deployment/bootstrap" uv==0.13.14
fi
uv="$deployment/bootstrap/bin/uv"
export UV_PYTHON_INSTALL_DIR="$deployment/python" UV_CACHE_DIR="$deployment/cache"
"$uv" python install 3.12.16 --no-bin
if [[ ! -x "$deployment/venv/bin/python" ]]; then
    "$uv" venv --python 3.12.16 "$deployment/venv"
fi

if [[ ! -d "$upstream/.git" ]]; then
    git init "$upstream"
    git -C "$upstream" remote add origin https://github.com/casys-kaist/LLMServingSim.git
    git -C "$upstream" fetch --depth 1 origin "$source_revision"
    git -C "$upstream" checkout --detach FETCH_HEAD
fi
if [[ $(git -C "$upstream" rev-parse HEAD) != "$source_revision" ]]; then
    echo "The existing upstream checkout has a different revision: $upstream" >&2
    exit 1
fi
git -C "$upstream" submodule update --init --recursive --depth 1 --jobs 8
chakra="$astra/extern/graph_frontend/chakra"
"$uv" pip install --python "$deployment/venv/bin/python" -r "$study_dir/scripts/requirements.txt" "$chakra"

apply_local_patch() {
    local checkout=$1 patch=$2
    if ! git -C "$checkout" apply --reverse --check "$patch" 2>/dev/null; then
        git -C "$checkout" apply "$patch"
    fi
}
apply_local_patch "$upstream" "$study_dir/patches/frontend.patch"
apply_local_patch "$astra" "$study_dir/patches/astra.patch"
apply_local_patch "$astra/extern/memory_backend/analytical" "$study_dir/patches/memory.patch"

export PATH="$deployment/venv/bin:$native/bin:$PATH"
export CMAKE_POLICY_VERSION_MINIMUM=3.5 CMAKE_PREFIX_PATH="$native"
export LD_LIBRARY_PATH="$native/lib64:$native/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
if [[ ! -x "$native/bin/protoc" ]]; then
    if [[ ! -d "$deployment/protobuf/.git" ]]; then
        git clone --depth=1 --branch v21.12 https://github.com/protocolbuffers/protobuf.git "$deployment/protobuf"
    fi
    cmake -S "$deployment/protobuf" -B "$deployment/protobuf-build" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$native" \
        -Dprotobuf_BUILD_TESTS=OFF -Dprotobuf_WITH_ZLIB=ON -Dprotobuf_BUILD_SHARED_LIBS=ON
    cmake --build "$deployment/protobuf-build" --parallel 12
    cmake --install "$deployment/protobuf-build"
fi
protobuf_library="$native/lib64/libprotobuf.so"
if [[ ! -f "$protobuf_library" ]]; then
    protobuf_library="$native/lib/libprotobuf.so"
fi
cmake -S "$astra/build/astra_analytical" -B "$astra/build/astra_analytical/build" \
    -G Ninja -DProtobuf_LIBRARY="$protobuf_library"
bash "$astra/build/astra_analytical/build.sh"
printf 'LLMServingSim deployment ready at %s\n' "$deployment"
