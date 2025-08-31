import PyInstaller.__main__
import shutil
import os
import os.path as osp
import sys
# pyinstaller  --add-binary cpp_to_py/cpybin/libflute.so:. --add-binary cpp_to_py/cpybin/libxplace_common.so:. --add-binary /usr/lib/x86_64-linux-gnu/libxcb.so.1:. main.py

def find_lib_files(path):
    prefixes = ["libtbb", "libxcb.so.1"]
    ret = []
    for file in os.listdir(path):
        for prefix in prefixes:
            if file.startswith(prefix):
                ret.append('--add-binary')
                ret.append(os.path.join(path, file) + ':.')
    return ret

def find_tcl_files(path):
    ret = []
    # for root, dirs, files in os.walk(path):
    # for file in files:
    #     if file.endswith('.tcl'):
    #         ret.append(os.path.join(root, file))

    for file in os.listdir(path):
        if file.endswith('.tcl'):
            pth = os.path.join(path, file)
            ret.append('--add-data')
            ret.append(pth + ':' + path)
    return ret

def find_tcl_json_files(path):
    ret = []
    for file in os.listdir(path):
        # if is file
        if os.path.isfile(os.path.join(path, file)):
            pth = os.path.join(path, file)
            ret.append('--add-data')
            ret.append(pth + ':' + path)
    return ret

pyinstaller_args = [
    'main.py',
    '--add-binary',
    'cpp_to_py/cpybin/libflute.so:.',
    '--add-binary',
    'cpp_to_py/cpybin/libxplace_common.so:.',
    '--add-data',
    'thirdparty/flute/POWV9.dat:thirdparty/flute',
    '--add-data',
    'thirdparty/flute/POST9.dat:thirdparty/flute',
    '--add-data',
    'thirdparty/flute_mp/lut.ICCAD2015/POST9.dat:thirdparty/flute_mp/lut.ICCAD2015',
    '--add-data',
    'thirdparty/flute_mp/lut.ICCAD2015/POWV9.dat:thirdparty/flute_mp/lut.ICCAD2015',
    '--noconfirm'
]
tcls = find_tcl_files('cpp_to_py/common/lib/sdc')
json_tcls = find_tcl_json_files('cpp_to_py/common/lib/sdc/json')
pyinstaller_args += tcls
pyinstaller_args += json_tcls
pyinstaller_args += find_lib_files('/usr/lib/x86_64-linux-gnu')
print("--------------------------------")
print("pyinstaller_args:")
print(pyinstaller_args)

PyInstaller.__main__.run(pyinstaller_args)

# Copy run.sh to dist/main
shutil.copy('run_deploy.sh', 'dist/run.sh')

import pulp
pulp_path = pulp.__path__[0]
print("pulp_path:")
print(pulp_path)

shutil.copytree(pulp_path, 'dist/main/_internal/pulp')

import graph_tool
graph_tool_path = graph_tool.__path__[0]
print("graph_tool_path:")
print(graph_tool_path)

# replace libstdc++.so.X with sys.executable
conda_path = sys.executable
conda_path = osp.dirname(osp.dirname(conda_path))
conda_libcpp = osp.join(conda_path, 'lib/libstdc++.so')
for file in os.listdir("dist/main/_internal/"):
    if file.startswith('libstdc++.so'):
        shutil.copy(conda_libcpp, osp.join("dist/main/_internal/", file))

shutil.copytree(graph_tool_path, 'dist/main/_internal/graph_tool', dirs_exist_ok=True)

from thirdparty import INSTA
INSTA_path = INSTA.__path__[0]
print("INSTA_path:")
print(INSTA_path)

shutil.copytree(INSTA_path, 'dist/main/_internal/thirdparty/INSTA', dirs_exist_ok=True)

