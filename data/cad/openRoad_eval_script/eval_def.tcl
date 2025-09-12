# This script evaluates the post-DP DEF file using OpenROAD
if {![info exists ::env(DESIGN_NAME)] || ![info exists ::env(DENS)]} {
    puts "Error: DESIGN_NAME environment variable not set."
    puts "Usage: DESIGN_NAME=<design_name> DENS=<density> openroad eval_def.tcl"
    exit 1
}
set design_name $::env(DESIGN_NAME)
set density $::env(DENS)

puts "reading lib.."
foreach libFile [glob "../ASAP7/LIB/*nldm*.lib"] {
    puts "lib: $libFile"
    read_liberty $libFile
}
puts "reading lef.."
read_lef ../ASAP7/techlef/asap7_tech_1x_201209.lef
foreach lef [glob "../ASAP7/LEF/*.lef"] {
    read_lef $lef
}
puts "reading def.."
read_def ../../../result/${design_name}_eval_${density}/output/placement_${design_name}_dp.def
#read_def ../ICCAD25_testcases/des/des.def
read_sdc ../ICCAD25_testcases/${design_name}/${design_name}.sdc
source ../ASAP7/setRC.tcl
estimate_parasitics -placement
report_tns
report_wns
report_power
check_placement -report_file_name report.json
#save_image ./eval_def
exit
