import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from thirdparty.INSTA import INSTA
import time
from utils import *
import pandas as pd

insta = INSTA()
base = 'data/cad/ICCAD25_testcases/' 
design_name = 'aes'

design_path = os.path.join(base, design_name)
# print(f"Design path: {design_path}")
if not os.path.exists(design_path):
    raise FileNotFoundError(f"Design path {design_path} does not exist.")
# find a folder whose name starts with 'INSTA' under design_path
insta_inputs_path = None
for root, dirs, files in os.walk(design_path):
    for dir_name in dirs:
        if dir_name.startswith('INSTA'):
            insta_inputs_path = os.path.join(root, dir_name)
            break
    if insta_inputs_path:
        break

# print(f"Using insta_inputs path: {insta_inputs_path}")

insta.do_set_insta_path(insta_inputs_path, design_name)
insta.do_initialization()

insta.do_diff_propagation(plot=False)
start_time = time.time()
(-insta.tns).backward()
# get the gradient of the tns
end_time = time.time()
print(f"Runtime of backward(): {end_time - start_time:.6f} seconds")

insta.do_extract_arc_grads()

# dump the gradients into the log file
print("net Arc gradients:")
for arc, grad in insta.netArc_2_riseFallGrads.items():
    print(f"Arc: {arc}, Gradient: {grad}")
print("\n")
    
print("cell Arc gradients done.")
for arc, grad in insta.cellArc_2_riseFallGrads.items():
    print(f"Cell Arc: {arc}, Gradient: {grad}")
print("\n")

print("Stage gradients:")
for stage, grad in insta.outPinName_2_stageGrad.items():
    print(f"Stage: {stage}, Gradient: {grad}")
    
# dump the gradients into 3 csv file under /tool/test_INSTA_{design_name}
# first create a DataFrame


# grads = insta.netArc_2_riseFallGrads
# for grad in grads:
#     print(grad, grads[grad])

insta.do_eval_propagation(plot=False)
