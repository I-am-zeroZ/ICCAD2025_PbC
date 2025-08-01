dataset="iccad2015"

# get dir names from data/raw/iccad2015/
dir_names=$(ls data/raw/$dataset/)

ARGVS="--timing_opt True"
# run all the scripts in the dir
for dir in $dir_names; do
    test_name=$(echo $dir | sed 's/\.txt//')
    echo Test case:$test_name
    python3 main.py --dataset $dataset --design_name $test_name $ARGVS
done
