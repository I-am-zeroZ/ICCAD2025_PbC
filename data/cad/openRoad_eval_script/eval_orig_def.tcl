# This script evaluates the original DEF file using OpenROAD
if {![info exists ::env(DESIGN_NAME)]} {
    puts "Error: DESIGN_NAME environment variable not set."
    puts "Usage: DESIGN_NAME=<design_name> openroad eval_orig_def.tcl"
    exit 1
}
set design_name $::env(DESIGN_NAME)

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
read_def ../ICCAD25_testcases/${design_name}/${design_name}.def
read_sdc ../ICCAD25_testcases/${design_name}/${design_name}.sdc
source ../ASAP7/setRC.tcl
estimate_parasitics -placement
report_tns
report_wns
report_power
check_placement -report_file_name orig_report.json
#save_image ./eval_def
exit
