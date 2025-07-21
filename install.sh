git config --global --add safe.directory $(pwd) && git config --global --add safe.directory $(pwd)/thirdparty/pybind11 && git submodule init && git submodule update
apt update && DEBIAN_FRONTEND=noninteractive apt install -y bison flex tcl libcairo2-dev cmake

# Install graph-tool for INSTA
mkdir -p download
pushd download
wget https://repo.prefix.dev/conda-forge/noarch/_x86_64-microarch-level-2-1_x86_64_v2.conda
mamba install _x86_64-microarch-level-2-1_x86_64_v2.conda
wget https://repo.prefix.dev/conda-forge/linux-64/graph-tool-base-2.68-py311h3a1c13a_1101.conda
mamba install graph-tool-base-2.68-py311h3a1c13a_1101.conda
mamba install pycairo --yes
popd
rm -rf download

pip3 install torch==2.0.0+cu118 --index-url https://download.pytorch.org/whl/cu118
# pip3 install torch==2.0.0+cu118 torchvision==0.15.1+cu118 --index-url https://download.pytorch.org/whl/cu118
pip3 install -r requirements.txt
pip3 install pyinstaller
