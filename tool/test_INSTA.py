import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from thirdparty.INSTA import INSTA
import time

insta = INSTA()
insta.do_set_insta_path('thirdparty/INSTA/testcase/aes_cipher_top/', 'aes')
insta.do_initialization()

insta.do_diff_propagation(plot=False)
start_time = time.time()
(-insta.tns).backward()
# get the gradient of the tns
end_time = time.time()
print(f"Runtime of backward(): {end_time - start_time:.6f} seconds")

insta.do_extract_arc_grads()

# grads = insta.netArc_2_riseFallGrads
# for grad in grads:
#     print(grad, grads[grad])

insta.do_eval_propagation(plot=False)
