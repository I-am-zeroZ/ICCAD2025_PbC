import os
import sys

def get_pyinstall_path(relative_path):
    """
    Constructs an absolute path for a resource, handling both
    standard script execution and PyInstaller bundled executables.
    """
    if getattr(sys, 'frozen', False):
        # We are running in a PyInstaller bundle
        base_path = sys._MEIPASS
        re = os.path.join(base_path, relative_path)
        # print(f"Use pyinstall path: {re}")
        return re
    else:
        # We are running a regular .py script
        return relative_path