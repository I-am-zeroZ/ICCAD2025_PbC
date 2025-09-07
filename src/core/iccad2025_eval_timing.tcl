if {![info exists ::env(DESIGN_NAME)] || ![info exists ::env(HWA)]} {
    puts "Error: DESIGN_NAME environment variable not set."
    puts "Usage: DESIGN_NAME=<design_name> DEF=<def_file> HWA=<hwa> openroad eval_def.tcl"
    exit 1
}
set design_name $::env(DESIGN_NAME)
set def_file $::env(DEF)
set hwa $::env(HWA)

puts "reading lib.."
foreach libFile [glob ${hwa}/data/raw/iccad2025/ASAP7/LIB/*nldm*.lib] {
    puts "lib: $libFile"
    read_liberty $libFile
}
puts "reading lef.."
read_lef ${hwa}/data/raw/iccad2025/ASAP7/techlef/asap7_tech_1x_201209.lef
foreach lef [glob ${hwa}/data/raw/iccad2025/ASAP7/LEF/*.lef] {
    read_lef $lef
}
puts "reading def.."
read_def $def_file
read_sdc ${hwa}/data/raw/iccad2025/${design_name}/${design_name}.sdc
source ${hwa}/data/raw/iccad2025/ASAP7/setRC.tcl
estimate_parasitics -placement

report_tns
# report_wns
# report_power

# check_placement -report_file_name report.json

# file mkdir reports
# set rc [check_placement -verbose -report_file_name reports/check_placement.json]

# if {$rc != 0} {
#   puts "Placement illegal. See reports/check_placement.json"
#   exit 1
# }

# puts "CWD: [pwd]"
# set rpt_dir  [file normalize [file join [pwd] reports]]
# file mkdir $rpt_dir
# set rpt_file [file join $rpt_dir check_placement.json]
# set rc [check_placement -verbose -report_file_name $rpt_file]
# puts "check_placement rc = $rc"
# puts "Report expected at: $rpt_file"
# puts "Report exists? [file exists $rpt_file]"


#save_image ./eval_def
exit