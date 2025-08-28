git config --global --add safe.directory $(pwd) && git config --global --add safe.directory $(pwd)/thirdparty/pybind11 && git submodule init && git submodule update
apt update && DEBIAN_FRONTEND=noninteractive apt install -y bison flex tcl libcairo2-dev cmake libtbb-dev
pip3 install torch==2.0.0+cu118 --index-url https://download.pytorch.org/whl/cu118
# pip3 install torch==2.0.0+cu118 torchvision==0.15.1+cu118 --index-url https://download.pytorch.org/whl/cu118
pip3 install -r requirements.txt